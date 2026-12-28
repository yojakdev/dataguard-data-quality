# DataGuard | Data Quality & Incident Detection

An incremental data engineering portfolio project by Yojak Choubisa, developed with AI coding assistance. The goal is to detect data quality incidents before unreliable retail KPIs reach a dashboard, while preserving valid business records and making every decision auditable.

## Source and scope

- Source: Chen, D. (2015). *Online Retail* [Dataset]. UCI Machine Learning Repository. [DOI: 10.24432/C5BW33](https://doi.org/10.24432/C5BW33) · [Official dataset](https://archive.ics.uci.edu/dataset/352/online%2Bretail).
- UCI describes 541,909 UK retailer transaction lines from December 2010 to December 2011; data is licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). On Day 2 the official archive was downloaded and all 541,909 data rows were counted and the eight-column workbook header was verified. Day 3 reports aggregate exact-repeat and blank-field warnings below.
- The data grain is a transaction **line item**, not an invoice. An invoice may include several products. UCI documents invoice numbers starting with C/c as cancellations.
- Preserve the raw dataset unmodified; introduce simulated incidents only into separate, labeled copies. Do not treat every identical record as a proven duplicate without a reliable line identifier. Missing customer IDs warrant investigation; they need not invalidate line-level monetary totals.

## Day 1: Define the KPI contract and a runnable acceptance test

Signed line value = quantity × unit price (GBP). The total includes signed cancellation quantities. It is not a claim about booked revenue, profit or real business savings.

Four synthetic line items illustrate the invariant:

| Invoice | Product | Qty | Unit GBP | Signed GBP |
|---|---|---:|---:|---:|
| 100001 | A | 2 | 3 | 6 |
| 100001 | B | 1 | 4 | 4 |
| C100002 | A | -1 | 3 | -3 |
| 100003 | A | 1 | 3 | 3 |
| **Total** | | | | **10** |

Appending a known injected repeat of the first line gives £16; the £6 difference is simulated KPI inflation. These are illustrative fixtures, not observed retailer incidents. The baseline deliberately retains the two legitimate items on the same invoice and the valid cancellation.

Day 1 uses only the Python standard library; install the Day 2 dependency before running the full suite:

```bash
python -m pip install -r requirements.txt
python -m unittest -v
```

`dataguard.py` and `test_dataguard.py` preserve the original signed-value baseline and regression fixtures.

## Day 2: Reproducible source ingestion and schema validation

Downloaded the official UCI ZIP on 2026-12-27. No raw workbook is tracked in this repository. From the repository folder, using Python 3.10+ (tested on Python 3.12) and the pinned openpyxl version:

```bash
mkdir -p data/raw
curl -fL 'https://archive.ics.uci.edu/static/public/352/online%2Bretail.zip' -o data/raw/online-retail.zip
python ingest.py data/raw/online-retail.zip
```

The loader checks the exact archive fingerprint before opening it, requires the expected XLSX member and one worksheet, verifies the exact ordered eight-column header, and streams rows read-only. It returned **541,909 line-item rows**, matching UCI's published count. The [source manifest](source_manifest.json) contains the verified archive and workbook SHA-256 fingerprints and the column list.

This is a structural gate, not a claim that every row is valid. The script does not drop duplicates, fill blanks, change signs, or calculate retail revenue. Those rules are separate future milestones. The acceptance tests check correct input, mismatched or extra columns, wrong workbook member, changed checksum and incorrect row count; the original KPI tests still pass.

**Interview explanation:** Before checking values, I validate the source version and table structure. If the file changes or a required column disappears, the ingestion fails rather than silently reporting misleading metrics. All rows are preserved for downstream checks.

## Day 3: Exact-repeat and missing-field warnings

Run the read-only quality profile on the same pinned UCI archive:

```bash
python quality_checks.py data/raw/online-retail.zip
python -m unittest -v
```

The [reproducible aggregate profile](quality_profile.json) reports:

| Metric | Observed |
|---|---:|
| Input and retained rows | 541,909 |
| Distinct parsed rows | 536,641 |
| Exact-repeat groups | 4,879 |
| Extra rows beyond the first in each group | 5,268 |
| All rows in repeat groups (including the first) | 10,147 |
| Missing CustomerID | 135,080 |
| Missing Description | 1,454 |
| Rows with any missing field | 135,080 |

All other fields have zero missing values under this rule. Missing means a blank cell, empty text or whitespace-only text; zero is not missing. A row with two missing fields is counted once in the any-missing total. The exact-repeat check compares all eight parsed fields; it does not treat a repeated invoice number alone as a duplicate. Numeric equality follows Python (1 and 1.0 compare equal); boolean and numeric types are kept separate. A repeat may be legitimate without a reliable line-level identifier, so these are warnings, not confirmed duplicate transactions. No values were dropped, filled, corrected, or exported at row level.

The shared read-only loader still validates the checksum, member and header before streaming and verifies the row count before returning a report. An in-memory counter keeps one key per distinct row; for substantially larger data, use an external grouping implementation. Fourteen synthetic regression tests cover the prior milestones, repeated invoice IDs with distinct items, known repeat injection, missing fields, zero handling and immutable-source checks. The official archive's SHA-256 remained unchanged. An independent pandas check also matched the repeat, missing-field and retained-row counts. Type/sign rules remain the next milestone.

**Interview explanation:** I count exact repeats using all columns, but preserve records because an invoice can legitimately contain several line items. I report blanks separately; missing customer IDs affect customer-level analytics, not necessarily line-value calculations.

## Incremental roadmap

1. KPI contract and regression fixture ✅
2. Reproducible source ingestion and schema validation ✅
3. Exact-repeat and missing-field alerts ✅
4. Type checks, sign/cancellation treatment, and business rules
5. Time and volume anomaly rules
6. Data contracts and KPI reconciliation
7. Incident severity, logs, quarantine and command-line workflow
8. Dashboard and controlled fault-injection evaluation
9. CI, reproducible documentation, and interview walkthrough

## Interview explanation

"I started with a measurable invariant. A legitimate invoice can have several product lines, and cancellation quantities must retain their sign. A known injected repeat changed the synthetic total from £10 to £16, so the test establishes a concrete failure that the future quality rules must detect. I use decimal arithmetic for currency, and separate simulation from the real source."

