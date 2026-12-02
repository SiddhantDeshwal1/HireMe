"""
HireMe AI Interview Session Store
==================================
Dual-backend short-lived session store (Redis with thread-safe in-memory fallback).
Provides:
  - Session state persistence with TTL
  - Session locking (`acquire_session_lock(session_id)`) with timeout & reentrancy support
  - Turn state persistence and progress tracking
  - Event pub/sub & SSE streaming (`publish_event()`, `subscribe_events()`)
  - Event replay buffer for reconnecting clients
"""
from __future__ import annotations

import asyncio
import collections
import json
import logging
import os
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from typing import Any, AsyncGenerator, Dict, List, Optional, Set

try:
    from models.interview import (
        InterviewSession,
        SessionEvent,
        TurnState,
    )
except ImportError:
    from backend.models.interview import (
        InterviewSession,
        SessionEvent,
        TurnState,
    )

log = logging.getLogger(__name__)

REDIS_URL = os.getenv("REDIS_URL", "").strip()
DEFAULT_SESSION_TTL = int(os.getenv("INTERVIEW_SESSION_TTL_SECS", "7200"))  # 2 hours
EVENT_BUFFER_SIZE = 100


class SessionLockError(Exception):
    """Raised when session lock cannot be acquired within timeout."""
    pass


class SessionLockContext:
    """Universal sync/async session lock context manager."""

    def __init__(self, lock_impl, session_id: str, timeout: float = 10.0):
        self._lock_impl = lock_impl
        self.session_id = session_id
        self.timeout = timeout
        self._acquired = False

    def __enter__(self):
        self._acquired = self._lock_impl._acquire_sync(self.session_id, self.timeout)
        if not self._acquired:
            raise SessionLockError(f"Failed to acquire session lock for {self.session_id} within {self.timeout}s")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._acquired:
            self._lock_impl._release_sync(self.session_id)
            self._acquired = False

    async def __aenter__(self):
        # Run sync acquire in threadpool or await asyncio lock
        self._acquired = await self._lock_impl._acquire_async(self.session_id, self.timeout)
        if not self._acquired:
            raise SessionLockError(f"Failed to acquire session lock for {self.session_id} within {self.timeout}s")
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self._acquired:
            await self._lock_impl._release_async(self.session_id)
            self._acquired = False


