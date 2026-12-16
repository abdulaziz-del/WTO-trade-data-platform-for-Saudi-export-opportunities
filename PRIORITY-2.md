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
