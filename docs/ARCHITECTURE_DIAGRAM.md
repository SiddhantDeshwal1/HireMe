# HireMe — Clean Architecture Diagram

> **System Overview:** High-performance, multi-source job aggregator with direct ATS ingestion, cross-platform deduplication, candidate preference vector matching, application history tracking, and **HireMe Copilot** (stateless AI career & compensation side-assistant powered by NVIDIA NIM).

---

## 1. System Topology & Component Interactions

```mermaid
flowchart TD
    %% Styling
    classDef client fill:#3b82f6,stroke:#1d4ed8,stroke-width:2px,color:#ffffff;
    classDef frontend fill:#1e293b,stroke:#3b82f6,stroke-width:2px,color:#f8fafc;
    classDef backend fill:#0f172a,stroke:#10b981,stroke-width:2px,color:#f8fafc;
    classDef storage fill:#1e1b4b,stroke:#8b5cf6,stroke-width:2px,color:#f8fafc;
    classDef pipeline fill:#312e81,stroke:#ec4899,stroke-width:2px,color:#f8fafc;
    classDef external fill:#1f2937,stroke:#64748b,stroke-width:1px,color:#e2e8f0;

    subgraph Client ["Client Browser"]
        User["Candidate / Admin User"]:::client
    end

    subgraph FE ["Frontend Layer (Next.js 16 · React 19 · Port 3000)"]
        Landing["/ Landing Page"]:::frontend
        Dashboard["/explore (Jobs; /dashboard redirects)"]:::frontend
        Admin["/admin (Scraper Telemetry & Control)"]:::frontend
        History["/history (Application Tracker)"]:::frontend
        Profile["/profile (Candidate Info & Resume)"]:::frontend
        JobDetail["/jobs/:id (Shared Job Details)"]:::frontend
        InterviewUI["/interviews, /new, /:id, /:id/report, /calibration (AI Interview Simulator)"]:::frontend
        PrefCtx["PreferencesContext (Per-account Browser Storage)"]:::frontend
        ScoreEngine["Client Match Scorer (matchScore.ts)"]:::frontend
        APIClient["API Client (lib/api.ts + lib/auth.ts + lib/interviewApi.ts)"]:::frontend
        ChatWidget["ChatWidget (HireMe Copilot Side-Widget)"]:::frontend
        ChatCtx["ChatContext (SSE Stream & Active Job Context)"]:::frontend
    end

    subgraph BE ["Backend Layer (FastAPI · Uvicorn · Port 8000)"]
        Router["FastAPI Application (main.py)"]:::backend
        AuthModule["JWT Auth & Security (auth.py)"]:::backend
        JobsRouter["Jobs Search Engine (/api/v1/jobs)"]:::backend
        ProfileRouter["Profile & Skills API (/api/v1/user)"]:::backend
        AppsRouter["Application Tracker API (/api/v1/user/applications)"]:::backend
        AdminRouter["Scraper Telemetry API (/api/v1/admin/scraper)"]:::backend
        WebhookEngine["Alert Engine (/api/v1/admin/webhooks)"]:::backend
        ResumeEngine["Resume Analyzer (pypdf + skill extractor)"]:::backend
        ChatAgent["Chat Agent & Guardrails (/api/v1/chat)"]:::backend
        InterviewRouter["AI Interview Router (/api/v1/interviews + WS /live)"]:::backend
        InterviewCore["Orchestrator, Context, Evaluator, Report & Calibration"]:::backend
        InterviewSpeech["Speech WS Gateway & Fernet Audio (interview_speech.py)"]:::backend
        InterviewPrep["Research Adapters & 2-Min Prep Worker (interview_research/prep_worker)"]:::backend
        CodeSandbox["Isolated Code Sandbox (bwrap/podman/docker/restricted)"]:::backend
        FilterEngine["Query Filter & Cursor Paginator (filters.py)"]:::backend
        DualCache["Dual Cache & Interview Store (Redis / In-Memory)"]:::backend
        WorkerDaemon["Background Worker Daemon (worker.py)"]:::backend
    end

    subgraph AI ["External AI Inference"]
        NvidiaNIM["NVIDIA NIM API (integrate.api.nvidia.com)"]:::external
    end

    subgraph DB ["Data & Persistence Layer"]
        DBStore[("SQLite WAL Database
        - jobs, users, user_saved_jobs
        - user_profiles, job_applications
        - career_facts, resume_versions
        - 16 Interview Tables (interview_sessions..interview_analytics_preferences)")]:::storage
    end

    subgraph Alerts ["Notification Targets"]
        Discord["Discord Webhooks (Embeds)"]:::external
        Telegram["Telegram Bot API"]:::external
    end

    subgraph Ingestion ["Ingestion Pipeline (curl_cffi TLS Impersonation)"]
        Registry["Scraper Registry (scrapers/__init__.py)"]:::pipeline
        AmzScraper["Amazon Jobs Scraper"]:::pipeline
        GglScraper["Google Careers Scraper"]:::pipeline
        MsftScraper["Microsoft Careers Scraper"]:::pipeline
        MetaScraper["Meta Careers Scraper"]:::pipeline
        NflxScraper["Netflix Careers Scraper"]:::pipeline
        UberScraper["Uber Careers Scraper"]:::pipeline
        RubrikScraper["Rubrik Careers Scraper"]:::pipeline
        GHScraper["Generic Greenhouse Adapter"]:::pipeline
        LeverScraper["Generic Lever Adapter"]:::pipeline
        WDScraper["Generic Workday Adapter"]:::pipeline
    end

    subgraph Targets ["Target Career Portals"]
        ExtAmazon["amazon.jobs (WAF / CSRF protected)"]:::external
        ExtGoogle["google.com/about/careers"]:::external
        ExtMicrosoft["careers.microsoft.com"]:::external
        ExtMeta["metacareers.com"]:::external
        ExtNetflix["explore.jobs.netflix.net"]:::external
        ExtUber["jobs.uber.com"]:::external
        ExtRubrik["rubrik.com/careers"]:::external
        ExtGH["boards.greenhouse.io/:company"]:::external
        ExtLever["jobs.lever.co/:company"]:::external
        ExtWD["*.myworkdayjobs.com"]:::external
    end

    %% User Interactions
    User -->|Views / Searches / Filters| Dashboard
    User -->|Monitors Scrapers & Crawlers| Admin
    User -->|Manages Applied Status| History
    User -->|Uploads Resume PDF / Links| Profile
    User -->|Views In-Depth Role| JobDetail
    User -->|"Mock Interviews & DSA Sandbox"| InterviewUI
    User -->|"Career & Compensation Chat"| ChatWidget

    %% Frontend Internal Flow
    Dashboard --> PrefCtx
    Dashboard --> ScoreEngine
    Dashboard --> APIClient
    Admin --> APIClient
    History --> APIClient
    Profile --> APIClient
    JobDetail --> APIClient
    InterviewUI --> APIClient
    JobDetail -.->|"Sets active_job_context"| ChatCtx
    ChatWidget --> ChatCtx

    %% Client to Backend
    APIClient -->|"HTTP / JSON & SSE (/api/v1/interviews)"| Router
    ChatCtx -->|"SSE Stream (/api/v1/chat/stream)"| Router

    %% Backend Routing
    Router --> JobsRouter
    Router -->|Authenticated account| ProfileRouter
    Router -->|Authenticated account| AppsRouter
    Router -->|Authenticated account| InterviewRouter
    Router -->|Administrator| AdminRouter
    Router --> AuthModule
    Router --> ChatAgent

    %% Query & Persistence
    JobsRouter <--> DualCache
    JobsRouter --> FilterEngine
    FilterEngine <--> DBStore
    ProfileRouter <--> DBStore
    ProfileRouter --> ResumeEngine
    AppsRouter <--> DBStore
    InterviewRouter --> InterviewCore
    InterviewRouter --> InterviewSpeech
    InterviewRouter --> InterviewPrep
    InterviewRouter --> CodeSandbox
    InterviewCore <--> DualCache
    InterviewCore <--> DBStore
    InterviewSpeech <--> DualCache
    InterviewSpeech <--> DBStore
    InterviewPrep <--> DualCache
    InterviewPrep <--> DBStore
    InterviewCore -->|"Multi-Task NIM + Circuit Breaker"| NvidiaNIM
    InterviewPrep -->|"Brave Search / Employer / OAuth Reddit"| NvidiaNIM
    WorkerDaemon -->|"Retention Expiry Purge"| InterviewPrep
    ChatAgent -->|"hireme_live_snapshot"| DBStore
    ChatAgent -->|"HTTPS SSE / JSON (llama-3.3-70b)"| NvidiaNIM

    %% Scraping Cycle
    AdminRouter -->|Manual Trigger| WorkerDaemon
    WorkerDaemon -->|Runs every 5 mins| Registry
    Registry --> AmzScraper & GglScraper & MsftScraper & MetaScraper & NflxScraper & UberScraper & RubrikScraper
    
    %% Scraper Execution
    AmzScraper -->|chrome120 TLS| ExtAmazon
    GglScraper -->|chrome120 TLS| ExtGoogle
    MsftScraper -->|chrome120 TLS| ExtMicrosoft
    MetaScraper -->|chrome120 TLS| ExtMeta
    NflxScraper -->|chrome120 TLS| ExtNetflix
    UberScraper -->|chrome120 TLS| ExtUber
    RubrikScraper -->|chrome120 TLS| ExtRubrik

    %% Data Ingestion back to DB
    Registry -->|Deduplicate & Upsert| DBStore
    DBStore -.->|Invalidate on Write| DualCache
```

