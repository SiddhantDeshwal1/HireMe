# HireMe — Project Progress & Milestone Tracking

> **Status:** Active Development  
> **Last Updated:** 2026-12-02  
> **Repository:** `HireMe` — Personalized Multi-Site Job Aggregator with Direct ATS Ingestion & AI Interview Simulator

---

## 📊 Summary Scorecard

| Milestone | Status | Completed Steps | Total Steps |
|---|---|:---:|:---:|
| **Phase 1: Foundation & Project Scaffolding** | ✅ Completed | 4 / 4 | 100% |
| **Phase 2: Ingestion & Multi-Portal Scraper Engine** | ✅ Completed | 8 / 8 | 100% |
| **Phase 3: Data Architecture, Storage & Deduplication** | ✅ Completed | 6 / 6 | 100% |
| **Phase 4: Candidate Personalization, Resume AI & ATS Parsing** | ✅ Completed | 5 / 5 | 100% |
| **Phase 5: Job Search, Filtering & Core Frontend Experience** | ✅ Completed | 7 / 7 | 100% |
| **Phase 6: Application Tracking, Telemetry & Operations** | ✅ Completed | 7 / 7 | 100% |
| **Phase 7: Documentation Architecture & Project Governance** | ✅ Completed | 5 / 5 | 100% |
| **Phase 8: Advanced ATS Adapters & Platform Expansion** | ✅ Completed | 5 / 5 | 100% |
| **Phase 9: Production Hardening, Multi-User Auth & Alerts** | ✅ Completed | 5 / 5 | 100% |
| **Phase 10: HireMe Copilot — API-Based Career & Compensation Agent** | ✅ Completed | 5 / 5 | 100% |
| **AI Interview Phase 1: Foundation, 14-Table Schema, Context & NIM Adapter** | ✅ Completed | 5 / 5 | 100% |
| **AI Interview Phase 2: State Machine, 8-Mode Fallbacks & Isolated Sandbox** | ✅ Completed | 5 / 5 | 100% |
| **AI Interview Phase 3: 0–4 Evaluator, Coaching Reports, API & UI** | ✅ Completed | 6 / 6 | 100% |
| **AI Interview Phase 4: Streaming WebSocket ASR/TTS Speech Gateway** | ✅ Completed | 3 / 3 | 100% |
| **AI Interview Phase 5: External Company Interview Web/Reddit Adapters** | ✅ Completed | 3 / 3 | 100% |
| **AI Interview Phase 6: Live 2-Minute Progressive Web-Prep Streaming** | ✅ Completed | 2 / 2 | 100% |
| **AI Interview Phase 7: Calibration, Evaluator Drift & Telemetry UI** | ✅ Completed | 2 / 2 | 100% |

---

## Phase 1: Foundation & Project Scaffolding
- [x] **Step 1.1**: Establish monorepo structure separating Next.js frontend (`frontend/`), FastAPI backend (`backend/`), and documentation (`docs/`).
- [x] **Step 1.2**: Configure root development environment, `.env.example`, `.gitignore`, and PNPM workspace.
- [x] **Step 1.3**: Build unified launch script (`start.sh`) managing concurrent backend virtual environment execution and frontend Turbopack server.
- [x] **Step 1.4**: Configure Tailwind CSS v4, Base UI, and Lucide Icons in the frontend workspace.

---

## Phase 2: Ingestion & Multi-Portal Scraper Engine
- [x] **Step 2.1**: Implement `BaseScraper` abstract interface and unified `SearchFilters` parameter model (`backend/scrapers/base.py`).
- [x] **Step 2.2**: Integrate `curl_cffi` with TLS fingerprint impersonation (`chrome120`) to bypass AWS WAF, Akamai, and Cloudflare challenges.
- [x] **Step 2.3**: Build Amazon Jobs scraper adapter with CSRF token extraction from session metadata and JSON API ingestion (`amazon_scraper.py`).
- [x] **Step 2.4**: Build Google Careers scraper adapter (`google_scraper.py`).
- [x] **Step 2.5**: Build Microsoft Careers scraper adapter (`microsoft_scraper.py`).
- [x] **Step 2.6**: Build Meta Careers scraper adapter (`meta_scraper.py`).
- [x] **Step 2.7**: Build Netflix Jobs adapter (`netflix_scraper.py`), Uber Careers adapter (`uber_scraper.py`), and Rubrik adapter (`rubrik_scraper.py`).
- [x] **Step 2.8**: Implement autonomous background worker loop running 5-minute crawl cycles across active sites in `backend/sites/links.txt`.

