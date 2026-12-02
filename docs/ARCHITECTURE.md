# HireMe — System Architecture

> **Version:** 2.1.0 · **Status:** Active Development (AI Interview Module Phases 1–7 Implemented) · **Last Updated:** 2026-12-02  
> **Clean Diagram Reference:** See [ARCHITECTURE_DIAGRAM.md](ARCHITECTURE_DIAGRAM.md) for full Mermaid sequence, state-machine & entity diagrams.

---

## Overview

HireMe is a job aggregator with direct employer adapters and curated ATS boards. It normalizes listings into a unified model, merges observations using stable job identifiers, stores them in SQLite (WAL mode), and serves a Next.js frontend. Candidate features include eligibility evidence, reviewed resume versions, saved searches, research answers, application history, **HireMe Copilot** (a stateless, guardrail-protected AI career & compensation side-assistant powered by NVIDIA NIM), and the **AI Interview Simulator (Phases 1–7)** — a stateful, server-authoritative mock interview engine with a multi-language code sandbox, 0–4 anchored rubric evaluation, coaching reports with question replay, WebSocket ASR/TTS speech with Fernet-encrypted audio storage, compliant company research, 2-minute progressive prep, and Human-AI calibration & longitudinal analytics. Scraper coverage and employer identity require live verification; a configured board is not proof of a healthy source.

```
                ┌──────────────────────────────────────────────────────────────┐
                │                       Next.js Frontend                       │
                │ Explore · Applications · Resumes · Alerts · Career · Admin   │
                │ Interviews (/interviews, /new, /[id], /[id]/report) · Copilot│
                └──────────────────────────────┬───────────────────────────────┘
                                               │ HTTP REST & SSE (localhost:8000)
                ┌──────────────────────────────▼───────────────────────────────┐
                │                       FastAPI Backend                        │
                │  /api/v1/jobs             /api/v1/user/*      /api/health    │
                │  /api/v1/career/*         /api/v1/resumes/*   /api/v1/alerts │
                │  /api/v1/interviews/*     /api/v1/chat/*      /api/v1/admin/*│
                └───┬──────────────────┬──────────────────┬──────────────────┬─┘
                    │                  │                  │                  │
      ┌─────────────▼────┐ ┌───────────▼──────────┐ ┌─────▼─────────┐ ┌──────▼───────────────────┐
      │ Dual Cache/Store │ │ SQLite Database(WAL) │ │ Code Sandbox  │ │ AI Subsystems (NIM)      │
      │ cache.py (TTL)   │ │ Jobs, Apps, Career   │ │ code_runner.py│ │ • HireMe Copilot         │
      │ interview_store  │ │ + 16 Interview Tables│ │ bwrap/podman/ │ │ • Interview Adapter      │
      │ (Redis/In-Memory)│ │ (interview_db.py)    │ │ docker/restr. │ │   (nvidia_adapter.py)    │
      └──────────────────┘ └───────────▲──────────┘ └───────────────┘ └──────┬───────────────────┘
                                       │ upsert / dedup                      │ HTTPS / SSE
                            ┌──────────┴───────────┐              ┌──────────▼───────────────────┐
                            │  Background Worker   │              │      NVIDIA NIM API          │
                            │  (periodic_worker)   │              │  (integrate.api.nvidia.com)  │
                            └──────────┬───────────┘              └──────────────────────────────┘
                                       │ periodic crawl
                        ┌──────────────▼──────────────┐
                        │       Scraper Registry      │
                        │    (scrapers/__init__.py)   │
                        └──┬──────┬──────┬──────┬─────┘
                           │      │      │      │
      ┌────────────────────▼┐ ┌───▼──────▼─┐ ┌──▼───────────────────┐
      │ Amazon Jobs Scraper │ │ Google/Meta│ │ Netflix, Uber, Rubrik│
      │  (curl_cffi chrome) │ │  Microsoft │ │ Ashby/GH/Lever/WD    │
      └─────────────────────┘ └────────────┘ └──────────────────────┘
```

---

## Directory Structure