class InterviewSessionStore:
    """High-performance Redis and in-memory session store for interview orchestration."""

    def __init__(self, default_ttl_secs: int = DEFAULT_SESSION_TTL, redis_url: Optional[str] = None):
        self.default_ttl = default_ttl_secs
        self.redis_url = redis_url if redis_url is not None else REDIS_URL
        self._redis = None
        self._redis_sub = None

        # In-memory storage structures
        self._memory_lock = threading.RLock()
        self._memory_sessions: Dict[str, tuple[float, InterviewSession]] = {}
        self._memory_locks: Dict[str, threading.RLock] = {}
        self._async_locks: Dict[str, asyncio.Lock] = {}
        self._memory_history: Dict[str, collections.deque[SessionEvent]] = {}
        self._subscribers: Dict[str, Set[asyncio.Queue[SessionEvent]]] = {}

        self._init_redis()

    def _init_redis(self) -> None:
        if not self.redis_url:
            log.info("INTERVIEW_STORE: No REDIS_URL configured; using thread-safe in-memory store.")
            return

        try:
            import redis
            client = redis.Redis.from_url(self.redis_url, decode_responses=True, socket_timeout=3.0)
            client.ping()
            self._redis = client
            log.info("INTERVIEW_STORE: Connected to Redis at %s", self.redis_url)
        except Exception as exc:
            log.warning("INTERVIEW_STORE: Redis connection failed (%s); fallback to in-memory: %s", self.redis_url, exc)
            self._redis = None

    @property
    def is_redis_active(self) -> bool:
        return self._redis is not None

    # -------------------------------------------------------------------------
    # Session Locks
    # -------------------------------------------------------------------------
    def acquire_session_lock(self, session_id: str, timeout_secs: float = 10.0) -> SessionLockContext:
        """Returns a context manager usable with both `with` and `async with`."""
        return SessionLockContext(self, session_id, timeout_secs)

    def _acquire_sync(self, session_id: str, timeout: float) -> bool:
        if self._redis is not None:
            try:
                # Use Redis distributed lock
                lock_key = f"interview:lock:{session_id}"
                deadline = time.time() + timeout
                while time.time() < deadline:
                    # NX with PX expiration
                    if self._redis.set(lock_key, "locked", nx=True, px=int(timeout * 1000)):
                        return True
                    time.sleep(0.02)
                return False
            except Exception as exc:
                log.warning("INTERVIEW_STORE: Redis lock failed, falling back to memory lock: %s", exc)

        with self._memory_lock:
            if session_id not in self._memory_locks:
                self._memory_locks[session_id] = threading.RLock()
            lock = self._memory_locks[session_id]

        return lock.acquire(timeout=timeout)

    def _release_sync(self, session_id: str) -> None:
        if self._redis is not None:
            try:
                lock_key = f"interview:lock:{session_id}"
                self._redis.delete(lock_key)
                return
            except Exception as exc:
                log.warning("INTERVIEW_STORE: Redis release lock failed: %s", exc)

        with self._memory_lock:
            lock = self._memory_locks.get(session_id)
            if lock is not None:
                try:
                    lock.release()
                except RuntimeError:
                    pass

    async def _acquire_async(self, session_id: str, timeout: float) -> bool:
        if self._redis is not None:
            # Run the redis sync polling in an executor
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(None, self._acquire_sync, session_id, timeout)

        # Asyncio lock for in-memory
        with self._memory_lock:
            if session_id not in self._async_locks:
                self._async_locks[session_id] = asyncio.Lock()
            async_lock = self._async_locks[session_id]

        try:
            await asyncio.wait_for(async_lock.acquire(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False

    async def _release_async(self, session_id: str) -> None:
        if self._redis is not None:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, self._release_sync, session_id)
            return

        with self._memory_lock:
            async_lock = self._async_locks.get(session_id)
            if async_lock is not None and async_lock.locked():
                async_lock.release()

    # -------------------------------------------------------------------------
    # Session Persistence CRUD
    # -------------------------------------------------------------------------
    def save_session(self, session: InterviewSession, ttl: Optional[int] = None) -> None:
        now = time.time()
        effective_ttl = ttl if ttl is not None else self.default_ttl
        session.updated_at = now
        session.expires_at = now + effective_ttl

        if self._redis is not None:
            try:
                key = f"interview:session:{session.session_id}"
                raw = session.model_dump_json()
                self._redis.set(key, raw, ex=effective_ttl)
                return
            except Exception as exc:
                log.warning("INTERVIEW_STORE: Redis save_session failed, writing to memory: %s", exc)

        with self._memory_lock:
            self._cleanup_expired_memory_sessions()
            self._memory_sessions[session.session_id] = (session.expires_at, session)

    def get_session(self, session_id: str) -> Optional[InterviewSession]:
        now = time.time()

        if self._redis is not None:
            try:
                key = f"interview:session:{session_id}"
                raw = self._redis.get(key)
                if raw is not None:
                    return InterviewSession.model_validate_json(raw)
                return None
            except Exception as exc:
                log.warning("INTERVIEW_STORE: Redis get_session failed, reading from memory: %s", exc)

        with self._memory_lock:
            entry = self._memory_sessions.get(session_id)
            if entry is not None:
                expires_at, sess = entry
                if now < expires_at:
                    return sess
                else:
                    self._memory_sessions.pop(session_id, None)
        return None

    def delete_session(self, session_id: str) -> bool:
        deleted = False
        if self._redis is not None:
            try:
                key = f"interview:session:{session_id}"
                hist_key = f"interview:history:{session_id}"
                lock_key = f"interview:lock:{session_id}"
                count = self._redis.delete(key, hist_key, lock_key)
                deleted = (count > 0)
            except Exception as exc:
                log.warning("INTERVIEW_STORE: Redis delete_session failed: %s", exc)

        with self._memory_lock:
            if session_id in self._memory_sessions:
                self._memory_sessions.pop(session_id, None)
                deleted = True
            self._memory_locks.pop(session_id, None)
            self._async_locks.pop(session_id, None)
            self._memory_history.pop(session_id, None)
            self._subscribers.pop(session_id, None)

        return deleted

    def list_active_sessions(self) -> List[str]:
        now = time.time()
        active_ids = set()

        if self._redis is not None:
            try:
                keys = self._redis.keys("interview:session:*")
                for k in keys:
                    active_ids.add(k.replace("interview:session:", ""))
            except Exception as exc:
                log.warning("INTERVIEW_STORE: Redis list_active_sessions failed: %s", exc)

        with self._memory_lock:
            for s_id, (expires_at, _) in list(self._memory_sessions.items()):
                if now < expires_at:
                    active_ids.add(s_id)
                else:
                    self._memory_sessions.pop(s_id, None)

        return sorted(list(active_ids))

    def _cleanup_expired_memory_sessions(self) -> None:
        now = time.time()
        expired = [s_id for s_id, (exp, _) in self._memory_sessions.items() if now >= exp]
        for s_id in expired:
            self._memory_sessions.pop(s_id, None)
            self._memory_locks.pop(s_id, None)
            self._async_locks.pop(s_id, None)
            self._memory_history.pop(s_id, None)
            self._subscribers.pop(s_id, None)

    # -------------------------------------------------------------------------
    # Turn State Management
    # -------------------------------------------------------------------------
    def save_turn(self, session_id: str, turn: TurnState) -> None:
        """Atomically appends or updates a turn in session state."""
        session = self.get_session(session_id)
        if not session:
            raise ValueError(f"Session {session_id} not found")

        # Update or append
        existing_idx = next((i for i, t in enumerate(session.turns) if t.turn_id == turn.turn_id), None)
        if existing_idx is not None:
            session.turns[existing_idx] = turn
        else:
            session.turns.append(turn)

        session.current_turn = turn
        self.save_session(session)

    def get_current_turn(self, session_id: str) -> Optional[TurnState]:
        session = self.get_session(session_id)
        if not session:
            return None
        return session.current_turn

    # -------------------------------------------------------------------------
    # Event Delivery / SSE PubSub
    # -------------------------------------------------------------------------
    def publish_event(self, session_id: str, event: SessionEvent | Dict[str, Any]) -> SessionEvent:
        """Publishes an event to all subscribers and appends to replay buffer."""
        if isinstance(event, dict):
            event = SessionEvent(session_id=session_id, **event)

        event_json = event.model_dump_json()

        # Buffer in memory
        with self._memory_lock:
            if session_id not in self._memory_history:
                self._memory_history[session_id] = collections.deque(maxlen=EVENT_BUFFER_SIZE)
            self._memory_history[session_id].append(event)

            # Deliver to local in-memory async queues
            subscribers = self._subscribers.get(session_id, set())
            for q in list(subscribers):
                try:
                    q.put_nowait(event)
                except asyncio.QueueFull:
                    log.warning("Subscriber queue full for session %s, dropping event", session_id)

        # Deliver to Redis if active
        if self._redis is not None:
            try:
                hist_key = f"interview:history:{session_id}"
                channel = f"interview:channel:{session_id}"
                pipe = self._redis.pipeline()
                pipe.rpush(hist_key, event_json)
                pipe.ltrim(hist_key, -EVENT_BUFFER_SIZE, -1)
                pipe.expire(hist_key, self.default_ttl)
                pipe.publish(channel, event_json)
                pipe.execute()
            except Exception as exc:
                log.warning("INTERVIEW_STORE: Redis publish_event failed: %s", exc)

        return event

    def get_event_history(self, session_id: str, last_event_id: Optional[str] = None) -> List[SessionEvent]:
        """Retrieves replay events for reconnection after last_event_id."""
        events: List[SessionEvent] = []

        if self._redis is not None:
            try:
                hist_key = f"interview:history:{session_id}"
                raw_items = self._redis.lrange(hist_key, 0, -1)
                if raw_items:
                    for raw in raw_items:
                        try:
                            events.append(SessionEvent.model_validate_json(raw))
                        except Exception:
                            continue
            except Exception as exc:
                log.warning("INTERVIEW_STORE: Redis get_event_history failed: %s", exc)

        if not events:
            with self._memory_lock:
                deque_items = self._memory_history.get(session_id, collections.deque())
                events = list(deque_items)

        if last_event_id:
            idx = next((i for i, e in enumerate(events) if e.event_id == last_event_id), None)
            if idx is not None:
                return events[idx + 1:]

        return events

    async def subscribe_events(
        self,
        session_id: str,
        last_event_id: Optional[str] = None,
        heartbeat_interval: float = 15.0,
    ) -> AsyncGenerator[SessionEvent, None]:
        """
        Async generator for Server-Sent Events (SSE).
        Replays buffered events since last_event_id, then yields real-time events.
        """
        queue: asyncio.Queue[SessionEvent] = asyncio.Queue(maxsize=EVENT_BUFFER_SIZE)

        with self._memory_lock:
            if session_id not in self._subscribers:
                self._subscribers[session_id] = set()
            self._subscribers[session_id].add(queue)

        # 1. Replay missed events
        missed_events = self.get_event_history(session_id, last_event_id)
        for evt in missed_events:
            yield evt

        # 2. Stream new events
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=heartbeat_interval)
                    yield event
                    if event.event_type in ("completed", "cancelled", "failed"):
                        break
                except asyncio.TimeoutError:
                    # Yield heartbeat keepalive
                    yield SessionEvent(
                        session_id=session_id,
                        event_type="heartbeat",
                        data={"time": time.time()}
                    )
        finally:
            with self._memory_lock:
                subs = self._subscribers.get(session_id)
                if subs and queue in subs:
                    subs.remove(queue)
                if subs is not None and len(subs) == 0:
                    self._subscribers.pop(session_id, None)


# Global singleton instance
interview_store = InterviewSessionStore()