---

## Phase 3: Data Architecture, Storage & Deduplication
- [x] **Step 3.1**: Define unified `NormalizedJob` dataclass with full metadata (salary ranges, location normalization, work setup, sources array).
- [x] **Step 3.2**: Implement SQLite storage engine with Write-Ahead Logging (`WAL` mode) and memory-mapped I/O (`backend/database.py`).
- [x] **Step 3.3**: Add SQLite performance indexes (`idx_jobs_dedup`, `idx_jobs_company`, `idx_jobs_work_setup`, `idx_jobs_posted`).
- [x] **Step 3.4**: Build 48-hour fuzzy cross-platform deduplication engine merging multi-source ATS records (`sources_json`).
- [x] **Step 3.5**: Implement 5-day rolling TTL expiry for automatic cleanup of stale listings.
- [x] **Step 3.6**: Implement high-throughput in-memory query cache (`backend/cache.py`) with automatic write-invalidation.

---

## Phase 4: Candidate Personalization, Resume AI & ATS Parsing
- [x] **Step 4.1**: Integrate `pypdf` text extraction engine for resume document uploads (PDF, TXT, DOCX).
- [x] **Step 4.2**: Build technical skill keyword parser recognizing 100+ programming languages, frameworks, databases, and DevOps tools (`resume_analyzer.py`).
- [x] **Step 4.3**: Implement automated seniority inference (entry, mid, senior, lead) and target role suggestions from parsed resumes.
- [x] **Step 4.4**: Create candidate profile database model (`user_profiles`) storing contact info, citizenship, portfolio links (GitHub, LinkedIn, LeetCode, Codeforces), and work authorization.
- [x] **Step 4.5**: Implement client-side match scoring algorithm (`frontend/src/lib/matchScore.ts`) displaying personalized match percentages and qualification reasons.

---

## Phase 5: Job Search, Filtering & Core Frontend Experience
- [x] **Step 5.1**: Build responsive curated job feed (`frontend/src/app/dashboard/page.tsx`) with search, seniority, work setup, and salary floor filters.
- [x] **Step 5.2**: Add company multi-select filter chips with live opening count badges.
- [x] **Step 5.3**: Implement brand asset management and company logo resolution (`frontend/src/lib/companyLogo.ts`).
- [x] **Step 5.4**: Build slide-over Job Details Sheet (`JobDetailsSheet.tsx`) and dedicated job details route (`/jobs/[id]`).
- [x] **Step 5.5**: Implement saved/bookmarked jobs persistence (`frontend/src/app/saved/page.tsx`).
- [x] **Step 5.6**: Build candidate onboarding questionnaire (`frontend/src/app/onboarding/page.tsx`).
- [x] **Step 5.7**: Build candidate profile management and resume upload UI (`frontend/src/app/profile/page.tsx`).

---

## Phase 6: Application Tracking, Telemetry & Operations
- [x] **Step 6.1**: Implement dedicated Application Tracking page (`frontend/src/app/history/page.tsx`) supporting application statuses (`applied`, `interviewing`, `rejected`, `offered`).
- [x] **Step 6.2**: Build post-application modal (`AppliedConfirmModal.tsx`) prompting candidates to log their submission when opening external portals.
- [x] **Step 6.3**: Create `job_applications` database schema with user indexing and backend REST CRUD endpoints (`/api/v1/user/applications`).
- [x] **Step 6.4**: Build Crawler Operations & Telemetry dashboard (`frontend/src/app/admin/page.tsx`) displaying live sync countdowns, per-portal stats, and real-time logs.
- [x] **Step 6.5**: Add manual scrape sweep trigger endpoint (`POST /api/v1/admin/scraper/trigger`).
- [x] **Step 6.6**: Add dynamic career portal onboarding endpoint (`POST /api/v1/admin/scraper/add-link`).
- [x] **Step 6.7**: Add dead listing reporting endpoint (`POST /api/v1/jobs/{id}/report-dead`) and sudo admin login (`/api/v1/auth/login`).

---

## Phase 7: Documentation Architecture & Project Governance
- [x] **Step 7.1**: Consolidate documentation into centralized `docs/` repository structure.
- [x] **Step 7.2**: Archive legacy prompt templates, developer notes, and v1 requirements into `docs/history/`.
- [x] **Step 7.3**: Create `RULES.md` specifying engineering conventions and documentation management rules.
- [x] **Step 7.4**: Author comprehensive system architecture diagrams in `docs/ARCHITECTURE_DIAGRAM.md` and update `docs/ARCHITECTURE.puml`.
- [x] **Step 7.5**: Create `PROGRESS.md` with milestone tracking and step-by-step progress tracking.

