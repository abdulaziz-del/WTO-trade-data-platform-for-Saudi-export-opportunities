# Priority 1A review and operations

Baseline `9503aa3`. Scope covers the existing Flask app and Arabic interface. No database migration, host change, account provisioning or new paid service. Keep one worker. A second worker would have independent cache state and rate limits.

## Run locally

Use Python 3.12 and an isolated virtual environment. From the repository root run the following commands with the environment active.

```sh
python -m pip install -r requirements.txt
python -m pip check
gunicorn app:app --bind 127.0.0.1:3000 --workers 1 --timeout 120 --config gunicorn.conf.py
```

The Procfile binds the host-provided PORT. Gunicorn starts the refresh thread after worker initialization. For development, python app.py also starts it. Other WSGI servers must call startup once per process. Avoid preloading and multiple replicas. The old self-ping using RENDER_EXTERNAL_URL is no longer required. Check hosting sleep and restart policies before rollout.

## Settings and data boundaries

- With no keys, the dashboard is available, source status is unconfigured, last success is null and live lists are empty. Use the examples checkbox for the original seven records and tariff rows. They remain unverified and excluded from statistics. Replace any old smoke check expecting seven default results or a successful sync without a key.
- WTO_API_KEY enables ePing polling. With a successful response, the next poll runs in one hour. On failure it retries in five minutes. Snapshots are process-local and lost on restart. The last successful snapshot survives a failed request in the same process. Up to six pages of 50 rows are requested. A capped sample is marked limited. Coverage and upstream schema require validation with authorized access.
- ENABLE_WTO_TARIFFS defaults off. Leave disabled until the HTTPS TimeSeries endpoint, subscription, 2023 indicator and classification are verified. The separate live API does not populate the static comparison table.
- Operator actions require OPERATOR_TOKEN, a high-entropy, operator-only server environment value. Use a private HTTPS deployment with trusted operators. Supply the same value in the settings password field for the active page only, or use an Authorization Bearer header. Never enter provider keys in the browser. Clear the field or reload after use. This temporary shared gate does not provide identity, roles or auditability. Use secure server secret storage and rotate through the host.
- CLAUDE_API_KEY is additionally required for AI. Leave unset pending explicit cost and transfer approval. Only send authorized public information. AI output is unverified. The configured model, billing and live output quality were not tested. Two-second process-wide request spacing for AI and individual external endpoints and 30 seconds for refresh are basic throttles. Budget enforcement and per-user quotas remain outstanding.
- The same-origin UI uses dedicated static assets. Recheck any external API consumers, framing, CSP, CORS, changes to GET refresh and removal of diagnostic key flags before rollout.

## HTTP changes

|Method and path|Expected behavior|
|---|---|
|GET /api/health|200 for liveness, source state, active refresh, cached counts and UTC success time. No credential flags.|
|GET /api/ready|200 for current source snapshot. 503 for starting, limited, stale, failed or unconfigured. Use liveness for process restarts.|
|GET /api/stats|Counts only the current stored sample, including unscored preliminary leads. Inspect source and cached_at before interpreting zeros.|
|GET /api/notifications|Positive page and rows, capped at 100 per page. Optional type SPS/TBT, status open, keyword and member. The client follows pages within a snapshot.|
|GET /api/opportunities|Open notice matches, nullable scores and priorities, verified false. Optional country, type and min_score from 0 to 100. examples=1 switches to legacy examples only.|
|GET /api/tariffs|Unavailable by default. examples=1 explicitly requests historical display values.|
|GET /api/wto/live-search|One search page. Accepts page, domainIds, documentSymbol, distributionDateFrom/To, countryIds, hs and freeText.|
|GET /api/wto/tariffs-live|Opt-in HTTPS proxy for reporter and comma-separated hs codes.|
|POST /api/refresh|Operator only. 202 means queued. Poll health for the outcome. GET refresh and notification refresh query no longer mutate state.|
|GET /api/test|Operator-only ePing check.|
|POST /api/analyze, /api/analyze-opportunity, /api/translate|Operator-only JSON. Supply public notice or opportunity with title, or text for translation. Max body 32 KiB.|

Errors include invalid input (400), bad authorization (401), busy (409), throttled (429), upstream failure (502) and disabled service (503). Display timestamps and coverage with all results. Notification status uses the UTC calendar date and explicit closure. Historical deadlines, code matching, tariff classifications and legal applicability still need authoritative validation.

## Reproduce checks

```sh
python -B -m unittest discover -s tests -v
sh tests/browser.sh
```

The backend tests use the standard library and app dependencies. The browser suite needs Playwright for Python (tested with 1.62.0) and Chromium. Set BROWSER_PYTHON if installed in another environment. The script starts an isolated local Gunicorn process on a free PORT (default 31591), unsets integrations and stops that process on exit. Test responses are isolated to test clients. No paid calls are necessary.

## Progress matrix

|Module|Existing status|Identified issues|Required changes|Implementation status|Test results|Remaining limitations|
|---|---|---|---|---|---|---|
|Startup and refresh|Preloaded cache|Empty worker and false success|Worker hook, snapshot and readiness|Tested — Passed|Gunicorn cold start and failure tests|One process, no persistence|
|API and security|Open actions|Unsafe boundaries|Token, validation, HTTPS, CSP and throttling|Tested — Passed|Local contract tests|No RBAC or independent security review|
|Arabic interface|Six panels|Broken clicks and mobile menu|DOM events and responsive controls|Tested — Passed|Chromium 1440, 768 and 390|No physical device or accessibility certification|
|Examples and leads|Hardcoded scores|Misleading totals|Opt-in examples, unscored leads|Tested — Passed|Isolation and filters|No verified opportunity engine|
|WTO and AI|Existing integrations|Unverified contracts|Provider validation|Requires External Access|Simulated success and failure only|Live credentials, licensing and approvals|
|Production|Host unknown|No staging evidence|Hosted verification|Requires User Approval|Unrun|No deployment|
|Priority 1B and later|Audit roadmap|Persistence, intelligence, governance|Separate authorization|Not Started|Unrun|Outside 1A|

The suite passed 13 backend tests and three viewport runs. Before release check live source contracts, licensed data, stale states, deployment logs, TLS and external API compatibility. Do not interpret passing local tests as production approval.

## Rollback

While unmerged, close the draft and leave main unchanged. For an authorized future release retain the prior build, dependency set, Procfile and host settings. Restore those together after approval, restart one worker and verify the root and health response. Keep WTO and AI credentials disabled on the old build because of its insecure tariff transport and public cost-bearing routes. Expect the prior unverified display constants and startup issues to return. No database rollback applies.
