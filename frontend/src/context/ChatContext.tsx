'use client';

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from 'react';
import { usePreferences } from '@/context/PreferencesContext';
import {
  buildSanitizedCandidateContext,
  buildSanitizedJobContext,
  fetchChatStatus,
  fetchUserProfile,
  streamChatCompletion,
} from '@/lib/api';
import {
  ChatMessageItem,
  ChatRequestPayload,
  ChatStatusResponse,
  JobPosting,
  UserProfile,
  UserProfileDashboard,
} from '@/types/job';

export interface ChatContextValue {
  isOpen: boolean;
  setIsOpen: (open: boolean) => void;
  toggleChat: () => void;
  openChatWithPrompt: (prompt?: string) => void;
  activeJob: JobPosting | null;
  setActiveJob: (job: JobPosting | null) => void;
  includeActiveJob: boolean;
  setIncludeActiveJob: (include: boolean) => void;
  messages: ChatMessageItem[];
  isStreaming: boolean;
  chatStatus: ChatStatusResponse | null;
  refreshChatStatus: () => Promise<void>;
  sendMessage: (content: string) => Promise<void>;
  stopStreaming: () => void;
  clearMessages: () => void;
}

const MESSAGES_STORAGE_KEY = 'hireme_copilot_messages_v1';
const MAX_STORED_MESSAGES = 50;
const MAX_CONTEXT_HISTORY = 20;
const SERVER_MESSAGES: ChatMessageItem[] = [];

let cachedMessages: ChatMessageItem[] = SERVER_MESSAGES;
let isMessagesHydrated = false;
const messageListeners = new Set<() => void>();

function emitMessagesChange(): void {
  for (const listener of messageListeners) {
    listener();
  }
}

function subscribeMessages(callback: () => void): () => void {
  messageListeners.add(callback);
  return () => {
    messageListeners.delete(callback);
  };
}

function getMessagesSnapshot(): ChatMessageItem[] {
  return cachedMessages;
}

function getServerMessagesSnapshot(): ChatMessageItem[] {
  return SERVER_MESSAGES;
}

function isValidStoredMessage(value: unknown): value is ChatMessageItem {
  if (typeof value !== 'object' || value === null) return false;
  const candidate = value as Partial<ChatMessageItem>;
  return (
    typeof candidate.id === 'string' &&
    (candidate.role === 'user' || candidate.role === 'assistant') &&
    typeof candidate.content === 'string' &&
    typeof candidate.createdAt === 'string'
  );
}

function hydrateMessagesFromSession(): void {
  if (isMessagesHydrated || typeof window === 'undefined') return;
  isMessagesHydrated = true;
  try {
    const raw = sessionStorage.getItem(MESSAGES_STORAGE_KEY);
    if (!raw) return;
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return;

    const restored = parsed
      .filter(isValidStoredMessage)
      .filter((m) => m.role === 'user' || m.content.trim().length > 0 || m.isError)
      .slice(-MAX_STORED_MESSAGES)
      .map((m) => ({
        ...m,
        isStreaming: false,
      }));

    if (restored.length > 0) {
      cachedMessages = restored;
      emitMessagesChange();
    }
  } catch {
    // Ignore malformed sessionStorage data
  }
}

function persistMessagesToSession(items: ChatMessageItem[]): void {
  if (typeof window === 'undefined') return;
  try {
    const sanitized = items
      .filter((m) => m.role === 'user' || m.content.trim().length > 0 || m.isError)
      .slice(-MAX_STORED_MESSAGES)
      .map((m) => ({
        ...m,
        isStreaming: false,
      }));
    sessionStorage.setItem(MESSAGES_STORAGE_KEY, JSON.stringify(sanitized));
  } catch {
    // Ignore sessionStorage quota or privacy errors
  }
}

function updateStoredMessages(
  updater: ChatMessageItem[] | ((prev: ChatMessageItem[]) => ChatMessageItem[]),
  persist: boolean = false
): void {
  const next = typeof updater === 'function' ? updater(cachedMessages) : updater;
  cachedMessages = next;
  if (persist) {
    persistMessagesToSession(next);
  }
  emitMessagesChange();
}

function createMessageId(prefix: string): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}_${crypto.randomUUID()}`;
  }
  return `${prefix}_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

