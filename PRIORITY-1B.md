# Priority 1B – WTO data and PostgreSQL

This draft builds on PR #1. It does not merge or deploy either stage. No production database was accessed. The local tests use synthetic inputs in disposable databases only. No observations from WTO have been retrieved or verified here.

## Source register

[WTO API portal](https://apiportal.wto.org/apis) is the catalog supplied by the owner. The active cloud policy blocked outbound requests before provider verification. The two candidate API paths below come from the existing repository. Neither product availability, schema, authentication, publication rights, subscription limits, update frequency nor history coverage has been confirmed against the portal. Do not enable publication until these are checked. There is no assumption of a free license.

|Source|Purpose|Implementation and limits|
|---|---|---|
|ePing, /eping/notifications/search|SPS/TBT notifications|HTTPS with WTO_API_KEY in subscription header, no redirects. Up to six 50-row pages per live run. Hourly polling, five-minute retry on failure. No guarantee of newest-first ordering or exhaustive coverage. Backfill uses explicit date windows.|
|TimeSeries, /timeseries/v1/data|Saudi indicator observations|Operator-requested sample of up to 100 requested rows, reporting economy 682. Requires ENABLE_WTO_SERIES=1, PostgreSQL, key and approved indicator. Limited results only. The separate legacy tariff proxy stays off by default and is not used for the dashboard.|

Before live testing, allow apiportal.wto.org and api.wto.org over HTTPS. Bind WTO_API_KEY securely to api.wto.org only. Check the actual operation definitions, required product subscriptions, data terms and quotas. Use a private staging instance. Compare a small official sample by symbol, date, member, revision, deadline, indicator, reporter, partner, product, period, unit and observation value. Validate source links, nomenclature and pagination before treating any data as reliable. A successful HTTP response alone does not validate trade data. No QRS or additional product is assumed.

## Setup

Use Python 3.12 with requirements.txt and PostgreSQL (tested on 16 locally). Keep one Gunicorn worker. When DATABASE_URL is absent the 1A in-memory mode remains available. It has no persistence. In database mode use a private socket or a TLS connection with verified identity. Configure the database URL outside version control. Use separate migration and application identities. Do not use a production database for development.

1. In a new development database run `python -m flask --app app migrate`. The command serializes migrations with an advisory lock, checks previously applied file hashes and applies pending SQL transactionally. No automatic schema change on web startup. Migration 001 adds source, run, version, membership, credential and access audit tables. Migration 002 preserves document order within each run.
2. Provision high-entropy operator tokens locally with `python -m flask --app app operator NAME ROLE`. Supply a unique randomly generated token of at least 32 characters through the hidden prompt. SHA-256 digests only are stored. Running the command again rotates the token. Use `python -m flask --app app revoke NAME` to disable it. These administrative commands require a trusted database identity. Restrict the web identity to schema usage, reading source and role records, inserting audit records, reading/inserting versions and membership, reading/inserting/updating runs and necessary sequence access. Do not grant schema or account administration to the server.
3. The analyst role permits AI routes, operator permits refresh, diagnostics and series imports, and admin permits both. Authorization uses bearer tokens, and database mode ignores the old OPERATOR_TOKEN. Use private HTTPS. AI remains subject to separate transfer and cost approval. Public access is limited to public data use cases. This is an interim service credential model, not full exporter accounts, OIDC or government identity management. Do not ingest restricted material.
4. Start with `gunicorn app:app --bind 127.0.0.1:3000 --workers 1 --config gunicorn.conf.py`. Check /api/health, /api/ready and /api/sources. SQL mode restores the last successful live snapshot as stale until a refresh succeeds. A failed database readiness probe returns 503. Liveness alone does not demonstrate storage or WTO availability.

## Data contracts and operation

- GET /api/sources returns portal and candidate paths, persistence mode, latest 30 attempts and the latest imported series sample. The Arabic settings panel displays these. POST /api/wto/series accepts JSON fields indicator and year. It requires approved access. Unknown Dataset shape, wrong reporter, indicator or year, missing units, non-finite values and conflicting dimensional keys fail closed. Series samples are not ranked or treated as verified tariff values.
- GET /api/notifications/history?id=DOCUMENT_ID returns up to 100 sightings with source URL, run ID, SHA-256 checksum and parsed record. The interface links to this history from stored notices and leads. Historical parsing uses current deadline rules. Original JSON objects are retained in the database. Hashes cover sorted compact JSON for each observation, not raw transport bytes.
- `python -m flask --app app backfill YYYY-MM-DD YYYY-MM-DD` archives up to 31 inclusive days and 100 pages per request. Date mismatches and over-limit windows fail. Historical runs never replace the live snapshot. Review quotas before bulk requests. Split larger intervals and validate counts. Live polling repeats the bounded request and writes only new content versions. It is not a provider cursor or full historical synchronization.
- Rows are versioned by source, logical key and payload hash. Each successful run records membership and order in the same transaction. Failed runs cannot replace the last good snapshot. An interrupted process can leave a running row. Inspect worker logs and confirm the process has terminated before reconciling such attempts. Monitor repeated failures, limited coverage, old timestamps and storage growth. Alerts, retention policy, encrypted scheduled backups and source-specific watermark support remain open.

## Verification, recovery and rollback

Use a disposable local PostgreSQL cluster with PGHOST set to its private Unix socket directory, PostgreSQL tools on PATH, and a role allowed to create test databases. Run `sh tests/postgres.sh` with BROWSER_PYTHON pointing to the interpreter with Playwright for the browser restore check. It creates two random databases, uses test-only provider mocks, applies migrations twice, runs 19 tests, dumps to a private temporary file, restores to the second database, compares ordered membership and payloads, and optionally starts isolated Gunicorn for Chromium. Test artifacts remain in the disposable environment. Run `sh tests/browser.sh` separately for the in-memory responsive suite.

For any later authorized rollout record a pre-change backup with pg_dump -Fc, secure it with encryption and restricted access, test pg_restore --exit-on-error into a separate empty database and compare data, permissions and health before cutover. Production migrations require a separate approval. Roll back by stopping the new worker and reverting to the prior release and configuration. Keep new tables intact for investigation. Do not silently fall back to shared operator access or erase imported history. Restore from the prior backup to an isolated instance if necessary. No destructive down migration included.

## Progress matrix

|Module|Existing status|Issue|Change|Implementation status|Test results|Remaining limitations|
|---|---|---|---|---|---|---|
|PostgreSQL|Process memory|Restart loss|Migrations and atomic snapshots|Tested — Passed|Local persistence, outage and rollback|Local only|
|WTO ePing|Bounded polling|No history|Versioning, backfill, stale recovery|Requires External Access|Fixture tests passed|Portal, key, contract and rights|
|TimeSeries|Disabled tariff proxy|No durable observations|Guarded Saudi samples|Requires External Access|Fixture checks passed|Indicator and live schema validation|
|Access|Shared gate|No distinct scopes|Hashed scoped tokens and authorization audit|Tested — Passed|Scope and revocation checks|No full user identity or production security review|
|Recovery|None|No drill|Dump and restore comparison|Tested — Passed|Restored browser history and sample|No hosted backup plan activated|
|Arabic interface|No source history|No provenance view|Settings and version details|Tested — Passed|Three widths and restored mobile workflow|Fixture data only|
|Release and priority 2|Pending|Source gates outstanding|Separate review|Requires User Approval|No deployment|No production authorization|

## Supplied API catalog update

The supplied Word list has 26 distinct route templates. Its data endpoint occurs twice and hs_version appears twice in the product query. Each is registered once. The supplied Python client uses settings and logger imports absent from this Flask app, follows redirects and uses plain HTTP for TimeSeries. The platform reuses its existing server-side HTTPS requests client, blocks redirects and sends the subscription key only in the header to api.wto.org. No uploaded code is executed or installed. The client reads a configured key and does not supply one.

|Group|Paths|Use|
|---|---:|---|
|ePing|2|Notification search and member lookup|
|QRS|6|HS editions, members, notifications, products, restrictions and detail by ID|
|TimeSeries|17|Observations, count, metadata, indicators, classifications, territories, reporters, partners, units and reference tables|
|TFAD|1|Procedures, contacts and single-window information|

The client associates ics, freeText, page and pageSize with notification search. These appear on a separate line after members in the document. The implementation follows the client here. The client language E replaces the old numeric default for ePing. Set WTO_EPING_LANGUAGE to override it after checking the provider contract. The time-series data route requests JSON only and requires ENABLE_WTO_SERIES=1. The application makes no automatic claims about tariffs, Saudi trade flows, regulatory coverage or indicator meanings based on these templates.

Use the settings panel with an operator credential. Choose an operation, fill its identifiers and filters, and request one page. Confirm member and product identifiers with the corresponding reference operations. Enter multiple TFAD countries separated by commas. Table previews include up to 50 rows and 12 columns. Inspect the complete returned JSON for other fields. A response larger than 4 MB after JSON re-encoding is rejected. No paid products are enabled by this change.

GET /api/wto/catalog exposes only definitions. POST /api/wto/lookup accepts path, params and optional archive. POST /api/wto/archive/<run> retrieves a saved result with parameters and checksum. The two POST routes require operator or admin privileges, or OPERATOR_TOKEN in memory-only mode. Saving is opt-in and requires migration 003 via the migration command above. Use only public parameters and data approved for storage. Each saved query counts as a single response document. The archive retains complete JSON values separately from normalized notification and indicator imports. Failed archive attempts may retain request parameters for diagnostics. Rollback to the previous 1B revision leaves archived rows intact.

|Module|Existing status|Issue|Change|Implementation status|Test results|Remaining limitations|
|---|---|---|---|---|---|---|
|WTO catalog|Two candidate operations|Missing reference and restriction queries|26 templates and Arabic query form|Requires External Access|All paths matched the supplied list. 24 local suite tests passed with simulated provider responses. Three widths and PostgreSQL restore passed.|Proxy blocked the portal and API. No credential active. Official contracts, usage rights and returned values remain unverified.|

## Live development verification update

This supersedes the initial connectivity limitations above for the operations listed below. Network access and a server-side WTO credential were available for this run. No credentials or live database contents were committed.

- The TimeSeries reporter lookup returned 682 and SAU. Numeric lang=1 succeeded where E returned 400. The indicators endpoint confirmed ITS_MTV_AX, annual merchandise exports by product group in million US dollars.
- Authenticated imports for Saudi Arabia returned 18 rows each in 2024 and 2025. Both matched the independent data_count operation. The public dashboard uses only reporter 682, partner 000, annual period A, product TO and unit USM. No subgroup summation. GET /api/saudi-exports compares the latest two stored years only when consecutive. PostgreSQL and the rendered view showed 305499 and 311992 million US dollars and 2.13% growth. These SITC groups do not establish HS-level opportunities.
- TFAD returned the Saudi record using numeric countries[]=682. The response was archived privately. TimeSeries HS_A_0010 with pc=080410 returned the 2023 Chinese simple average MFN ad valorem duty for dates. This is neither a Saudi preferential rate nor a current customs quote. The supplied TRF_0010 and HS_X_0040 searches returned 204. Product codes were rejected under spc. The existing opt-in tariff route retains its 2023 scope.
- ePing and QRS requests returned Cloudflare HTTP 403 pages. No notifications or restriction records were ingested. Only the requests listed here were checked live. Licensing, production access and broader coverage remain unverified.
- The imports used an isolated development database and temporary ENABLE_WTO_SERIES=1 and ENABLE_WTO_TARIFFS=1 process settings. To reproduce, configure a migrated development database, provision an operator, enable series and import ITS_MTV_AX separately for 2024 and 2025 through settings. The CSV is a separate local deliverable. The deployment will need its own imports.
