# UK Economic Data Tracker — Build Proposal

**Prepared:** 2026-03-22
**Status:** Planning

---

## 1. Objectives

A single, continuously updated system that:

1. Automatically ingests UK economic data releases and major surveys on publication
2. Stores everything in a harmonised, revision-aware database
3. Serves a live dashboard with charts, release calendars, and summary tables
4. Produces automated written commentary on new releases

---

## 2. Data Coverage

### 2.1 Official Statistics — ONS

All accessible via the **ONS Beta API** (REST/JSON, no key required).

| Indicator | Release cadence | ONS dataset ID |
|-----------|----------------|----------------|
| GDP (monthly estimate) | Monthly, ~6 wks lag | `MGS` / `ABMI` |
| GDP (quarterly, 3 estimates) | Quarterly | `ABMI` |
| CPI / CPIH inflation | Monthly | `MM23` |
| RPI | Monthly | `MM23` |
| Labour Force Survey — unemployment rate | Monthly (rolling 3m) | `LMS` |
| Average Weekly Earnings | Monthly | `EARN01` |
| Retail Sales Index | Monthly | `DRSI` |
| Industrial Production & Manufacturing Output | Monthly | `CGCE` |
| UK Trade in Goods & Services | Monthly | `OT` |
| Public Sector Net Borrowing / Debt | Monthly | `PSF` |
| UK House Price Index | Monthly, ~3 wks lag | `HPSSA` |

ONS also publishes a **release calendar** via API — this is the backbone of the scheduling system.

### 2.2 Bank of England

Accessible via the **BoE Interactive Database API** (IADB, REST/JSON).

| Indicator | Series code(s) |
|-----------|---------------|
| Bank Rate (official) | `IUDBEDR` |
| Effective mortgage rates | `IUMBV34`, `IUMBV42` |
| Money supply (M4) | `LPMAUZI` |
| Mortgage approvals (net) | `LPMBI2Q` |
| Consumer credit | `LPMBI54` |
| Sterling exchange rate index | `XUDLBK67` |

MPC decisions and minutes are published as PDFs — these can be scraped for the rate decision and forward guidance text.

### 2.3 Business & Consumer Surveys

These are the most operationally complex — most lack formal APIs.

| Survey | Publisher | Cadence | Collection method |
|--------|-----------|---------|-------------------|
| Manufacturing PMI (flash + final) | S&P Global / CIPS | Monthly | Press release scrape |
| Services PMI (flash + final) | S&P Global / CIPS | Monthly | Press release scrape |
| Construction PMI | S&P Global / CIPS | Monthly | Press release scrape |
| Composite PMI | S&P Global / CIPS | Monthly | Derived from above |
| GfK Consumer Confidence | GfK / ONS | Monthly | ONS API (`GFKCC`) or GfK press release |
| CBI Industrial Trends Survey | CBI | Quarterly | CBI press release / downloadable Excel |
| CBI Distributive Trades | CBI | Monthly | CBI press release |
| RICS Residential Market Survey | RICS | Monthly | RICS website / downloadable |
| BRC Retail Sales Monitor | BRC | Monthly | BRC press release |
| Lloyds Business Barometer | Lloyds | Monthly | Press release |
| Deloitte CFO Survey | Deloitte | Quarterly | PDF press release |

### 2.4 House Prices (Private Sector)

| Index | Publisher | Cadence | Collection method |
|-------|-----------|---------|-------------------|
| Nationwide HPI | Nationwide | Monthly | Press release / direct download |
| Halifax HPI | Halifax / Lloyds | Monthly | Press release |
| Rightmove HPI | Rightmove | Monthly | Press release |

### 2.5 Fiscal & Structural

| Source | Content | Cadence | Method |
|--------|---------|---------|--------|
| OBR Economic & Fiscal Outlook | Forecasts, fiscal aggregates | Bi-annual | PDF + downloadable Excel workbook |
| OBR Public Finances Databank | Historical fiscal series | Quarterly update | Direct Excel download |
| HMRC Statistics | Tax receipts by type | Monthly | HMRC website / CSV download |

