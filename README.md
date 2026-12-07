# NHS A&E four-hour performance: pipeline, SPC charts and forecast check
**Live dashboard:** https://nhs-ae-pipeline-dashboard.streamlit.app/

A small, reproducible pipeline that turns NHS England's monthly A&E files into a checked SQL database, then reports four-hour performance with statistical process control (SPC) charts and a forecast whose accuracy is tested before it is trusted. A Streamlit dashboard sits on top.

Data: April 2019 to October 2026, 91 monthly files, 18,940 organisation rows. Everything runs from scripts, and the raw files are stored unchanged with a hash so revised months are detected.

![England four-hour performance, SPC chart](docs/figures/spc_england_all.png)

![England forecast to March 2027](docs/figures/forecast_england_all.png)

## What it found

All numbers below are from the scripts in this repository. Where a result is uncertain, the caveat is next to it.

- **Four-hour performance fell and has only partly recovered.** The England series (all A&E types) ran at a mean of 84.1% before the pandemic (April 2019 to February 2020), fell to 65.2% in December 2022, and reached 77.1% in March 2026 against a 78% target. The latest month in the data (October 2026) is 74.0%.
- **After April 2023 there is a sustained shift above the 2023 baseline.** The baseline year (April 2023 to March 2024) has a mean of 72.2%. Every signal after the baseline year is above the mean, 14 months are above the upper limit (74.9%), and performance rose between February and March in 2024, 2025 and 2026. That fits the incentive months marked on the chart, but the chart cannot show that the incentives caused it. September and October 2026 were back inside the limits.
- **Northern Care Alliance (organisation code RM3)** had a baseline mean of 63.9% (limits 58.5% to 69.4%), about 8 points below England. All 32 months from March 2024 are above that mean and the last eight months are above the upper limit. At the latest month the trust is at 71.2% against 74.0% for England.
- **A national forecast to March 2027 is 77.5%** (95% interval 72.7% to 82.2%), with about a 3% chance of reaching the 82% target on a normal approximation. A seasonal ARIMA model beat naive baselines in validation (mean absolute error 1.10 points against 1.54). The model holds no information about interventions, so this shows what recent behaviour implies and not what a policy push could do.
- **The trust-level forecast is not relied on.** With 43 months of history, SARIMA lost to a naive baseline (error 2.71 against 1.45), and with 61 months it only tied (2.05 against 2.08). The dashboard marks it "not validated".
- **Raw files need care.** Fifteen trusts reported zero four-hour breaches while seeing 1,000 or more Type 1 attendances a month, in 686 organisation-months between May 2019 and May 2023. This matches the field-test period described by NHS England. Left in, they raise the national figure (April 2020: 91.5% with them, 90.4% without, published 90.4%). The pipeline flags them and leaves them out of the comparable series.
- **The provider files do not match the published series exactly.** From 2021 they give about 3% fewer attendances, and their four-hour percentage differs by about 0.5 points on average. The cause is not established, so the national headline uses NHS England's published England series and the provider files are used for trust-level analysis.

## Findings to decisions

| Finding (from a scoping literature review, not yet verified source by source) | Decision in this project | Status |
|---|---|---|
| Definitions change (all types, Type 1, provider or acute footprint) | Every series is labelled with its definition; the data dictionary records the clean names | Done |
| Monthly figures are revised and recent months are provisional | Raw files kept unchanged, SHA-256 hash per file, changed files reloaded | Hash check done; provisional-month flag not yet built |
| SPC separates signal from noise | XmR charts with four signal rules, two baselines, direction markers | Done |
| A simple SARIMA model matched machine learning in one 2026 study | Naive and seasonal naive baselines plus two SARIMA models, rolling-origin validation; machine learning not tried | Done |
| Targets differ by year (78% for March 2026, 82% for March 2027) | Each target line is labelled with its year; source for the dates still to be added | Partly done |
| Open aggregate data cannot explain why performance changes | No causal claims; incentive months shown as annotations only | Done |

## Quick start

Python 3.12 or later. On Windows the Python launcher is `py`.

```
py -m pip install -r requirements-pipeline.txt
py src/download_ae.py 2019-20 2020-21 2021-22 2022-23 2023-24 2024-25 2025-26 2026-27 --timeseries
py src/ingest.py
py src/clean.py
py src/compare_published.py
py src/spc.py
py src/forecast.py
py src/export_dashboard_data.py
py -m streamlit run app.py
```