---

## 2. Ingestion & Deduplication Pipeline Flow

```mermaid
sequenceDiagram
    autonumber
    participant W as Background Worker
    participant R as Scraper Registry
    participant S as Company Scrapers (curl_cffi)
    participant ATS as External Career Sites
    participant D as Deduplication & Normalizer
    participant DB as SQLite DB (WAL)
    participant C as Query Cache

    loop Every 300 Seconds
        W->>R: scrape_all_sites()
        R->>S: Dispatch scrape jobs concurrently
        par Concurrent Crawls
            S->>ATS: TLS Fingerprinted HTTP GET (chrome120)
            ATS-->>S: Raw HTML / JSON Payload
        end
        S->>D: Stream raw records to Normalizer
        D->>D: Parse location, salary, experience, skills
        D->>D: Generate fuzzy dedup_key (company + title)
        alt Listing exists within 48h
            D->>DB: Append source ATS URL to sources_json
            D->>DB: Refresh updated_at & expires_at (5-day TTL)
        else New Listing
            D->>DB: Insert new NormalizedJob record
        end
        DB-->>W: Return count of newly indexed jobs
        W->>C: Invalidate cache (cache.invalidate_all())
    end
```

---

## 3. Data Model & Entity Relationship Diagram

```mermaid
erDiagram
    JOBS {
        string id PK
        string slug
        string title
        string company_name
        string company_domain
        string company_id
        string company_logo_url
        string city
        string state
        string country
        boolean is_remote_eligible
        string work_setup
        string job_type
        string experience_level
        int salary_min
        int salary_max
        string salary_currency
        string salary_interval
        boolean salary_is_estimated
        string description_html
        string description_markdown
        string skills_json
        string sources_json
        string apply_url
        string posted_at
        string updated_at
        string expires_at
        boolean is_dead
        int report_count
        string dedup_key UK
    }

    USER_PROFILES {
        string username PK
        string first_name
        string last_name
        string email
        string phone
        string location
        string citizenship
        string work_authorization
        string current_title
        int years_of_experience
        string linkedin_url
        string github_url
        string portfolio_url
        string leetcode_url
        string codeforces_url
        string best_projects_json
        string visa_sponsorship
        string military_veteran_status
        string government_employee
        string gender
        string race_ethnicity
        string disability_status
        string resume_file_name
        string resume_text
        string resume_skills_json
        string preferences_json
        string updated_at
    }

    JOB_APPLICATIONS {
        string id PK
        string username FK
        string job_id FK
        string job_title
        string company_name
        string company_logo_url
        string apply_url
        string status
        string applied_at
        string notes
    }

    DEAD_REPORTS {
        int id PK
        string job_id FK
        string reason
        string notes
        string reported_at
    }

    USER_PROFILES ||--o{ JOB_APPLICATIONS : "tracks"
    JOBS ||--o{ JOB_APPLICATIONS : "referenced_in"
    JOBS ||--o{ DEAD_REPORTS : "receives"
```

