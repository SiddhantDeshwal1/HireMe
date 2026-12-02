"""
HireMe Hardened Multi-Language Code Runner Sandbox
==================================================
Executes untrusted candidate solutions across 6 languages:
  python | javascript | typescript | go | java | cpp

Security & Isolation Architecture:
  - Backend auto-detection (CODE_RUNNER_BACKEND=auto|bwrap|podman|docker|restricted):
      1. `bwrap` (bubblewrap): --unshare-net, --unshare-pid, --die-with-parent,
         read-only OS directory bindings, isolated writable /work scratch dir,
         --tmpfs /tmp, --clearenv, plus RLIMIT_CPU / RLIMIT_AS / RLIMIT_DATA /
         RLIMIT_NPROC / RLIMIT_FSIZE.
      2. `podman` / `docker`: --network=none, --memory=256m, --cpus=1,
         --pids-limit=64, --read-only, isolated /work bind.
      3. `restricted`: isolated temp dir, minimal sanitized env, and RLIMIT_* caps.
  - Default execution timeout: 3.0s per run.
  - Default memory cap: 256MB.
  - Output truncation cap: 64KB.
  - Guaranteed temporary directory cleanup in `finally` (including chmod for Go).
  - Strict separation of visible/custom runs (`is_submission=False`) from
    hidden test evaluation (`is_submission=True`), never leaking hidden inputs
    or expected outputs.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import resource
import secrets
import shutil
import sqlite3
import stat
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import interview_db
    import interview_dsa_catalog
except ImportError:
    from backend import interview_db, interview_dsa_catalog

log = logging.getLogger(__name__)

# ── Constants & Configuration ────────────────────────────────────────────────

SUPPORTED_LANGUAGES: Tuple[str, ...] = (
    "python",
    "javascript",
    "typescript",
    "go",
    "java",
    "cpp",
)

_LANGUAGE_ALIASES: Dict[str, str] = {
    "python": "python",
    "python3": "python",
    "py": "python",
    "javascript": "javascript",
    "js": "javascript",
    "node": "javascript",
    "nodejs": "javascript",
    "typescript": "typescript",
    "ts": "typescript",
    "go": "go",
    "golang": "go",
    "java": "java",
    "cpp": "cpp",
    "c++": "cpp",
    "cxx": "cpp",
}

DEFAULT_TIMEOUT_SECONDS: float = 3.0
DEFAULT_COMPILE_TIMEOUT_SECONDS: float = 45.0
DEFAULT_MEMORY_MB: int = 256
MAX_OUTPUT_BYTES: int = 64 * 1024  # 64KB
MAX_FSIZE_BYTES: int = 16 * 1024 * 1024  # 16MB

_BWRAP_HEALTH_CACHE: Optional[bool] = None
_PODMAN_HEALTH_CACHE: Optional[bool] = None
_DOCKER_HEALTH_CACHE: Optional[bool] = None


def normalize_language(language: str) -> Optional[str]:
    """Normalize a user/API language identifier to a canonical supported language."""
    if not isinstance(language, str):
        return None
    return _LANGUAGE_ALIASES.get(language.strip().lower())


def _truncate_output(text: str, limit: int = MAX_OUTPUT_BYTES) -> str:
    if not text:
        return ""
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= limit:
        return text
    suffix = "\n...[output truncated at 64KB]"
    keep = max(0, limit - len(suffix.encode("utf-8")))
    truncated = encoded[:keep].decode("utf-8", errors="ignore")
    return truncated + suffix


def _probe_bwrap() -> bool:
    global _BWRAP_HEALTH_CACHE
    if _BWRAP_HEALTH_CACHE is not None:
        return _BWRAP_HEALTH_CACHE
    bwrap_bin = shutil.which("bwrap")
    if not bwrap_bin:
        _BWRAP_HEALTH_CACHE = False
        return False
    try:
        cmd = [bwrap_bin]
        for path in ("/usr", "/bin", "/lib", "/lib64", "/etc"):
            if os.path.exists(path):
                cmd.extend(["--ro-bind", path, path])
        cmd.extend(["--dev", "/dev", "--proc", "/proc", "--unshare-net", "--", "/bin/true"])
        res = subprocess.run(cmd, capture_output=True, timeout=3.0)
        _BWRAP_HEALTH_CACHE = res.returncode == 0
    except Exception:
        _BWRAP_HEALTH_CACHE = False
    return _BWRAP_HEALTH_CACHE


def _probe_container_cli(tool: str) -> bool:
    global _PODMAN_HEALTH_CACHE, _DOCKER_HEALTH_CACHE
    if tool == "podman" and _PODMAN_HEALTH_CACHE is not None:
        return _PODMAN_HEALTH_CACHE
    if tool == "docker" and _DOCKER_HEALTH_CACHE is not None:
        return _DOCKER_HEALTH_CACHE
    bin_path = shutil.which(tool)
    ok = False
    if bin_path:
        try:
            res = subprocess.run([bin_path, "info"], capture_output=True, timeout=4.0)
            ok = res.returncode == 0
        except Exception:
            ok = False
    if tool == "podman":
        _PODMAN_HEALTH_CACHE = ok
    elif tool == "docker":
        _DOCKER_HEALTH_CACHE = ok
    return ok


def detect_sandbox_backend(preferred: Optional[str] = None) -> str:
    """
    Detect the strongest available sandbox backend.
    Respects `preferred` or `CODE_RUNNER_BACKEND` (`auto|bwrap|podman|docker|restricted`).
    """
    mode = (preferred or os.environ.get("CODE_RUNNER_BACKEND", "auto")).strip().lower()
    if mode not in ("auto", "bwrap", "podman", "docker", "restricted"):
        mode = "auto"

    if mode == "restricted":
        return "restricted"
    if mode == "bwrap":
        if _probe_bwrap():
            return "bwrap"
        if _probe_container_cli("podman"):
            return "podman"
        return "restricted"
    if mode == "podman":
        if _probe_container_cli("podman"):
            return "podman"
        if _probe_bwrap():
            return "bwrap"
        return "restricted"
    if mode == "docker":
        if _probe_container_cli("docker"):
            return "docker"
        if _probe_bwrap():
            return "bwrap"
        return "restricted"

    # auto: prefer bwrap -> podman -> docker -> restricted
    if _probe_bwrap():
        return "bwrap"
    if _probe_container_cli("podman"):
        return "podman"
    if _probe_container_cli("docker"):
        return "docker"
    return "restricted"


def get_available_runtimes() -> Dict[str, bool]:
    """Report which language compilers/interpreters and sandbox backends exist."""
    node_ok = shutil.which("node") is not None
    return {
        "python": shutil.which("python3") is not None,
        "javascript": node_ok,
        "typescript": node_ok,
        "go": shutil.which("go") is not None,
        "java": shutil.which("javac") is not None and shutil.which("java") is not None,
        "cpp": shutil.which("g++") is not None,
        "bwrap": _probe_bwrap(),
        "podman": _probe_container_cli("podman"),
        "docker": _probe_container_cli("docker"),
    }


def _rmtree_force(path: str) -> None:
    """Recursively remove temp dir, fixing read-only permissions (e.g. Go module cache)."""
    def _on_error(func, p, _exc_info):
        try:
            os.chmod(p, stat.S_IRWXU)
            func(p)
        except Exception:
            pass

    if path and os.path.exists(path):
        shutil.rmtree(path, onerror=_on_error)


def _count_uid_tasks() -> int:
    """Best-effort count of current UID threads/processes in /proc to avoid NPROC EAGAIN."""
    uid = os.getuid()
    count = 0
    try:
        for entry in os.scandir("/proc"):
            if not entry.name.isdigit():
                continue
            try:
                if entry.stat().st_uid == uid:
                    task_dir = os.path.join(entry.path, "task")
                    if os.path.isdir(task_dir):
                        count += len(os.listdir(task_dir))
                    else:
                        count += 1
            except Exception:
                continue
    except Exception:
        return 256
    return max(count, 1)


def _make_preexec_limits(
    cpu_seconds: int,
    memory_mb: int,
    language: str,
    is_compile: bool = False,
):
    """Create a preexec_fn applying RLIMIT_CPU, RLIMIT_AS/DATA, RLIMIT_NPROC, RLIMIT_FSIZE."""
    mem_bytes = max(64, memory_mb) * 1024 * 1024
    if is_compile:
        as_bytes = 4 * 1024 * 1024 * 1024
        data_bytes = 1024 * 1024 * 1024
    elif language in ("python", "cpp"):
        as_bytes = mem_bytes
        data_bytes = mem_bytes
    elif language == "javascript":
        # V8 reserves a 4GB virtual Pointer Compression Cage + CodeRange; cap heap via --max-old-space-size
        as_bytes = max(4 * 1024 * 1024 * 1024, mem_bytes * 16)
        data_bytes = None
    elif language == "typescript":
        # Node's built-in TS stripper uses Wasm which reserves an 8GB+ virtual guard region
        as_bytes = max(12 * 1024 * 1024 * 1024, mem_bytes * 16)
        data_bytes = None  # RLIMIT_DATA blocks V8 mmap() allocations on Linux
    elif language == "go":
        as_bytes = 1536 * 1024 * 1024
        data_bytes = mem_bytes
    else:  # java
        as_bytes = 2 * 1024 * 1024 * 1024
        data_bytes = None  # JVM uses mmap for heap (-Xmx256m) + metaspace

    uid_tasks = _count_uid_tasks()
    nproc_cap = max(uid_tasks + 128, 1024)

    def _apply_limits() -> None:
        try:
            os.setsid()
        except Exception:
            pass

        def _set_rl(res_id: int, val: int) -> None:
            try:
                _soft, hard = resource.getrlimit(res_id)
                target = val if hard == resource.RLIM_INFINITY else min(val, hard)
                resource.setrlimit(res_id, (target, target))
            except Exception:
                pass

        _set_rl(resource.RLIMIT_CPU, max(1, cpu_seconds))
        _set_rl(resource.RLIMIT_FSIZE, MAX_FSIZE_BYTES)
        _set_rl(resource.RLIMIT_NPROC, nproc_cap)
        if data_bytes is not None:
            _set_rl(resource.RLIMIT_DATA, data_bytes)
        _set_rl(resource.RLIMIT_AS, as_bytes)

    return _apply_limits


def _build_bwrap_cmd(
    workdir: str,
    inner_cmd: List[str],
    env_vars: Dict[str, str],
) -> List[str]:
    bwrap_bin = shutil.which("bwrap") or "bwrap"
    cmd = [bwrap_bin]
    for ro_dir in ("/usr", "/bin", "/lib", "/lib64", "/etc"):
        if os.path.exists(ro_dir):
            cmd.extend(["--ro-bind", ro_dir, ro_dir])
    cmd.extend([
        "--bind", workdir, "/work",
        "--chdir", "/work",
        "--dev", "/dev",
        "--proc", "/proc",
        "--tmpfs", "/tmp",
        "--unshare-net",
        "--unshare-pid",
        "--new-session",
        "--die-with-parent",
        "--clearenv",
    ])
    for k, v in env_vars.items():
        cmd.extend(["--setenv", k, v])
    cmd.append("--")
    cmd.extend(inner_cmd)
    return cmd


def _build_container_cmd(
    backend: str,
    workdir: str,
    language: str,
    inner_cmd: List[str],
    memory_mb: int,
    env_vars: Dict[str, str],
) -> List[str]:
    image_map = {
        "python": "python:3.12-alpine",
        "javascript": "node:20-alpine",
        "typescript": "node:20-alpine",
        "go": "golang:1.22-alpine",
        "java": "eclipse-temurin:21-jdk-alpine",
        "cpp": "gcc:13",
    }
    cli = shutil.which(backend) or backend
    cmd = [
        cli, "run", "--rm",
        "--network=none",
        f"--memory={memory_mb}m",
        "--cpus=1",
        "--pids-limit=64",
        "--read-only",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=32m",
        "-v", f"{workdir}:/work:rw",
        "-w", "/work",
    ]
    for k, v in env_vars.items():
        cmd.extend(["-e", f"{k}={v}"])
    cmd.append(image_map.get(language, "alpine:latest"))
    cmd.extend(inner_cmd)
    return cmd


def _run_sandboxed_process(
    *,
    backend: str,
    workdir: str,
    inner_cmd: List[str],
    language: str,
    timeout_seconds: float,
    memory_mb: int,
    is_compile: bool = False,
    stdin_text: Optional[str] = None,
) -> Tuple[int, str, str, bool, int]:
    """
    Execute `inner_cmd` inside the selected sandbox backend.
    Returns: (returncode, stdout, stderr, timed_out, elapsed_ms)
    """
    safe_workdir = "/work" if backend in ("bwrap", "podman", "docker") else workdir
    env_vars: Dict[str, str] = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": safe_workdir,
        "TMPDIR": "/tmp",
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "NODE_OPTIONS": f"--max-old-space-size={memory_mb}",
        "GOCACHE": f"{safe_workdir}/.gocache",
        "GOPATH": f"{safe_workdir}/.gopath",
        "GOMODCACHE": f"{safe_workdir}/.gomod",
        "GOFLAGS": "-modcacherw",
        "CGO_ENABLED": "0",
        "GOMAXPROCS": "2",
        "GOMEMLIMIT": f"{memory_mb}MiB",
    }

    # Remap /work references in inner_cmd when running in restricted fallback
    effective_inner = [
        arg.replace("/work", workdir) if backend == "restricted" else arg
        for arg in inner_cmd
    ]

    if backend == "bwrap":
        cmd = _build_bwrap_cmd(workdir, effective_inner, env_vars)
    elif backend in ("podman", "docker"):
        cmd = _build_container_cmd(backend, workdir, language, effective_inner, memory_mb, env_vars)
    else:
        cmd = effective_inner

    cpu_secs = max(1, math.ceil(timeout_seconds)) + (30 if is_compile else 1)
    preexec = None
    if backend in ("bwrap", "restricted"):
        preexec = _make_preexec_limits(
            cpu_seconds=cpu_secs,
            memory_mb=memory_mb,
            language=language,
            is_compile=is_compile,
        )

    proc_env = env_vars if backend == "restricted" else os.environ.copy()
    t0 = time.monotonic()
    timed_out = False
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=workdir,
            stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=proc_env,
            preexec_fn=preexec,
        )
        try:
            stdout_str, stderr_str = proc.communicate(input=stdin_text, timeout=timeout_seconds)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                proc.kill()
            except Exception:
                pass
            try:
                stdout_str, stderr_str = proc.communicate(timeout=1.0)
            except Exception:
                stdout_str, stderr_str = "", ""
            rc = -9
    except Exception as exc:
        elapsed_ms = max(1, int((time.monotonic() - t0) * 1000))
        return -1, "", str(exc), False, elapsed_ms

    elapsed_ms = max(1, int((time.monotonic() - t0) * 1000))
    return rc, _truncate_output(stdout_str or ""), _truncate_output(stderr_str or ""), timed_out, elapsed_ms


# ── Multi-Language Harness Generators ────────────────────────────────────────

_PY_HARNESS_TEMPLATE = '''
import json
import resource
import sys
import traceback

class ListNode:
    def __init__(self, val=0, next=None):
        self.val = val
        self.next = next

class TreeNode:
    def __init__(self, val=0, left=None, right=None):
        self.val = val
        self.left = left
        self.right = right

def _to_list_node(arr):
    if not arr:
        return None
    dummy = ListNode(0)
    curr = dummy
    for v in arr:
        curr.next = ListNode(v)
        curr = curr.next
    return dummy.next

def _from_list_node(head):
    out = []
    seen = set()
    while head is not None:
        if id(head) in seen:
            raise ValueError("Cycle detected in returned ListNode")
        seen.add(id(head))
        out.append(head.val)
        head = head.next
    return out

def _to_tree_node(arr):
    if not arr or arr[0] is None:
        return None
    from collections import deque
    root = TreeNode(arr[0])
    q = deque([root])
    i = 1
    while q and i < len(arr):
        node = q.popleft()
        if i < len(arr) and arr[i] is not None:
            node.left = TreeNode(arr[i])
            q.append(node.left)
        i += 1
        if i < len(arr) and arr[i] is not None:
            node.right = TreeNode(arr[i])
            q.append(node.right)
        i += 1
    return root

def _from_tree_node(root):
    if root is None:
        return []
    from collections import deque
    out = []
    q = deque([root])
    while q:
        n = q.popleft()
        if n is None:
            out.append(None)
        else:
            out.append(n.val)
            q.append(n.left)
            q.append(n.right)
    while out and out[-1] is None:
        out.pop()
    return out

__CANDIDATE_CODE__

def _run_harness():
    with open("tests.json", "r", encoding="utf-8") as f:
        spec = json.load(f)
    nonce = spec["nonce"]
    mode = spec["mode"]
    cases = spec["cases"]
    res_path = f".hm_res_{nonce}.jsonl"

    def _emit(line):
        with open(res_path, "a", encoding="utf-8") as rf:
            rf.write(line + "\\n")

    for idx, case in enumerate(cases):
        try:
            args = case["args"]
            if mode == "function":
                fn = globals().get(spec["entrypoint"])
                if fn is None:
                    raise NameError(f"Function '{spec['entrypoint']}' is not defined")
                converted = []
                for val, ptype in zip(args, spec["param_types"]):
                    if ptype == "list_node":
                        converted.append(_to_list_node(val))
                    elif ptype == "tree_node":
                        converted.append(_to_tree_node(val))
                    else:
                        converted.append(val)
                res = fn(*converted)
                rtype = spec["return_type"]
                if rtype == "list_node":
                    res = _from_list_node(res)
                elif rtype == "tree_node":
                    res = _from_tree_node(res)
            elif mode == "class_ops":
                ops, op_args = args[0], args[1]
                cls = globals().get(spec["class_name"])
                if cls is None:
                    raise NameError(f"Class '{spec['class_name']}' is not defined")
                method_map = spec["method_map"]
                obj = None
                out = []
                for op, oarg in zip(ops, op_args):
                    if op == spec["class_name"]:
                        obj = cls(*oarg)
                        out.append(None)
                    else:
                        mname = method_map[op]
                        out.append(getattr(obj, mname)(*oarg))
                res = out
            else:
                raise ValueError(f"Unsupported mode: {mode}")
            _emit(f"{nonce}:RES:{idx}:{json.dumps({'ok': True, 'val': res})}")
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
            _emit(f"{nonce}:RES:{idx}:{json.dumps({'ok': False, 'err': err})}")

    rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    _emit(f"{nonce}:MEM:{rss_kb}")

if __name__ == "__main__":
    _run_harness()
'''

_JS_HARNESS_TEMPLATE = '''
const fs = require("fs");

class ListNode {
    constructor(val = 0, next = null) {
        this.val = val;
        this.next = next;
    }
}

class TreeNode {
    constructor(val = 0, left = null, right = null) {
        this.val = val;
        this.left = left;
        this.right = right;
    }
}

function _toListNode(arr) {
    if (!arr || arr.length === 0) return null;
    const dummy = new ListNode(0);
    let curr = dummy;
    for (const v of arr) {
        curr.next = new ListNode(v);
        curr = curr.next;
    }
    return dummy.next;
}

function _fromListNode(head) {
    const out = [];
    const seen = new Set();
    let curr = head;
    while (curr !== null && curr !== undefined) {
        if (seen.has(curr)) throw new Error("Cycle detected in returned ListNode");
        seen.add(curr);
        out.push(curr.val);
        curr = curr.next;
    }
    return out;
}

function _toTreeNode(arr) {
    if (!arr || arr.length === 0 || arr[0] === null) return null;
    const root = new TreeNode(arr[0]);
    const q = [root];
    let i = 1;
    while (q.length > 0 && i < arr.length) {
        const node = q.shift();
        if (i < arr.length && arr[i] !== null && arr[i] !== undefined) {
            node.left = new TreeNode(arr[i]);
            q.push(node.left);
        }
        i++;
        if (i < arr.length && arr[i] !== null && arr[i] !== undefined) {
            node.right = new TreeNode(arr[i]);
            q.push(node.right);
        }
        i++;
    }
    return root;
}

function _fromTreeNode(root) {
    if (!root) return [];
    const out = [];
    const q = [root];
    while (q.length > 0) {
        const n = q.shift();
        if (!n) {
            out.push(null);
        } else {
            out.push(n.val);
            q.push(n.left || null);
            q.push(n.right || null);
        }
    }
    while (out.length > 0 && out[out.length - 1] === null) out.pop();
    return out;
}

__CANDIDATE_CODE__

(function _runHarness() {
    const spec = JSON.parse(fs.readFileSync("tests.json", "utf-8"));
    const nonce = spec.nonce;
    const mode = spec.mode;
    const resPath = `.hm_res_${nonce}.jsonl`;
    const emit = (line) => fs.appendFileSync(resPath, line + "\\n");
    for (let idx = 0; idx < spec.cases.length; idx++) {
        const c = spec.cases[idx];
        try {
            let res;
            if (mode === "function") {
                const fn = eval(spec.entrypoint);
                if (typeof fn !== "function") {
                    throw new Error(`Function '${spec.entrypoint}' is not defined`);
                }
                const converted = c.args.map((val, i) => {
                    const ptype = spec.param_types[i];
                    if (ptype === "list_node") return _toListNode(val);
                    if (ptype === "tree_node") return _toTreeNode(val);
                    return val;
                });
                res = fn(...converted);
                if (spec.return_type === "list_node") res = _fromListNode(res);
                else if (spec.return_type === "tree_node") res = _fromTreeNode(res);
            } else if (mode === "class_ops") {
                const [ops, opArgs] = c.args;
                const Cls = eval(spec.class_name);
                let obj = null;
                const out = [];
                for (let i = 0; i < ops.length; i++) {
                    const op = ops[i];
                    const oarg = opArgs[i];
                    if (op === spec.class_name) {
                        obj = new Cls(...oarg);
                        out.push(null);
                    } else {
                        const mname = spec.method_map[op];
                        const r = obj[mname](...oarg);
                        out.push(r === undefined ? null : r);
                    }
                }
                res = out;
            } else {
                throw new Error(`Unsupported mode: ${mode}`);
            }
            emit(`${nonce}:RES:${idx}:${JSON.stringify({ ok: true, val: res })}`);
        } catch (err) {
            emit(`${nonce}:RES:${idx}:${JSON.stringify({ ok: false, err: String(err && err.message ? err.message : err) })}`);
        }
    }
    const rssKb = Math.round((process.memoryUsage().rss || 0) / 1024);
    emit(`${nonce}:MEM:${rssKb}`);
})();
'''

_TS_HARNESS_TEMPLATE = '''
import * as fs from "fs";

class ListNode {
    val: number;
    next: ListNode | null;
    constructor(val: number = 0, next: ListNode | null = null) {
        this.val = val;
        this.next = next;
    }
}

class TreeNode {
    val: number;
    left: TreeNode | null;
    right: TreeNode | null;
    constructor(val: number = 0, left: TreeNode | null = null, right: TreeNode | null = null) {
        this.val = val;
        this.left = left;
        this.right = right;
    }
}

function _toListNode(arr: number[] | null): ListNode | null {
    if (!arr || arr.length === 0) return null;
    const dummy = new ListNode(0);
    let curr: ListNode = dummy;
    for (const v of arr) {
        curr.next = new ListNode(v);
        curr = curr.next;
    }
    return dummy.next;
}

function _fromListNode(head: ListNode | null): number[] {
    const out: number[] = [];
    const seen = new Set<ListNode>();
    let curr: ListNode | null = head;
    while (curr !== null && curr !== undefined) {
        if (seen.has(curr)) throw new Error("Cycle detected in returned ListNode");
        seen.add(curr);
        out.push(curr.val);
        curr = curr.next;
    }
    return out;
}

function _toTreeNode(arr: (number | null)[] | null): TreeNode | null {
    if (!arr || arr.length === 0 || arr[0] === null) return null;
    const root = new TreeNode(arr[0]);
    const q: TreeNode[] = [root];
    let i = 1;
    while (q.length > 0 && i < arr.length) {
        const node = q.shift()!;
        if (i < arr.length && arr[i] !== null && arr[i] !== undefined) {
            node.left = new TreeNode(arr[i] as number);
            q.push(node.left);
        }
        i++;
        if (i < arr.length && arr[i] !== null && arr[i] !== undefined) {
            node.right = new TreeNode(arr[i] as number);
            q.push(node.right);
        }
        i++;
    }
    return root;
}

function _fromTreeNode(root: TreeNode | null): (number | null)[] {
    if (!root) return [];
    const out: (number | null)[] = [];
    const q: (TreeNode | null)[] = [root];
    while (q.length > 0) {
        const n = q.shift()!;
        if (!n) {
            out.push(null);
        } else {
            out.push(n.val);
            q.push(n.left || null);
            q.push(n.right || null);
        }
    }
    while (out.length > 0 && out[out.length - 1] === null) out.pop();
    return out;
}

__CANDIDATE_CODE__

(function _runHarness(): void {
    const spec: any = JSON.parse(fs.readFileSync("tests.json", "utf-8"));
    const nonce: string = spec.nonce;
    const mode: string = spec.mode;
    const resPath: string = `.hm_res_${nonce}.jsonl`;
    const emit = (line: string): void => fs.appendFileSync(resPath, line + "\\n");
    for (let idx = 0; idx < spec.cases.length; idx++) {
        const c = spec.cases[idx];
        try {
            let res: any;
            if (mode === "function") {
                const fn = eval(spec.entrypoint);
                if (typeof fn !== "function") {
                    throw new Error(`Function '${spec.entrypoint}' is not defined`);
                }
                const converted = c.args.map((val: any, i: number) => {
                    const ptype = spec.param_types[i];
                    if (ptype === "list_node") return _toListNode(val);
                    if (ptype === "tree_node") return _toTreeNode(val);
                    return val;
                });
                res = fn(...converted);
                if (spec.return_type === "list_node") res = _fromListNode(res);
                else if (spec.return_type === "tree_node") res = _fromTreeNode(res);
            } else if (mode === "class_ops") {
                const [ops, opArgs] = c.args;
                const Cls = eval(spec.class_name);
                let obj: any = null;
                const out: any[] = [];
                for (let i = 0; i < ops.length; i++) {
                    const op = ops[i];
                    const oarg = opArgs[i];
                    if (op === spec.class_name) {
                        obj = new Cls(...oarg);
                        out.push(null);
                    } else {
                        const mname = spec.method_map[op];
                        const r = obj[mname](...oarg);
                        out.push(r === undefined ? null : r);
                    }
                }
                res = out;
            } else {
                throw new Error(`Unsupported mode: ${mode}`);
            }
            emit(`${nonce}:RES:${idx}:${JSON.stringify({ ok: true, val: res })}`);
        } catch (err: any) {
            emit(`${nonce}:RES:${idx}:${JSON.stringify({ ok: false, err: String(err && err.message ? err.message : err) })}`);
        }
    }
    const rssKb = Math.round((process.memoryUsage().rss || 0) / 1024);
    emit(`${nonce}:MEM:${rssKb}`);
})();
'''


# ── Literal Builders for Go / Java / C++ ─────────────────────────────────────

def _cpp_literal(val: Any, ptype: str) -> str:
    if ptype == "int":
        return str(int(val))
    if ptype == "float":
        return repr(float(val))
    if ptype == "bool":
        return "true" if val else "false"
    if ptype == "str":
        return json.dumps(str(val))
    if ptype == "int[]":
        return "{" + ", ".join(str(int(x)) for x in val) + "}"
    if ptype == "int[][]":
        inner = ", ".join("{" + ", ".join(str(int(y)) for y in row) + "}" for row in val)
        return "{" + inner + "}"
    if ptype in ("str[]", "list_str"):
        return "{" + ", ".join(json.dumps(str(x)) for x in val) + "}"
    if ptype == "list_node":
        return "_toListNode({" + ", ".join(str(int(x)) for x in val) + "})"
    if ptype == "tree_node":
        items = ["nullopt" if x is None else f"optional<int>({int(x)})" for x in val]
        return "_toTreeNode(vector<optional<int>>{" + ", ".join(items) + "})"
    return json.dumps(val)


def _cpp_type(ptype: str) -> str:
    return {
        "int": "int",
        "float": "double",
        "bool": "bool",
        "str": "string",
        "int[]": "vector<int>",
        "int[][]": "vector<vector<int>>",
        "list_int_list": "vector<vector<int>>",
        "str[]": "vector<string>",
        "list_str": "vector<string>",
        "list_str_list": "vector<vector<string>>",
        "list_node": "ListNode*",
        "tree_node": "TreeNode*",
    }[ptype]


def _java_literal(val: Any, ptype: str) -> str:
    if ptype == "int":
        return str(int(val))
    if ptype == "float":
        return repr(float(val))
    if ptype == "bool":
        return "true" if val else "false"
    if ptype == "str":
        return json.dumps(str(val))
    if ptype == "int[]":
        return "new int[]{" + ", ".join(str(int(x)) for x in val) + "}"
    if ptype == "int[][]":
        inner = ", ".join("new int[]{" + ", ".join(str(int(y)) for y in row) + "}" for row in val)
        return "new int[][]{" + inner + "}"
    if ptype == "str[]":
        return "new String[]{" + ", ".join(json.dumps(str(x)) for x in val) + "}"
    if ptype == "list_str":
        if not val:
            return "new ArrayList<String>()"
        return "new ArrayList<>(Arrays.asList(" + ", ".join(json.dumps(str(x)) for x in val) + "))"
    if ptype == "list_node":
        return "_toListNode(new int[]{" + ", ".join(str(int(x)) for x in val) + "})"
    if ptype == "tree_node":
        items = ["null" if x is None else str(int(x)) for x in val]
        return "_toTreeNode(new Integer[]{" + ", ".join(items) + "})"
    return json.dumps(val)


def _java_type(ptype: str) -> str:
    return {
        "int": "int",
        "float": "double",
        "bool": "boolean",
        "str": "String",
        "int[]": "int[]",
        "int[][]": "int[][]",
        "list_int_list": "List<List<Integer>>",
        "str[]": "String[]",
        "list_str": "List<String>",
        "list_str_list": "List<List<String>>",
        "list_node": "ListNode",
        "tree_node": "TreeNode",
    }[ptype]


def _go_literal(val: Any, ptype: str) -> str:
    if ptype == "int":
        return str(int(val))
    if ptype == "float":
        return repr(float(val))
    if ptype == "bool":
        return "true" if val else "false"
    if ptype == "str":
        return json.dumps(str(val))
    if ptype == "int[]":
        return "[]int{" + ", ".join(str(int(x)) for x in val) + "}"
    if ptype == "int[][]":
        inner = ", ".join("[]int{" + ", ".join(str(int(y)) for y in row) + "}" for row in val)
        return "[][]int{" + inner + "}"
    if ptype in ("str[]", "list_str"):
        return "[]string{" + ", ".join(json.dumps(str(x)) for x in val) + "}"
    if ptype == "list_node":
        return "_toListNode([]int{" + ", ".join(str(int(x)) for x in val) + "})"
    if ptype == "tree_node":
        items = ["nil" if x is None else f"_intPtr({int(x)})" for x in val]
        return "_toTreeNode([]*int{" + ", ".join(items) + "})"
    return json.dumps(val)


def _generate_cpp_source(
    candidate_code: str,
    harness_spec: Dict[str, Any],
    cases: List[Dict[str, Any]],
    nonce: str,
) -> str:
    preamble = """#include <algorithm>
