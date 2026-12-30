# DataGuard | Data Quality & Incident Detection

An incremental data engineering portfolio project by Yojak Choubisa, developed with AI coding assistance. The goal is to detect data quality incidents before unreliable retail KPIs reach a dashboard, while preserving valid business records and making every decision auditable.

[**Explore the live interactive dashboard**](https://yojakdev.github.io/dataguard-data-quality/) · [Regression tests](https://github.com/yojakdev/dataguard-data-quality/actions/runs/52728253665)\n\n## Source and scope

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

The shared read-only loader still validates the checksum, member and header before streaming and verifies the row count before returning a report. An in-memory counter keeps one key per distinct row; for substantially larger data, use an external grouping implementation. Fourteen synthetic regression tests cover the prior milestones, repeated invoice IDs with distinct items, known repeat injection, missing fields, zero handling and immutable-source checks. The official archive's SHA-256 remained unchanged. An independent pandas check also matched the repeat, missing-field and retained-row counts. Day 4 adds independent field/sign and volume checks without replacing the repeat profile.

**Interview explanation:** I count exact repeats using all columns, but preserve records because an invoice can legitimately contain several line items. I report blanks separately; missing customer IDs affect customer-level analytics, not necessarily line-value calculations.

## Day 4: Field contracts, signed-value reconciliation and daily volume signals

```bash
python contracts.py data/raw/online-retail.zip > contract_audit.json
python -m unittest -v
```

The [aggregate audit](contract_audit.json) contains 305 observed date buckets, row-level rule counts aggregated by severity (no identifiers), and a precisely reconciled signed-value calculation.

| Check on the pinned source | Observed |
|---|---:|
| Rows retained | 541,909 |
| Pass field contract without warnings | 406,789 |
| Rows requiring field/sign review | 135,120 |
| Blocked from proposed KPI view | 0 |
| Cancellation-prefix rows | 9,288 |
| Negative quantity without cancellation prefix | 1,336 |
| Positive quantity with cancellation prefix | 0 |
| Zero unit prices | 2,515 |
| Negative unit prices | 2 |
| Daily volume warning dates | 9 |

Pass/warning/block above describe only the field/sign contract; exact-repeat candidates are independently counted on Day 3. Findings overlap, so do not add their row counts to obtain distinct rows. Cancellation-prefix rows are not all negative-quantity records: the other negative quantities may be adjustments, returns or other events requiring review. Zero or negative unit-price cells are not automatically discarded. Three nonstandard invoice identifiers are reported, not force-converted to a standard invoice. Missing customer IDs and descriptions remain warnings; absent or nonnumeric quantity/price, unusable required keys, and invalid timestamps block the proposed KPI view. Numeric strings and booleans are not silently coerced. Dates use the source's naive timestamps, with a December 2010–December 2011 analytical window; this is not a timezone or coverage claim.

**Reconciliation:** all 541,909 rows had computable signed line value. The raw computable total and eligible total both equal **£9,747,747.934**, difference £0. This is a mathematical sum of signed quantity × unit price, not booked revenue, profit, an audited business KPI, or validated sales. Exact-repeat warnings and zero/negative-price rows are still included. In a corrupted synthetic copy, a computable blocked line is accounted for separately and an uncomputable monetary value is counted rather than imputed to zero. The invariant is input computable value = eligible value + blocked computable value.

**Daily volume:** compare an interior observed day against the median of the four previous interior observed dates on the same weekday, when baseline ≥20 rows. Flag ratios below 0.5× or above 2×. The first and last observations are excluded as potentially partial. Interior coverage is assumed, not verified. Missing calendar dates are not labeled outages; these thresholds are illustrative and observed spikes/dips are investigation signals, not proof of incidents. Example: 2011-08-30 had 3,235 lines versus baseline 1,244 (2.60×); 2011-02-06 had 279 versus 800.5 (0.35×). No future dates inform the baseline.

The source archive checksum was verified before and after reading. An independent pandas calculation matched row count, cancellation-prefix and sign/price exception counts, and the exact signed-value total. Twenty-four regression tests now cover this milestone, including numeric/text/boolean distinctions, cancellation signs, missing optional fields, blocked-versus-uncomputable reconciliation, date bounds, overlapping warnings, prior-only volume baselines, a real XLSX test fixture, and earlier tests. Next: incident reporting, local quarantine, fault-injection evaluation and a unified CLI/dashboard.

**Interview explanation:** A missing customer ID does not invalidate line-level arithmetic. I distinguish warnings (retain and investigate) from blockers (exclude only from the proposed KPI view). I preserve signed cancellations, account separately for blocked and uncomputable rows, and compare volume to prior same weekdays rather than using tomorrow's information.


## Day 5: One-pass incident workflow, quarantine and controlled evaluation

```bash
python workflow.py data/raw/online-retail.zip --report incident_report.json --quarantine data/quarantine/references.json
python fault_evaluation.py > fault_evaluation.json
python -m unittest -v
python -m http.server 8000
```

Open `http://localhost:8000/` for the interactive dashboard (also available as [index.html](index.html)). The single audit traversal reuses the prior field contract, adds repeat warnings, and creates an aggregate incident queue with severity, count, unit and suggested review action. Source checksum and row count must pass before outputs are written. The two JSON reports are independently replaced atomically; the source is never changed. A quarantine reference only records the worksheet row number (including the header offset) and blocking rules, with the pinned source fingerprint; it is optional and stored locally under the ignored `data/quarantine/` directory, not posted publicly. No original data rows are copied. The report excludes blocked rows **only** from the proposed KPI view.

| Unified official-source result | Observed |
|---|---:|
| Verified and retained input lines | 541,909 |
| Pass without a field/repeat warning | 401,564 |
| Highest severity warning (field/sign or repeat) | 140,345 |
| Highest severity block / quarantine references | 0 |
| Rule-level signals (mixed units) | 10 |
| Exact repeats beyond first occurrence | 5,268 |
| Volume alert dates | 9 |
| Computable signed-value reconciliation difference | £0 |

The combined highest-severity breakdown counts each row exactly once, with block > warning > pass. Only repeat occurrences after the first receive a repeat warning; a repeat group is not a confirmed duplicate. Daily alert events are separate from row severity. Rule-level counts overlap and can refer to different units, so their sum is not a unique row count. The official source has no row blockers under these illustrative analytical rules, **not** proof of perfectly clean data. The unified report exactly matched both previous official-source audit outputs.

The seven hand-built [fault evaluation cases](fault_evaluation.json) cover a clean control, known repeat, missing optional customer ID, text quantity, invalid timestamp, inconsistent cancellation sign, and missing unit price. All seven met their predeclared exact rule set, blocked-row count and eligible signed-value expectation. For example, the known injected repeat raises the illustrative total from £10 to £16 without automatically deleting a line; invalid timestamp blocks a still-computable £6 and retains its signed value in reconciliation. This is a deterministic scenario check, **not** a measured production detection rate or evidence of real retailer incidents.

The [live dashboard](https://yojakdev.github.io/dataguard-data-quality/) offers severity/search filters, quarter selection, volume markers, an alert-only table, signed-value reconciliation, a controlled test matrix and a persistent light/dark theme. The charts use aggregate data only. The GitHub Actions Python 3.10/3.12 regression workflow succeeded. The hosted dashboard was opened and quarter/alert filters, marker details, severity/search and theme were checked in a desktop browser. Mobile-responsive CSS is included, but mobile browser rendering has not yet been independently retested. Thirty-two automated Python tests pass, including eight new workflow tests for consistency with existing aggregators, severity precedence, quarantine row references, safe output handling and the synthetic fault matrix.

**Interview explanation:** “DataGuard assigns an auditable severity, retains warnings, and sends only contract blockers to a separate quarantine-reference queue. For a controlled repeat, it flags the extra line without guessing whether it is a true business duplicate. Every incident includes its count and unit, and I reconcile computable input value against accepted plus blocked value.”

## Incremental roadmap

1. KPI contract and regression fixture ✅
2. Reproducible source ingestion and schema validation ✅
3. Exact-repeat and missing-field alerts ✅
4. Type checks, sign/cancellation treatment, and business rules ✅
5. Time and volume anomaly rules ✅
6. Data contracts and KPI reconciliation ✅
7. Incident severity, logs, quarantine and command-line workflow ✅
8. Dashboard and controlled fault-injection evaluation ✅
9. CI, reproducible documentation, and interview walkthrough ✅ (private guide delivered)

## Interview explanation

"I started with a measurable invariant. A legitimate invoice can have several product lines, and cancellation quantities must retain their sign. A known injected repeat changed the synthetic total from £10 to £16, so the test establishes a concrete failure that the future quality rules must detect. I use decimal arithmetic for currency, and separate simulation from the real source."