## Platform expansion additions

```mermaid
flowchart LR
    CareerUI[Career profile] --> CareerAPI[Authenticated career API]
    JobUI[Job evidence panel] --> CareerAPI
    CareerAPI --> DB[(SQLite)]
    JobUI --> HistoryAPI[Observed history API]
    Worker --> Ashby[Ashby adapter]
    Worker --> History[Snapshots and change events]
    History --> DB
    HistoryAPI --> DB
    ApplicationUI[Application statuses] --> OwnedAPI[Owned status updates and audit]
    OwnedAPI --> DB
```

Production PostgreSQL and distributed workers are future delivery gates.

---

## 4. HireMe Copilot — Stateless Context & Guardrail Flow

```mermaid
sequenceDiagram
    autonumber
    participant UI as "ChatWidget & ChatContext"
    participant API as "FastAPI (/api/v1/chat/stream)"
    participant GR as "Chat Guardrails (3-Layer)"
    participant DB as "SQLite DB (WAL)"
    participant NIM as "NVIDIA NIM API (integrate.api.nvidia.com)"

    UI->>API: POST messages + active_job_context + candidate_context
    API->>GR: Layer 1 Check (rate limit, injection, off-topic, PII scrub)
    alt Blocked by Layer 1 Guardrail
        GR-->>UI: Safe policy refusal response
    else Valid Career / Compensation Query
        API->>DB: Query deterministic hireme_live_snapshot
        DB-->>API: Live counts, company metrics, salary ranges & matching roles
        API->>NIM: Layer 2 System Prompt + Snapshot + Scrubbed History (SSE)
        loop Token Stream
            NIM-->>GR: Stream completion delta chunks
            GR->>GR: Layer 3 Filter (strip reasoning blocks & prompt leaks)
            GR-->>UI: SSE data chunk (rendered via ChatMarkdown)
        end
    end
```

