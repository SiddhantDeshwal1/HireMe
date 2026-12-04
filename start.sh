#!/usr/bin/env bash

# ==============================================================================
# HireMe — Unified Starter Script
# ==============================================================================
# Launches the FastAPI backend (port 8000) and Next.js frontend (port 3000).
# Supports foreground mode (default) and detached background mode (-d).
# ==============================================================================

set -eo pipefail

DEV_MODE=0
DETACHED_MODE=0

for arg in "$@"; do
    case "$arg" in
        --dev)
            DEV_MODE=1
            ;;
        -d|--detach|--detached)
            DETACHED_MODE=1
            ;;
        --help|-h)
            echo "Usage: ./start.sh [OPTIONS]"
            echo ""
            echo "Options:"
            echo "  -d, --detached   Run backend and frontend in the background (detached mode)"
            echo "  --dev            Run Next.js with HMR ('next dev') and uvicorn '--reload'"
            echo "  -h, --help       Show this help message and exit"
            echo ""
            echo "Examples:"
            echo "  ./start.sh            Start in foreground (production Next.js build)"
            echo "  ./start.sh -d         Start detached in background (stop with ./stop.sh)"
            echo "  ./start.sh --dev -d   Start detached in active development mode"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg (run ./start.sh --help for usage)" >&2
            exit 1
            ;;
    esac
done

# ── Colors & Formatting ───────────────────────────────────────────────────────
if [ -n "${NO_COLOR:-}" ] || [ ! -t 1 ]; then
    BOLD="" DIM="" NC=""
    C_INFO="" C_OK="" C_WARN="" C_ERR="" C_LOG="" C_STEP="" C_URL="" C_ACCENT=""
else
    BOLD='\033[1m'
    DIM='\033[2m'
    NC='\033[0m'
    C_INFO='\033[0;36m'     # Cyan
    C_OK='\033[0;32m'       # Green
    C_WARN='\033[1;33m'     # Yellow
    C_ERR='\033[0;31m'      # Red
    C_LOG='\033[0;90m'      # Gray / Dim Log
    C_STEP='\033[1;35m'     # Bold Magenta
    C_URL='\033[4;36m'      # Underlined Cyan
    C_ACCENT='\033[1;34m'   # Bold Blue
fi

ts() { date +"%H:%M:%S"; }
log_info()  { echo -e "${C_LOG}$(ts)${NC} ${C_INFO}${BOLD}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${C_LOG}$(ts)${NC} ${C_OK}${BOLD}[ OK ]${NC}  $*"; }
log_warn()  { echo -e "${C_LOG}$(ts)${NC} ${C_WARN}${BOLD}[WARN]${NC}  $*"; }
log_error() { echo -e "${C_LOG}$(ts)${NC} ${C_ERR}${BOLD}[ERR ]${NC}  $*" >&2; }
log_msg()   { echo -e "${C_LOG}$(ts)${NC} ${C_LOG}[LOG ]${NC}  ${DIM}$*${NC}"; }
log_step()  {
    echo ""
    echo -e "${C_STEP}▸ [$1] $2${NC}"
    echo -e "${C_LOG}────────────────────────────────────────────────────────────────────────────${NC}"
}

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
VENV_DIR="$ROOT_DIR/.venv"
RUNTIME_DIR="$ROOT_DIR/.hireme"
PID_DIR="$RUNTIME_DIR/pids"
LOG_DIR="$RUNTIME_DIR/logs"
BACKEND_PID_FILE="$PID_DIR/backend.pid"
FRONTEND_PID_FILE="$PID_DIR/frontend.pid"
BACKEND_LOG="$LOG_DIR/backend.log"
FRONTEND_LOG="$LOG_DIR/frontend.log"

mkdir -p "$PID_DIR" "$LOG_DIR"

MODE_LABEL=$([ "$DETACHED_MODE" -eq 1 ] && echo "DETACHED (-d)" || echo "FOREGROUND")
BUILD_LABEL=$([ "$DEV_MODE" -eq 1 ] && echo "DEV (HMR + --reload)" || echo "PRODUCTION (next start)")