```
HireMe/
├── .env.example                    # Full environment variable template (auth, NIM, sandbox, speech, Reddit)
├── README.md                       # Repository overview and setup guide
├── start.sh                        # Unified dev starter script
│
├── frontend/                       # Next.js 16 App Router (React 19)
│   ├── Dockerfile                  # Production multi-stage frontend container (NEXT_PUBLIC_BACKEND_URL build arg)
│   └── src/
│       ├── app/
│       │   ├── page.tsx            # Landing page
│       │   ├── explore/page.tsx    # Canonical job feed, company filter & search
│       │   ├── dashboard/page.tsx  # Query-preserving redirect to /explore
│       │   ├── admin/page.tsx      # Scraper telemetry & crawler control
│       │   ├── history/page.tsx    # Application tracking, evidence & mock interview launch
│       │   ├── research/page.tsx   # Job-scoped & general company/salary research UI
│       │   ├── resumes/page.tsx    # Reviewed resume versions, analyzer & PDF/DOCX export
│       │   ├── alerts/page.tsx     # Saved search criteria & verified alert channels
│       │   ├── interviews/
│       │   │   ├── page.tsx        # AI Interview Hub, history & longitudinal analytics
│       │   │   ├── new/page.tsx    # Interview setup wizard (role, mode, persona, consent)
│       │   │   ├── calibration/page.tsx # Admin Human-AI calibration & drift workbench
│       │   │   └── [id]/
│       │   │       ├── page.tsx    # Live interview room, dialogue, hints & DSA IDE
│       │   │       └── report/page.tsx # 0–4 coaching report, 7-day plan & question replay
│       │   ├── profile/page.tsx    # Profile details, confirmed career facts, links, resume upload
│       │   ├── onboarding/page.tsx # Candidate preference survey
│       │   ├── saved/page.tsx      # Redirects to /saved-roles
│       │   ├── saved-roles/page.tsx# Bookmarked jobs
│       │   └── jobs/[id]/page.tsx  # Dedicated job view & mock interview launch
│       ├── components/             # Reusable UI, auth, dashboard, layout, explore & interview components
│       │   ├── auth/LoginModal.tsx # Sign-in & registration modal
│       │   ├── chat/
│       │   │   ├── ChatWidget.tsx  # Floating circular Copilot button & drawer UI
│       │   │   └── ChatMarkdown.tsx# XSS-safe streaming Markdown renderer
│       │   ├── explore/
│       │   │   └── jobNavigation.test.mjs # Frontend navigation & return-URL unit tests
│       │   ├── interview/
│       │   │   ├── PrepWindowPanel.tsx           # 2-min prep window & SSE log panel
│       │   │   └── InterviewCodingWorkspace.tsx  # Multi-language DSA editor & test runner
│       │   └── resumes/
│       │       └── ResumeAnalyzerChat.tsx        # Interactive resume analyzer & tailoring assistant
│       ├── context/                # PreferencesContext & ChatContext
│       │   └── ChatContext.tsx     # Global Copilot state, SSE stream & active job context
│       ├── lib/                    # alerts.ts, api.ts, auth.ts, auth.test.mjs, career.ts, companyLogo.ts, currency.ts, deduplication.ts, experience.ts, interviewApi.ts, interviewSpeech.ts, interviews.ts, matchScore.ts, research.ts, resumes.ts, skills.ts, utils.ts
│       └── types/                  # job.ts, interview.ts (strict TypeScript contracts)
│
├── backend/                        # FastAPI REST API & Ingestion Engine
│   ├── app/main.py                 # API router mounts (career, history, interview, research, resume_preparation, resume_studio, saved_searches) & /logos static mount
│   ├── auth.py                     # JWT token issuance, bcrypt hashing & auth dependencies
│   ├── scripts/bootstrap_admin.py  # Explicit CLI admin bootstrap (HIREME_BOOTSTRAP_ADMIN_*)
│   ├── database.py                 # SQLite WAL schema, indexing & dedup
│   ├── applications.py             # Account-scoped application tracking helpers
│   ├── career.py                   # Account-owned confirmed career facts store
│   ├── career_api.py               # /api/v1/career/* router
│   ├── history_api.py              # /api/v1/history/* observed listing history router
│   ├── job_history.py              # Job observation & history event persistence
│   ├── job_categorizer.py          # Deterministic role/domain categorization
│   ├── skill_extractor.py          # Normalized skill extraction from job descriptions
│   ├── scripts/enrich_db_skills.py # Backfill skill extraction script
│   ├── matching_engine.py          # Candidate-to-job match score computation
│   ├── source_registry.py          # Curated source board registry & crawl intervals
│   ├── logo_pipeline.py            # ATS & brand logo fetcher/cacher (/logos)
│   ├── worker.py                   # Background scraper daemon, verifier, logo sync & retention purge
│   ├── filters.py                  # Cursor-based pagination & query filtering
│   ├── cache.py                    # Dual-mode query cache (Redis & In-Memory TTL)
│   ├── notifications.py            # Verified email/Telegram alert dispatcher & delivery log
│   ├── research.py                 # Brave search & optional AI evidence organizer
│   ├── research_api.py             # /api/v1/research/* router & daily quotas
│   ├── resume_analyzer.py          # PyPDF extraction & skill analysis
│   ├── resume_preparation.py       # Account-owned resume versions & PDF/DOCX export
│   ├── resume_preparation_api.py   # /api/v1/resumes/prepare* router
│   ├── resume_studio_api.py        # /api/v1/resumes/studio* router
│   ├── saved_searches.py           # Saved search criteria & verified alert destinations
│   ├── chat_agent.py               # NVIDIA NIM SSE & JSON client + live DB snapshot builder
│   ├── chat_prompts.py             # HireMe Copilot persona & epistemic truthfulness prompt
│   ├── chat_guardrails.py          # 3-layer input/output guardrails, PII scrubber, <think> filter, rate limiter
│   ├── interview_api.py            # Account-scoped /api/v1/interviews REST, SSE & WS /live router
│   ├── interview_db.py             # 14 core SQLite WAL interview tables, CRUD & scoped deletion
│   ├── interview_store.py          # Dual-mode Redis / thread-safe in-memory session store & SSE pub/sub
│   ├── interview_orchestrator.py   # Server-authoritative finite state machine & turn/hint/timer rules
│   ├── interview_context.py        # Confirmed-facts context builder & PII/EEO redaction engine
│   ├── interview_prompts.py        # Versioned prompts, 4 personas & evaluator answer-key stripping
│   ├── nvidia_adapter.py           # Multi-task NVIDIA NIM adapter, circuit breaker, token budget & audit log
│   ├── interview_speech.py         # Ephemeral 60s speech tokens, WS barge-in & Fernet audio storage
│   ├── interview_research.py       # Brave/Employer/OAuth Reddit/Link adapters, credibility scoring & purge
│   ├── interview_prep_worker.py    # 5-stage 2-min progressive prep & non-mutation checkpoint
│   ├── interview_calibration.py    # 2 calibration/analytics tables, Human-AI MAE/Pearson & cohort analytics
│   ├── interview_fallbacks.py      # <100ms deterministic fallback plans across all 8 interview modes
│   ├── interview_evaluator.py      # 0–4 anchored rubric scorer, deterministic overrides & 2nd-pass audit
│   ├── interview_report.py         # Coaching report synthesizer, 7-day plan & question replay deltas
│   ├── interview_dsa_catalog.py    # 26 HireMe-owned DSA problems across 11 patterns + embeddings
│   ├── code_runner.py              # Isolated multi-language sandbox (bwrap/podman/docker/restricted)
│   ├── requirements.txt            # Python dependencies
│   ├── .dockerignore               # Excludes local DBs, caches, tests, .env & encrypted audio from image
│   ├── models/
│   │   ├── job.py                  # NormalizedJob dataclass
│   │   ├── user.py                 # User, Token, and Webhook Pydantic models
│   │   ├── chat.py                 # ChatMessage, ChatRequest, ChatResponse & context models
│   │   └── interview.py            # Strict Pydantic v2 (extra="forbid") schemas & FSM enums
│   ├── scrapers/                   # Modular company scrapers (BaseScraper)
│   │   ├── base.py                 # Abstract base class & search filters
│   │   ├── amazon_scraper.py       # Amazon Jobs adapter (WAF/CSRF)
│   │   ├── google_scraper.py       # Google Careers adapter
│   │   ├── microsoft_scraper.py    # Microsoft Careers adapter
│   │   ├── meta_scraper.py         # Meta Careers adapter
│   │   ├── netflix_scraper.py      # Netflix Careers adapter
│   │   ├── uber_scraper.py         # Uber Careers adapter
│   │   ├── rubrik_scraper.py       # Rubrik Careers adapter
│   │   ├── ashby_scraper.py        # Ashby published postings adapter
│   │   ├── greenhouse_scraper.py   # Generic Greenhouse ATS board adapter
│   │   ├── lever_scraper.py        # Generic Lever ATS board adapter
│   │   └── workday_scraper.py      # Generic Workday Jobs adapter
│   ├── tests/                      # Automated pytest suite (37 test modules + conftest.py)
│   │   ├── conftest.py             # Shared test isolation & DB fixtures
│   │   ├── test_account_endpoints.py, test_auth.py, test_platform_security.py, test_profile_defaults.py, test_saved_jobs.py
│   │   ├── test_ashby.py, test_scrapers.py, test_source_registry.py, test_verifier.py, test_worker_outcomes.py
│   │   ├── test_career.py, test_job_categorizer.py, test_job_history.py, test_logo_pipeline_and_studio.py
│   │   ├── test_filters.py, test_filters_and_queries.py, test_foundational_repairs.py, test_models_and_database.py
│   │   ├── test_notifications.py, test_research.py, test_resume_analysis.py, test_resume_endpoints.py, test_resume_preparation.py, test_resume_versions.py
│   │   ├── test_chat_agent.py      # Unit & adversarial security tests for Copilot & guardrails
│   │   ├── test_evaluation_benchmark.py       # Core evaluation benchmark tests
│   │   ├── test_interview_api.py   # End-to-end /api/v1/interviews API & isolation tests
│   │   ├── test_interview_benchmark.py        # Fairness, prompt-injection & override benchmarks
│   │   ├── test_interview_calibration.py      # Human-AI calibration, drift & <20 cohort tests
│   │   ├── test_interview_code_runner.py      # 26-problem catalog & multi-lang sandbox tests
│   │   ├── test_interview_db.py               # Core 14-table SQLite WAL schema & scoped deletion tests
│   │   ├── test_interview_evaluation_report.py# 0–4 evaluator, report & replay delta tests
│   │   ├── test_interview_evaluator.py        # Overrides, masking & 2nd-pass validation tests
│   │   ├── test_interview_module.py           # Store, fallbacks & orchestrator tests
│   │   ├── test_interview_orchestrator.py     # FSM transition, capping, hint & timer tests
│   │   ├── test_interview_phases_4_to_7.py    # Integrated Phases 4–7 security & WS/prep/calibration tests
│   │   ├── test_interview_research.py         # External research adapters, scoring & takedown tests
│   │   └── test_interview_speech.py           # Ephemeral tokens, WS barge-in & Fernet audio tests
│   ├── Dockerfile                  # Production multi-stage backend container (6 sandbox toolchains + bwrap)
│   ├── media/
│   │   ├── logos/                  # Brand logo assets served via /logos
│   │   └── interview_audio/        # Consent-gated Fernet-encrypted (.enc) audio storage
│   └── sites/
│       ├── curated_boards.json     # Curated ATS board seed definitions
│       ├── links.txt               # Active tracked career URLs
│       └── new_links.txt           # Pending URL queue
│
├── docker-compose.yml              # FastAPI, Next.js, persisted SQLite & interview audio, Redis 7
│
└── docs/                           # Documentation, diagrams & visual assets
    ├── RULES.md                    # Project engineering rules and doc standards
    ├── PROGRESS.md                 # Roadmap, phase tracking & milestones
    ├── ARCHITECTURE.md             # In-depth architectural specification
    ├── ARCHITECTURE_DIAGRAM.md     # Clean Mermaid system architecture diagrams
    ├── ARCHITECTURE.puml           # PlantUML system architecture diagram
    ├── IMPLEMENTATION_STATUS.md    # Delivery gates & verification matrix
    ├── UI_REDESIGN.md              # Frontend shell & redesign verification notes
    ├── screenshots/                # Application UI screenshots
    └── history/                    # Historical notes & previous iteration files
        ├── README.md               # Overview of archived assets
        ├── backend_requirements_v1.md # Initial v1 frontend handoff spec
        ├── scraper_onboarding_prompt.md # Reverse-engineering LLM prompt
        └── scraper_pipeline_notes.md # Early scraper notes & TODOs
```