#include <climits>
#include <cmath>
#include <cstdint>
#include <deque>
#include <functional>
#include <iomanip>
#include <iostream>
#include <list>
#include <map>
#include <numeric>
#include <optional>
#include <queue>
#include <set>
#include <sstream>
#include <stack>
#include <stdexcept>
#include <string>
#include <sys/resource.h>
#include <tuple>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>
using namespace std;

struct ListNode {
    int val;
    ListNode *next;
    ListNode() : val(0), next(nullptr) {}
    ListNode(int x) : val(x), next(nullptr) {}
    ListNode(int x, ListNode *next) : val(x), next(next) {}
};

struct TreeNode {
    int val;
    TreeNode *left;
    TreeNode *right;
    TreeNode() : val(0), left(nullptr), right(nullptr) {}
    TreeNode(int x) : val(x), left(nullptr), right(nullptr) {}
    TreeNode(int x, TreeNode *left, TreeNode *right) : val(x), left(left), right(right) {}
};

static ListNode* _toListNode(const vector<int>& arr) {
    ListNode dummy(0);
    ListNode* curr = &dummy;
    for (int v : arr) { curr->next = new ListNode(v); curr = curr->next; }
    return dummy.next;
}

static vector<int> _fromListNode(ListNode* head) {
    vector<int> out;
    unordered_set<ListNode*> seen;
    while (head) {
        if (seen.count(head)) throw runtime_error("Cycle detected in ListNode");
        seen.insert(head);
        out.push_back(head->val);
        head = head->next;
    }
    return out;
}