---

## 5. AI Interview Simulator — Subsystem Architecture (Phases 1–7)

```mermaid
flowchart TD
    classDef ui fill:#1e293b,stroke:#3b82f6,stroke-width:2px,color:#f8fafc;
    classDef api fill:#0f172a,stroke:#10b981,stroke-width:2px,color:#f8fafc;
    classDef core fill:#172554,stroke:#60a5fa,stroke-width:2px,color:#f8fafc;
    classDef sandbox fill:#312e81,stroke:#ec4899,stroke-width:2px,color:#f8fafc;
    classDef store fill:#1e1b4b,stroke:#8b5cf6,stroke-width:2px,color:#f8fafc;
    classDef ext fill:#1f2937,stroke:#64748b,stroke-width:1px,color:#e2e8f0;

    subgraph UI ["Next.js Interview Routes (/interviews/*)"]
        Hub["/interviews (Hub, Longitudinal Analytics & Opt-Out)"]:::ui
        Setup["/interviews/new (Mode, Persona & Consent Wizard)"]:::ui
        Room["/interviews/[id] (PrepWindowPanel + Live WS Audio + Coding Workspace)"]:::ui
        ReportUI["/interviews/[id]/report (0–4 Scorecard, Sources, Replay & Scoped Delete)"]:::ui
        CalUI["/interviews/calibration (Admin Human-AI Calibration Workbench)"]:::ui
    end

    subgraph API ["FastAPI Interview Router (interview_api.py · /api/v1/interviews)"]
        Lifecycle["Session CRUD & State Endpoints (/start, /pause, /resume, /end)"]:::api
        TurnAPI["Turns, Clarify & Hints (/answers, /clarify, /hint)"]:::api
        CodeAPI["Code Endpoints (/code-runs & /submissions)"]:::api
        SSE["SSE Event Stream (/events with Last-Event-ID replay)"]:::api
        SpeechAPI["Speech & Audio Privacy (POST /speech-token, WS /live, /consent, /audio)"]:::api
        ResearchAPI["Research Sources (/sources & /sources/:id/remove)"]:::api
        ReportAPI["Report & Replay (/report, /turns/:id/replay, DELETE ?scope=)"]:::api
        CalAPI["Analytics & Admin Calibration (/analytics, /opt-out, /calibration, /human-review)"]:::api
    end

    subgraph Engine ["Orchestration, Speech, Prep, Evaluation & Calibration"]
        Ctx["interview_context.py (Confirmed Facts Only + PII/EEO Scrub)"]:::core
        Fallbacks["interview_fallbacks.py (<100ms 8-Mode Plans)"]:::core
        Orch["interview_orchestrator.py (Server FSM, <=2 Follow-ups, Hints 1-3)"]:::core
        Prompts["interview_prompts.py (Secret Separation & XML Boundaries)"]:::core
        NIM["nvidia_adapter.py (6+1 Tasks, Circuit Breaker, Token Budget)"]:::core
        SpeechGW["interview_speech.py (60s Tokens, Barge-In, <0.55 ASR, Fernet Audio)"]:::core
        PrepWorker["interview_prep_worker.py (5-Stage 2-Min Prep & Non-Mutation Checkpoint)"]:::core
        ResearchEng["interview_research.py (Brave 18m->36m, Employer, Reddit OAuth, Link Discovery)"]:::core
        Eval["interview_evaluator.py (0-4 Rubric, Overrides, Masking, 2nd Pass)"]:::core
        RepGen["interview_report.py (Readiness Bands, LeetCode Links, Replay Delta)"]:::core
        CalEngine["interview_calibration.py (MAE/Pearson Drift & >=20 Cohort Safeguard)"]:::core
    end

    subgraph Sandbox ["DSA Catalog & Isolated Code Runner"]
        Catalog["interview_dsa_catalog.py (26 Owned Problems, 11 Patterns)"]:::sandbox
        Runner["code_runner.py (bwrap -> podman -> docker -> restricted)"]:::sandbox
    end

    subgraph Persistence ["Session Coordination, SQLite WAL & Periodic Purge"]
        MemStore[("interview_store.py (Redis / In-Memory Locks, Speech Tokens & SSE Buffer)")]:::store
        SQLite[("SQLite WAL (14 Core Tables + interview_human_reviews + interview_analytics_preferences)")]:::store
        PurgeWorker["worker.py (purge_expired_interview_assets_and_evidence)"]:::store
    end

    NvidiaCloud["NVIDIA NIM & ASR/TTS Gateways"]:::ext
    ExtResearch["Brave Search API · Employer Careers (chrome120) · Reddit OAuth"]:::ext

    Hub & Setup & Room & ReportUI --> Lifecycle & TurnAPI & CodeAPI & SSE & SpeechAPI & ResearchAPI & ReportAPI
    Hub & CalUI --> CalAPI
    Lifecycle --> Ctx & Fallbacks & Orch & PrepWorker
    PrepWorker --> NIM & ResearchEng
    ResearchEng -->|"24h Cache & Weighted Credibility"| ExtResearch
    ResearchEng -->|"normalize_research_evidence()"| NIM
    SpeechAPI --> SpeechGW --> MemStore
    SpeechGW -->|"WS Proxy / TTS"| NvidiaCloud
    ResearchAPI --> ResearchEng
    TurnAPI --> Orch & Prompts & NIM & Eval
    CodeAPI --> Catalog & Runner & Eval
    SSE <--> MemStore
    ReportAPI --> RepGen & Eval & ResearchEng
    CalAPI --> CalEngine
    Orch <--> MemStore
    NIM -->|"X-Idempotency-Key + JSON Repair"| NvidiaCloud
    NIM -->|"Audit Telemetry"| SQLite
    PurgeWorker -->|"Expired Audio Blobs & Evidence"| SQLite
    Ctx & Fallbacks & Orch & SpeechGW & ResearchEng & PrepWorker & Eval & RepGen & CalEngine & Catalog & Runner <--> SQLite
```