---

## Phase 8: Advanced ATS Adapters & Platform Expansion (Completed)
- [x] **Step 8.1**: Initial multi-portal crawlers operational (Amazon, Google, Microsoft, Meta, Netflix, Uber, Rubrik).
- [x] **Step 8.2**: Build generic Greenhouse ATS board scraper (`boards.greenhouse.io/<company>`).
- [x] **Step 8.3**: Build generic Lever ATS board scraper (`jobs.lever.co/<company>`).
- [x] **Step 8.4**: Build Workday Jobs ATS adapter with dynamic session discovery.
- [x] **Step 8.5**: Implement automated dead-link background verification crawler.

---

## Phase 9: Production Hardening, Multi-User Auth & Alerts (Completed)
- [x] **Step 9.1**: Support multi-database architecture (SQLite default + PostgreSQL compatibility via `DATABASE_URL`).
- [x] **Step 9.2**: Implement JWT-based multi-user authentication (`bcrypt` password hashing, token issuance, `users` and `user_saved_jobs` tables).
- [x] **Step 9.3**: Deploy dual-mode Redis caching and distributed task orchestration.
- [x] **Step 9.4**: Build real-time notification webhook alert engine (Discord embeds, Telegram markdown, generic JSON).
- [x] **Step 9.5**: Containerize architecture with multi-stage Dockerfiles (`backend/Dockerfile` with 6-language sandbox runtimes `python3`, `nodejs`, `golang`, `default-jdk-headless`, `g++`, and `bubblewrap`; `frontend/Dockerfile` with `NEXT_PUBLIC_BACKEND_URL` build arg) and `docker-compose.yml` (FastAPI, Next.js, Redis 7, `backend_data`, `interview_audio_data` persistent volume, and `redis_data`).

---

## Phase 10: HireMe Copilot — API-Based Career & Compensation Agent (Completed)
- [x] **Step 10.1**: Author HireMe Copilot persona, domain scope boundaries, and epistemic truthfulness system prompt with stateless context injection (`backend/chat_prompts.py`).
- [x] **Step 10.2**: Implement 3-layer defense-in-depth guardrails with Redis-backed distributed sliding-window rate limiting (with in-memory fallback), prompt-injection/jailbreak blocking, outbound PII scrubbing, and `<think>` tag output filtering (`backend/chat_guardrails.py`).
- [x] **Step 10.3**: Build NVIDIA NIM OpenAI-compatible SSE streaming and JSON completion engine with deterministic SQLite `hireme_live_snapshot` grounding (`backend/chat_agent.py`, `backend/models/chat.py`, `/api/v1/chat/*`).
- [x] **Step 10.4**: Create floating circular HireMe Copilot side-widget, global `ChatContext` with active job & candidate context awareness, and XSS-safe streaming Markdown renderer (`ChatWidget.tsx`, `ChatMarkdown.tsx`, `ChatContext.tsx`).
- [x] **Step 10.5**: Add automated unit and adversarial security test suite verifying guardrails, PII redaction, rate limits, `<think>` stripping, and SSE streaming (`backend/tests/test_chat_agent.py`).

---

## UI redesign implementation

- Shared Explore/Saved/standalone job details; mobile detail links and list return context; URL filter round trips and query-preserving compatibility redirect.
- Compact navigation, mobile filter disclosure, native scrolling, semantic theme tokens, accessible menus/dialogs, and shared text wordmark.
- Profile/onboarding/application/admin loading and error states; explicit authentication; current-account server enforcement; no fabricated profile or mutation success.
- Profile defaults preserve unknown fields; explicit empty and zero edits persist. Resume validation and extraction avoid invented skills or experience.
- Regression coverage and review screenshots are described in [UI redesign implementation](docs/UI_REDESIGN.md). Custom logo concepts and favicon kit remain open.

---

## AI Interview Simulator — Phases 1–7 (Completed)

