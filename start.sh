#!/usr/bin/env bash

# ==============================================================================
# HireMe — Unified Starter Script
# ==============================================================================
# Sets up Python virtualenv, installs dependencies, launches the FastAPI
# backend (port 8000), builds Next.js for instant route switches (or runs
# `next dev` when --dev is passed), and starts the frontend (port 3000).
# ==============================================================================

set -eo pipefail

DEV_MODE=0
for arg in "$@"; do
    case "$arg" in
        --dev)
            DEV_MODE=1
            ;;
        --help|-h)
            echo "Usage: ./start.sh [--dev]"
            echo "  (default)  Build Next.js production bundle and run 'next start' for instant route transitions"
            echo "  --dev      Run 'next dev' with HMR for active frontend development"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg (supported: --dev, --help)" >&2
            exit 1
            ;;
    esac
done

# ANSI Color Codes
CYAN='\033[0;36m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
PURPLE='\033[0;35m'
BOLD='\033[1m'
NC='\033[0m' # No Color

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
VENV_DIR="$ROOT_DIR/.venv"

echo -e "${PURPLE}${BOLD}"
echo "╔═══════════════════════════════════════════════════════════════════════════╗"
echo "║                          HIREME DEV ENVIRONMENT                           ║"
echo "║      Personalized Job Aggregator, Copilot & AI Interview Simulator        ║"
echo "╚═══════════════════════════════════════════════════════════════════════════╝"
echo -e "${NC}"

if [ -f "$ROOT_DIR/.env" ]; then
    echo -e "${CYAN}🔐 Loading environment configuration from .env...${NC}"
    set -a
    # shellcheck disable=SC1091
    . "$ROOT_DIR/.env"
    set +a
fi

# ── 1. Clean Stale Processes on Target Ports ──────────────────────────────────

free_port() {
    local port=$1
    local pids=""
    if command -v lsof &>/dev/null; then
        pids=$(lsof -ti :"$port" 2>/dev/null || true)
    elif command -v fuser &>/dev/null; then
        pids=$(fuser "$port/tcp" 2>/dev/null || true)
    fi

    if [ -n "$pids" ]; then
        echo -e "${YELLOW}⚡ Port $port is already in use by PID(s): $pids. Cleaning up...${NC}"
        echo "$pids" | xargs -r kill -9 2>/dev/null || true
        sleep 0.5
    fi
}

free_port 8000
free_port 3000

# ── 2. Virtual Environment ─────────────────────────────────────────────────────

if ! command -v python3 &>/dev/null; then
    echo -e "${RED}❌ python3 not found on PATH. Please install Python 3.10+.${NC}"
    exit 1
fi

if [ ! -f "$VENV_DIR/bin/activate" ]; then
    echo -e "${YELLOW}⚡ Virtual environment not found or incomplete. Creating at $VENV_DIR ...${NC}"
    python3 -m venv "$VENV_DIR"
fi

echo -e "${CYAN}🔧 Sourcing Python virtual environment...${NC}"
# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

# ── 3. Backend Dependencies ───────────────────────────────────────────────────

echo -e "${CYAN}📦 Verifying backend Python requirements...${NC}"
pip install -q -r "$BACKEND_DIR/requirements.txt"
mkdir -p "$ROOT_DIR/db" "$BACKEND_DIR/media/logos" "$BACKEND_DIR/media/interview_audio" "$FRONTEND_DIR/public/logos"
SANDBOX_INFO="restricted subprocess"
if command -v bwrap &>/dev/null; then
    SANDBOX_INFO="bubblewrap (bwrap)"
elif command -v podman &>/dev/null; then
    SANDBOX_INFO="podman"
elif command -v docker &>/dev/null; then
    SANDBOX_INFO="docker"
fi
echo -e "${GREEN}✓ Backend dependencies ready (Code Sandbox: $SANDBOX_INFO).${NC}"

# ── 4. Frontend Dependencies ──────────────────────────────────────────────────

if command -v pnpm &> /dev/null; then
    PACKAGE_MGR="pnpm"
elif command -v npx &> /dev/null; then
    PACKAGE_MGR="npx --yes pnpm@11.28.4"
elif command -v npm &> /dev/null; then
    PACKAGE_MGR="npm"
else
    echo -e "${RED}❌ Neither pnpm, npx, nor npm found on PATH. Please install Node.js/pnpm.${NC}"
    exit 1
fi

if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
    echo -e "${YELLOW}⚡ Frontend node_modules missing. Installing via $PACKAGE_MGR...${NC}"
    (cd "$FRONTEND_DIR" && $PACKAGE_MGR install)
fi