---

## Core Data Flow

### 1. Link Management Flow

```
new_links.txt                         links.txt
─────────────                         ─────────
User adds URL  ──► Reverse Engineer ──► URL moved here
                   (docs/history/)
                   ↓
                   Scraper adapter written
                   (scrapers/<site>_scraper.py)
                   ↓
                   Registered in REGISTRY dict
                   (scrapers/__init__.py)
                   ↓
                   Worker auto-picks it up next cycle
```

### 2. Periodic Scrape Flow (`SCRAPE_INTERVAL_SECONDS`, default 6 hours)

```
periodic_worker()
  ↓
due boards from source_registry (fallback: links.txt)
  ↓
for each board:
  get_scraper_for_url()  → looks up REGISTRY by hostname
    ↓
  scraper.scrape_jobs(SearchFilters(max_pages=SCRAPE_MAX_PAGES))
    ↓ (runs in thread pool, non-blocking curl_cffi)
  list[NormalizedJob]
    ↓
  upsert_jobs()          → deduplication (48h window, stable job key)
    ↓
  purge_expired_interview_assets_and_evidence()
    ↓
  cache.invalidate_all()
```

### 3. Application Tracking Flow

```
User applies on external ATS portal
  ↓
Frontend prompts "Did you submit an application?" for the same signed-in account (AppliedConfirmModal)
  ↓
POST /api/v1/user/applications
  ↓
Recorded in job_applications SQLite table (status: 'applied')
  ↓
Available at /history with filterable statuses (applied, interviewing, rejected, offered)
```