### AI Interview Phase 1: Foundation, 14-Table Schema, Context & NIM Adapter (Completed)
- [x] **Step I1.1**: Define strict Pydantic v2 (`ConfigDict(extra="forbid")`) schemas, state enums, and request/response contracts (`backend/models/interview.py`, `frontend/src/types/interview.ts`).
- [x] **Step I1.2**: Implement 14 SQLite WAL tables (`interview_sessions` through `question_source_links`) with account-scoped CRUD, evaluator-only key stripping, and scoped deletion (`all`, `audio`, `transcripts`) in `backend/interview_db.py`, initialized in `backend/main.py` lifespan.
- [x] **Step I1.3**: Build confirmed-facts-only context builder (`backend/interview_context.py`) with resume omission detection, prior evaluation lookups, and regex PII/EEO scrubbing (`scrub_pii_and_eeo`).
- [x] **Step I1.4**: Author versioned interviewer, evaluator, second-pass, planner, competency, report, and evidence-normalizer prompts with 4 personas (`supportive`, `neutral`, `concise_senior`, `pressure`), 14 behavioral invariants, XML untrusted-data boundaries, and secret separation (`backend/interview_prompts.py`).
- [x] **Step I1.5**: Build multi-task NVIDIA NIM adapter (`backend/nvidia_adapter.py`) with `ModelCapabilities`, circuit breaker (5 failures / 45s cooldown), per-session token budget (`INTERVIEW_MAX_SESSION_TOKEN_BUDGET`), `sha256` `X-Idempotency-Key`, single JSON repair attempt, and `interview_model_calls` audit logging.

### AI Interview Phase 2: State Machine, 8-Mode Fallbacks & Isolated Sandbox (Completed)
- [x] **Step I2.1**: Implement dual-mode session store (`backend/interview_store.py`) supporting Redis (`REDIS_URL`) and thread-safe in-memory storage with reentrant session locks, 2h TTL, and a 100-event SSE replay buffer.
- [x] **Step I2.2**: Build deterministic `<100ms` fallback plan & question bank (`backend/interview_fallbacks.py`) across all 8 interview modes (`full_mock`, `technical_screening`, `dsa`, `system_design`, `behavioral`, `hiring_manager`, `hr_screening`, `sales_case`) with automatic non-technical role case swapping.
- [x] **Step I2.3**: Implement server-authoritative finite state machine (`backend/interview_orchestrator.py`) enforcing `VALID_TRANSITIONS`, `<=2` follow-ups per question (3rd overridden to `advance`), monotonic hints (Levels 1–3), low-confidence (`< 0.55`) clarification without penalty, and pause/resume/disconnect/reconnect lifecycle.
- [x] **Step I2.4**: Seed 26 HireMe-owned DSA problems across 11 patterns with deterministic embeddings and post-evaluation LeetCode practice links (`backend/interview_dsa_catalog.py`).
- [x] **Step I2.5**: Build hardened multi-language code execution sandbox (`backend/code_runner.py`) for Python, JavaScript, TypeScript, Go, Java, and C++ using `CODE_RUNNER_BACKEND` (`auto|bwrap|podman|docker|restricted`) with 3s run timeout, 256MB memory cap, 64KB output truncation, and hidden-test separation.

### AI Interview Phase 3: 0–4 Evaluator, Coaching Reports, API & UI (Completed)
- [x] **Step I3.1**: Implement 0–4 anchored rubric evaluator (`backend/interview_evaluator.py`) with category-specific weights (fixed DSA weights, Behavioral, Technical Knowledge, System Design), deterministic code-failure overrides, `< 0.55` transcription confidence masking (`not_scorable` + renormalization), and second-pass arbitration triggers.
- [x] **Step I3.2**: Build coaching report & replay engine (`backend/interview_report.py`) generating anchored readiness bands (`Needs foundations`, `Developing`, `Interview-capable`, `Strong for expected level`), verbatim evidence, 7-day practice plans, resume suggestions, post-interview LeetCode links, anti-hiring-probability guardrails, and non-mutating Attempt 1 vs Attempt 2 replay deltas.
- [x] **Step I3.3**: Expose account-scoped `/api/v1/interviews` REST & SSE router (`backend/interview_api.py`), including server-tracked progressive hints (`POST /api/v1/interviews/{session_id}/hint`), mounted in `backend/main.py` with `.env.example` and `backend/requirements.txt` updates.
- [x] **Step I3.4**: Build Next.js App Router interview experiences: Interview Hub (`/interviews`), Setup Wizard (`/interviews/new`), Live Room (`/interviews/[id]` with `PrepWindowPanel` & `InterviewCodingWorkspace`), and Coaching Report & Replay (`/interviews/[id]/report`), plus entry links from `Navbar`, `JobDetailPanel`, and `/history`.
- [x] **Step I3.5**: Implement interview API clients (`frontend/src/lib/interviewApi.ts`, `frontend/src/lib/interviews.ts`) and strict TypeScript contracts (`frontend/src/types/interview.ts`).
- [x] **Step I3.6**: Add comprehensive backend test suites (`test_interview_db.py`, `test_interview_module.py`, `test_interview_orchestrator.py`, `test_interview_evaluator.py`, `test_interview_evaluation_report.py`, `test_interview_code_runner.py`, `test_interview_benchmark.py`, `test_interview_api.py`, `test_interview_speech.py`, `test_interview_research.py`, `test_interview_calibration.py`, `test_interview_phases_4_to_7.py`).