echo -e "${C_ACCENT}${BOLD}"
echo "╔═══════════════════════════════════════════════════════════════════════════╗"
echo "║                              HIREME PLATFORM                              ║"
echo "║       Personalized Job Aggregator, Copilot & AI Interview Simulator       ║"
echo "╚═══════════════════════════════════════════════════════════════════════════╝"
echo -e "${NC}"
log_info "Run mode : ${BOLD}${MODE_LABEL}${NC}  |  Build : ${BOLD}${BUILD_LABEL}${NC}"
log_msg  "Workspace: $ROOT_DIR"

# ── Step 1: Environment Configuration ─────────────────────────────────────────
log_step "1/6" "Environment & Persistent Secrets"

if [ ! -f "$ROOT_DIR/.env" ]; then
    if [ -f "$ROOT_DIR/.env.example" ]; then
        cp "$ROOT_DIR/.env.example" "$ROOT_DIR/.env"
        log_warn "Created .env from .env.example (edit .env to add API keys and SMTP credentials)."
    else
        touch "$ROOT_DIR/.env"
        log_warn "Created empty .env file."
    fi
fi

# Ensure JWT_SECRET persists across restarts so logged-in sessions are preserved
if command -v python3 &>/dev/null; then
    python3 - "$ROOT_DIR/.env" <<'PY'
import pathlib, secrets, base64, os, sys

env_path = pathlib.Path(sys.argv[1])
lines = env_path.read_text(encoding="utf-8").splitlines()
updated = False
has_jwt = False
has_enc = False
out = []
for line in lines:
    stripped = line.strip()
    if stripped.startswith("JWT_SECRET="):
        has_jwt = True
        val = stripped.split("=", 1)[1].strip()
        if not val:
            line = f"JWT_SECRET={secrets.token_urlsafe(48)}"
            updated = True
    elif stripped.startswith("INTERVIEW_ENCRYPTION_KEY="):
        has_enc = True
        val = stripped.split("=", 1)[1].strip()
        if not val:
            line = f"INTERVIEW_ENCRYPTION_KEY={base64.urlsafe_b64encode(os.urandom(32)).decode()}"
            updated = True
    out.append(line)

if not has_jwt:
    out.append(f"JWT_SECRET={secrets.token_urlsafe(48)}")
    updated = True
if not has_enc:
    out.append(f"INTERVIEW_ENCRYPTION_KEY={base64.urlsafe_b64encode(os.urandom(32)).decode()}")
    updated = True

if updated:
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY
fi

log_info "Loading environment from .env"
set -a
# shellcheck disable=SC1091
. "$ROOT_DIR/.env"
set +a

if [ -n "${NVIDIA_API_KEY:-}" ] || [ -n "${NVIDIA_LLM_API_KEY:-}" ]; then
    log_ok "NVIDIA NIM API key detected."
else
    log_warn "NVIDIA_API_KEY is empty in .env — AI Copilot & Interview LLM calls will stay disabled until added."
fi

if [ -n "${ALERT_SMTP_HOST:-}" ] && [ -n "${ALERT_SMTP_FROM:-}" ]; then
    log_ok "Email SMTP configured (${ALERT_SMTP_HOST} / ${ALERT_SMTP_FROM})."
else
    log_warn "Email SMTP not configured in .env (ALERT_SMTP_HOST / ALERT_SMTP_FROM empty)."
fi

# ── Step 2: Gracefully Stop Existing Processes ────────────────────────────────
log_step "2/6" "Port & Process Hygiene"

graceful_stop_pids() {
    local label=$1
    local pids=$2
    [ -z "$pids" ] && return 0

    log_warn "$label active (PID(s): $(echo "$pids" | tr '\n' ' ' | xargs)). Sending SIGTERM for clean shutdown..."
    echo "$pids" | xargs -r kill -TERM 2>/dev/null || true

    local waited=0
    while [ "$waited" -lt 25 ]; do
        local alive=""
        for p in $pids; do
            if kill -0 "$p" 2>/dev/null; then
                alive="$alive $p"
            fi
        done
        if [ -z "$alive" ]; then
            log_ok "$label exited cleanly."
            return 0
        fi
        sleep 0.2
        waited=$((waited + 1))
    done

    log_warn "$label did not exit after 5s; forcing SIGKILL..."
    echo "$pids" | xargs -r kill -KILL 2>/dev/null || true
    sleep 0.3
}