The first run downloads about 90 files. `data/` is not stored in Git and is rebuilt by the scripts. For a trust, find its code with `py src/series.py find "northern care"`, then run for example:

```
py src/spc.py --source trust --org RM3 --start 2023-04 --phase 2023-04:2024-03
py src/forecast.py --source trust --org RM3 --train-start 2023-04
```

## Repository layout

| Path | What it does |
|---|---|
| `src/download_ae.py` | Finds each month's CSV on the NHS England year pages and saves it as `ae_YYYY_MM.csv` |
| `src/ingest.py` | Loads each CSV unchanged, as text, into SQLite and logs a hash per file |
| `src/clean.py` | Maps changing column names to one set, flags unreliable rows, builds checks and views |
| `src/compare_published.py` | Checks the provider files against NHS England's published England series |
| `src/series.py` | Loads a monthly series (England or one trust) for the SPC and forecast scripts |
| `src/spc.py` | XmR charts with four signal rules and two baselines |
| `src/forecast.py` | Naive, seasonal naive and SARIMA models with rolling-origin validation |
| `src/export_dashboard_data.py` | Writes the small CSV files the dashboard reads |
| `app.py` | Streamlit dashboard: England, one trust, all trusts, forecast, data quality, about |
| `docs/` | Data quality notes and figures |
| `dashboard_data/` | Compact CSV files for the dashboard |

## Tools

| Purpose | Tool |
| --- | --- |
| Language | Python 3.14.2 (Windows) |
| Data handling | pandas 3.0.1, NumPy |
| Storage | SQLite (raw text tables with a SHA-256 hash per source file, plus the cleaned `ae_monthly` table) |
| Statistics | SciPy; XmR control limits calculated in `src/spc.py` |
| Forecasting | statsmodels (SARIMA), with naive and seasonal naive baselines |
| Charts | matplotlib |
| Dashboard | Streamlit 1.68.0, pyarrow 26.0.1 |
| Reading NHS England Excel files | xlrd, openpyxl |
| Testing the dashboard | Streamlit AppTest, run on synthetic data |
| Version control | Git and GitHub |

Dashboard-only dependencies are in `requirements.txt`. The full pipeline (download, ingest, clean, SPC, forecast) needs `requirements-pipeline.txt`.

## Method notes

- **SPC.** Individuals and moving-range (XmR) charts. The mean and limits come from a baseline period, with limits at the mean plus or minus 2.66 times the average moving range. Signals: a point outside the limits, seven points on one side of the mean, seven points rising or falling, and two of three points beyond the 2-sigma line. Rule names follow the NHSRplotthedots package; the thresholds have not been checked against its documentation line by line. The baselines (April 2019 to February 2020 and April 2023 to March 2024) are the analyst's choice, and both contain signals, so the means and limits are rough.
- **Forecast.** Models are compared by expanding-window validation (at least 36 months of training, 1 to 5 months ahead, refitted at every origin). A SARIMA forecast whose error is larger than a naive baseline is marked not validated.
- **Reconciliation.** The provider files are compared month by month with NHS England's published England time series. Details are in `docs/data_quality_notes.md`.

## Limitations

- Open aggregate data cannot explain why a trust performs as it does, and supports no claims about individual patients or causes.
- From 2021 the provider files give about 3% fewer attendances than the published series, and the cause is not established.
- The rule that flags unreliable rows is a judgement, tested against national totals only.
- Booked-appointment columns are assumed to be inside the Type 1, Type 2 and other totals. This is not confirmed.
- XmR charts do not model seasonality, so winter dips can be flagged without a special cause.
- Only one trust has been charted in detail, and trust-level data cannot separate a single hospital within a trust.
- The latest months may be provisional and revised after download. Files were downloaded on 3 December 2026.
- The month of the 2023 recovery plan and the dates of the incentive months are marked on the charts but still need a source.

## Author

Huzaifa Aslam · MSc Data Science, University of Chester · [GitHub](https://github.com/HuzaifaAslam-coder)

## Data and licence

The data are the NHS England A&E Attendances and Emergency Admissions statistics, published by NHS England, which licenses its statistics under the Open Government Licence v3.0 (https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).

Contains public sector information licensed under the Open Government Licence v3.0.

This is an independent project. It is not an official NHS England product and is not endorsed by NHS England. The repository's code is MIT licensed; the data keep their original licence.
