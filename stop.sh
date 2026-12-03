#!/usr/bin/env bash

# ==============================================================================
# HireMe — Graceful Stop Script
# ==============================================================================
# Cleanly terminates detached or foreground HireMe backend (:8000) and
# frontend (:3000) processes without deleting database, .env, or user state.
# ==============================================================================

set -eo pipefail

if [ -n "${NO_COLOR:-}" ] || [ ! -t 1 ]; then
    BOLD="" DIM="" NC=""
    C_INFO="" C_OK="" C_WARN="" C_ERR="" C_LOG="" C_ACCENT=""
else
    BOLD='\033[1m'
    DIM='\033[2m'
    NC='\033[0m'
    C_INFO='\033[0;36m'
    C_OK='\033[0;32m'
    C_WARN='\033[1;33m'
    C_ERR='\033[0;31m'
    C_LOG='\033[0;90m'
    C_ACCENT='\033[1;34m'
fi

ts() { date +"%H:%M:%S"; }
log_info()  { echo -e "${C_LOG}$(ts)${NC} ${C_INFO}${BOLD}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${C_LOG}$(ts)${NC} ${C_OK}${BOLD}[ OK ]${NC}  $*"; }
log_warn()  { echo -e "${C_LOG}$(ts)${NC} ${C_WARN}${BOLD}[WARN]${NC}  $*"; }
log_error() { echo -e "${C_LOG}$(ts)${NC} ${C_ERR}${BOLD}[ERR ]${NC}  $*" >&2; }
log_msg()   { echo -e "${C_LOG}$(ts)${NC} ${C_LOG}[LOG ]${NC}  ${DIM}$*${NC}"; }

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_DIR="$ROOT_DIR/.hireme/pids"
BACKEND_PID_FILE="$PID_DIR/backend.pid"
FRONTEND_PID_FILE="$PID_DIR/frontend.pid"

echo -e "${C_ACCENT}${BOLD}"
echo "╔═══════════════════════════════════════════════════════════════════════════╗"
echo "║                           HIREME STOP UTILITY                             ║"
echo "╚═══════════════════════════════════════════════════════════════════════════╝"
echo -e "${NC}"

STOPPED_ANY=0

stop_pid_tree() {
    local label=$1
    local pid=$2
    if [ -z "$pid" ] || ! kill -0 "$pid" 2>/dev/null; then
        return 1
    fi

    # Include child processes (e.g., pnpm -> next-server, uvicorn reloader -> worker)
    local children=""
    if command -v pgrep &>/dev/null; then
        children=$(pgrep -P "$pid" 2>/dev/null || true)
    fi
    local targets="$pid $children"

    log_info "Stopping $label (PID(s): $(echo "$targets" | xargs))..."
    for p in $targets; do
        kill -TERM "$p" 2>/dev/null || true
    done

    local waited=0
    while [ "$waited" -lt 25 ]; do
        local still_alive=""
        for p in $targets; do
            if kill -0 "$p" 2>/dev/null; then
                still_alive="$still_alive $p"
            fi
        done
        if [ -z "$still_alive" ]; then
            log_ok "$label stopped cleanly."
            return 0
        fi
        sleep 0.2
        waited=$((waited + 1))
    done

    log_warn "$label did not exit gracefully; sending SIGKILL..."
    for p in $targets; do
        kill -KILL "$p" 2>/dev/null || true
    done
    sleep 0.2
    log_ok "$label terminated."
    return 0
}

stop_port_if_busy() {
    local label=$1
    local port=$2
    local pids=""
    if command -v lsof &>/dev/null; then
        pids=$(lsof -ti :"$port" 2>/dev/null || true)
    elif command -v fuser &>/dev/null; then
        pids=$(fuser "$port/tcp" 2>/dev/null || true)
    fi
    [ -z "$pids" ] && return 1

    log_warn "Found $label listener(s) on port $port (PID(s): $(echo "$pids" | tr '\n' ' ' | xargs)). Sending SIGTERM..."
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
            log_ok "Port $port freed cleanly."
            return 0
        fi
        sleep 0.2
        waited=$((waited + 1))
    done

    log_warn "Port $port listener did not exit in time; sending SIGKILL..."
    echo "$pids" | xargs -r kill -KILL 2>/dev/null || true
    sleep 0.2
    log_ok "Port $port cleared."
    return 0
}

if [ -f "$FRONTEND_PID_FILE" ]; then
    FPID=$(cat "$FRONTEND_PID_FILE" 2>/dev/null || true)
    if stop_pid_tree "Frontend" "$FPID"; then
        STOPPED_ANY=1
    else
        log_msg "Tracked Frontend PID ($FPID) is not running."
    fi
    rm -f "$FRONTEND_PID_FILE"
fi

if [ -f "$BACKEND_PID_FILE" ]; then
    BPID=$(cat "$BACKEND_PID_FILE" 2>/dev/null || true)
    if stop_pid_tree "Backend" "$BPID"; then
        STOPPED_ANY=1
    else
        log_msg "Tracked Backend PID ($BPID) is not running."
    fi
    rm -f "$BACKEND_PID_FILE"
fi

if stop_port_if_busy "Frontend" 3000; then
    STOPPED_ANY=1
fi

if stop_port_if_busy "Backend" 8000; then
    STOPPED_ANY=1
fi

echo ""
if [ "$STOPPED_ANY" -eq 1 ]; then
    log_ok "HireMe services stopped. Database, .env, and session state are intact."
else
    log_info "No running HireMe services were found on ports 8000 or 3000."
fi