static TreeNode* _toTreeNode(const vector<optional<int>>& arr) {
    if (arr.empty() || !arr[0].has_value()) return nullptr;
    TreeNode* root = new TreeNode(arr[0].value());
    queue<TreeNode*> q;
    q.push(root);
    size_t i = 1;
    while (!q.empty() && i < arr.size()) {
        TreeNode* n = q.front(); q.pop();
        if (i < arr.size() && arr[i].has_value()) { n->left = new TreeNode(arr[i].value()); q.push(n->left); }
        i++;
        if (i < arr.size() && arr[i].has_value()) { n->right = new TreeNode(arr[i].value()); q.push(n->right); }
        i++;
    }
    return root;
}

static string _jsonEscape(const string& s) {
    string o = "\\"";
    for (unsigned char c : s) {
        if (c == '\\\\') o += "\\\\\\\\";
        else if (c == '"') o += "\\\\\\"";
        else if (c == '\\n') o += "\\\\n";
        else if (c == '\\r') o += "\\\\r";
        else if (c == '\\t') o += "\\\\t";
        else o += c;
    }
    o += "\\"";
    return o;
}

static string _toJson(int v) { return to_string(v); }
static string _toJson(double v) { ostringstream os; os << setprecision(15) << v; return os.str(); }
static string _toJson(bool v) { return v ? "true" : "false"; }
static string _toJson(const string& v) { return _jsonEscape(v); }
template<typename T>
static string _toJson(const vector<T>& vec) {
    string o = "[";
    for (size_t i = 0; i < vec.size(); i++) {
        if (i > 0) o += ",";
        o += _toJson(vec[i]);
    }
    o += "]";
    return o;
}
"""
    mode = harness_spec["mode"]
    body_lines: List[str] = []
    for idx, c in enumerate(cases):
        body_lines.append("    try {")
        if mode == "function":
            ep = harness_spec["entrypoint"].get("cpp") or harness_spec["entrypoint"]["default"]
            params = harness_spec["params"]
            ret_type = harness_spec["returns"]
            arg_vars = []
            for pidx, p in enumerate(params):
                vname = f"arg_{idx}_{pidx}"
                lit = _cpp_literal(c["args"][pidx], p["type"])
                ctype = _cpp_type(p["type"])
                body_lines.append(f"        {ctype} {vname} = {lit};")
                arg_vars.append(vname)
            body_lines.append("        Solution sol;")
            call_expr = f"sol.{ep}({', '.join(arg_vars)})"
            if ret_type == "list_node":
                body_lines.append(f"        auto raw_res = {call_expr};")
                body_lines.append("        auto res = _fromListNode(raw_res);")
            else:
                body_lines.append(f"        auto res = {call_expr};")
            body_lines.append(
                f'        cout << "{nonce}:RES:{idx}:" << "{{\\"ok\\":true,\\"val\\":" << _toJson(res) << "}}" << endl;'
            )
        elif mode == "class_ops":
            cls_name = harness_spec["class_name"]
            methods = harness_spec["methods"]
            ops, op_args = c["args"][0], c["args"][1]
            body_lines.append('        string json_arr = "[";')
            body_lines.append(f"        {cls_name}* obj = nullptr;")
            for step_i, (op, oarg) in enumerate(zip(ops, op_args)):
                prefix = 'if (0) {}'  # no-op formatting
                _ = prefix
                if step_i > 0:
                    body_lines.append('        json_arr += ",";')
                if op == cls_name:
                    ctor_lits = [
                        _cpp_literal(a, t) for a, t in zip(oarg, harness_spec.get("ctor_params", []))
                    ]
                    body_lines.append(f"        obj = new {cls_name}({', '.join(ctor_lits)});")
                    body_lines.append('        json_arr += "null";')
                else:
                    mspec = methods[op]
                    mname = mspec.get("cpp") or mspec["default"]
                    m_lits = [_cpp_literal(a, t) for a, t in zip(oarg, mspec["params"])]
                    if mspec["returns"] == "void":
                        body_lines.append(f"        obj->{mname}({', '.join(m_lits)});")
                        body_lines.append('        json_arr += "null";')
                    else:
                        body_lines.append(f"        json_arr += _toJson(obj->{mname}({', '.join(m_lits)}));")
            body_lines.append('        json_arr += "]";')
            body_lines.append("        delete obj;")
            body_lines.append(
                f'        cout << "{nonce}:RES:{idx}:" << "{{\\"ok\\":true,\\"val\\":" << json_arr << "}}" << endl;'
            )
        body_lines.append("    } catch (const exception& e) {")
        body_lines.append(
            f'        cout << "{nonce}:RES:{idx}:" << "{{\\"ok\\":false,\\"err\\":" << _jsonEscape(e.what()) << "}}" << endl;'
        )
        body_lines.append("    }")

    main_fn = (
        "\nint main() {\n"
        + "\n".join(body_lines)
        + f'\n    struct rusage ru; getrusage(RUSAGE_SELF, &ru); cout << "{nonce}:MEM:" << ru.ru_maxrss << endl;\n'
        + "    return 0;\n}\n"
    )
    return preamble + "\n" + candidate_code + "\n" + main_fn


def _generate_java_files(
    workdir: str,
    candidate_code: str,
    harness_spec: Dict[str, Any],
    cases: List[Dict[str, Any]],
    nonce: str,
) -> None:
    with open(os.path.join(workdir, "ListNode.java"), "w", encoding="utf-8") as f:
        f.write(
            "public class ListNode {\n"
            "    public int val;\n"
            "    public ListNode next;\n"
            "    public ListNode() {}\n"
            "    public ListNode(int val) { this.val = val; }\n"
            "    public ListNode(int val, ListNode next) { this.val = val; this.next = next; }\n"
            "}\n"
        )
    with open(os.path.join(workdir, "TreeNode.java"), "w", encoding="utf-8") as f:
        f.write(
            "public class TreeNode {\n"
            "    public int val;\n"
            "    public TreeNode left;\n"
            "    public TreeNode right;\n"
            "    public TreeNode() {}\n"
            "    public TreeNode(int val) { this.val = val; }\n"
            "    public TreeNode(int val, TreeNode left, TreeNode right) {\n"
            "        this.val = val; this.left = left; this.right = right;\n"
            "    }\n"
            "}\n"
        )

    cand_filename = "Solution.java"
    if harness_spec["mode"] == "class_ops":
        cand_filename = f"{harness_spec['class_name']}.java"

    code_to_write = candidate_code
    if "import java.util" not in code_to_write and "package " not in code_to_write:
        code_to_write = "import java.util.*;\n" + code_to_write
    with open(os.path.join(workdir, cand_filename), "w", encoding="utf-8") as f:
        f.write(code_to_write)

    mode = harness_spec["mode"]
    lines: List[str] = [
        "import java.util.*;",
        "public class Main {",
        "    static ListNode _toListNode(int[] arr) {",
        "        ListNode dummy = new ListNode(0), curr = dummy;",
        "        for (int v : arr) { curr.next = new ListNode(v); curr = curr.next; }",
        "        return dummy.next;",
        "    }",
        "    static int[] _fromListNode(ListNode head) {",
        "        List<Integer> out = new ArrayList<>();",
        "        Set<ListNode> seen = Collections.newSetFromMap(new IdentityHashMap<>());",
        "        while (head != null) {",
        "            if (!seen.add(head)) throw new RuntimeException(\"Cycle in ListNode\");",
        "            out.add(head.val); head = head.next;",
        "        }",
        "        int[] res = new int[out.size()];",
        "        for (int i = 0; i < out.size(); i++) res[i] = out.get(i);",
        "        return res;",
        "    }",
        "    static TreeNode _toTreeNode(Integer[] arr) {",
        "        if (arr.length == 0 || arr[0] == null) return null;",
        "        TreeNode root = new TreeNode(arr[0]);",
        "        Queue<TreeNode> q = new ArrayDeque<>(); q.add(root);",
        "        int i = 1;",
        "        while (!q.isEmpty() && i < arr.length) {",
        "            TreeNode n = q.poll();",
        "            if (i < arr.length && arr[i] != null) { n.left = new TreeNode(arr[i]); q.add(n.left); }",
        "            i++;",
        "            if (i < arr.length && arr[i] != null) { n.right = new TreeNode(arr[i]); q.add(n.right); }",
        "            i++;",
        "        }",
        "        return root;",
        "    }",
        "    static String _esc(String s) {",
        "        if (s == null) return \"null\";",
        "        return \"\\\"\" + s.replace(\"\\\\\", \"\\\\\\\\\").replace(\"\\\"\", \"\\\\\\\"\").replace(\"\\n\", \"\\\\n\").replace(\"\\r\", \"\\\\r\") + \"\\\"\";",
        "    }",
        "    static String _toJson(Object obj) {",
        "        if (obj == null) return \"null\";",
        "        if (obj instanceof Integer || obj instanceof Long || obj instanceof Double || obj instanceof Boolean) return obj.toString();",
        "        if (obj instanceof String) return _esc((String) obj);",
        "        if (obj instanceof int[]) {",
        "            int[] a = (int[]) obj; StringBuilder sb = new StringBuilder(\"[\");",
        "            for (int i = 0; i < a.length; i++) { if (i > 0) sb.append(','); sb.append(a[i]); }",
        "            return sb.append(']').toString();",
        "        }",
        "        if (obj instanceof int[][]) {",
        "            int[][] a = (int[][]) obj; StringBuilder sb = new StringBuilder(\"[\");",
        "            for (int i = 0; i < a.length; i++) { if (i > 0) sb.append(','); sb.append(_toJson(a[i])); }",
        "            return sb.append(']').toString();",
        "        }",
        "        if (obj instanceof String[]) {",
        "            String[] a = (String[]) obj; StringBuilder sb = new StringBuilder(\"[\");",
        "            for (int i = 0; i < a.length; i++) { if (i > 0) sb.append(','); sb.append(_esc(a[i])); }",
        "            return sb.append(']').toString();",
        "        }",
        "        if (obj instanceof List<?>) {",
        "            List<?> lst = (List<?>) obj; StringBuilder sb = new StringBuilder(\"[\");",
        "            for (int i = 0; i < lst.size(); i++) { if (i > 0) sb.append(','); sb.append(_toJson(lst.get(i))); }",
        "            return sb.append(']').toString();",
        "        }",
        "        return _esc(obj.toString());",
        "    }",
        "    public static void main(String[] args) {",
    ]

    for idx, c in enumerate(cases):
        lines.append("        try {")
        if mode == "function":
            ep = harness_spec["entrypoint"].get("java") or harness_spec["entrypoint"]["default"]
            params = harness_spec["params"]
            ret_type = harness_spec["returns"]
            arg_vars = []
            for pidx, p in enumerate(params):
                vname = f"arg_{idx}_{pidx}"
                lit = _java_literal(c["args"][pidx], p["type"])
                jtype = _java_type(p["type"])
                lines.append(f"            {jtype} {vname} = {lit};")
                arg_vars.append(vname)
            lines.append("            Solution sol = new Solution();")
            call_expr = f"sol.{ep}({', '.join(arg_vars)})"
            if ret_type == "list_node":
                lines.append(f"            int[] res = _fromListNode({call_expr});")
            else:
                jret = _java_type(ret_type)
                lines.append(f"            {jret} res = {call_expr};")
            lines.append(
                f'            System.out.println("{nonce}:RES:{idx}:" + "{{\\"ok\\":true,\\"val\\":" + _toJson(res) + "}}");'
            )
        elif mode == "class_ops":
            cls_name = harness_spec["class_name"]
            methods = harness_spec["methods"]
            ops, op_args = c["args"][0], c["args"][1]
            lines.append('            StringBuilder sb = new StringBuilder("[");')
            lines.append(f"            {cls_name} obj = null;")
            for step_i, (op, oarg) in enumerate(zip(ops, op_args)):
                if step_i > 0:
                    lines.append("            sb.append(',');")
                if op == cls_name:
                    ctor_lits = [_java_literal(a, t) for a, t in zip(oarg, harness_spec.get("ctor_params", []))]
                    lines.append(f"            obj = new {cls_name}({', '.join(ctor_lits)});")
                    lines.append('            sb.append("null");')
                else:
                    mspec = methods[op]
                    mname = mspec.get("java") or mspec["default"]
                    m_lits = [_java_literal(a, t) for a, t in zip(oarg, mspec["params"])]
                    if mspec["returns"] == "void":
                        lines.append(f"            obj.{mname}({', '.join(m_lits)});")
                        lines.append('            sb.append("null");')
                    else:
                        lines.append(f"            sb.append(_toJson(obj.{mname}({', '.join(m_lits)})));")
            lines.append("            sb.append(']');")
            lines.append(
                f'            System.out.println("{nonce}:RES:{idx}:" + "{{\\"ok\\":true,\\"val\\":" + sb.toString() + "}}");'
            )
        lines.append("        } catch (Throwable t) {")
        lines.append(
            f'            System.out.println("{nonce}:RES:{idx}:" + "{{\\"ok\\":false,\\"err\\":" + _esc(t.toString()) + "}}");'
        )
        lines.append("        }")

    lines.append("        long memKb = (Runtime.getRuntime().totalMemory() - Runtime.getRuntime().freeMemory()) / 1024;")
    lines.append(f'        System.out.println("{nonce}:MEM:" + memKb);')
    lines.append("    }")
    lines.append("}")

    with open(os.path.join(workdir, "Main.java"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def _generate_go_files(
    workdir: str,
    candidate_code: str,
    harness_spec: Dict[str, Any],
    cases: List[Dict[str, Any]],
    nonce: str,
) -> None:
    with open(os.path.join(workdir, "types.go"), "w", encoding="utf-8") as f:
        f.write(
            "package main\n\n"
            "type ListNode struct {\n"
            "\tVal  int\n"
            "\tNext *ListNode\n"
            "}\n\n"
            "type TreeNode struct {\n"
            "\tVal   int\n"
            "\tLeft  *TreeNode\n"
            "\tRight *TreeNode\n"
            "}\n\n"
            "func _intPtr(v int) *int { return &v }\n\n"
            "func _toListNode(arr []int) *ListNode {\n"
            "\tdummy := &ListNode{}\n"
            "\tcurr := dummy\n"
            "\tfor _, v := range arr {\n"
            "\t\tcurr.Next = &ListNode{Val: v}\n"
            "\t\tcurr = curr.Next\n"
            "\t}\n"
            "\treturn dummy.Next\n"
            "}\n\n"
            "func _fromListNode(head *ListNode) []int {\n"
            "\tout := []int{}\n"
            "\tseen := map[*ListNode]bool{}\n"
            "\tfor head != nil {\n"
            "\t\tif seen[head] { panic(\"cycle detected in ListNode\") }\n"
            "\t\tseen[head] = true\n"
            "\t\tout = append(out, head.Val)\n"
            "\t\thead = head.Next\n"
            "\t}\n"
            "\treturn out\n"
            "}\n\n"
            "func _toTreeNode(arr []*int) *TreeNode {\n"
            "\tif len(arr) == 0 || arr[0] == nil { return nil }\n"
            "\troot := &TreeNode{Val: *arr[0]}\n"
            "\tq := []*TreeNode{root}\n"
            "\ti := 1\n"
            "\tfor len(q) > 0 && i < len(arr) {\n"
            "\t\tn := q[0]\n"
            "\t\tq = q[1:]\n"
            "\t\tif i < len(arr) && arr[i] != nil {\n"
            "\t\t\tn.Left = &TreeNode{Val: *arr[i]}\n"
            "\t\t\tq = append(q, n.Left)\n"
            "\t\t}\n"
            "\t\ti++\n"
            "\t\tif i < len(arr) && arr[i] != nil {\n"
            "\t\t\tn.Right = &TreeNode{Val: *arr[i]}\n"
            "\t\t\tq = append(q, n.Right)\n"
            "\t\t}\n"
            "\t\ti++\n"
            "\t}\n"
            "\treturn root\n"
            "}\n"
        )

    go_code = candidate_code
    if not re.match(r"^\s*package\s+\w+", go_code):
        go_code = "package main\n\n" + go_code
    with open(os.path.join(workdir, "solution.go"), "w", encoding="utf-8") as f:
        f.write(go_code)

    mode = harness_spec["mode"]
    lines: List[str] = [
        "package main",
        "",
        "import (",
        '\t"encoding/json"',
        '\t"fmt"',
        '\t"runtime"',
        ")",
        "",
        "func _emitCase(idx int, fn func() any) {",
        "\tdefer func() {",
        "\t\tif r := recover(); r != nil {",
        f'\t\t\tb, _ := json.Marshal(map[string]any{{"ok": false, "err": fmt.Sprint(r)}})',
        f'\t\t\tfmt.Printf("{nonce}:RES:%d:%s\\n", idx, string(b))',
        "\t\t}",
        "\t}()",
        "\tval := fn()",
        '\tb, _ := json.Marshal(map[string]any{"ok": true, "val": val})',
        f'\tfmt.Printf("{nonce}:RES:%d:%s\\n", idx, string(b))',
        "}",
        "",
        "func main() {",
    ]

    for idx, c in enumerate(cases):
        lines.append(f"\t_emitCase({idx}, func() any {{")
        if mode == "function":
            ep = harness_spec["entrypoint"].get("go") or harness_spec["entrypoint"]["default"]
            params = harness_spec["params"]
            ret_type = harness_spec["returns"]
            arg_vars = []
            for pidx, p in enumerate(params):
                vname = f"arg{pidx}"
                lit = _go_literal(c["args"][pidx], p["type"])
                lines.append(f"\t\t{vname} := {lit}")
                arg_vars.append(vname)
            call_expr = f"{ep}({', '.join(arg_vars)})"
            if ret_type == "list_node":
                lines.append(f"\t\treturn _fromListNode({call_expr})")
            elif ret_type in ("int[]", "int[][]", "list_int_list", "list_str_list"):
                lines.append(f"\t\tres := {call_expr}")
                lines.append("\t\tif res == nil { return []any{} }")
                lines.append("\t\treturn res")
            else:
                lines.append(f"\t\treturn {call_expr}")
        elif mode == "class_ops":
            cls_name = harness_spec["class_name"]
            methods = harness_spec["methods"]
            ops, op_args = c["args"][0], c["args"][1]
            lines.append("\t\tout := []any{}")
            lines.append(f"\t\tvar obj {cls_name}")
            for op, oarg in zip(ops, op_args):
                if op == cls_name:
                    ctor_lits = [_go_literal(a, t) for a, t in zip(oarg, harness_spec.get("ctor_params", []))]
                    lines.append(f"\t\tobj = Constructor({', '.join(ctor_lits)})")
                    lines.append("\t\tout = append(out, nil)")
                else:
                    mspec = methods[op]
                    mname = mspec.get("go") or mspec["default"]
                    m_lits = [_go_literal(a, t) for a, t in zip(oarg, mspec["params"])]
                    if mspec["returns"] == "void":
                        lines.append(f"\t\tobj.{mname}({', '.join(m_lits)})")
                        lines.append("\t\tout = append(out, nil)")
                    else:
                        lines.append(f"\t\tout = append(out, obj.{mname}({', '.join(m_lits)}))")
            lines.append("\t\treturn out")
        lines.append("\t})")

    lines.append("\tvar ms runtime.MemStats")
    lines.append("\truntime.ReadMemStats(&ms)")
    lines.append(f'\tfmt.Printf("{nonce}:MEM:%d\\n", ms.Sys/1024)')
    lines.append("}")

    with open(os.path.join(workdir, "main.go"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


# ── Output Comparison Helpers ────────────────────────────────────────────────

def _values_equal_exact(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(_values_equal_exact(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return set(a.keys()) == set(b.keys()) and all(_values_equal_exact(a[k], b[k]) for k in a)
    return a == b


def _normalize_item_key(item: Any) -> str:
    return json.dumps(item, sort_keys=True)


def _compare_result(actual: Any, expected: Any, compare_mode: str, case_args: Optional[List[Any]] = None) -> bool:
    if compare_mode == "exact":
        return _values_equal_exact(actual, expected)
    if compare_mode == "unordered_list":
        if not isinstance(actual, list) or not isinstance(expected, list):
            return False
        return sorted(_normalize_item_key(x) for x in actual) == sorted(_normalize_item_key(x) for x in expected)
    if compare_mode == "unordered_nested_list":
        if not isinstance(actual, list) or not isinstance(expected, list):
            return False
        norm_a = sorted(sorted(_normalize_item_key(el) for el in sub) for sub in actual if isinstance(sub, list))
        norm_e = sorted(sorted(_normalize_item_key(el) for el in sub) for sub in expected if isinstance(sub, list))
        return len(norm_a) == len(actual) and norm_a == norm_e
    if compare_mode == "float_tol":
        if isinstance(expected, list) and isinstance(actual, list):
            if len(expected) != len(actual):
                return False
            for a, e in zip(actual, expected):
                if e is None or a is None:
                    if e is not a:
                        return False
                elif isinstance(a, bool) or isinstance(e, bool):
                    return False
                elif isinstance(a, (int, float)) and isinstance(e, (int, float)):
                    if abs(float(a) - float(e)) > 1e-5:
                        return False
                else:
                    return False
            return True
        if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
            return abs(float(actual) - float(expected)) <= 1e-5
        return _values_equal_exact(actual, expected)
    if compare_mode == "valid_topo_order":
        if expected == []:
            return actual == []
        if not isinstance(actual, list) or not case_args or len(case_args) < 2:
            return False
        num_courses, prereqs = case_args[0], case_args[1]
        if len(actual) != num_courses:
            return False
        if set(actual) != set(range(num_courses)):
            return False
        pos = {course: idx for idx, course in enumerate(actual)}
        for course, prereq in prereqs:
            if pos[prereq] >= pos[course]:
                return False
        return True
    return _values_equal_exact(actual, expected)


def _infer_harness_spec(problem: Optional[Dict[str, Any]], language: str, source_code: str) -> Optional[Dict[str, Any]]:
    if problem and problem.get("harness_spec"):
        return problem["harness_spec"]
    if problem and problem.get("problem_id"):
        cat_spec = interview_dsa_catalog.get_harness_spec(problem["problem_id"])
        if cat_spec:
            return cat_spec
    # Infer Python/JS entrypoint from starter_code or source_code
    starter = (problem or {}).get("starter_code", {})
    sample = starter.get(language) or source_code
    if language == "python":
        m = re.search(r"def\s+([a-zA-Z_]\w*)\s*\(([^)]*)\)", sample)
        if m:
            params = [p.split(":")[0].strip() for p in m.group(2).split(",") if p.strip()]
            return {
                "mode": "function",
                "entrypoint": {"python": m.group(1), "default": m.group(1)},
                "params": [{"name": name, "type": "any"} for name in params],
                "returns": "any",
                "compare": "exact",
            }
    elif language in ("javascript", "typescript"):
        m = re.search(r"function\s+([a-zA-Z_$][\w$]*)\s*\(([^)]*)\)", sample)
        if m:
            params = [p.split(":")[0].strip() for p in m.group(2).split(",") if p.strip()]
            return {
                "mode": "function",
                "entrypoint": {"default": m.group(1)},
                "params": [{"name": name, "type": "any"} for name in params],
                "returns": "any",
                "compare": "exact",
            }
    return None


def _execute_stdin_cases(
    *,
    backend: str,
    workdir: str,
    run_cmd: List[str],
    language: str,
    cases: List[Dict[str, Any]],
    is_hidden: bool,
    timeout_seconds: float,
    memory_mb: int,
) -> Tuple[List[Dict[str, Any]], int, bool, Optional[str], str, str]:
    results: List[Dict[str, Any]] = []
    total_ms = 0
    timed_out_any = False
    err_summary: Optional[str] = None
    all_stdout: List[str] = []
    all_stderr: List[str] = []

    for idx, c in enumerate(cases):
        stdin_val = str(c.get("stdin", ""))
        expected_out = str(c.get("expected_stdout", c.get("expected", ""))).rstrip()
        rc, out, err, timed_out, elapsed_ms = _run_sandboxed_process(
            backend=backend,
            workdir=workdir,
            inner_cmd=run_cmd,
            language=language,
            timeout_seconds=timeout_seconds,
            memory_mb=memory_mb,
            is_compile=False,
            stdin_text=stdin_val,
        )
        total_ms += elapsed_ms
        if out:
            all_stdout.append(out)
        if err:
            all_stderr.append(err)

        actual_out = out.rstrip()
        passed = (not timed_out) and (rc == 0) and (actual_out == expected_out)
        case_err = None
        if timed_out:
            timed_out_any = True
            case_err = f"Time Limit Exceeded ({timeout_seconds:.1f}s)"
            err_summary = err_summary or case_err
        elif rc != 0:
            case_err = err.strip() or f"Runtime Error (exit code {rc})"
            err_summary = err_summary or case_err

        if is_hidden:
            results.append({
                "name": f"Hidden Test #{idx + 1}",
                "visibility": "hidden",
                "passed": passed,
                "error": case_err if not passed else None,
            })
        else:
            results.append({
                "name": c.get("id") or f"Test #{idx + 1}",
                "visibility": "visible",
                "passed": passed,
                "input": c.get("input", stdin_val),
                "expected": expected_out,
                "actual": actual_out,
                "error": case_err,
            })

    return (
        results,
        total_ms,
        timed_out_any,
        err_summary,
        _truncate_output("\n".join(all_stdout)),
        _truncate_output("\n".join(all_stderr)),
    )


# ── Public Runner Entrypoint ─────────────────────────────────────────────────

def run_code(
    *,
    problem_id: str,
    language: str,
    source_code: str,
    is_submission: bool = False,
    custom_tests: Optional[List[Dict[str, Any]]] = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    memory_mb: int = DEFAULT_MEMORY_MB,
    sandbox_backend: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """
    Compile (if applicable) and execute candidate code inside an isolated sandbox.

    - When `is_submission=False`: runs ONLY visible examples or `custom_tests`.
      Hidden test cases are never loaded into the sandbox and never returned.
    - When `is_submission=True`: runs BOTH visible examples and hidden tests.
      Hidden test expected values and inputs are never exposed in `test_results`.
    """
    norm_lang = normalize_language(language)
    backend = detect_sandbox_backend(sandbox_backend)

    def _error_result(summary: str, compile_ok: bool = False, compile_output: str = "") -> Dict[str, Any]:
        return {
            "problem_id": problem_id,
            "language": norm_lang or language,
            "is_submission": bool(is_submission),
            "compile_ok": compile_ok,
            "compile_output": _truncate_output(compile_output),
            "visible_passed": 0,
            "visible_total": 0,
            "hidden_passed": 0,
            "hidden_total": 0,
            "runtime_ms": 0,
            "memory_kb": 0,
            "error_summary": summary,
            "sandbox_backend": backend,
            "test_results": [],
            "stdout": "",
            "stderr": "",
            "timed_out": False,
        }

    if not norm_lang:
        return _error_result(f"Unsupported language: {language}")
    if not source_code or not source_code.strip():
        return _error_result("Source code is empty.")

    # Resolve problem definition (in-memory catalog first, then DB)
    problem = interview_dsa_catalog.get_catalog_definition(problem_id)
    if problem is None:
        try:
            problem = interview_db.get_catalog_problem(
                problem_id, include_hidden_tests=bool(is_submission), conn=conn
            )
        except Exception:
            problem = None

    # Assemble visible and hidden test suites strictly honoring `is_submission`
    if custom_tests is not None:
        visible_cases = list(custom_tests)
    elif problem is not None:
        visible_cases = list(problem.get("examples", []))
    else:
        visible_cases = []

    hidden_cases: List[Dict[str, Any]] = []
    if is_submission and problem is not None:
        hidden_cases = list(problem.get("hidden_tests", []))

    all_cases: List[Tuple[bool, Dict[str, Any]]] = (
        [(False, c) for c in visible_cases] + [(True, c) for c in hidden_cases]
    )
    if not all_cases:
        return _error_result(f"No executable test cases found for problem '{problem_id}'.", compile_ok=True)

    is_stdin_mode = any("stdin" in c for _, c in all_cases)
    harness_spec = None if is_stdin_mode else _infer_harness_spec(problem, norm_lang, source_code)
    if not is_stdin_mode and harness_spec is None:
        return _error_result(
            f"Unable to construct test harness for problem '{problem_id}' in '{norm_lang}'."
        )

    nonce = f"__HM_{secrets.token_hex(8)}__"
    workdir = tempfile.mkdtemp(prefix="hireme_sandbox_")

    try:
        # ── Step 1: Materialize source + harness files in isolated temp dir ───
        compile_cmd: Optional[List[str]] = None
        run_cmd: List[str] = []

        if is_stdin_mode:
            if norm_lang == "python":
                with open(os.path.join(workdir, "solution.py"), "w", encoding="utf-8") as f:
                    f.write(source_code)
                run_cmd = ["python3", "/work/solution.py"]
            elif norm_lang == "javascript":
                with open(os.path.join(workdir, "solution.js"), "w", encoding="utf-8") as f:
                    f.write(source_code)
                run_cmd = ["node", f"--max-old-space-size={memory_mb}", "/work/solution.js"]
            elif norm_lang == "typescript":
                with open(os.path.join(workdir, "solution.ts"), "w", encoding="utf-8") as f:
                    f.write(source_code)
                run_cmd = [
                    "node", "--no-warnings", "--experimental-strip-types",
                    f"--max-old-space-size={memory_mb}", "/work/solution.ts",
                ]
            elif norm_lang == "go":
                with open(os.path.join(workdir, "main.go"), "w", encoding="utf-8") as f:
                    f.write(source_code)
                compile_cmd = ["go", "build", "-o", "/work/app", "/work/main.go"]
                run_cmd = ["/work/app"]
            elif norm_lang == "cpp":
                with open(os.path.join(workdir, "main.cpp"), "w", encoding="utf-8") as f:
                    f.write(source_code)
                compile_cmd = ["g++", "-std=c++17", "-O2", "/work/main.cpp", "-o", "/work/app"]
                run_cmd = ["/work/app"]
            elif norm_lang == "java":
                with open(os.path.join(workdir, "Main.java"), "w", encoding="utf-8") as f:
                    f.write(source_code)
                compile_cmd = [
                    "javac", "-J-Xmx512m", "-J-XX:CompressedClassSpaceSize=64m",
                    "-J-XX:ReservedCodeCacheSize=64m", "/work/Main.java",
                ]
                run_cmd = [
                    "java", f"-Xmx{memory_mb}m", "-XX:CompressedClassSpaceSize=64m",
                    "-XX:ReservedCodeCacheSize=64m", "-Xss512k", "-cp", "/work", "Main",
                ]
        else:
            assert harness_spec is not None
            flat_cases = [c for _, c in all_cases]
            ep = harness_spec.get("entrypoint", {}).get(norm_lang) or harness_spec.get("entrypoint", {}).get("default", "")
            param_types = [p["type"] for p in harness_spec.get("params", [])]
            return_type = harness_spec.get("returns", "any")
            method_map = {}
            if harness_spec["mode"] == "class_ops":
                for op, mspec in harness_spec.get("methods", {}).items():
                    method_map[op] = mspec.get("py" if norm_lang == "python" else "default", op)

            tests_payload = {
                "nonce": nonce,
                "mode": harness_spec["mode"],
                "entrypoint": ep,
                "param_types": param_types,
                "return_type": return_type,
                "class_name": harness_spec.get("class_name", ""),
                "method_map": method_map,
                "cases": [{"args": c["args"]} for c in flat_cases],
            }

            if norm_lang == "python":
                with open(os.path.join(workdir, "tests.json"), "w", encoding="utf-8") as f:
                    json.dump(tests_payload, f)
                harness_src = _PY_HARNESS_TEMPLATE.replace("__CANDIDATE_CODE__", source_code)
                with open(os.path.join(workdir, "runner.py"), "w", encoding="utf-8") as f:
                    f.write(harness_src)
                # Syntax pre-check for crisp compile_ok diagnostics
                compile_cmd = ["python3", "-m", "py_compile", "/work/runner.py"]
                run_cmd = ["python3", "/work/runner.py"]
            elif norm_lang == "javascript":
                with open(os.path.join(workdir, "tests.json"), "w", encoding="utf-8") as f:
                    json.dump(tests_payload, f)
                harness_src = _JS_HARNESS_TEMPLATE.replace("__CANDIDATE_CODE__", source_code)
                with open(os.path.join(workdir, "runner.js"), "w", encoding="utf-8") as f:
                    f.write(harness_src)
                compile_cmd = ["node", "--check", "/work/runner.js"]
                run_cmd = ["node", f"--max-old-space-size={memory_mb}", "/work/runner.js"]
            elif norm_lang == "typescript":
                with open(os.path.join(workdir, "tests.json"), "w", encoding="utf-8") as f:
                    json.dump(tests_payload, f)
                harness_src = _TS_HARNESS_TEMPLATE.replace("__CANDIDATE_CODE__", source_code)
                with open(os.path.join(workdir, "runner.ts"), "w", encoding="utf-8") as f:
                    f.write(harness_src)
                run_cmd = [
                    "node", "--no-warnings", "--experimental-strip-types",
                    f"--max-old-space-size={memory_mb}", "/work/runner.ts",
                ]
            elif norm_lang == "cpp":
                cpp_src = _generate_cpp_source(source_code, harness_spec, flat_cases, nonce)
                with open(os.path.join(workdir, "main.cpp"), "w", encoding="utf-8") as f:
                    f.write(cpp_src)
                compile_cmd = ["g++", "-std=c++17", "-O2", "/work/main.cpp", "-o", "/work/app"]
                run_cmd = ["/work/app"]
            elif norm_lang == "java":
                _generate_java_files(workdir, source_code, harness_spec, flat_cases, nonce)
                java_files = [
                    f"/work/{fn}" for fn in sorted(os.listdir(workdir)) if fn.endswith(".java")
                ]
                compile_cmd = [
                    "javac", "-J-Xmx512m", "-J-XX:CompressedClassSpaceSize=64m",
                    "-J-XX:ReservedCodeCacheSize=64m", "-d", "/work", *java_files,
                ]
                run_cmd = [
                    "java", f"-Xmx{memory_mb}m", "-XX:CompressedClassSpaceSize=64m",
                    "-XX:ReservedCodeCacheSize=64m", "-Xss512k", "-cp", "/work", "Main",
                ]
            elif norm_lang == "go":
                _generate_go_files(workdir, source_code, harness_spec, flat_cases, nonce)
                compile_cmd = [
                    "go", "build", "-o", "/work/app",
                    "/work/types.go", "/work/solution.go", "/work/main.go",
                ]
                run_cmd = ["/work/app"]

        # ── Step 2: Compile / Syntax Check Inside Sandbox ─────────────────────
        compile_ok = True
        compile_output = ""
        if compile_cmd is not None:
            c_rc, c_out, c_err, c_to, _c_ms = _run_sandboxed_process(
                backend=backend,
                workdir=workdir,
                inner_cmd=compile_cmd,
                language=norm_lang,
                timeout_seconds=DEFAULT_COMPILE_TIMEOUT_SECONDS,
                memory_mb=memory_mb,
                is_compile=True,
            )
            compile_output = _truncate_output((c_out + "\n" + c_err).strip())
            if c_to or c_rc != 0:
                compile_ok = False
                return {
                    "problem_id": problem_id,
                    "language": norm_lang,
                    "is_submission": bool(is_submission),
                    "compile_ok": False,
                    "compile_output": compile_output or "Compilation failed.",
                    "visible_passed": 0,
                    "visible_total": len(visible_cases),
                    "hidden_passed": 0,
                    "hidden_total": len(hidden_cases),
                    "runtime_ms": 0,
                    "memory_kb": 0,
                    "error_summary": "Compilation timed out" if c_to else f"Compile/Syntax Error: {compile_output[:300]}",
                    "sandbox_backend": backend,
                    "test_results": [],
                    "stdout": "",
                    "stderr": compile_output,
                    "timed_out": c_to,
                }

        # ── Step 3: Execute Stdin Mode OR Structured Harness Mode ─────────────
        if is_stdin_mode:
            vis_res, ms_v, to_v, err_v, out_v, stderr_v = _execute_stdin_cases(
                backend=backend,
                workdir=workdir,
                run_cmd=run_cmd,
                language=norm_lang,
                cases=visible_cases,
                is_hidden=False,
                timeout_seconds=timeout_seconds,
                memory_mb=memory_mb,
            )
            hid_res: List[Dict[str, Any]] = []
            ms_h = 0
            to_h = False
            err_h: Optional[str] = None
            if hidden_cases:
                hid_res, ms_h, to_h, err_h, _, _ = _execute_stdin_cases(
                    backend=backend,
                    workdir=workdir,
                    run_cmd=run_cmd,
                    language=norm_lang,
                    cases=hidden_cases,
                    is_hidden=True,
                    timeout_seconds=timeout_seconds,
                    memory_mb=memory_mb,
                )
            vis_passed = sum(1 for r in vis_res if r["passed"])
            hid_passed = sum(1 for r in hid_res if r["passed"])
            return {
                "problem_id": problem_id,
                "language": norm_lang,
                "is_submission": bool(is_submission),
                "compile_ok": True,
                "compile_output": compile_output,
                "visible_passed": vis_passed,
                "visible_total": len(visible_cases),
                "hidden_passed": hid_passed,
                "hidden_total": len(hidden_cases),
                "runtime_ms": ms_v + ms_h,
                "memory_kb": 0,
                "error_summary": err_v or err_h,
                "sandbox_backend": backend,
                "test_results": vis_res + hid_res,
                "stdout": out_v,
                "stderr": stderr_v,
                "timed_out": to_v or to_h,
            }

        # Structured harness execution
        rc, stdout_str, stderr_str, timed_out, elapsed_ms = _run_sandboxed_process(
            backend=backend,
            workdir=workdir,
            inner_cmd=run_cmd,
            language=norm_lang,
            timeout_seconds=timeout_seconds,
            memory_mb=memory_mb,
            is_compile=False,
        )

        # TypeScript syntax/parse error surfaces at runtime via node --experimental-strip-types
        if norm_lang == "typescript" and rc != 0 and "SyntaxError" in stderr_str:
            return {
                "problem_id": problem_id,
                "language": norm_lang,
                "is_submission": bool(is_submission),
                "compile_ok": False,
                "compile_output": stderr_str,
                "visible_passed": 0,
                "visible_total": len(visible_cases),
                "hidden_passed": 0,
                "hidden_total": len(hidden_cases),
                "runtime_ms": elapsed_ms,
                "memory_kb": 0,
                "error_summary": f"SyntaxError: {stderr_str[:300]}",
                "sandbox_backend": backend,
                "test_results": [],
                "stdout": stdout_str,
                "stderr": stderr_str,
                "timed_out": timed_out,
            }

        parsed_cases: Dict[int, Dict[str, Any]] = {}
        memory_kb = 0
        user_stdout_lines: List[str] = []

        res_file_path = os.path.join(workdir, f".hm_res_{nonce}.jsonl")
        result_lines: List[str] = []
        if os.path.exists(res_file_path):
            try:
                with open(res_file_path, "r", encoding="utf-8", errors="replace") as rf:
                    result_lines = rf.read().splitlines()
            except Exception:
                result_lines = []

        for line in result_lines + stdout_str.splitlines():
            if line.startswith(f"{nonce}:RES:"):
                rest = line[len(f"{nonce}:RES:"):]
                idx_str, _, json_part = rest.partition(":")
                try:
                    parsed_cases[int(idx_str)] = json.loads(json_part)
                except Exception:
                    pass
            elif line.startswith(f"{nonce}:MEM:"):
                try:
                    memory_kb = max(0, int(line[len(f"{nonce}:MEM:"):].strip()))
                except Exception:
                    pass
            elif line not in result_lines:
                user_stdout_lines.append(line)

        user_stdout = _truncate_output("\n".join(user_stdout_lines))
        compare_mode = harness_spec.get("compare", "exact")

        visible_passed = 0
        hidden_passed = 0
        test_results: List[Dict[str, Any]] = []
        first_error: Optional[str] = None

        if timed_out:
            first_error = f"Time Limit Exceeded ({timeout_seconds:.1f}s)"
        elif rc != 0 and not parsed_cases:
            first_error = stderr_str.strip() or f"Runtime Error (exit code {rc})"

        hidden_counter = 0
        for idx, (is_hidden, case) in enumerate(all_cases):
            res_entry = parsed_cases.get(idx)
            passed = False
            case_err: Optional[str] = None
            actual_val: Any = None

            if res_entry is None:
                case_err = first_error or "Process exited before completing test case."
            elif not res_entry.get("ok"):
                case_err = str(res_entry.get("err") or "Runtime error")
                first_error = first_error or case_err
            else:
                actual_val = res_entry.get("val")
                passed = _compare_result(
                    actual_val,
                    case.get("expected"),
                    compare_mode,
                    case_args=case.get("args"),
                )
                if not passed:
                    case_err = "Wrong Answer"
                    first_error = first_error or "One or more test cases failed."

            if is_hidden:
                hidden_counter += 1
                if passed:
                    hidden_passed += 1
                # NEVER include hidden expected output or hidden input details
                test_results.append({
                    "name": f"Hidden Test #{hidden_counter}",
                    "visibility": "hidden",
                    "passed": passed,
                    "error": case_err if not passed else None,
                })
            else:
                if passed:
                    visible_passed += 1
                test_results.append({
                    "name": case.get("id") or f"Example #{idx + 1}",
                    "visibility": "visible",
                    "passed": passed,
                    "input": case.get("input", case.get("args")),
                    "expected": case.get("expected"),
                    "actual": actual_val,
                    "error": case_err,
                })

        return {
            "problem_id": problem_id,
            "language": norm_lang,
            "is_submission": bool(is_submission),
            "compile_ok": compile_ok,
            "compile_output": compile_output,
            "visible_passed": visible_passed,
            "visible_total": len(visible_cases),
            "hidden_passed": hidden_passed,
            "hidden_total": len(hidden_cases),
            "runtime_ms": elapsed_ms,
            "memory_kb": memory_kb,
            "error_summary": first_error,
            "sandbox_backend": backend,
            "test_results": test_results,
            "stdout": user_stdout,
            "stderr": stderr_str,
            "timed_out": timed_out,
        }
    finally:
        _rmtree_force(workdir)


execute_code = run_code


def run_and_persist_code_run(
    session_id: str,
    username: str,
    request_data: Any,
    turn_id: Optional[str] = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    memory_mb: int = DEFAULT_MEMORY_MB,
    sandbox_backend: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Execute code in sandbox and persist the run record to `interview_code_runs`."""
    payload = request_data.model_dump() if hasattr(request_data, "model_dump") else dict(request_data)
    result = run_code(
        problem_id=payload["problem_id"],
        language=payload["language"],
        source_code=payload["source_code"],
        is_submission=bool(payload.get("is_submission", False)),
        custom_tests=payload.get("custom_tests"),
        timeout_seconds=timeout_seconds,
        memory_mb=memory_mb,
        sandbox_backend=sandbox_backend,
        conn=conn,
    )
    saved = interview_db.save_code_run(
        session_id=session_id,
        username=username,
        code_run_data={
            "turn_id": turn_id,
            "problem_id": result["problem_id"],
            "language": result["language"],
            "source_code": payload["source_code"],
            "is_submission": result["is_submission"],
            "compile_ok": result["compile_ok"],
            "compile_output": result["compile_output"],
            "visible_passed": result["visible_passed"],
            "visible_total": result["visible_total"],
            "hidden_passed": result["hidden_passed"],
            "hidden_total": result["hidden_total"],
            "runtime_ms": result["runtime_ms"],
            "memory_kb": result["memory_kb"],
            "stated_time_complexity": payload.get("stated_time_complexity"),
            "stated_space_complexity": payload.get("stated_space_complexity"),
            "approach_explanation": payload.get("approach_explanation"),
            "error_summary": result["error_summary"],
            "sandbox_backend": result["sandbox_backend"],
        },
        conn=conn,
    )
    saved["test_results"] = result["test_results"]
    saved["stdout"] = result["stdout"]
    saved["stderr"] = result["stderr"]
    saved["timed_out"] = result["timed_out"]
    return saved


__all__ = [
    "DEFAULT_MEMORY_MB",
    "DEFAULT_TIMEOUT_SECONDS",
    "MAX_OUTPUT_BYTES",
    "SUPPORTED_LANGUAGES",
    "detect_sandbox_backend",
    "execute_code",
    "get_available_runtimes",
    "normalize_language",
    "run_and_persist_code_run",
    "run_code",
]
