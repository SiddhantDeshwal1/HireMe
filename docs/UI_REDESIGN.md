# HireMe UI redesign implementation

The first implementation replaces competing job views and promotional styling with shared job content, compact controls, clear account states, and truthful request feedback. Existing filter work was retained. No dependencies were added.

## Engineering scope

Policy: implementation; deep planning; dependency context; impact-based verification; parallel agents for job flows, profile/onboarding, and visual foundations, with integration owned by the primary agent. Writes are scoped to frontend UI/API/session code, the account/profile/resume backend paths needed by that UI, regression tests, and repository documentation. Existing scraper, geographic-query, launcher, and unrelated user edits are preserved.

## Route coverage

| Route | Behavior |
| --- | --- |
| `/` | Plain sourcing explanation, direct browse action, optional preferences. |
| `/explore` | URL-driven filters, shared job rows/details, mobile detail links, real empty/error states, explicit offline examples. Mobile filters collapse into a bounded panel; short windows allow document scrolling to retain usable list space. |
| `/dashboard` | Compatibility redirect to Explore preserving query parameters. |
| `/jobs/[id]` | Shared detail content with validated list return context, retry, closed/missing/sample states. |
| `/saved-roles` | Account-scoped browser shortlist, filtered selection, missing/failed records, native mobile links, scroll restoration. |
| `/saved` | Existing redirect to Saved jobs retained. |
| `/onboarding` | Optional resume, manual preferences, keyboard selections, final review, device-local preference save. |
| `/profile` | Current account only, real loading/retry, blank unknown fields, labeled editable data, saved/dirty feedback, resume parsing errors. |
| `/history` | Applications table and mobile list, truthful account data, filters, confirmed removal. |
| `/admin` | Administrator-only telemetry requests, live/stale/unavailable states, precise pending/success/error actions. |

## Shared behavior

- Native scrolling; browser-relative type scale; system font stacks; neutral semantic theme tokens; shared focus and reduced-motion behavior.
- Desktop navigation and accessible mobile/account menus. Accessible login and application-confirmation dialogs. Placeholder footer destinations removed.
- A shared text wordmark replaces duplicated briefcase tiles. Employer assets keep their proportions; logo lookup checks actual domain boundaries and exact known aliases. Failed image state resets by source.
- Authentication restores from the server bearer session, not a cached user label. Registration is explicit. Failed login cannot create a local or server account. Sign-out resets local identity and pending applications.
- Preferences, shortlist IDs, and report acknowledgments use per-account browser storage. They do not promise cross-device synchronization. Existing matching legacy data can migrate without assigning another user's data.
- Profile, resume, applications, and scraper actions never fabricate successful responses. Account endpoints derive ownership from the authenticated user. Scraper controls require an administrator. No wider authorization audit of saved-job or webhook APIs was performed.
- Application confirmation is bound to the account that opened the employer site and retains failed submissions for retry. Closed and example jobs have no Apply action.
- Resume extraction rejects unreadable, empty, unsupported, or oversized uploads before mutation; unknown skills and experience are not invented. Unknown experience remains unset rather than replacing prior user data.
- Product copy describes operations and missing data directly. Employer-authored job descriptions remain distinct from product copy.

## Verification

Executable regressions live in `backend/tests/test_account_endpoints.py`, `backend/tests/test_profile_defaults.py`, `backend/tests/test_resume_analysis.py`, `backend/tests/test_resume_endpoints.py`, `frontend/src/components/explore/jobNavigation.test.mjs`, and `frontend/src/lib/auth.test.mjs`. Final integration results: 102 backend tests passed; 8 navigation and 9 authentication regressions passed; TypeScript passed; ESLint reported 0 errors and 7 effect-related warnings; the production webpack build passed; 18 Chromium interaction checks passed with no runtime exceptions. A final targeted dark-theme check measured saved-action text at 8.80:1 and employer-link text at 10.06:1 against their composed backgrounds. A 780 × 437 window retained a scrollable job list and document overflow rather than collapsing the list. Browser interactions use controlled backend fixtures; they do not exercise live employer applications or trigger scraping.

Current review screenshots use the `docs/screenshots/ui-` prefix. Original screenshots remain as historical references. Screenshots cover light/dark Home and Explore, mobile job details, Profile, Saved, Applications, application retry, onboarding, and preference review.

## Remaining identity work

A new custom logo concept family, chosen mark, and favicon kit remain a separate design deliverable. This implementation standardizes the existing product name and employer-logo behavior without claiming a completed identity redesign. Existing persisted sample profile values are not deleted automatically because they cannot safely be distinguished from intentional user data.