free_port() {
    local port=$1
    local pids=""
    if command -v lsof &>/dev/null; then
        pids=$(lsof -ti :"$port" 2>/dev/null || true)
    elif command -v fuser &>/dev/null; then
        pids=$(fuser "$port/tcp" 2>/dev/null || true)
    fi
    if [ -n "$pids" ]; then
        graceful_stop_pids "Port $port" "$pids"
    else
        log_msg "Port $port is free."
    fi
}

for pf in "$BACKEND_PID_FILE" "$FRONTEND_PID_FILE"; do
    if [ -f "$pf" ]; then
        old_pid=$(cat "$pf" 2>/dev/null || true)
        if [ -n "$old_pid" ] && kill -0 "$old_pid" 2>/dev/null; then
            graceful_stop_pids "Previous HireMe service ($old_pid)" "$old_pid"
        fi
        rm -f "$pf"
    fi
done

free_port 8000
free_port 3000

# ── Step 3: Python Virtualenv & Backend Dependencies ──────────────────────────
log_step "3/6" "Backend Environment & Dependencies"

if ! command -v python3 &>/dev/null; then
    log_error "python3 not found on PATH. Please install Python 3.10+."
    exit 1
fi

if [ ! -f "$VENV_DIR/bin/activate" ]; then
    log_warn "Virtual environment missing at $VENV_DIR. Creating..."
    python3 -m venv "$VENV_DIR"
fi

log_msg "Activating virtualenv: $VENV_DIR"
# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

log_msg "Verifying Python packages from backend/requirements.txt..."
pip install -q -r "$BACKEND_DIR/requirements.txt"
RESOLVED_DB_PATH="${HIREME_DB_PATH:-${XDG_DATA_HOME:-$HOME/.local/share}/hireme/hireme_jobs.db}"
mkdir -p "$(dirname "$RESOLVED_DB_PATH")" "$BACKEND_DIR/media/logos" "$BACKEND_DIR/media/interview_audio" "$FRONTEND_DIR/public/logos"

SANDBOX_INFO="restricted subprocess"
if command -v bwrap &>/dev/null; then
    SANDBOX_INFO="bubblewrap (bwrap)"
elif command -v podman &>/dev/null; then
    SANDBOX_INFO="podman"
elif command -v docker &>/dev/null; then
    SANDBOX_INFO="docker"
fi
log_ok "Backend ready (DB: $RESOLVED_DB_PATH | Sandbox: $SANDBOX_INFO)."

# ── Step 4: Frontend Dependencies ─────────────────────────────────────────────
log_step "4/6" "Frontend Dependencies & Build"

if command -v pnpm &> /dev/null; then
    PACKAGE_MGR="pnpm"
elif command -v npx &> /dev/null; then
    PACKAGE_MGR="npx --yes pnpm@11.28.4"
elif command -v npm &> /dev/null; then
    PACKAGE_MGR="npm"
else
    log_error "Neither pnpm, npx, nor npm found on PATH. Please install Node.js/pnpm."
    exit 1
fi
log_msg "Package manager: $PACKAGE_MGR"

if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
    log_warn "frontend/node_modules missing. Installing dependencies..."
    (cd "$FRONTEND_DIR" && $PACKAGE_MGR install)
fi

if [ "$DEV_MODE" -eq 0 ]; then
    log_info "Building Next.js production bundle..."
    (
        cd "$FRONTEND_DIR"
        $PACKAGE_MGR run build
    )
    log_ok "Next.js production build complete."
else
    log_msg "Skipping production build (--dev mode uses live HMR)."
fi

# ── Cleanup Handler (Foreground Mode) ─────────────────────────────────────────
BACKEND_PID=""
FRONTEND_PID=""
CLEANED_UP=0