---

### AI Interview Phase 4: Streaming WebSocket ASR/TTS Speech Gateway (Completed)
- [x] **Step I4.1**: Implement `backend/interview_speech.py` and `POST /api/v1/interviews/{session_id}/speech-token` + bidirectional `WS /api/v1/interviews/{session_id}/live` (and `/speech/ws`) with strict single-use 60s `spt_` token validation, `mic_consent` enforcement, and backend proxy fallback.
- [x] **Step I4.2**: Implement `SpeechSessionCoordinator` with immediate `barge_in` TTS cancellation (`tts.stop`), `0.75–1.5x` speed clamping, `1x` free replay per turn, `< 0.55` low-ASR non-penalizing clarification & unscored fluency, and clean `speech_fallback` transitions preserving transcript segments.
- [x] **Step I4.3**: Wire consent-gated Fernet-encrypted audio storage (`POST /audio`, `GET /audio/{asset_id}`, `INTERVIEW_ENCRYPTION_KEY` isolated from `JWT_SECRET`, persisted across container restarts via `docker-compose.yml` `interview_audio_data` volume) with immediate deletion on `PATCH /consent` revocation or `DELETE ?scope=audio` and automated expiry cleanup (`purge_expired_interview_assets_and_evidence()` in `backend/worker.py`).

### AI Interview Phase 5: External Company Interview Web/Reddit Adapters (Completed)
- [x] **Step I5.1**: Implement compliant `BraveSearchDiscoveryAdapter`, `EmployerCareersAdapter` (`curl_cffi` `chrome120` + SSRF checks), OAuth `LicensedRedditAdapter` (`REDDIT_CLIENT_ID`/`SECRET`/`USER_AGENT`, `no_model_training`), and link-only `MediumLinkDiscoveryAdapter` / LeetCode-only company/role question discovery (`LeetCodeLinkDiscoveryAdapter` — non-DSA rounds surface verified LeetCode `#` numbers + links rather than asking fake DSA quizzes) (`backend/interview_research.py`).
- [x] **Step I5.2**: Integrate 8-pattern query generation, 12–18m -> 36m date window expansion, weighted credibility scoring (`High`/`Medium`/`Low`/`Generated`), generalized pattern extraction (`normalize_research_evidence()`), and 24h research bundle caching.
- [x] **Step I5.3**: Enforce `date_kind`, `confidence_label`, and `retention_expiry` governance with `GET /sources`, immediate excerpt scrubbing (`POST /sources/{source_id}/remove`), and active-only report rendering.

### AI Interview Phase 6: Live 2-Minute Progressive Web-Prep Streaming (Completed)
- [x] **Step I6.1**: Implement 5-stage progressive background preparation (`backend/interview_prep_worker.py`: `context_loaded`, `competencies_extracted`, `research_retrieved`, `questions_selected`, `plan_finalized`) streaming `prep.progress` and `prep.ready` SSE events into `PrepWindowPanel.tsx`.
- [x] **Step I6.2**: Support immediate `POST /api/v1/interviews/{session_id}/start` without blocking and enforce the Non-Mutation Checkpoint (`merge_plan_without_mutating_asked`) so already-asked questions are never overwritten.

### AI Interview Phase 7: Calibration, Evaluator Drift & Telemetry UI (Completed)
- [x] **Step I7.1**: Add `interview_human_reviews` and `interview_analytics_preferences` tables (`backend/interview_calibration.py`) plus admin-only endpoints (`POST .../human-review`, `GET /api/v1/interviews/calibration`) computing MAE, within-0.5 agreement, Pearson r, readiness-band agreement, version/question-type drift breakdowns, and `<20` / `MAE > 0.5` alerts in `/interviews/calibration`.
- [x] **Step I7.2**: Expose longitudinal candidate analytics (`GET /api/v1/interviews/analytics`, `POST .../analytics/opt-out`) with skill trajectories, 7-day priority competencies, replay improvement deltas, and consented aggregate cohorts enforcing `<20` cohort suppression (`SAMPLE_SIZE_THRESHOLD = 20`, `INSUFFICIENT_SAMPLE_DISCLAIMER`).