### 4. Deduplication Strategy

| Step | Detail |
|------|--------|
| **Key** | `normalize(company_name) + ":" + normalize(title)` |
| **Time window** | 48 hours |
| **On duplicate** | Merge `sources[]` arrays (keeps all origin URLs) |
| **Canonical URL** | Direct ATS link preferred over aggregator |
| **TTL** | 5 days rolling expiry |

### 5. HireMe Copilot — API-Based Career & Compensation Agent (No RAG)

HireMe Copilot provides real-time career coaching, compensation benchmarking, resume/ATS gap analysis, and role comparison through a lightweight stateless context-injection pipeline rather than a vector database or RAG retrieval stack.

```
ChatWidget.tsx + ChatContext.tsx
  ↓  Assembles client payload:
  │  • messages[] (bounded conversation window)
  │  • active_job_context (currently inspected role metadata, salary, skills)
  │  • candidate_context (target roles, seniority, resume skills, preferences)
  ↓
POST /api/v1/chat/stream (SSE)  or  POST /api/v1/chat (JSON)
  ↓
Layer 1 Guardrails (chat_guardrails.py)
  │  • Sliding-window IP rate limiter
  │  • Prompt-injection / jailbreak & off-topic / harmful intent filter
  │  • Outbound PII scrubber (redacts emails, phone numbers, SSNs before LLM call)
  ↓
Deterministic Live Grounding (chat_agent.py + chat_prompts.py)
  │  • Queries SQLite for hireme_live_snapshot (active job counts, company breakdown,
  │    indexed salary bands, and top matching openings)
  │  • Layer 2 System Prompt enforces HireMe Copilot persona & epistemic truthfulness
  │    (strictly distinguishes live HireMe DB facts from general market estimates)
  ↓
NVIDIA NIM Inference API (https://integrate.api.nvidia.com/v1)
  │  • Model: meta/llama-3.3-70b-instruct (configurable via NVIDIA_MODEL)
  │  • Streams OpenAI-compatible SSE chunks back to FastAPI
  ↓
Layer 3 Output Guardrails + UI Rendering
     • Strips internal <think>...</think> reasoning blocks & system-prompt leaks
     • Renders tokens progressively via XSS-safe ChatMarkdown.tsx
```

| Layer | Module | Responsibilities |
|-------|--------|------------------|
| **Stateless Context** | `ChatContext.tsx` · `chat_agent.py` | Combines `active_job_context`, `candidate_context`, and deterministic SQLite `hireme_live_snapshot` per turn with zero server-side session storage |
| **NVIDIA NIM Engine** | `chat_agent.py` · `models/chat.py` | Serves `GET /api/v1/chat/status`, `POST /api/v1/chat/stream` (SSE), and `POST /api/v1/chat` (JSON); degrades gracefully to standby mode when `NVIDIA_API_KEY` is unset |
| **Layer 1 (Input)** | `chat_guardrails.py` | Per-IP sliding-window rate limiter, payload size bounds, prompt-injection & off-topic blocking, and regex PII scrubbing prior to external API transit |
| **Layer 2 (Prompt)** | `chat_prompts.py` | Enforces career/compensation scope, structured formatting, and epistemic truthfulness anchored to `hireme_live_snapshot` |
| **Layer 3 (Output)** | `chat_guardrails.py` · `ChatMarkdown.tsx` | Stateful streaming `<think>` tag stripper, system-instruction leak filter, and safe client-side Markdown rendering |

### 6. AI Interview Simulator (Phases 1–7 Implemented)

The AI Interview Module provides stateful, role-calibrated mock interviews across 8 modes (`full_mock`, `technical_screening`, `dsa`, `system_design`, `behavioral`, `hiring_manager`, `hr_screening`, `sales_case`) and 4 interviewer personas (`supportive`, `neutral`, `concise_senior`, `pressure`), backed by strict account ownership, deterministic offline fallbacks, an isolated multi-language coding sandbox, 0–4 anchored rubric grading, a live WebSocket speech gateway with Fernet-encrypted optional audio retention, compliant external company research, progressive 2-minute non-mutating preparation, and Human-AI rubric calibration & longitudinal analytics.

#### 6.1 End-to-End Execution Pipeline (Phases 1–7)