cleanup() {
    local exit_code=$?
    [ "$CLEANED_UP" -eq 1 ] && exit "$exit_code"
    CLEANED_UP=1
    trap - EXIT SIGINT SIGTERM

    echo ""
    log_warn "Shutting down HireMe services gracefully..."
    if [ -n "$FRONTEND_PID" ] && kill -0 "$FRONTEND_PID" 2>/dev/null; then
        graceful_stop_pids "Frontend (PID $FRONTEND_PID)" "$FRONTEND_PID"
    fi
    if [ -n "$BACKEND_PID" ] && kill -0 "$BACKEND_PID" 2>/dev/null; then
        graceful_stop_pids "Backend (PID $BACKEND_PID)" "$BACKEND_PID"
    fi
    rm -f "$BACKEND_PID_FILE" "$FRONTEND_PID_FILE"
    free_port 8000 >/dev/null 2>&1 || true
    free_port 3000 >/dev/null 2>&1 || true

    if [ "$exit_code" -eq 0 ] || [ "$exit_code" -eq 130 ]; then
        log_ok "All services stopped cleanly. Database and session state preserved."
        exit 0
    else
        log_error "Services exited with error code $exit_code."
        exit "$exit_code"
    fi
}

if [ "$DETACHED_MODE" -eq 0 ]; then
    trap cleanup SIGINT SIGTERM EXIT
fi

# ── Step 5: Launch Backend ────────────────────────────────────────────────────
log_step "5/6" "Starting FastAPI Backend (:8000)"

UVICORN_CMD=(uvicorn app.main:app --host 0.0.0.0 --port 8000)
if [ "$DEV_MODE" -eq 1 ]; then
    UVICORN_CMD+=(--reload)
fi

if [ "$DETACHED_MODE" -eq 1 ]; then
    : > "$BACKEND_LOG"
    (
        cd "$BACKEND_DIR"
        nohup "${UVICORN_CMD[@]}" > "$BACKEND_LOG" 2>&1 < /dev/null &
        echo $! > "$BACKEND_PID_FILE"
    )
    BACKEND_PID=$(cat "$BACKEND_PID_FILE")
    log_msg "Detached backend spawned (PID $BACKEND_PID) -> $BACKEND_LOG"
else
    (
        cd "$BACKEND_DIR"
        exec "${UVICORN_CMD[@]}"
    ) &
    BACKEND_PID=$!
    echo "$BACKEND_PID" > "$BACKEND_PID_FILE"
    log_msg "Backend spawned (PID $BACKEND_PID)"
fi

log_info "Waiting for backend health check (http://localhost:8000/api/health)..."
BACKEND_READY=0
for _ in {1..40}; do
    if curl -sf http://localhost:8000/api/health >/dev/null 2>&1; then
        BACKEND_READY=1
        break
    fi
    if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
        log_error "Backend process ($BACKEND_PID) exited unexpectedly!"
        if [ "$DETACHED_MODE" -eq 1 ] && [ -f "$BACKEND_LOG" ]; then
            echo -e "${C_ERR}--- Last 25 lines of $BACKEND_LOG ---${NC}" >&2
            tail -n 25 "$BACKEND_LOG" >&2
        fi
        exit 1
    fi
    sleep 0.5
done

if [ "$BACKEND_READY" -eq 1 ]; then
    log_ok "Backend is healthy on http://localhost:8000"
else
    log_warn "Backend health check timed out — it may still be warming up."
fi

# ── Step 6: Launch Frontend ───────────────────────────────────────────────────
log_step "6/6" "Starting Next.js Frontend (:3000)"

if [ "$DEV_MODE" -eq 1 ]; then
    FRONTEND_SUBCMD="dev"
else
    FRONTEND_SUBCMD="start"
fi

if [ "$DETACHED_MODE" -eq 1 ]; then
    : > "$FRONTEND_LOG"
    (
        cd "$FRONTEND_DIR"
        PORT=3000 nohup $PACKAGE_MGR run "$FRONTEND_SUBCMD" > "$FRONTEND_LOG" 2>&1 < /dev/null &
        echo $! > "$FRONTEND_PID_FILE"
    )
    FRONTEND_PID=$(cat "$FRONTEND_PID_FILE")
    log_msg "Detached frontend spawned (PID $FRONTEND_PID) -> $FRONTEND_LOG"
