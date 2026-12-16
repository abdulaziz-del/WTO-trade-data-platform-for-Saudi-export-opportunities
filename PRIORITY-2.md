# Market screening pilot

Stacked on Priority 1B. This is a research filter. No sales forecasts, HS-level recommendations or final opportunity scores are issued.

## Reproduction

Use an isolated development database and the setup in PRIORITY-1B.md. Apply migration 004 with `python -m flask --app app migrate`. It adds a source tag for market snapshots. With secure WTO_API_KEY, DATABASE_URL and ENABLE_WTO_SERIES=1 run `python -m flask --app app sync-markets 2025`. Import is manual. GET /api/markets reads the latest successful snapshot. Refresh the browser after import. For rollback revert the branch and retain archived data. There is no production migration or deployment in this review.

## Coverage and method

Source is https://api.wto.org/timeseries/v1/data with its data_count companion. Each run records its queries and original observations. For 2024–2025, the WTO returned 252 annual import rows (ITS_MTV_AM) and 324 export rows (ITS_MTV_AX). Both matched the separate source counts. One request per series, maximum 500 each. Reject duplicates, missing totals, mismatched dimensions or incomplete counts. Availability of a subgroup is required on both sides. No interpolation or substitution.

The seven pilot markets are China, India, Japan, Korea, UAE, Egypt and the US. Selection is illustrative, not a ranking. Compare reported world imports for each market in millions of USD with the previous year. No growth rate for zero base. The 17 SITC3 groups overlap. Do not add them. Saudi revealed comparative advantage equals the group's share in Saudi merchandise exports divided by its share in world merchandise exports, using the current year and TO totals. Compare only records with world partner 000. Peer exports show scale among the seven economies and cannot establish supplier market shares in a specific destination.

The initial research filter requires positive growth rounded to two decimals and unrounded RCA at least 1. Exclude flagged inputs, stale runs (90 days, more than two calendar years behind or a newer failed run) and missing evidence. This first screen yielded 12 out of 119 comparisons. All 17 UAE comparisons had source estimates. The 90-day rule and markets are pilot choices subject to review. Revalidate data before relying on a downloaded snapshot.

## Progress matrix

|Module|Existing status|Issue|Change|Implementation status|Test results|Remaining limitations|
|---|---|---|---|---|---|---|
|Screening|Saudi totals only|No comparable demand|WTO batch, growth and RCA|Tested — Passed|29 tests including DB integration, three viewport checks and live mobile filter|Annual groups, selected markets|
|Competitive scale|No peer comparison|No destination shares|Group exports to world|Tested — Passed|Live records rendered|Bilateral data still needed|
|Eight-factor scoring and eligibility|No verified decisions|Incomplete evidence|Keep score null and actionable false|Blocked|Withholding covered in tests|HS6 flows, market access, certification, sanctions, origin, capacity, logistics, policy risks and historical calibration required|
|Regulatory evidence|ePing and QRS|Cloudflare 403 on this run|No inference from absent responses|Requires External Access|Live checks denied|Obtain provider-supported access or licensed extracts|

Run tests/postgres.sh and tests/browser.sh as documented in PRIORITY-1B.md. Do not interpret estimates, growth or RCA as proof of addressable demand, origin or preferential treatment. Public redistribution terms still need review.

## HS6 tariff follow-up

Apply migration 005 with the same migration command. For a licensed development account and a migrated database set ENABLE_WTO_TARIFFS=1 and run `python -m flask --app app sync-tariffs 2025`. This reads the three calendar years ending in the argument, checks the WTO count, and archives one bounded snapshot. GET /api/tariffs defaults to the latest archived rates. Original examples remain opt-in. The dashboard uses the last requested year and the tariff panel offers all three. For rollback restore the preceding application revision and leave the snapshots intact.

|Module|Existing status|Issue|Change|Implementation status|Test results|Remaining limitations|
|---|---|---|---|---|---|---|
|HS6 MFN|Static examples and single lookup|No historical comparisons|Archive and compare seven HS codes across seven markets|Tested — Passed|77 rows matched the 2023–2025 count, 75 numeric and two null. 32 tests plus restored and responsive browser checks passed.|HS_A_0010 simple ad valorem averages only. HS edition unspecified. No origin-specific preference or landed cost.|
|Regulatory and bilateral flows|Access restricted|403 on QRS and ePing retry, cloud network denied UN Comtrade|Requested comtradeapi.un.org in environment draft|Requires External Access|No new trade-flow or regulatory claims|No automatic mapping of SITC groups to HS codes|

No rows returned for the 2026 count for this selection. A missing market/year is not zero. US crude petroleum values for 2023 and 2025 are null. Do not infer regulatory clearance or adjust the research signal from these tariffs.

## Bilateral pilot update

UN Comtrade access is now available for the public preview on comtradeapi.un.org. No WTO key is sent to this host. Apply migration 006 via the existing migration command on a development database. This extends the source check to the single UN endpoint. With DATABASE_URL set, run `python -m flask --app app sync-comtrade 2025`. The CLI fetches each of seven products separately for each of two calendar years. It spaces calls, handles 429 responses and splits requests reaching the preview cap. GET /api/bilateral reads the last published batch. Public redistribution and sustained quota requirements need separate review. Roll back by restoring the prior app build and keeping the archive.

The UN preview uses area codes 699 and 842 for India and the US in this sample. Do not join to the WTO reporter codes without a crosswalk. The import uses H6 (HS 2022), annual goods imports, all customs procedures, all modes, secondary partner zero and primaryValue in USD. The denominator is the reporting area's world import value for one product and year. Require agreement between partner sum and world aggregate within the larger of USD 1 and one part per million. Leave missing Saudi partner rows blank. Show change in percentage points for paired shares. Leading other partners exclude world and Saudi Arabia. These are importer-reported flows and can differ from exporter statistics. No HS-to-SITC mapping or automatic approval of a commercial opportunity is inferred.

|Module|Existing status|Issue|Change|Implementation status|Test results|Remaining limitations|
|---|---|---|---|---|---|---|
|Bilateral flows|Previously blocked|No supplier shares|Public preview and stored observations|Tested — Passed|2,783 rows, 42 product/market pairs balanced for both years, 32 Saudi values in 2025 matched a separate partner-only UN query|No UAE records returned, 10 pairs lacked 2025 Saudi rows|
|Arabic comparison|Aggregate peer scale|No market-specific ranks|HS6 filter, top other partners, shares and changes|Tested — Passed|36 tests, restored browser checks and live desktop/mobile filter checks|Manual snapshots only, market eligibility and regulatory evidence still pending|