```
POST /api/v1/interviews (interview_api.py)
  ↓  build_interview_context() (interview_context.py)
  │  • Loads job listing + observed job_history + career_profile (confirmed facts ONLY)
  │  • Flags confirmed skills omitted from the selected resume version
  │  • Scrubs PII (phones, emails, addresses, ZIP, SSN, API keys) & strips all EEO fields
  ↓  generate_fallback_plan() + seed/select from question_catalog (<100ms)
  │  • Persists session, consent & locked rubric weights to SQLite WAL (16 tables)
  │  • Optional async NVIDIA NIM enrichment (extract_competencies + generate_interview_plan)
  │  • Streams prep.progress / prep.ready / turn.updated / eval.completed via GET .../events (SSE)
  ↓
Live Session Coordination (interview_store.py + interview_orchestrator.py)
  │  • Dual-backend store: Redis (REDIS_URL) with thread-safe in-memory fallback,
  │    reentrant session locks, 2h TTL (INTERVIEW_SESSION_TTL_SECS), and 100-event replay buffer
  │  • Server-authoritative FSM controls transitions:
  │    created -> researching -> ready -> introduction -> resume_discussion ->
  │    behavioral -> role_technical -> coding_or_case -> candidate_questions ->
  │    completed -> evaluating -> report_ready (+ paused, disconnected, cancelled, failed)
  │  • Enforces max_follow_ups <= 2 (3rd follow-up overridden to advance),
  │    monotonic hints (Levels 1 -> 2 -> 3), and low transcript confidence protection (< 0.55)
  ↓
Isolated DSA Code Sandbox (code_runner.py + interview_dsa_catalog.py)
  │  • 26 HireMe-owned DSA problems across 11 patterns with deterministic feature embeddings
  │  • 6 languages: python, javascript, typescript, go, java, cpp
  │  • Backend priority (CODE_RUNNER_BACKEND): bwrap -> podman -> docker -> restricted subprocess
  │  • /code-runs tests visible/custom cases without locking; /submissions runs hidden tests
  ↓
0–4 Anchored Evaluator & Coaching Report (interview_evaluator.py + interview_report.py)
     • Deterministic overrides strictly cap code_correctness / algorithmic_correctness
       when compile fails, runtime/timeout errors occur, or hidden/public tests fail
     • Low transcript confidence (< 0.55) or user-flagged audio marks verbal dimensions
       'not_scorable' and dynamically renormalizes remaining scorable weights
     • Second-pass validation triggers on extreme scores (< 1.0 or > 3.7), low confidence
       (< 0.65), runner/LLM conflicts, or intra-rubric contradictions
     • Synthesizes anchored readiness bands ('Needs foundations', 'Developing',
       'Interview-capable', 'Strong for expected level'), 7-day plan, post-interview
       LeetCode links, and non-mutating Question Replay deltas (never outputs hiring % odds)
```

#### 6.2 Persistence Layer — 16 SQLite WAL Tables (`backend/interview_db.py` & `backend/interview_calibration.py`)

Initialized during FastAPI `lifespan` via `init_interview_tables()` (14 core tables) and `init_calibration_tables()` (2 Phase 7 tables) with `PRAGMA journal_mode=WAL` and `PRAGMA foreign_keys=ON`. Every session-owned query scopes by `username` and strips evaluator-only answer keys unless `include_evaluator_only=True`:

| # | Table | Purpose |
|---|---|---|
| 1 | `interview_sessions` | Session lifecycle state, mode, duration, difficulty, persona, active section, turn index, and token budget |
| 2 | `interview_plans` | Competency matrix, section time allocations, and prompt/model version metadata |
| 3 | `interview_questions` | Ordered question cards, locked `score_weights_json`, `expected_answer_elements_json`, `common_errors_json`, and catalog link |
| 4 | `interview_source_evidence` | Retrieved/normalized company loop evidence with `date_kind`, `confidence_label`, `usage_permission`, `retention_expiry`, and `removal_status` |
| 5 | `interview_turns` | Spoken/displayed prompts, candidate transcripts, confidence flags, code/diagrams, hints, and follow-ups |
| 6 | `interview_answer_segments` | Fine-grained speaker-attributed (`candidate` / `interviewer`) transcript segments with timestamps |
| 7 | `interview_code_runs` | Sandbox execution telemetry (`compile_ok`, `visible_passed/total`, `hidden_passed/total`, runtime/memory, `sandbox_backend`) |
| 8 | `interview_evaluations` | Per-turn 0–4 rubric scores, weighted score, verbatim strengths/gaps, `not_scorable` dimensions, and 2nd-pass audit fields |
| 9 | `interview_reports` | Persisted coaching reports with readiness band, section scores, 7-day plan, resume suggestions, and post-interview LeetCode links |
| 10 | `interview_model_calls` | Per-call NIM audit log (`task_name`, `sha256` `idempotency_key`, `model_id`, token counts, latency, repair/error status) |
| 11 | `interview_consents` | Explicit mic/recording consent and retention policies (`audio_retention_policy`, `transcript_retention_policy`, `revoked_at`) |
| 12 | `interview_audio_assets` | Fernet-encrypted audio blob pointers (`encryption_key_id`, `retention_expiry`, `deleted_at`) for scoped deletion |
| 13 | `question_catalog` | 26 seeded HireMe-owned DSA problems with hidden tests, complexity targets, multi-language starter code, and embeddings |
| 14 | `question_source_links` | Curator-approved post-evaluation practice links (`canonical_url`, `attribution_label`) |
| 15 | `interview_human_reviews` | Admin 0–4 calibration scores paired with AI evaluation scores, `abs_delta`, `agreement_within_half`, and prompt/rubric/evaluator versions |
| 16 | `interview_analytics_preferences` | Per-account longitudinal cohort opt-out flags (`analytics_opt_out`, `updated_at`) |

#### 6.3 Multi-Task NVIDIA NIM Adapter (`backend/nvidia_adapter.py` & `backend/interview_prompts.py`)

`NvidiaAdapter` isolates interview LLM calls behind `ModelCapabilities` profiles, a sliding `CircuitBreaker` (opens after 5 consecutive failures for a 45s cooldown), `SessionTokenTracker` (`INTERVIEW_MAX_SESSION_TOKEN_BUDGET`, default `120000`), exponential backoff retries (`429`/`500`/`502`/`503`/`504`), `X-Idempotency-Key` (`sha256`), single-pass JSON repair, and automatic routing to `interview_fallbacks.py` when unconfigured or degraded:

1. `extract_competencies()` — Extracts structured technical/behavioral/domain/system-design competencies from sanitized job context (`NVIDIA_INTERVIEW_MODEL`).
2. `generate_interview_plan()` — Produces time-allocated sections and questions tailored to mode, difficulty, confirmed facts, and resume omissions (`NVIDIA_INTERVIEW_MODEL`).
3. `generate_interviewer_turn()` — Executes the 14-invariant Master Interviewer persona using answer-key-stripped payloads (`sanitize_question_for_interviewer()`).
4. `evaluate_candidate_answer()` — Scores responses against the 0–4 anchored rubric with verbatim citations (`NVIDIA_EVALUATION_MODEL`).
5. `validate_evaluation_second_pass()` — Arbitrates extreme, low-confidence, or contradictory evaluations (`NVIDIA_EVALUATION_MODEL`).
6. `generate_coaching_report()` — Synthesizes readiness-band coaching summaries, 7-day drills, and resume/profile guidance (`NVIDIA_EVALUATION_MODEL`).
7. `normalize_research_evidence()` — Normalizes external discussion snippets into abstract pattern cards without reproducing proprietary text.

*Note on embedding & rerank config*: `NVIDIA_EMBEDDING_MODEL` (`nvidia/nv-embedqa-e5-v5`) and `NVIDIA_RERANK_MODEL` (`nvidia/nv-rerankqa-mistral-4b-v3`) are registered in `MODEL_CAPABILITIES` and `.env.example`; Phase 1–3 catalog similarity currently uses deterministic feature vectors in `interview_dsa_catalog.py`.

#### 6.4 Isolated Code Sandbox (`backend/code_runner.py`)

Supports `python`, `javascript`, `typescript`, `go`, `java`, and `cpp` across 4 isolation backends selected via `CODE_RUNNER_BACKEND`:
- `bwrap` (Bubblewrap): `--unshare-net`, `--unshare-pid`, `--die-with-parent`, read-only OS bindings, writable `/work` scratch dir, `--tmpfs /tmp`, `--clearenv`, plus `RLIMIT_CPU` / `RLIMIT_AS` / `RLIMIT_DATA` / `RLIMIT_NPROC` / `RLIMIT_FSIZE`.
- `podman` / `docker`: `--network=none`, `--memory=256m`, `--cpus=1`, `--pids-limit=64`, `--read-only`, isolated `/work` bind.
- `restricted`: Isolated temporary directory, minimal sanitized environment, and `RLIMIT_*` caps when container/namespace tools are unavailable.
- Enforces `3.0s` execution timeout (`45.0s` compile timeout), `256 MB` memory limit, `64 KB` output truncation, and strict separation of `/code-runs` (visible/custom tests) from `/submissions` (visible + hidden tests, stripping hidden inputs/expected outputs from API responses).

#### 6.5 Privacy, Security & Anti-Leak Controls

- **Secret Separation**: `interview_db.py`, `interview_prompts.py`, and `interview_api.py` strip `expected_answer_elements`, `common_errors`, `hidden_tests`, `solution_outline`, `solution_code`, `reference_solution`, and `score_weights` from all interviewer prompts and client-facing session/question responses.
- **PII & EEO Scrubbing**: `interview_context.py` (`scrub_pii_and_eeo()`) redacts emails, phone numbers, street addresses, ZIP codes, SSNs, and API/Bearer tokens, removes protected EEO fields (`gender`, `race`, `disability`, `veteran`, `citizenship`, etc.), restricts career context strictly to `confirmed=True` facts, and wraps untrusted text in XML boundary tags while neutralizing `<` / `>` delimiters.
- **Scoped Deletion**: `DELETE /api/v1/interviews/{session_id}?scope=all|audio|transcripts` supports wiping encrypted audio files, clearing candidate transcripts while preserving session metadata, or cascading deletion across all child interview tables.
- **Strict Schemas & Ownership**: `models/interview.py` uses `ConfigDict(extra="forbid")`, and every `/api/v1/interviews/*` endpoint requires authentication (`require_current_user` or SSE `?token=`) and returns `404` on cross-user session IDs.

#### 6.6 Implemented Phases 4–7 (Speech, Research, 2-Min Prep & Calibration)

1. **Phase 4 — Speech WebSocket Gateway & Encrypted Audio Privacy (`backend/interview_speech.py`)**:
   - **Ephemeral Speech Tokens (`POST /api/v1/interviews/{id}/speech-token`)**: Mints a 60-second single-use token (`spt_...`, `SPEECH_TOKEN_TTL_SECONDS=60`) strictly gated on `mic_consent=True` (returns `403` otherwise). Attempts optional NVIDIA ephemeral token exchange when `NVIDIA_ASR_BASE_URL` and `NVIDIA_SPEECH_API_KEY` are configured, falling back to backend WebSocket proxy mode so long-lived keys never reach browsers. Token reuse is rejected with WS close `4401`, and cross-account connections are rejected with `4403`.
   - **Bidirectional Streaming WS (`WS /api/v1/interviews/{id}/live` & `/speech/ws`)**: Handles `audio.start`/`audio.end`, `transcript.partial`/`transcript.final`, `tts.play`/`tts.replay` (enforcing `1x` free replay per turn and `0.75–1.5x` playback speed clamping), `barge_in` (immediately cancelling active `synthesize_tts_stream` and emitting `tts.stop`), `speech.low_confidence` (confidence `< 0.55` persists segments, flags turn, requests non-penalizing clarification, and marks verbal fluency unscored), and `speech.fallback` (transitions cleanly to `speech_fallback` text mode while preserving all persisted transcript segments).
   - **Consent-Gated Fernet Audio Storage (`POST /audio`, `GET /audio/{asset_id}`)**: Requires `recording_consent=True`, active retention (`7d` or `30d`), and a dedicated `INTERVIEW_ENCRYPTION_KEY` (explicitly rejecting reuse of `JWT_SECRET`, returning `503` when unconfigured). Stores ciphertext `.enc` files in `backend/media/interview_audio/`, restricts decrypted downloads strictly to the owning account, and deletes blobs immediately upon consent revocation (`PATCH /consent`) or `DELETE /{id}?scope=audio`.

