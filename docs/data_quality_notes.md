# Data quality notes (Day 2)

Source: NHS England monthly A&E provider files (CSV), April 2019 to October 2026, 91 months, 91 files.
Checked against: NHS England's published England monthly time series (XLS, published 12 November 2026).

## What was checked

| Check | Result |
|---|---|
| Months present, April 2019 to October 2026 | 91 of 91, none missing |
| Column names across years | Changed. 2019-20 files use "Number of ..." prefixes; 2025 onward adds "Booked Appointments" columns. All mapped to one standard set |
| Stray empty columns | September 2024 file has blank "Unnamed" columns. Ignored |
| Provider rows vs the England total row inside each file | Within 0.5% for every month |
| Duplicate organisation rows, negative values, breaches above attendances | None found |
| Blank 4-hour figures for Type 1 departments | None |

## Finding 1: 15 trusts recorded zero breaches while in field testing

- 686 organisation-months (15 organisations, May 2019 to May 2023) have at least 1,000 Type 1 attendances and exactly zero attendances over 4 hours.
- This matches the NHS England note that fourteen trusts field-tested new urgent and emergency care standards between May 2019 and May 2023 and stopped reporting four-hour performance. The zeros mean "not reported", not "no waits".
- Left in, they inflate national 4-hour performance. January 2023: 74.9% with them, 71.8% without.
- Handling: rows are flagged (`suspect_zero_4h = 1`), never deleted. The `*_comparable` views exclude them.

## Finding 2: excluding those trusts matches NHS England's published series

Average absolute error in the national 4-hour percentage against the published series, in percentage points:

| Year | All types, flagged rows kept | All types, flagged rows excluded | Type 1, kept | Type 1, excluded |
|---|---|---|---|---|
| 2019 | 1.37 | 0.00 | 2.46 | 0.00 |
| 2020 | 1.31 | 0.11 | 2.24 | 0.04 |
| 2021 | 1.83 | 0.55 | 3.36 | 0.38 |
| 2022 | 2.61 | 0.59 | 4.90 | 0.38 |
| 2023 | 1.32 | 0.59 | 2.20 | 0.34 |
| 2024 | 0.56 | 0.56 | 0.31 | 0.31 |
| 2025 | 0.58 | 0.58 | 0.34 | 0.34 |
| 2026 | 0.49 | 0.49 | 0.23 | 0.23 |

- April 2020 matches the published figure exactly once the trusts are excluded: 90.44% against 90.44%. With them kept it is 91.48%.
- 2019 matches exactly in every month once they are excluded.
- Decision: use the version that excludes flagged rows for all trend, SPC and forecast work.

## Finding 3: from 2021 our attendance totals sit below the published ones (open)

- 2019: attendances match the published series exactly.
- From 2021, summed provider attendances are lower than published by roughly 2% for Type 1, 1% for Type 2 and 5 to 7% for Type 3. In total this is about 3 to 3.6% (January 2023: -3.6%; October 2026: -3.1%).
- Our national 4-hour percentage differs from the published one by about 0.5 percentage points on average from 2021 (0.49 to 0.59 across years). In the three months compared one by one (January 2023, January 2024, October 2026) ours was lower by 0.46 to 0.67 points. The direction has not been checked for every month.
- Cause not established. The published file describes itself as an "estimated total" of booked and non-booked attendances, so it may include estimates or sources that the monthly provider files do not. This has not been verified and should be confirmed in the NHS England definitions before anything is claimed.
- Handling: provider-level analysis uses the cleaned provider data; national headline series use the published England time series where an official figure is needed. Both are shown together on the dashboard with this gap stated.

## Limitations to carry into the README

- Provider data under-counts published national attendances by about 3% from 2021.
- The 15 field-test trusts are excluded from the comparable series for May 2019 to May 2023, so trust-level comparisons for those organisations in that window are not possible.
- Monthly files are revised after publication. The pipeline hashes each file so a revised month is detected and reloaded.
- Checks were run on the files as downloaded on 3 December 2026.
