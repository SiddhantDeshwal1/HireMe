# HireMe — System Architecture

> **Version:** 2.0.0 · **Status:** Active Development · **Last Updated:** 2026-10-08  
> **Clean Diagram Reference:** See [ARCHITECTURE_DIAGRAM.md](ARCHITECTURE_DIAGRAM.md) for full Mermaid sequence & entity diagrams.

---

## Overview

HireMe is a job aggregator with direct employer adapters and curated ATS boards. It normalizes listings into a unified model, merges observations using stable job identifiers, stores them in SQLite (WAL mode), and serves a Next.js frontend. Candidate features include eligibility evidence, reviewed resume versions, saved searches, research answers, application history, and **HireMe Copilot** — a stateless, guardrail-protected AI career & compensation side-assistant powered by NVIDIA NIM. Scraper coverage and employer identity require live verification; a configured board is not proof of a healthy source.

```
                ┌─────────────────────────────────────────────────────────┐
                │                    Next.js Frontend                     │
                │ (Explore · Applications · Admin · Profile · Saved · ChatWidget) │
                └────────────────────────────┬────────────────────────────┘
                                             │ HTTP REST & SSE (localhost:8000)
                ┌────────────────────────────▼────────────────────────────┐
                │                     FastAPI Backend                     │
                │        /api/v1/jobs               /api/health           │
                │        /api/v1/user/applications /api/v1/resume/upload │
                │        /api/v1/admin/scraper/*    /api/v1/user/profile  │
                │        /api/v1/chat/stream        /api/v1/chat/status   │
                └───┬──────────────────┬──────────────────┬─────────────┬─┘
                    │                  │                  │             │
      ┌─────────────▼────┐ ┌───────────▼──────────┐ ┌─────▼────────┐ ┌──▼───────────────────┐
      │ In-Memory Cache  │ │ SQLite Database(WAL) │ │ PyPDF Parser │ │ HireMe Copilot Agent │
      │  (cache.py TTL)  │ │ (jobs, apps, profs)  │ │ (resume_prs) │ │ (chat_agent/guardrl) │
      └──────────────────┘ └───────────▲──────────┘ └──────────────┘ └──────────┬───────────┘
                                       │ upsert / dedup                         │ HTTPS / SSE
                            ┌──────────┴───────────┐                 ┌──────────▼───────────┐
                            │  Background Worker   │                 │    NVIDIA NIM API    │
                            │  (periodic_worker)   │                 │ (llama-3.3-70b-inst) │
                            └──────────┬───────────┘                 └──────────────────────┘
                                       │ every 5 min
                        ┌──────────────▼──────────────┐
                        │       Scraper Registry      │
                        │    (scrapers/__init__.py)   │
                        └──┬──────┬──────┬──────┬─────┘
                           │      │      │      │
      ┌────────────────────▼┐ ┌───▼──────▼─┐ ┌──▼───────────────────┐
      │ Amazon Jobs Scraper │ │ Google/Meta│ │ Netflix, Uber, Rubrik│
      │  (curl_cffi chrome) │ │  Microsoft │ │ (curl_cffi chrome)   │
      └─────────────────────┘ └────────────┘ └───────────────────────┘
```

---

## Directory Structure