---

## 3. Database Design

### 3.1 Technology

**SQLite** for the initial build (single-file, zero infrastructure, easily portable).
Migrate to **PostgreSQL** if multi-user access or cloud hosting becomes necessary.

### 3.2 Schema

```
sources          — one row per data provider (ONS, BoE, GfK, …)
series           — one row per indicator/series (with metadata: units, SA flag, source)
releases         — one row per publication event (release date, revised, URL)
observations     — time series values with vintage tracking (value, date, vintage_date, release_id)
release_calendar — forward-looking schedule scraped from ONS calendar + manually maintained
```

The `vintage_date` column on observations is the key design decision: it lets you reconstruct what was known *at any point in time*, which matters for understanding historical real-time data and revisions to GDP, for example.

### 3.3 Harmonisation rules

- All dates stored as `YYYY-MM-DD` (first day of reference period)
- Frequency codes: `M` (monthly), `Q` (quarterly), `A` (annual)
- Units explicit in series metadata (£bn, index, %, pp)
- Seasonal adjustment flag on every series (`SA`, `NSA`, `WDA`)
- All values stored as floats; percentage points and index levels are not mixed

---

## 4. Automated Collection Architecture

### 4.1 Scheduling

**GitHub Actions** (free tier, no server required) with two trigger types:

1. **Cron schedule** — runs daily at 07:00 UK time; checks the release calendar and fetches any indicator due that day
2. **Webhook / manual dispatch** — for ad-hoc pulls or backfilling

Alternatively, a local **cron job** if everything stays on-machine.

### 4.2 Collection pipeline (per source)

```
Scheduler triggers → Fetcher (source-specific) → Parser → Validator → Writer → Notifier
```

- **Fetcher**: source-specific module (ONS API client, BoE API client, web scraper, Excel downloader)
- **Parser**: normalises response into `(series_id, date, value, vintage_date)` tuples
- **Validator**: range checks, missing-value detection, comparison to previous vintage
- **Writer**: upserts into SQLite; flags revisions where `value` has changed for an existing `(series_id, date)`
- **Notifier**: posts a Slack/email digest or writes a changelog entry

### 4.3 Source-specific collection methods

| Method | Sources | Tools |
|--------|---------|-------|
| REST API (JSON) | ONS, BoE | `requests` + `pandas` |
| Excel / CSV direct download | OBR databank, HMRC, RICS, CBI | `requests` + `openpyxl` / `pandas` |
| HTML scraping (structured tables) | Nationwide, Halifax, BRC | `BeautifulSoup` / `lxml` |
| PDF text extraction | MPC minutes, Deloitte CFO | `pdfplumber` |
| Press release scraping | PMIs, GfK | `BeautifulSoup` + regex for headline figure |

### 4.4 Revision detection

On each ingestion, the writer compares the incoming value against the stored value for the same `(series_id, date)`. If different:
- The old observation is retained with its original `vintage_date`
- A new observation row is inserted with today's `vintage_date`
- A revision event is logged in a `revisions` table

This means you always have a full revision history for GDP and other heavily revised series.

---

## 5. Dashboard

### 5.1 Technology

**Streamlit** — fastest to build, easy to deploy locally or on Streamlit Cloud.
Upgrade path to **Dash / Plotly** if more interactivity is needed later.

### 5.2 Pages

**Overview / Scorecard**
- Grid of headline indicators: latest value, previous value, change, direction arrow
- Traffic-light RAG status (above/below recent trend)
- "Last updated" timestamp for each series

**Release Calendar**
- Monthly calendar view showing upcoming releases
- Highlights what has been released today / this week
- Links to source publication

**Individual Indicators**
- Time series chart with customisable date range
- Ability to overlay multiple series (e.g. CPI + AWE for real wage squeeze)
- Revision band showing range of historical vintages
- Latest release note / context blurb (auto-generated — see §6)