else
    (
        cd "$FRONTEND_DIR"
        PORT=3000 exec $PACKAGE_MGR run "$FRONTEND_SUBCMD"
    ) &
    FRONTEND_PID=$!
    echo "$FRONTEND_PID" > "$FRONTEND_PID_FILE"
    log_msg "Frontend spawned (PID $FRONTEND_PID)"
fi

log_info "Waiting for frontend to accept connections (http://localhost:3000)..."
FRONTEND_READY=0
for _ in {1..40}; do
    if curl -sf http://localhost:3000 >/dev/null 2>&1; then
        FRONTEND_READY=1
        break
    fi
    if ! kill -0 "$FRONTEND_PID" 2>/dev/null; then
        log_error "Frontend process ($FRONTEND_PID) exited unexpectedly!"
        if [ "$DETACHED_MODE" -eq 1 ] && [ -f "$FRONTEND_LOG" ]; then
            echo -e "${C_ERR}--- Last 25 lines of $FRONTEND_LOG ---${NC}" >&2
            tail -n 25 "$FRONTEND_LOG" >&2
        fi
        exit 1
    fi
    sleep 0.5
done

if [ "$FRONTEND_READY" -eq 1 ]; then
    log_ok "Frontend is ready on http://localhost:3000"
else
    log_warn "Frontend readiness check timed out — check logs if unreachable."
fi

# ── Summary Dashboard ─────────────────────────────────────────────────────────
echo ""
echo -e "${C_OK}${BOLD}╔═══════════════════════════════════════════════════════════════════════════╗${NC}"
echo -e "${C_OK}${BOLD}║                          HIREME IS NOW RUNNING                            ║${NC}"
echo -e "${C_OK}${BOLD}╠═══════════════════════════════════════════════════════════════════════════╣${NC}"
echo -e "${C_OK}║${NC}  ${BOLD}Explore Jobs${NC}       ${C_URL}http://localhost:3000/explore${NC}"
echo -e "${C_OK}║${NC}  ${BOLD}My Career${NC}          ${C_URL}http://localhost:3000/my-career${NC}"
echo -e "${C_OK}║${NC}  ${BOLD}AI Interviews${NC}      ${C_URL}http://localhost:3000/interviews${NC}"
echo -e "${C_OK}║${NC}  ${BOLD}Backend API Docs${NC}   ${C_URL}http://localhost:8000/docs${NC}"
echo -e "${C_OK}║${NC}  ${BOLD}Health Telemetry${NC}   ${C_URL}http://localhost:8000/api/health${NC}"
echo -e "${C_OK}${BOLD}╠═══════════════════════════════════════════════════════════════════════════╣${NC}"
echo -e "${C_OK}║${NC}  ${BOLD}Backend PID${NC}        ${C_INFO}$BACKEND_PID${NC}    ${BOLD}Frontend PID${NC}  ${C_INFO}$FRONTEND_PID${NC}"
if [ "$DETACHED_MODE" -eq 1 ]; then
echo -e "${C_OK}║${NC}  ${BOLD}Backend Log${NC}        ${DIM}$BACKEND_LOG${NC}"
echo -e "${C_OK}║${NC}  ${BOLD}Frontend Log${NC}       ${DIM}$FRONTEND_LOG${NC}"
fi
echo -e "${C_OK}${BOLD}╚═══════════════════════════════════════════════════════════════════════════╝${NC}"

if [ "$DETACHED_MODE" -eq 1 ]; then
    echo ""
    log_info "Running in detached mode. Useful commands:"
    log_msg  "  Stop servers : ./stop.sh"
    log_msg  "  Follow logs  : tail -f $BACKEND_LOG $FRONTEND_LOG"
    echo ""
    exit 0
else
    echo ""
    log_warn "Running in foreground mode. Press [Ctrl+C] to stop cleanly (or run ./stop.sh)."
    echo ""
    wait "$BACKEND_PID" "$FRONTEND_PID"
fi