function formatFriendlyChatError(code: string, message: string): string {
  if (code === 'missing_api_key') {
    return (
      message ||
      'AI Career Copilot is not configured yet. Add NVIDIA_API_KEY to backend/.env and restart the backend server to enable live responses.'
    );
  }
  if (code === 'rate_limited') {
    return (
      message ||
      'The AI Copilot is temporarily rate-limited. Please wait a few seconds and try again.'
    );
  }
  if (code === 'network_error') {
    return (
      message ||
      'Unable to reach the HireMe backend right now. Please make sure the FastAPI server is running and try again.'
    );
  }
  return message || 'Something went wrong while generating a response. Please try again.';
}

const ChatContext = createContext<ChatContextValue | undefined>(undefined);

export function ChatProvider({ children }: { children: React.ReactNode }) {
  const { profile, currentUser } = usePreferences();

  const messages = useSyncExternalStore(
    subscribeMessages,
    getMessagesSnapshot,
    getServerMessagesSnapshot
  );

  const [isOpen, setIsOpenState] = useState<boolean>(false);
  const [activeJob, setActiveJobState] = useState<JobPosting | null>(null);
  const [includeActiveJob, setIncludeActiveJobState] = useState<boolean>(true);
  const [isStreaming, setIsStreaming] = useState<boolean>(false);
  const [chatStatus, setChatStatus] = useState<ChatStatusResponse | null>(null);

  const isOpenRef = useRef<boolean>(false);
  const activeJobRef = useRef<JobPosting | null>(null);
  const includeActiveJobRef = useRef<boolean>(true);
  const isStreamingRef = useRef<boolean>(false);
  const abortControllerRef = useRef<AbortController | null>(null);
  const profileRef = useRef<UserProfile>(profile);
  const dashboardProfileRef = useRef<UserProfileDashboard | null>(null);

  useEffect(() => {
    hydrateMessagesFromSession();
  }, []);

  useEffect(() => {
    profileRef.current = profile;
  }, [profile]);

  useEffect(() => {
    let cancelled = false;
    const username = currentUser?.username || 'admin';
    fetchUserProfile(username)
      .then((data) => {
        if (!cancelled) {
          dashboardProfileRef.current = data;
        }
      })
      .catch(() => {
        // Ignore enrichment errors; fallback preferences remain available
      });
    return () => {
      cancelled = true;
    };
  }, [currentUser?.username]);

  useEffect(() => {
    let cancelled = false;
    fetchChatStatus()
      .then((status) => {
        if (!cancelled) {
          setChatStatus(status);
        }
      })
      .catch(() => {
        // Fallback status already handled inside fetchChatStatus
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  const refreshChatStatus = useCallback(async (): Promise<void> => {
    const status = await fetchChatStatus();
    setChatStatus(status);
  }, []);

  const setIsOpen = useCallback((open: boolean): void => {
    isOpenRef.current = open;
    setIsOpenState(open);
    if (open) {
      void fetchChatStatus().then((status) => {
        setChatStatus(status);
      });
    }
  }, []);

  const toggleChat = useCallback((): void => {
    setIsOpen(!isOpenRef.current);
  }, [setIsOpen]);

  const setActiveJob = useCallback((job: JobPosting | null): void => {
    activeJobRef.current = job;
    setActiveJobState(job);
  }, []);

  const setIncludeActiveJob = useCallback((include: boolean): void => {
    includeActiveJobRef.current = include;
    setIncludeActiveJobState(include);
  }, []);

  const stopStreaming = useCallback((): void => {
    const controller = abortControllerRef.current;
    if (controller) {
      abortControllerRef.current = null;
      controller.abort();
    }
    isStreamingRef.current = false;
    setIsStreaming(false);
    updateStoredMessages(
      (prev) =>
        prev
          .filter((msg) => !(msg.isStreaming && !msg.isError && msg.content.length === 0))
          .map((msg) => (msg.isStreaming ? { ...msg, isStreaming: false } : msg)),
      true
    );
  }, []);

  const clearMessages = useCallback((): void => {
    const controller = abortControllerRef.current;
    if (controller) {
      abortControllerRef.current = null;
      controller.abort();
    }
    isStreamingRef.current = false;
    setIsStreaming(false);
    cachedMessages = SERVER_MESSAGES;
    if (typeof window !== 'undefined') {
      try {
        sessionStorage.removeItem(MESSAGES_STORAGE_KEY);
      } catch {
        // Ignore sessionStorage errors
      }
    }
    emitMessagesChange();
  }, []);

  const sendMessage = useCallback(async (content: string): Promise<void> => {
    const trimmed = content.trim();
    if (!trimmed || isStreamingRef.current) return;

    hydrateMessagesFromSession();

    const nowIso = new Date().toISOString();
    const userMessage: ChatMessageItem = {
      id: createMessageId('usr'),
      role: 'user',
      content: trimmed,
      createdAt: nowIso,
    };

    const assistantId = createMessageId('ast');
    const assistantMessage: ChatMessageItem = {
      id: assistantId,
      role: 'assistant',
      content: '',
      createdAt: nowIso,
      isStreaming: true,
    };

    const priorMessages = cachedMessages;
    updateStoredMessages([...priorMessages, userMessage, assistantMessage], false);

    const controller = new AbortController();
    abortControllerRef.current = controller;
    isStreamingRef.current = true;
    setIsStreaming(true);

    const historyForApi = [...priorMessages, userMessage]
      .filter((m) => !m.isError && m.content.trim().length > 0)
      .slice(-MAX_CONTEXT_HISTORY)
      .map((m) => ({
        role: m.role,
        content: m.content,
      }));

    const jobToInclude = includeActiveJobRef.current ? activeJobRef.current : null;
    const payload: ChatRequestPayload = {
      messages: historyForApi,
      jobContext: buildSanitizedJobContext(jobToInclude),
      candidateContext: buildSanitizedCandidateContext(
        profileRef.current,
        dashboardProfileRef.current
      ),
      includeJobContext: Boolean(jobToInclude),
    };

    let hasError = false;

    try {
      await streamChatCompletion(
        payload,
        {
          onToken: (token) => {
            updateStoredMessages(
              (prev) =>
                prev.map((msg) =>
                  msg.id === assistantId
                    ? { ...msg, content: msg.content + token, isStreaming: true }
                    : msg
                ),
              false
            );
          },
          onError: (code, message) => {
            hasError = true;
            if (code === 'missing_api_key') {
              setChatStatus((prev) => (prev ? { ...prev, configured: false } : prev));
            }
            const friendly = formatFriendlyChatError(code, message);
            updateStoredMessages(
              (prev) =>
                prev.map((msg) =>
                  msg.id === assistantId
                    ? {
                        ...msg,
                        content: msg.content.trim()
                          ? `${msg.content}\n\n${friendly}`
                          : friendly,
                        isStreaming: false,
                        isError: true,
                      }
                    : msg
                ),
              true
            );
          },
          onDone: () => {
            if (hasError || controller.signal.aborted) return;
            updateStoredMessages(
              (prev) =>
                prev.map((msg) =>
                  msg.id === assistantId
                    ? {
                        ...msg,
                        content:
                          msg.content.trim().length > 0
                            ? msg.content
                            : 'I could not generate a response for that prompt. Please try rephrasing your question.',
                        isStreaming: false,
                      }
                    : msg
                ),
              true
            );
          },
        },
        controller.signal
      );
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
        isStreamingRef.current = false;
        setIsStreaming(false);
      }
      updateStoredMessages(
        (prev) =>
          prev
            .filter((msg) => !(msg.id === assistantId && !msg.isError && msg.content.length === 0))
            .map((msg) => (msg.id === assistantId ? { ...msg, isStreaming: false } : msg)),
        true
      );
    }
  }, []);

  const openChatWithPrompt = useCallback(
    (prompt?: string): void => {
      setIsOpen(true);
      const trimmed = prompt?.trim();
      if (trimmed) {
        void sendMessage(trimmed);
      }
    },
    [sendMessage, setIsOpen]
  );

  const contextValue = useMemo<ChatContextValue>(
    () => ({
      isOpen,
      setIsOpen,
      toggleChat,
      openChatWithPrompt,
      activeJob,
      setActiveJob,
      includeActiveJob,
      setIncludeActiveJob,
      messages,
      isStreaming,
      chatStatus,
      refreshChatStatus,
      sendMessage,
      stopStreaming,
      clearMessages,
    }),
    [
      isOpen,
      setIsOpen,
      toggleChat,
      openChatWithPrompt,
      activeJob,
      setActiveJob,
      includeActiveJob,
      setIncludeActiveJob,
      messages,
      isStreaming,
      chatStatus,
      refreshChatStatus,
      sendMessage,
      stopStreaming,
      clearMessages,
    ]
  );

  return <ChatContext.Provider value={contextValue}>{children}</ChatContext.Provider>;
}

export function useChat(): ChatContextValue {
  const context = useContext(ChatContext);
  if (!context) {
    throw new Error('useChat must be used within a ChatProvider');
  }
  return context;
}
