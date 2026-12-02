# HireMe 🚀

> **Personalized Multi-Site Job Aggregator with Direct ATS Ingestion & Real-Time Match Scoring**

HireMe solves job-search fatigue and aggregator spam by crawling career portals directly at the source (Amazon, Google, Microsoft, Meta, Netflix, Uber, Rubrik). It normalizes listings into a unified schema, deduplicates cross-platform postings, and pairs candidates with high-confidence roles using client-side preference vectors and an ATS-grade resume analyzer.

---

[![Next.js](https://img.shields.io/badge/Next.js-16.3.8-black?style=flat-square&logo=next.js)](https://nextjs.org/)
[![React](https://img.shields.io/badge/React-19.2.8-blue?style=flat-square&logo=react)](https://react.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=flat-square&logo=fastapi)](https://fastapi.tiangolo.com/)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python)](https://python.org/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.0+-3178C6?style=flat-square&logo=typescript)](https://www.typescriptlang.org/)
[![Tailwind CSS](https://img.shields.io/badge/TailwindCSS-v4-38B2AC?style=flat-square&logo=tailwind-css)](https://tailwindcss.com/)
[![SQLite](https://img.shields.io/badge/SQLite-WAL%20Mode-003B57?style=flat-square&logo=sqlite)](https://www.sqlite.org/)

---

## 📸 Application Showcase

### 1. Curated Job Feed & Match Scoring
*Filter by verified direct-source roles, real-time match scores, company logos, salary floors, and remote preference.*
![HireMe Curated Feed](docs/screenshots/dashboard.png)

---

### 2. Live Scraper Monitor & Ingestion Telemetry
*Admin dashboard tracking multi-portal crawlers, TLS fingerprint latency, sync frequency, and real-time event logs.*
![Scraper Monitor](docs/screenshots/admin-monitor.png)

---

### 3. Resume & ATS Match Analyzer
*Upload PDF/DOCX resumes or paste text to extract technical skills and calculate match weights against live roles.*
![Resume Analyzer](docs/screenshots/resume-analyzer.png)

---

### 4. Interactive Candidate Onboarding
*Granular preferences setup for target roles, seniority, compensation minimums, and tech stack.*
![Onboarding Flow](docs/screenshots/onboarding.png)

---

## ⚡ Key Features

- **Direct ATS & Career Site Ingestion**: Bypasses aggregator spam by scraping primary company career portals with `curl_cffi` TLS fingerprint impersonation (`chrome120`).
- **Cross-Platform Deduplication**: Intelligent 48-hour fuzzy matching engine that deduplicates identical roles across multi-region postings.
- **Sub-100ms Query Performance**: SQLite in WAL (Write-Ahead Logging) mode with an indexed job store and in-memory TTL query caching.
- **Resume Skill Extraction & ATS Matching**: Server-side PDF parser (`pypdf`) paired with keyword and skill extraction to score postings based on candidate background.
- **Autonomous Scraper Daemon**: Background worker running 5-minute crawl cycles across registered company adapters.
- **HireMe Copilot (AI Career & Compensation Side-Assistant)**: Floating circular side-widget powered by NVIDIA NIM (`meta/llama-3.3-70b-instruct`) with SSE token streaming, stateless SQLite live-snapshot grounding (zero RAG overhead), active job & candidate context injection, and 3-layer guardrails with PII scrubbing and Redis-backed distributed rate limiting (with in-memory fallback).
- **AI Interview Simulator (Phases 1–7)**: Role- and resume-calibrated mock interviews across 8 modes (`full_mock`, `technical_screening`, `dsa`, `system_design`, `behavioral`, `hiring_manager`, `hr_screening`, `sales_case`), server-authoritative state machine with server-tracked progressive hints (`POST /hint`), isolated 6-language DSA sandbox (`bwrap`/`podman`/`docker`/`restricted`), 0–4 anchored rubric grading with deterministic overrides, coaching reports & non-mutating question replay, streaming WebSocket ASR/TTS speech gateway (`WS /live`) enforcing single-use `spt_` tokens and `mic_consent` with barge-in & Fernet-encrypted optional audio retention, compliant external company research adapters + LeetCode-only company/role question discovery (non-DSA rounds surface verified LeetCode `#` + links rather than asking fake DSA quizzes) + 2-minute progressive non-mutating prep, longitudinal skill analytics (`<20` cohort suppression with `INSUFFICIENT_SAMPLE_DISCLAIMER`), and an admin Human-AI calibration workbench (`/interviews/calibration`).
- **Modern Responsive UI**: Built with Next.js 16 (App Router), Tailwind CSS v4, Framer Motion, and Base UI components.

---

## 🏗️ Architecture Overview

```mermaid
flowchart TD
    subgraph Frontend ["Next.js 16 (React 19) — Port 3000"]
        UI["Curated Dashboard / Feed"]
        Pref["Candidate Preferences & Onboarding"]
        ResumeUI["ATS Resume Analyzer"]
        AdminUI["Scraper Pipeline Telemetry"]
        ChatUI["HireMe Copilot (ChatWidget)"]
    end

    subgraph Backend ["FastAPI — Port 8000"]
        API["FastAPI REST & SSE Endpoints"]
        Cache["In-Memory Query Cache"]
        DB[("SQLite DB — WAL Mode")]
        Worker["Background Worker Loop"]
        ResumeEngine["PyPDF Skill Extraction Engine"]
        ChatAgent["Chat Agent & 3-Layer Guardrails"]
    end

    subgraph AI ["External AI Inference"]
        NIM["NVIDIA NIM API (integrate.api.nvidia.com)"]
    end

    subgraph Pipeline ["Ingestion Pipeline (curl_cffi)"]
        Registry["Scraper Registry"]
        Amazon["Amazon Jobs Adapter"]
        Google["Google Careers Adapter"]
        Microsoft["Microsoft Careers Adapter"]
        Meta["Meta Careers Adapter"]
        Netflix["Netflix Careers Adapter"]
        Uber["Uber Careers Adapter"]
        Rubrik["Rubrik Careers Adapter"]
    end

    UI -->|REST / Cursor Pagination| API
    AdminUI -->|Telemetry / Trigger| API
    ResumeUI -->|Upload PDF / Text| API
    ChatUI -->|"SSE Stream (/api/v1/chat/stream)"| API
    API --> Cache
    API --> DB
    API --> ResumeEngine
    API --> ChatAgent
    ChatAgent -->|Live DB Snapshot| DB
    ChatAgent -->|HTTPS / SSE| NIM

    Worker -->|Every 5 mins| Registry
    Registry --> Amazon & Google & Microsoft & Meta & Netflix & Uber & Rubrik
    Registry -->|Deduplicate & Upsert| DB
```

Detailed technical design, architecture diagrams, rules, and tracking are documented in:
- [System Architecture](docs/ARCHITECTURE.md)
- [System Architecture Diagram (Mermaid)](docs/ARCHITECTURE_DIAGRAM.md)
- [PlantUML Architecture Diagram](docs/ARCHITECTURE.puml)
- [Engineering Rules & Conventions](docs/RULES.md)
- [Project Progress & Roadmap](docs/PROGRESS.md)
- [Archived Backend Requirements](docs/history/backend_requirements_v1.md)

---

## 📁 Repository Structure

```
HireMe/
├── README.md                       # Project overview & documentation
├── start.sh                        # Unified development starter script
│
├── backend/                        # FastAPI REST API & Ingestion Pipeline
│   ├── app/main.py                 # API router, CORS & endpoint definitions
│   ├── database.py                 # SQLite schema, indexing & deduplication
│   ├── worker.py                   # Periodic background scraper daemon
│   ├── filters.py                  # Cursor-based pagination & query filtering
│   ├── cache.py                    # In-memory query caching layer
│   ├── resume_analyzer.py          # PyPDF text extraction & skill analysis
│   ├── chat_agent.py               # NVIDIA NIM SSE/JSON client & live DB snapshot builder
│   ├── chat_prompts.py             # HireMe Copilot persona & epistemic truthfulness prompt
│   ├── chat_guardrails.py          # 3-layer guardrails, PII scrubber, <think> filter & rate limiter
│   ├── interview_api.py            # Account-scoped /api/v1/interviews REST, SSE & WS /live router
│   ├── interview_db.py             # 16 SQLite WAL interview tables (14 core + 2 calibration) & scoped deletion
│   ├── interview_store.py          # Dual-mode Redis / in-memory session store, tokens & SSE pub/sub
│   ├── interview_orchestrator.py   # Server-authoritative FSM, follow-up caps, hints & timers
│   ├── interview_context.py        # Confirmed-facts context builder & PII/EEO scrubber
│   ├── interview_prompts.py        # Versioned prompts, 4 personas & secret separation
│   ├── nvidia_adapter.py           # Multi-task NVIDIA NIM adapter, circuit breaker & audit log
│   ├── interview_speech.py         # Ephemeral 60s spt_ speech tokens, consent checks, WS barge-in & Fernet audio storage
│   ├── interview_research.py       # Brave/Employer/OAuth Reddit/LeetCode-only link adapters, scoring & purge
│   ├── interview_prep_worker.py    # 5-stage 2-min progressive prep & non-mutation checkpoint
│   ├── interview_calibration.py    # Human-AI MAE/Pearson calibration & longitudinal analytics (<20 cohort suppression)
│   ├── interview_fallbacks.py      # <100ms deterministic 8-mode interview plan generator
│   ├── interview_evaluator.py      # 0-4 rubric scorer, deterministic overrides & 2nd-pass validation
│   ├── interview_report.py         # Coaching report synthesizer, 7-day plan & replay deltas
│   ├── interview_dsa_catalog.py    # 26 HireMe-owned DSA problems across 11 patterns
│   ├── code_runner.py              # Hardened multi-language sandbox (bwrap/podman/docker/restricted)
│   ├── requirements.txt            # Python backend dependencies
│   ├── models/                     # NormalizedJob, User, Chat & Interview Pydantic models
│   ├── scrapers/                   # Modular company scrapers
│   │   ├── base.py                 # Base scraper interface & search filters
│   │   ├── amazon_scraper.py       # Amazon Jobs adapter
│   │   ├── google_scraper.py       # Google Careers adapter
│   │   ├── microsoft_scraper.py    # Microsoft Careers adapter
│   │   ├── meta_scraper.py         # Meta Careers adapter
│   │   ├── netflix_scraper.py      # Netflix Careers adapter
│   │   ├── uber_scraper.py         # Uber Careers adapter
│   │   └── rubrik_scraper.py       # Rubrik Careers adapter
│   ├── tests/                      # Automated pytest suite (scrapers, auth, chat & interview suite)
│   ├── media/
│   │   ├── logos/                  # Company SVG/PNG assets
│   │   └── interview_audio/        # Consent-gated Fernet-encrypted (.enc) audio storage
│   └── sites/                      # Monitored URLs (links.txt, new_links.txt)
│
├── frontend/                       # Next.js 16 Web Application
│   ├── src/
│   │   ├── app/                    # App Router pages (explore, admin, history, career, resumes, interviews, interviews/calibration)
│   │   ├── components/             # Reusable UI, dialogs, chat/ & interview/ workspace components
│   │   ├── context/                # Preferences, Auth & ChatContext
│   │   ├── lib/                    # API clients (api.ts, interviewApi.ts, interviewSpeech.ts, interviews.ts), logo & match scoring
│   │   └── types/                  # Strict TypeScript data contracts (job.ts, interview.ts)
│   ├── public/                     # Static assets & SVG icons
│   ├── package.json                # Frontend dependencies & scripts
│   └── tsconfig.json               # TypeScript configuration
│
├── docs/                           # Project Documentation & Assets
│   ├── RULES.md                    # Project engineering standards & doc conventions
│   ├── PROGRESS.md                 # Roadmap, phase progress & milestone tracking
│   ├── ARCHITECTURE.md             # In-depth architectural specification
│   ├── ARCHITECTURE_DIAGRAM.md     # Clean Mermaid system architecture diagrams
│   ├── ARCHITECTURE.puml           # PlantUML system architecture diagram
│   ├── screenshots/                # Application screenshots
│   └── history/                    # Historical notes & previous iteration files
│       ├── README.md               # Summary of archived documents
│       ├── backend_requirements_v1.md # Initial v1 frontend handoff spec
│       ├── scraper_onboarding_prompt.md # Reverse-engineering LLM prompt
│       └── scraper_pipeline_notes.md # Early developer notes & TODOs
│
├── .env.example                    # Environment variable template
├── .gitignore                      # Git ignore rules (Python, Node, DB, caches)
└── pnpm-workspace.yaml             # PNPM monorepo workspace configuration
```

---

## 🚀 Quickstart

### Prerequisites

- **Node.js**: `v20.x` or later (tested on Node v24)
- **pnpm**: `v9.x` or later
- **Python**: `3.10+` (tested on Python 3.12/3.14)

### One-Command Launch (Recommended)

Run the unified startup script from the root of the repository:

```bash
chmod +x start.sh
./start.sh
```

This script will automatically:
1. Create and activate a Python virtual environment (`.venv`)
2. Install Python dependencies from `backend/requirements.txt`
3. Install frontend dependencies via `pnpm`
4. Launch the FastAPI backend on `http://localhost:8000`
5. Launch the Next.js development server on `http://localhost:3000`

---

### Manual Setup

#### 1. Backend (FastAPI)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Start the API server with live reloading
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

#### 2. Frontend (Next.js)

```bash
cd frontend
pnpm install

# Start the development server
pnpm dev
```

Visit `http://localhost:3000` in your browser.

---

## 📡 API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | System health, indexed job count, cache hit rate & worker state |
| `GET` | `/api/v1/jobs` | Paginated and filtered job feed (supports query, seniority, roles, salary) |
| `GET` | `/api/v1/jobs/{id}` | Detailed job posting information |
| `POST` | `/api/v1/resume/parse` | Parse uploaded resume (PDF/TXT) and extract technical skills |
| `GET` | `/api/admin/scraper/status` | Crawler telemetry, active portals, and scraping log stream |
| `POST` | `/api/admin/scraper/trigger` | Manually trigger a scrape cycle across all registered portals |
| `POST` | `/api/admin/scraper/add-link` | Queue a new career site URL for onboarding |
| `GET` | `/api/v1/chat/status` | HireMe Copilot readiness, configuration status & active NIM model |
| `POST` | `/api/v1/chat/stream` | Stream HireMe Copilot SSE responses with context & 3-layer guardrails |
| `POST` | `/api/v1/chat` | Synchronous JSON fallback for HireMe Copilot career & salary queries |
| `POST` | `/api/v1/interviews` | Create an account-owned AI mock interview session with consent & fallback plan |
| `GET` | `/api/v1/interviews/history` | List authenticated user's interview sessions, readiness bands & strong/weak areas |
| `GET` | `/api/v1/interviews/{session_id}` | Fetch sanitized session status, active section/question, turns & timing |
| `POST` | `/api/v1/interviews/{session_id}/start` | Transition interview from `created`/`ready` to the opening section |
| `POST` | `/api/v1/interviews/{session_id}/pause` | Pause active session and halt active timer accumulation |
| `POST` | `/api/v1/interviews/{session_id}/resume` | Resume a paused session back to its prior section state |
| `POST` | `/api/v1/interviews/{session_id}/end` | End interview early or finalize evaluation and coaching report |
| `GET` | `/api/v1/interviews/{session_id}/events` | SSE stream (`prep.progress`, `prep.ready`, `turn.updated`, `eval.completed`) |
| `POST` | `/api/v1/interviews/{session_id}/answers` | Submit candidate answer, request hints (`1-3`), or handle low-confidence audio |
| `POST` | `/api/v1/interviews/{session_id}/clarify` | Request scoped clarification on the active question |
| `POST` | `/api/v1/interviews/{session_id}/hint` | Reveal next progressive hint level (`1 -> 2 -> 3`) |
| `POST` | `/api/v1/interviews/{session_id}/code-runs` | Execute code against visible/custom tests in isolated sandbox without locking |
| `POST` | `/api/v1/interviews/{session_id}/submissions` | Lock code submission, execute hidden tests, score deterministically & advance |
| `GET` | `/api/v1/interviews/{session_id}/report` | Retrieve 0–4 anchored coaching report, 7-day plan & post-interview LeetCode links |
| `POST` | `/api/v1/interviews/{session_id}/turns/{turn_id}/replay` | Re-evaluate a revised answer non-mutatingly and compute Attempt 1 vs 2 delta |
| `POST` | `/api/v1/interviews/{session_id}/speech-token` | Mint 60s single-use ephemeral speech token (`mic_consent=True` required) |
| `WS` | `/api/v1/interviews/{session_id}/live` | Bidirectional ASR/TTS WebSocket (`barge_in`, `<0.55` clarification, `speech.fallback`) |
| `GET`/`PATCH` | `/api/v1/interviews/{session_id}/consent` | Inspect or update mic/recording consent; revocation immediately deletes audio blobs |
| `POST`/`GET` | `/api/v1/interviews/{session_id}/audio` | Upload (`POST`) or decrypt-stream (`GET .../audio/{asset_id}`) Fernet-encrypted audio |
| `GET`/`POST` | `/api/v1/interviews/{session_id}/sources` | List normalized external research sources or remove & scrub (`.../sources/{source_id}/remove`) |
| `GET`/`POST` | `/api/v1/interviews/analytics` | Account longitudinal skill trajectories & cohort opt-out (`POST .../analytics/opt-out`) |
| `GET`/`POST` | `/api/v1/interviews/calibration` | Admin-only calibration dashboard (`GET`) & 0–4 human review (`POST .../turns/{turn_id}/human-review`) |
| `DELETE` | `/api/v1/interviews/{session_id}` | Scoped deletion (`?scope=all|audio|transcripts`) across session resources |

Interactive Swagger documentation is available at `http://localhost:8000/docs`.

---

## 🎯 AI Interview Simulator (Phases 1–7)

The AI Interview Simulator runs end-to-end inside HireMe with strict account isolation, instant deterministic offline fallbacks (`<100ms`), PII/EEO redaction, verified multi-language DSA execution, live WebSocket speech with encrypted audio privacy, compliant external research, progressive 2-minute prep, and calibration telemetry.

### Setup & User Flow
1. **Launch Setup**: Visit `/interviews/new` directly, from the **Interviews** hub (`/interviews`), from any job detail pane (`/jobs/[id]`), or from an application row in `/history`.
2. **Calibrate Session**: Choose a target job (or custom role/company), optional reviewed resume version, duration (`15`, `30`, `45`, or `60` minutes), difficulty (`realistic`, `easy`, `stretch`), input mode (`text`, `voice`, `mixed`), programming language, interviewer persona (`supportive`, `neutral`, `concise_senior`, `pressure`), and explicit mic/recording/retention consent.
3. **Live Interview Room (`/interviews/[id]`)**: Progresses through the 2-minute non-blocking background prep window (`PrepWindowPanel` streaming 5 stages without mutating already-asked questions), structured conversational turns with a server-enforced `<=2` follow-up cap, server-tracked monotonic progressive hints via `POST /api/v1/interviews/{session_id}/hint` (Levels `1 -> 2 -> 3`), optional live WebSocket ASR/TTS (`WS /live`) enforcing single-use `spt_` tokens and `mic_consent` with immediate `barge_in` and safe `speech_fallback`, and an integrated coding workspace (`InterviewCodingWorkspace`) backed by 26 HireMe-owned DSA problems (`backend/interview_dsa_catalog.py`).
4. **Coaching Report, Sources & Question Replay (`/interviews/[id]/report`)**: Produces 0–4 anchored rubric scores, readiness bands (`Needs foundations`, `Developing`, `Interview-capable`, `Strong for expected level` — never hiring probabilities), deterministic test overrides when code tests fail, a 7-day practice plan, LeetCode-only company/role question discovery (non-DSA rounds surface verified LeetCode `#` numbers and links rather than asking fake DSA quizzes), normalized external source attribution with one-click removal/scrubbing, scoped deletion (`audio` / `transcripts` / `all`), and non-mutating Question Replay deltas.
5. **Longitudinal Analytics & Admin Calibration (`/interviews` & `/interviews/calibration`)**: Tracks account-scoped skill trajectories and cohort opt-out on `/interviews` (suppressing comparative cohort statistics when sample size `< 20` via `SAMPLE_SIZE_THRESHOLD = 20` and `INSUFFICIENT_SAMPLE_DISCLAIMER`), while `/interviews/calibration` provides admins with 0–4 human review scoring, MAE/Pearson drift metrics, and version breakdowns.
6. **Production Docker Compose (`docker-compose.yml`)**: Runs FastAPI (with `python`, `nodejs`, `golang`, `default-jdk-headless`, `g++`, and `bubblewrap` installed for all 6 sandbox languages), Next.js (`NEXT_PUBLIC_BACKEND_URL` passed as a build arg), and Redis 7 (backing distributed Copilot rate limiting and live interview store), persisting SQLite (`backend_data:/app/data`), Fernet-encrypted interview audio (`interview_audio_data:/app/media/interview_audio`), and Redis (`redis_data:/data`).

### Supported Interview Modes
| Mode | Identifier | Focus |
|---|---|---|
| Full Mock Interview | `full_mock` | End-to-end loop: intro, resume walkthrough, behavioral, technical, coding/case, candidate Q&A |
| Technical Screening | `technical_screening` | Concise intro, technical depth, problem solving, and Q&A |
| DSA Round | `dsa` | Algorithms & data structures using the 26-problem catalog and isolated code runner |
| System Design | `system_design` | Capacity assumptions, APIs/data models, scalability, reliability, and trade-offs |
| Behavioral | `behavioral` | STAR-method ownership, conflict resolution, measurable outcomes, and reflection |
| Hiring Manager | `hiring_manager` | Past scope, architectural judgment, cross-functional impact, and execution |
| HR Screening | `hr_screening` | Background, role alignment, communication, and logistics |
| Sales / Case Interview | `sales_case` | Non-technical discovery, stakeholder pitch, product sense, and structured case framing |

### Isolated DSA Code Sandbox Configuration (`CODE_RUNNER_BACKEND`)
`backend/code_runner.py` supports 6 languages (`python`, `javascript`, `typescript`, `go`, `java`, `cpp`) with a `3.0s` execution timeout (`45.0s` compile timeout), `256 MB` memory cap, and `64 KB` output truncation:
- `CODE_RUNNER_BACKEND=auto` *(default)*: Auto-detects the strongest available sandbox in priority order: `bwrap` -> `podman` -> `docker` -> `restricted`.
- `bwrap`: Uses Linux `bubblewrap` (`--unshare-net`, `--unshare-pid`, `--die-with-parent`, read-only OS binds, `--tmpfs /tmp`, `--clearenv`) + `RLIMIT_*` caps.
- `podman` / `docker`: Runs ephemeral containers with `--network=none`, `--memory=256m`, `--cpus=1`, `--pids-limit=64`, and `--read-only`.
- `restricted`: Runs in an isolated temporary directory with a minimal sanitized environment and `RLIMIT_*` caps when namespace/container tools are unavailable.

### Verification Commands
Run the AI Interview backend unit, sandbox, benchmark, and API integration suites (works offline without an NVIDIA API key using deterministic fallbacks):

```bash
# Run the full AI Interview test suite
.venv/bin/pytest backend/tests/test_interview_*.py -v

# Run targeted suites
.venv/bin/pytest backend/tests/test_interview_db.py backend/tests/test_interview_orchestrator.py -v
.venv/bin/pytest backend/tests/test_interview_code_runner.py -v
.venv/bin/pytest backend/tests/test_interview_evaluator.py backend/tests/test_interview_evaluation_report.py -v
.venv/bin/pytest backend/tests/test_interview_benchmark.py backend/tests/test_interview_api.py -v
.venv/bin/pytest backend/tests/test_interview_speech.py backend/tests/test_interview_research.py backend/tests/test_interview_calibration.py -v
.venv/bin/pytest backend/tests/test_interview_phases_4_to_7.py -v
```

---

## 🔒 Environment Configuration

Copy the example configuration file:

```bash
cp .env.example .env
```

| Variable | Default | Purpose |
|---|---|---|
| `NEXT_PUBLIC_BACKEND_URL` | `http://localhost:8000` | Target FastAPI backend URL for client requests |
| `NVIDIA_API_KEY` | *(empty)* | NVIDIA NIM API key (`nvapi-...`) enabling HireMe Copilot (also fallback for interview adapter) |
| `NVIDIA_BASE_URL` | `https://integrate.api.nvidia.com/v1` | OpenAI-compatible NVIDIA NIM inference base URL |
| `NVIDIA_MODEL` | `meta/llama-3.3-70b-instruct` | Default LLM identifier used by HireMe Copilot |
| `NVIDIA_MAX_TOKENS` | `1024` | Maximum completion tokens per Copilot response |
| `NVIDIA_TEMPERATURE` | `0.35` | Sampling temperature tuned for factual career & compensation guidance |
| `NVIDIA_LLM_API_KEY` | *(empty)* | Dedicated NVIDIA NIM API key for AI Interview tasks (falls back to `NVIDIA_API_KEY`) |
| `NVIDIA_LLM_BASE_URL` | `https://integrate.api.nvidia.com/v1` | Base URL for AI Interview NIM endpoints (falls back to `NVIDIA_BASE_URL`) |
| `NVIDIA_INTERVIEW_MODEL` | `meta/llama-3.3-70b-instruct` | NIM model used for competency extraction, planning & interviewer turns |
| `NVIDIA_EVALUATION_MODEL` | `meta/llama-3.3-70b-instruct` | NIM model used for 0–4 scoring, second-pass arbitration & coaching reports |
| `NVIDIA_EMBEDDING_MODEL` | `nvidia/nv-embedqa-e5-v5` | Configured embedding model identifier registered in `ModelCapabilities` |
| `NVIDIA_RERANK_MODEL` | `nvidia/nv-rerankqa-mistral-4b-v3` | Configured rerank model identifier registered in `ModelCapabilities` |
| `NVIDIA_ASR_BASE_URL` | *(empty)* | Optional NVIDIA streaming ASR gateway base URL (`interview_speech.py`) |
| `NVIDIA_TTS_BASE_URL` | *(empty)* | Optional NVIDIA TTS synthesis base URL (`interview_speech.py`) |
| `NVIDIA_SPEECH_API_KEY` | *(empty)* | Dedicated NVIDIA speech API key (falls back to `NVIDIA_LLM_API_KEY` / `NVIDIA_API_KEY`) |
| `INTERVIEW_ENCRYPTION_KEY` | *(empty)* | Dedicated Fernet key for consent-gated audio encryption (never reuses `JWT_SECRET`) |
| `BRAVE_SEARCH_API_KEY` | *(empty)* | Brave Web Search API key for company interview research & link discovery |
| `REDDIT_CLIENT_ID` | *(empty)* | Reddit OAuth client ID enabling licensed `LicensedRedditAdapter` |
| `REDDIT_CLIENT_SECRET` | *(empty)* | Reddit OAuth client secret for `LicensedRedditAdapter` |
| `REDDIT_USER_AGENT` | *(empty)* | Descriptive Reddit API User-Agent required for OAuth client-credentials calls |
| `REDDIT_ALLOW_LLM_PROSE` | `false` | When `false`, withholds raw Reddit prose from LLM pattern extraction |
| `CODE_RUNNER_BACKEND` | `auto` | Sandbox isolation backend (`auto`, `bwrap`, `podman`, `docker`, or `restricted`) |
| `INTERVIEW_MAX_SESSION_TOKEN_BUDGET` | `120000` | Per-session NVIDIA NIM token ceiling before routing to deterministic fallbacks |
| `INTERVIEW_SESSION_TTL_SECS` | `7200` | Live interview session TTL in Redis / in-memory store (`2 hours`) |
| `REDIS_URL` | *(empty)* | Optional Redis URL for distributed caching, session locks & SSE pub/sub |

---

## 🛡️ License

This project is licensed under the [MIT License](LICENSE).