# ── 5. Process Cleanup Handler ────────────────────────────────────────────────

BACKEND_PID=""
FRONTEND_PID=""
CLEANED_UP=0

cleanup() {
    local exit_code=$?
    # Guard against recursive / re-entrant invocation
    [ "$CLEANED_UP" -eq 1 ] && exit "$exit_code"
    CLEANED_UP=1
    trap - EXIT SIGINT SIGTERM

    echo -e "\n${YELLOW}🛑 Shutting down HireMe services...${NC}"
    if [ -n "$FRONTEND_PID" ] && kill -0 "$FRONTEND_PID" 2>/dev/null; then
        echo -e "${CYAN}  Stopping Frontend (PID $FRONTEND_PID)...${NC}"
        kill "$FRONTEND_PID" 2>/dev/null || true
    fi
    if [ -n "$BACKEND_PID" ] && kill -0 "$BACKEND_PID" 2>/dev/null; then
        echo -e "${CYAN}  Stopping Backend (PID $BACKEND_PID)...${NC}"
        kill "$BACKEND_PID" 2>/dev/null || true
    fi
    # Also clean up ports if any orphaned child remained
    free_port 8000
    free_port 3000

    if [ "$exit_code" -eq 0 ] || [ "$exit_code" -eq 130 ]; then
        echo -e "${GREEN}✓ All services stopped. Goodbye!${NC}"
        exit 0
    else
        echo -e "${RED}⚠️  Services stopped after error (exit code $exit_code).${NC}"
        exit "$exit_code"
    fi
}

trap cleanup SIGINT SIGTERM EXIT

# ── 6. Launch Backend (FastAPI on port 8000) ──────────────────────────────────

echo -e "\n${CYAN}🚀 Starting FastAPI backend on http://localhost:8000 ...${NC}"
(
    cd "$BACKEND_DIR"
    if [ "$DEV_MODE" -eq 1 ]; then
        exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
    else
        exec uvicorn app.main:app --host 0.0.0.0 --port 8000
    fi
) &
BACKEND_PID=$!

# Wait for backend to respond to health check (up to 15s)
echo -ne "${YELLOW}⏳ Waiting for backend to warm up...${NC}"
BACKEND_READY=0
for i in {1..30}; do
    if curl -sf http://localhost:8000/api/health >/dev/null 2>&1; then
        echo -e " ${GREEN}✓ Backend is healthy!${NC}"
        BACKEND_READY=1
        break
    fi
    # Check if backend process died
    if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
        echo -e "\n${RED}❌ Backend process exited unexpectedly. Check logs above.${NC}"
        exit 1
    fi
    sleep 0.5
done
if [ "$BACKEND_READY" -eq 0 ]; then
    echo -e "\n${YELLOW}⚠️  Backend health check timed out — it may still be starting up.${NC}"
fi

# ── 7. Launch Frontend (Next.js on port 3000) ─────────────────────────────────

if [ "$DEV_MODE" -eq 1 ]; then
    echo -e "${CYAN}🚀 Starting Next.js frontend in --dev mode (HMR) on http://localhost:3000 ...${NC}"
    (
        cd "$FRONTEND_DIR"
        PORT=3000 exec $PACKAGE_MGR run dev
    ) &
    FRONTEND_PID=$!
else
    echo -e "${CYAN}🏗️  Building Next.js production bundle for instant route transitions...${NC}"
    (
        cd "$FRONTEND_DIR"
        $PACKAGE_MGR run build
    )
    echo -e "${CYAN}🚀 Starting Next.js production server on http://localhost:3000 ...${NC}"
    (
        cd "$FRONTEND_DIR"
        PORT=3000 exec $PACKAGE_MGR run start
    ) &
    FRONTEND_PID=$!
fi

echo -e "\n${GREEN}${BOLD}==========================================================================="
echo -e "  HireMe is now running!"
echo -e "  🌐 Job Explorer:        ${CYAN}http://localhost:3000/explore${GREEN}"
echo -e "  🎙️ AI Mock Interviews:  ${CYAN}http://localhost:3000/interviews${GREEN}"
echo -e "  📊 Calibration Console: ${CYAN}http://localhost:3000/interviews/calibration${GREEN}"
echo -e "  🔌 Backend API Docs:    ${CYAN}http://localhost:8000/docs${GREEN}"
echo -e "  🩺 Health Telemetry:    ${CYAN}http://localhost:8000/api/health${GREEN}"
echo -e "===========================================================================${NC}"
echo -e "${YELLOW}Press [Ctrl+C] anytime to stop both servers cleanly.${NC}\n"

# Wait on background processes
wait "$BACKEND_PID" "$FRONTEND_PID"