---

## 6. AI Interview Simulator — Server-Authoritative State Machine

```mermaid
stateDiagram-v2
    [*] --> created : "POST /api/v1/interviews (instant fallback plan)"
    created --> researching : "NIM configured (async enrichment)"
    created --> ready : "NIM unconfigured (instant deterministic plan)"
    researching --> ready : "Competencies & plan finalized or degraded fallback"

    ready --> introduction : "POST .../start"
    ready --> role_technical : "Mode skips intro"
    ready --> coding_or_case : "Direct DSA / case entry"

    introduction --> resume_discussion
    introduction --> behavioral
    introduction --> role_technical
    introduction --> coding_or_case
    resume_discussion --> behavioral
    resume_discussion --> role_technical
    behavioral --> role_technical
    behavioral --> coding_or_case
    role_technical --> coding_or_case
    role_technical --> candidate_questions
    coding_or_case --> candidate_questions
    candidate_questions --> completed : "Final turn or timer budget exhausted"

    introduction --> paused : "POST .../pause"
    resume_discussion --> paused
    behavioral --> paused
    role_technical --> paused
    coding_or_case --> paused
    candidate_questions --> paused
    paused --> introduction : "POST .../resume (restores prior_state)"
    paused --> role_technical : "Restores prior active section"
    paused --> coding_or_case : "Restores prior active section"

    role_technical --> disconnected : "Client disconnect"
    disconnected --> role_technical : "Reconnect restores prior_state"
    role_technical --> speech_fallback : "WS speech.fallback (transcripts preserved)"
    speech_fallback --> role_technical : "Text-mode turn submission continues"

    completed --> evaluating : "POST .../end or GET .../report"
    evaluating --> report_ready : "0-4 rubric + coaching report persisted"
    completed --> report_ready : "Direct synthesis"

    created --> cancelled
    ready --> cancelled
    paused --> cancelled
    created --> failed
    researching --> failed
    evaluating --> failed

    report_ready --> [*]
    cancelled --> [*]
    failed --> [*]
```

> **Phases 1–7 Implemented:** Full lifecycle & sandbox (Phases 1–3), Streaming WebSocket ASR/TTS speech gateway & Fernet encrypted audio retention (Phase 4), compliant external company research & takedown governance (Phase 5), 5-stage 2-minute progressive non-mutating prep (Phase 6), and longitudinal analytics & admin Human-AI calibration workbench `/interviews/calibration` (Phase 7).