```
/home/opc/services/hireme/
├── RULES.md                        # Project engineering rules and doc standards
├── PROGRESS.md                     # Roadmap, phase tracking & milestones
├── README.md                       # Repository overview and setup guide
├── start.sh                        # Unified dev starter script
│
├── frontend/                       # Next.js 16 App Router (React 19)
│   └── src/
│       ├── app/
│       │   ├── page.tsx            # Landing page
│       │   ├── dashboard/page.tsx  # Main job feed, company filter & search
│       │   ├── admin/page.tsx      # Scraper telemetry & crawler control
│       │   ├── history/page.tsx    # Application tracking & status history
│       │   ├── profile/page.tsx    # Profile details, links, resume upload
│       │   ├── onboarding/page.tsx # Candidate preference survey
│       │   ├── saved/page.tsx      # Bookmarked jobs
│       │   └── jobs/[id]/page.tsx  # Dedicated job view
│       ├── components/             # Reusable UI & dashboard components
│       │   └── chat/
│       │       ├── ChatWidget.tsx  # Floating circular Copilot button & drawer UI
│       │       └── ChatMarkdown.tsx# XSS-safe streaming Markdown renderer
│       ├── context/                # PreferencesContext, Auth & ChatContext
│       │   └── ChatContext.tsx     # Global Copilot state, SSE stream & active job context
│       ├── lib/                    # api.ts, matchScore.ts, companyLogo.ts
│       └── types/job.ts            # TypeScript strict data contracts
│
├── backend/                        # FastAPI REST API & Ingestion Engine
│   ├── main.py                     # API router & endpoint definitions
│   ├── auth.py                     # JWT token issuance, bcrypt hashing & auth dependencies
│   ├── database.py                 # SQLite WAL & PostgreSQL schema, indexing & dedup
│   ├── worker.py                   # Background scraper daemon & telemetry
│   ├── filters.py                  # Cursor-based pagination & query filtering
│   ├── cache.py                    # Dual-mode query cache (Redis & In-Memory TTL)
│   ├── notifications.py            # Discord/Telegram webhook alert dispatcher
│   ├── resume_analyzer.py          # PyPDF extraction & skill analysis
│   ├── chat_agent.py               # NVIDIA NIM SSE & JSON client + live DB snapshot builder
│   ├── chat_prompts.py             # HireMe Copilot persona & epistemic truthfulness prompt
│   ├── chat_guardrails.py          # 3-layer input/output guardrails, PII scrubber, <think> filter, rate limiter
│   ├── requirements.txt            # Python dependencies
│   ├── models/
│   │   ├── job.py                  # NormalizedJob dataclass
│   │   ├── user.py                 # User, Token, and Webhook Pydantic models
│   │   └── chat.py                 # ChatMessage, ChatRequest, ChatResponse & context models
│   ├── scrapers/                   # Modular company scrapers (BaseScraper)
│   │   ├── base.py                 # Abstract base class & search filters
│   │   ├── amazon_scraper.py       # Amazon Jobs adapter (WAF/CSRF)
│   │   ├── google_scraper.py       # Google Careers adapter
│   │   ├── microsoft_scraper.py    # Microsoft Careers adapter
│   │   ├── meta_scraper.py         # Meta Careers adapter
│   │   ├── netflix_scraper.py      # Netflix Careers adapter
│   │   ├── uber_scraper.py         # Uber Careers adapter
│   │   ├── rubrik_scraper.py       # Rubrik Careers adapter
│   │   ├── greenhouse_scraper.py   # Generic Greenhouse ATS board adapter
│   │   ├── lever_scraper.py        # Generic Lever ATS board adapter
│   │   └── workday_scraper.py      # Generic Workday Jobs adapter
│   ├── tests/                      # Automated pytest suite (Scrapers, Auth, Alerts, DB, Chat)
│   │   └── test_chat_agent.py      # Unit & adversarial security tests for Copilot & guardrails
│   ├── Dockerfile                  # Production multi-stage backend container
│   ├── media/logos/                # Brand logo assets served via /logos
│   └── sites/
│       ├── links.txt               # Active tracked career URLs
│       └── new_links.txt           # Pending URL queue
│
├── frontend/                       # Next.js 16 Web Application
│   ├── Dockerfile                  # Production multi-stage frontend container
│   └── src/
│
├── docker-compose.yml              # FastAPI, Next.js, persisted SQLite, Redis 7
│       ├── links.txt               # Active tracked career URLs
│       └── new_links.txt           # Pending URL queue
│
└── docs/                           # Documentation, diagrams & visual assets
    ├── ARCHITECTURE.md             # In-depth architectural specification
    ├── ARCHITECTURE_DIAGRAM.md     # Clean Mermaid system architecture diagrams
    ├── ARCHITECTURE.puml           # PlantUML system architecture diagram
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

### 2. Periodic Scrape Flow (every 5 minutes)

```
periodic_worker()
  ↓
read_links()           → reads links.txt
  ↓
for each URL:
  get_scraper_for_url()  → looks up REGISTRY by hostname
    ↓
  scraper.scrape_jobs(SearchFilters(max_pages=2))
    ↓ (runs in thread pool, non-blocking curl_cffi)
  list[NormalizedJob]
    ↓
  upsert_jobs()          → deduplication (48h window, fuzzy key)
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

---

## Running Locally

```bash
# Recommended one-command startup:
./start.sh

# Or manual:
# Backend:
cd backend && uvicorn main:app --reload --host 0.0.0.0 --port 8000

# Frontend:
cd frontend && pnpm dev
```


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
characters) by running `python backend/bootstrap_admin.py` with those values in the
environment. Plaintext legacy password storage is rejected.

The resume flow stores reviewed, account-owned versions. Each can be exported as
PDF or DOCX and optionally linked to an application record. The system does not
claim that a generated document will pass every ATS. Research answers always retain
listing and profile caveats. With `BRAVE_SEARCH_API_KEY`, salary, employer identity,
hiring, and visa questions can include cited public search snippets; snippets are
leads to verify, not proof. With AI provider configuration, the hosted model can
organize cited evidence but cannot add its own claims or links. Daily request quotas
bound both web and model calls.