**Surveys Dashboard**
- PMI composite chart with manufacturing/services split
- Consumer and business confidence indices on one panel
- Historical context: long-run average line, recession shading

**Nowcast Panel** *(later phase)*
- GDP nowcast built from monthly indicators (retail sales, IP, services output)

---

## 6. Automated Analysis

### 6.1 Release commentary

On ingestion of a new release, a Python script:

1. Pulls the new value, previous value, consensus forecast (where available — see below), and historical context from the database
2. Calls the Claude API with a structured prompt including all of the above
3. Writes a short (150–250 word) commentary to a `commentaries` table and renders it on the dashboard indicator page

**Consensus forecasts** — Reuters/Bloomberg poll medians are paywalled, but:
- ONS publishes its own survey of independent forecasters monthly
- HM Treasury publishes the Forecasts for the UK Economy (independent forecasters panel) monthly — free, downloadable Excel

### 6.2 Weekly digest

Every Monday morning: automated summary of the previous week's releases, any significant surprises vs consensus, and a look-ahead to the coming week. Exported as HTML email or saved as a report file.

### 6.3 Correlation and context engine

A lightweight module that, when a new release arrives, automatically:
- Checks how this series has correlated historically with other tracked series
- Flags if the print is more than 1.5 standard deviations from a rolling 24-month mean
- Notes if it conflicts with or confirms recent survey evidence

---

## 7. Technology Stack Summary

| Layer | Tool | Rationale |
|-------|------|-----------|
| Language | Python 3.12 | Ecosystem coverage for all data tasks |
| Data collection | `requests`, `BeautifulSoup`, `pdfplumber`, `openpyxl` | Each handles a different source type |
| Data processing | `pandas`, `numpy` | Standard harmonisation and calculation |
| Database | SQLite (→ PostgreSQL) | Zero-infrastructure start |
| ORM / queries | `sqlalchemy` + raw SQL | Flexible |
| Scheduling | GitHub Actions cron | No server needed |
| Dashboard | Streamlit | Fast build, easy deployment |
| Charts | Plotly | Interactive, publication quality |
| Analysis | Claude API (claude-opus-4-6) | Automated commentary |
| Environment | `uv` + `pyproject.toml` | Reproducible deps |
| Version control | Git + GitHub | CI/CD, Actions runner |

---

## 8. Phased Build Plan

### Phase 1 — Core pipeline (ONS + BoE)
- ONS API client covering ~12 key series
- BoE IADB client covering Bank Rate + money/credit
- SQLite schema with vintage tracking
- Daily GitHub Actions runner
- Basic Streamlit dashboard: scorecard + time series charts

### Phase 2 — Surveys & private sources
- PMI scrapers (S&P Global press releases)
- GfK, Nationwide, Halifax, RICS scrapers
- OBR databank + HMRC CSV downloaders
- Release calendar integration
- Dashboard: surveys page + calendar page

### Phase 3 — Automated analysis
- Claude API commentary on each release
- ONS / HMT consensus forecast ingestion
- Weekly digest generator
- Revision detection alerts

### Phase 4 — Advanced
- Real GDP nowcast model
- Cross-indicator correlation alerts
- Export to Excel / PDF reports on demand
- Possible public deployment (Streamlit Cloud or self-hosted)

---

## 9. Key Risks & Mitigations

| Risk | Mitigation |
|------|-----------|
| ONS / BoE API changes breaking collection | Pin to versioned endpoints; add schema validation on response |
| Press release format changes (PMI, GfK) | Alert on parse failure; fallback to manual entry for that month |
| Data access restrictions | All sources used here are free and publicly accessible; no paywalls |
| Revision detection false positives | Validate against source-flagged revision notices before logging |
| GitHub Actions free-tier limits | Pipeline is lightweight; well within 2,000 mins/month free allowance |

---

*Next step: confirm scope of Phase 1 and begin building the ONS API client and database schema.*