2. **Phase 5 — External Company Research & Compliance Governance (`backend/interview_research.py`, `backend/worker.py`)**:
   - **Approved Adapter Hierarchy**: `BraveSearchDiscoveryAdapter` (`BRAVE_SEARCH_API_KEY`, SSRF-safe via `safe_source_url`, never scrapes Google SERP), `EmployerCareersAdapter` (`curl_cffi` `chrome120`), `LicensedRedditAdapter` (OAuth client-credentials active only when `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, and `REDDIT_USER_AGENT` are set; honors rate limits, records `no_model_training`, and withholds raw prose from LLMs unless `REDDIT_ALLOW_LLM_PROSE=true`), plus link-only `MediumLinkDiscoveryAdapter` and `LeetCodeLinkDiscoveryAdapter`.
   - **Query Expansion, Scoring & Caching**: Generates 8 canonical queries (`generate_search_queries()`), searches 12–18 months (`PRIMARY_WINDOW_MONTHS=18`) first and automatically expands to 36 months (`EXPANDED_WINDOW_MONTHS=36`) when `< 3` credible results are found, tracks `date_kind` (`publication`, `claimed_interview`, `search_engine`, `unknown`), computes weighted credibility (`exact_company 0.25 + role_match 0.20 + recency 0.15 + stage_identified 0.10 + geo_match 0.05 + first_person 0.10 + corroboration 0.10 + source_reliability 0.05`) -> `High`/`Medium`/`Low`/`Generated`, extracts generalized patterns via `NvidiaAdapter.normalize_research_evidence`, and caches bundles by `(company, role, level, date_bucket)` for 24 hours.
   - **Source Visibility, Takedown & Retention Purge**: Exposes `GET /api/v1/interviews/{id}/sources` and `POST /api/v1/interviews/{id}/sources/{source_id}/remove` (scrubbing `short_excerpt` and hiding removed sources from `/sources` and `/report`). Periodic cleanup runs via `purge_expired_interview_assets_and_evidence()` in `backend/worker.py`.

3. **Phase 6 — Live 2-Minute Progressive Background Prep (`backend/interview_prep_worker.py`)**:
   - **5-Stage Non-Blocking Pipeline**: Executes asynchronously while candidates review onboarding/mic checks without blocking `POST /start`: `0–10s` `context_loaded` -> `10–30s` `competencies_extracted` -> `30–60s` `research_retrieved` -> `60–100s` `questions_selected` -> `100–120s` `plan_finalized`, streaming `prep.progress`, `prep.ready`, and `research_degraded`/`model_degraded` SSE events into `PrepWindowPanel.tsx`.
   - **Non-Mutation Checkpoint**: `merge_plan_without_mutating_asked()` inspects SQLite `interview_turns` and live `interview_store` under session lock right before committing and strictly preserves every already-asked question or section untouched.

4. **Phase 7 — Calibration, Longitudinal Analytics & Admin Workbench (`backend/interview_calibration.py`, `/interviews/calibration`)**:
   - **Admin Human-AI Calibration**: `POST /api/v1/interviews/{id}/turns/{turn_id}/human-review` and `GET /api/v1/interviews/calibration` (gated by `require_admin_user`) compute MAE, within-0.5 agreement rate, Pearson correlation, readiness-band agreement, breakdowns by `question_type`, `rubric_version`, `prompt_version`, and `evaluator_version`, plus sample-size (`< 20`) and `MAE > 0.5` drift alerts, rendered in `/interviews/calibration`.
   - **Longitudinal Candidate Analytics & Privacy Cohort Safeguard**: `GET /api/v1/interviews/analytics` and `POST /api/v1/interviews/analytics/opt-out` surface per-account session timelines, recurring strong/weak skill dimensions with trajectory deltas, 7-day priority competencies, replay deltas, and consented aggregate cohorts enforcing `SAMPLE_SIZE_THRESHOLD = 20` (`INSUFFICIENT_SAMPLE_DISCLAIMER`) and excluding opted-out accounts and revoked consents.

| Phase 4–7 Endpoint / Env Var | Purpose |
|---|---|
| `POST /api/v1/interviews/{id}/speech-token`, `WS .../live`, `WS .../speech/ws` | Ephemeral 60s token minting & live bidirectional ASR/TTS/barge-in/fallback WS gateway |
| `GET/PATCH /api/v1/interviews/{id}/consent`, `POST /audio`, `GET /audio/{asset_id}` | Granular consent management, Fernet audio upload/download & revocation cleanup |
| `GET /api/v1/interviews/{id}/sources`, `POST .../sources/{source_id}/remove` | Normalized external evidence listing & immediate takedown/scrubbing |
| `GET /api/v1/interviews/analytics`, `POST .../analytics/opt-out` | Account longitudinal analytics & cohort opt-out toggle (`<20` safeguarded) |
| `GET /api/v1/interviews/calibration`, `POST .../turns/{turn_id}/human-review` | Admin-only 0–4 human review submission & calibration/drift dashboard |
| `NVIDIA_ASR_BASE_URL`, `NVIDIA_TTS_BASE_URL`, `NVIDIA_SPEECH_API_KEY` | Optional NVIDIA speech gateway endpoints & API key (falls back to `NVIDIA_LLM_API_KEY` / `NVIDIA_API_KEY`) |
| `INTERVIEW_ENCRYPTION_KEY`, `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT`, `REDDIT_ALLOW_LLM_PROSE` | Dedicated Fernet key for optional audio storage & licensed Reddit OAuth adapter config |

---

## Running Locally & Production Containers

```bash
# Recommended one-command startup:
./start.sh

# Or manual:
# Backend:
cd backend && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Frontend:
cd frontend && pnpm dev

# Production Docker Compose:
docker compose up --build
```

- **Backend Container (`backend/Dockerfile`)**: Multi-stage `python:3.12-slim` build installing all 6 code-sandbox runtimes in `runner` (`python3`, Node.js 22 with `--experimental-strip-types` + global `typescript`/`tsc`, `golang`, `default-jdk-headless`, `g++`) alongside `bubblewrap`, `curl`, and `ca-certificates`, running as unprivileged user `hireme`.
- **Frontend Container (`frontend/Dockerfile`)**: Multi-stage `node:20-alpine` build accepting `ARG NEXT_PUBLIC_BACKEND_URL` (and setting `ENV NEXT_PUBLIC_BACKEND_URL`) before `pnpm build` so Next.js client bundles receive the configured API origin.
- **Compose Persistence & Env Parity (`docker-compose.yml`, `.env.example`)**: Persists SQLite WAL via `backend_data:/app/data` (`HIREME_DB_PATH=/app/data/hireme_jobs.db`), Fernet-encrypted `.enc` interview audio via `interview_audio_data:/app/media/interview_audio`, and Redis state via `redis_data:/data` (`REDIS_URL=redis://redis:6379/0`), while forwarding `SCRAPE_INTERVAL_SECONDS`, `SCRAPE_MAX_PAGES`, `INTERVIEW_SESSION_TTL_SECS`, `REDDIT_ALLOW_LLM_PROSE`, and `NEXT_PUBLIC_BACKEND_URL`.


## UI and account behavior

The canonical job list is `/explore`; `/dashboard` forwards its query parameters there. `/saved` redirects to `/saved-roles`. Explore, Saved, and `/jobs/[id]` use the same job rows and detail content. Desktop selects a detail pane; mobile links open the standalone page with an allowlisted return URL. Search filters are read from the URL, and list scroll positions are retained in session storage.

The shared shell uses native scrolling, system fonts, semantic light/dark tokens, accessible menus/dialogs, and reduced-motion preferences. `BrandLogo` provides a shared text wordmark; employer images use domain-aware identity resolution and source-specific fallback state.

Sign-in and registration use separate endpoints. A successful response stores the bearer token; reloading restores the session through `/api/v1/auth/me`. Login failures never create accounts. Account profile, resume, and application endpoints require authentication and derive ownership from that session. Scraper status and mutations require an administrator. Legacy username parameters remain accepted but cannot choose another account. These changes do not cover the existing saved-job or webhook endpoint authorization policies.

Preferences, shortlist IDs, and report acknowledgments are stored per account in browser local storage; guest preferences and shortlist IDs have a separate scope. They do not imply cross-device synchronization. Profile details, resumes, and application records use the server. New profiles contain only known identity and blank unprovided details. Profile/resume/admin/application failures throw errors rather than inventing successful results. Job search alone can show clearly labeled offline examples; sample detail pages disable applications and reporting. Resume inputs advertise PDF/TXT, matching the current parser.

See [UI redesign implementation](UI_REDESIGN.md) for coverage and verification.


## Platform expansion: first implementation slice

The current runtime remains FastAPI, SQLite WAL, and the in-process worker.
PostgreSQL/Celery migration is planned, not implemented. Compose persists the actual
SQLite database in `backend_data` with `HIREME_DB_PATH=/app/data/hireme_jobs.db`;
it does not set an unused PostgreSQL URL. New additive routers expose
account-owned career facts and job assessments, observed listing history, research,
and resume preparation. See IMPLEMENTATION_STATUS.md for delivery gates.

Scraping defaults to six hours (`SCRAPE_INTERVAL_SECONDS`) with up to ten pages
(`SCRAPE_MAX_PAGES`), with no hardcoded engineer keyword. The registry includes
Ashby published postings. Live source availability requires separate verification.
Job identity now prefers stable IDs, employer-scoped source identities, and apply
URLs; matching titles alone no longer merge distinct requisitions. History records
observations and content changes without assuming partial crawl omissions mean closure.

Saved jobs require account authentication; webhook management and cache clear require
an administrator. Application status updates enforce ownership and record audit events.
The alert dispatcher evaluates new jobs against account-owned saved-search criteria,
including jobs without a precomputed match score. Delivery supports verified email
and Telegram destinations when a provider is configured. Failed deliveries remain
retryable; arbitrary webhook destinations are not accepted.

Production startup requires a unique `JWT_SECRET` of at least 32 characters. Local
development generates a process-local secret if none is configured. No administrator
is seeded with public credentials. An administrator can be created explicitly with
`HIREME_BOOTSTRAP_ADMIN_USERNAME` and `HIREME_BOOTSTRAP_ADMIN_PASSWORD` (at least 16
characters) by running `python backend/scripts/bootstrap_admin.py` with those values in the
environment. Plaintext legacy password storage is rejected.

The resume flow stores reviewed, account-owned versions. Each can be exported as
PDF or DOCX and optionally linked to an application record. The system does not
claim that a generated document will pass every ATS. Research answers always retain
listing and profile caveats. With `BRAVE_SEARCH_API_KEY`, salary, employer identity,
hiring, and visa questions can include cited public search snippets; snippets are
leads to verify, not proof. With AI provider configuration, the hosted model can
organize cited evidence but cannot add its own claims or links. Daily request quotas
bound both web and model calls.
