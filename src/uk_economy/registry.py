"""
Registry of all series collected in Phase 1.

ONS series codes verified against: www.ons.gov.uk/{url_path}/data
BoE series codes verified against:  https://www.bankofengland.co.uk/boeapps/iadb/

The old api.ons.gov.uk endpoint was decommissioned 25 Nov 2024.
ONS series are now fetched via the website data endpoint.
url_path is the path on www.ons.gov.uk (excluding the trailing /data).
"""

from dataclasses import dataclass, field


@dataclass
class SeriesConfig:
    code: str           # internal unique key
    name: str           # display name
    source: str         # "ons" or "boe"
    dataset_id: str     # ONS dataset code, or "boe" for BoE series
    series_id: str      # ONS timeseries code or BoE series code
    units: str          # e.g. "%", "index (2022=100)", "£bn"
    frequency: str      # M, Q, A
    sa_flag: str        # SA, NSA, WDA, or ""
    description: str = ""
    url_path: str = ""  # ONS: path on www.ons.gov.uk before /data; BoE: leave empty
    daily: bool = False # BoE series that return daily data → resampled to monthly
    # Bulletin fallback — used when the API lags behind a published release
    source_url: str = ""         # link to the dataset/series page shown in the dashboard
    bulletin_url: str = ""       # URL of the /latest ONS bulletin page
    headline_label: str = ""     # phrase to search for in the bulletin (case-insensitive)
    value_pattern: str = r"(\d+\.?\d*)%"  # regex to pull the value; group 1 = number
    stale_after_days: int = 0    # trigger bulletin fallback if latest obs is this many days old (0 = never)
    decimal_places: int = 1      # decimal places used when formatting the value in the dashboard
    next_release_date: str = ""  # ISO date (YYYY-MM-DD); overridden at runtime by release calendar scraper
    release_keywords: str = ""   # keyword(s) to search ONS release calendar; "" = skip
    explainer: str = ""          # optional collapsible explanatory note shown in the dashboard


# ---------------------------------------------------------------------------
# ONS series
# ---------------------------------------------------------------------------
# Fetched via: GET https://www.ons.gov.uk/{url_path}/data
# The old api.ons.gov.uk endpoint was decommissioned 25 Nov 2024.
# url_path values below are verified against the live ONS website.

ONS_SERIES: list[SeriesConfig] = [

    # --- Prices ---
    SeriesConfig(
        code="ons_cpi",
        name="CPI inflation",
        source="ons",
        dataset_id="mm23",
        series_id="d7g7",
        units="% (12m)",
        frequency="M",
        sa_flag="NSA",
        description="Consumer Prices Index, all items, 12-month rate",
        url_path="economy/inflationandpriceindices/timeseries/d7g7/mm23",
        source_url="https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/d7g7/mm23",
        bulletin_url="https://www.ons.gov.uk/economy/inflationandpriceindices/bulletins/consumerpriceinflation/latest",
        headline_label="consumer prices index (cpi)",
        stale_after_days=45,
        release_keywords="consumer price inflation",
    ),
    SeriesConfig(
        code="ons_cpih",
        name="CPIH inflation",
        source="ons",
        dataset_id="mm23",
        series_id="l55o",
        units="% (12m)",
        frequency="M",
        sa_flag="NSA",
        description="CPI including owner-occupiers' housing costs, 12-month rate",
        url_path="economy/inflationandpriceindices/timeseries/l55o/mm23",
        source_url="https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/l55o/mm23",
        bulletin_url="https://www.ons.gov.uk/economy/inflationandpriceindices/bulletins/consumerpriceinflation/latest",
        headline_label="consumer prices index including owner occupiers",
        stale_after_days=45,
        release_keywords="consumer price inflation",
    ),
    SeriesConfig(
        code="ons_rpi",
        name="RPI inflation",
        source="ons",
        dataset_id="mm23",
        series_id="czbh",
        units="% (12m)",
        frequency="M",
        sa_flag="NSA",
        description="Retail Prices Index, all items, 12-month rate",
        url_path="economy/inflationandpriceindices/timeseries/czbh/mm23",
        source_url="https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/czbh/mm23",
        release_keywords="consumer price inflation",
    ),

    # --- GDP ---
    SeriesConfig(
        code="ons_gdp_level",
        name="GDP (chained volume, quarterly)",
        source="ons",
        dataset_id="pn2",
        series_id="abmi",
        units="£mn",
        frequency="Q",
        sa_flag="SA",
        description="GDP chained volume measures, SA, quarterly (ABMI in PN2 dataset).",
        url_path="economy/grossdomesticproductgdp/timeseries/abmi/pn2",
        source_url="https://www.ons.gov.uk/economy/grossdomesticproductgdp/timeseries/abmi/pn2",
        value_pattern=r"([\d,]+)",
        release_keywords="GDP first quarterly estimate",
    ),
    SeriesConfig(
        code="ons_gdp_q",
        name="GDP (quarterly, % change QoQ)",
        source="ons",
        dataset_id="pn2",
        series_id="ihyq",
        units="% (QoQ)",
        frequency="Q",
        sa_flag="SA",
        description="GDP quarter-on-quarter growth, chained volume measures, SA. "
                    "IHYQ in PN2. Note: IHYT is the GDP deflator, not real growth.",
        url_path="economy/grossdomesticproductgdp/timeseries/ihyq/pn2",
        source_url="https://www.ons.gov.uk/economy/grossdomesticproductgdp/timeseries/ihyq/pn2",
        bulletin_url="https://www.ons.gov.uk/economy/grossdomesticproductgdp/bulletins/gdpfirstquarterlyestimateuk/latest",
        headline_label="gross domestic product",
        value_pattern=r"([-\d.]+)%",
        stale_after_days=100,
        release_keywords="GDP first quarterly estimate",
    ),
    SeriesConfig(
        code="ons_gdp_q_yoy",
        name="GDP (quarterly, % change YoY)",
        source="ons",
        dataset_id="pn2",
        series_id="ihyr",
        units="% (YoY)",
        frequency="Q",
        sa_flag="SA",
        description="GDP year-on-year growth (Q on same Q last year), chained volume, SA. IHYR in PN2. "
                    "Note: IHYP is the annual rate only.",
        url_path="economy/grossdomesticproductgdp/timeseries/ihyr/pn2",
        source_url="https://www.ons.gov.uk/economy/grossdomesticproductgdp/timeseries/ihyr/pn2",
        bulletin_url="https://www.ons.gov.uk/economy/grossdomesticproductgdp/bulletins/gdpfirstquarterlyestimateuk/latest",
        value_pattern=r"([-\d.]+)%",
        stale_after_days=100,
        release_keywords="GDP first quarterly estimate",
    ),
    SeriesConfig(
        code="ons_gdp_m",
        name="GDP (monthly, % change MoM)",
        source="ons",
        dataset_id="mgdp",
        series_id="ecyx",
        units="% (MoM)",
        frequency="M",
        sa_flag="SA",
        description="Monthly GDP (GVA) month-on-month % change, chained volume, SA. ECYX in MGDP.",
        url_path="economy/grossdomesticproductgdp/timeseries/ecyx/mgdp",
        source_url="https://www.ons.gov.uk/economy/grossdomesticproductgdp/timeseries/ecyx/mgdp",
        bulletin_url="https://www.ons.gov.uk/economy/grossdomesticproductgdp/bulletins/gdpmonthlyestimateuk/latest",
        headline_label="monthly gdp",
        value_pattern=r"([-\d.]+)%",
        stale_after_days=45,
        release_keywords="GDP monthly estimate",
    ),
    SeriesConfig(
        code="ons_gdp_m_3m",
        name="GDP (monthly, 3m-on-3m % change)",
        source="ons",
        dataset_id="mgdp",
        series_id="ed3h",
        units="% (3m/3m)",
        frequency="M",
        sa_flag="SA",
        description="Monthly GDP (GVA) three-month on three-month % change, chained volume, SA. ED3H in MGDP.",
        url_path="economy/grossdomesticproductgdp/timeseries/ed3h/mgdp",
        source_url="https://www.ons.gov.uk/economy/grossdomesticproductgdp/timeseries/ed3h/mgdp",
        bulletin_url="https://www.ons.gov.uk/economy/grossdomesticproductgdp/bulletins/gdpmonthlyestimateuk/latest",
        headline_label="real gross domestic product",
        value_pattern=r"([-\d.]+)%",
        stale_after_days=45,
        release_keywords="GDP monthly estimate",
    ),

    # --- Labour market ---
    SeriesConfig(
        code="ons_unemployment",
        name="Unemployment rate",
        source="ons",
        dataset_id="lms",
        series_id="mgsx",
        units="%",
        frequency="M",
        sa_flag="SA",
        description="LFS unemployment rate, 16+, all persons, SA (rolling 3-month)",
        url_path="employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms",
        source_url="https://www.ons.gov.uk/employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms",
        bulletin_url="https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/bulletins/uklabourmarket/latest",
        headline_label="unemployment rate",
        stale_after_days=45,
        release_keywords="UK labour market",
    ),
    SeriesConfig(
        code="ons_employment",
        name="Employment rate",
        source="ons",
        dataset_id="lms",
        series_id="lf24",
        units="%",
        frequency="M",
        sa_flag="SA",
        description="LFS employment rate, 16-64, all persons, SA",
        url_path="employmentandlabourmarket/peopleinwork/employmentandemployeetypes/timeseries/lf24/lms",
        source_url="https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/timeseries/lf24/lms",
        bulletin_url="https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/bulletins/uklabourmarket/latest",
        headline_label="employment rate",
        stale_after_days=45,
        release_keywords="UK labour market",
    ),
    SeriesConfig(
        code="ons_inactivity",
        name="Economic inactivity rate",
        source="ons",
        dataset_id="lms",
        series_id="lf2s",
        units="%",
        frequency="M",
        sa_flag="SA",
        description="LFS economic inactivity rate, 16-64, all persons, SA (rolling 3-month)",
        url_path="employmentandlabourmarket/peoplenotinwork/economicinactivity/timeseries/lf2s/lms",
        source_url="https://www.ons.gov.uk/employmentandlabourmarket/peoplenotinwork/economicinactivity/timeseries/lf2s/lms",
        bulletin_url="https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/bulletins/uklabourmarket/latest",
        headline_label="economic inactivity rate",
        stale_after_days=45,
        release_keywords="UK labour market",
    ),
    SeriesConfig(
        code="ons_awe_total",
        name="Average Weekly Earnings (total pay)",
        source="ons",
        dataset_id="emp",
        series_id="kab9",
        units="£/week",
        frequency="M",
        sa_flag="SA",
        description="AWE total pay including bonuses, whole economy, SA. Level in £/week.",
        url_path="employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kab9/emp",
        source_url="https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kab9/emp",
        bulletin_url="https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/bulletins/uklabourmarket/latest",
        headline_label="average weekly earnings",
        value_pattern=r"£([\d,]+)",
        stale_after_days=45,
        release_keywords="UK labour market",
    ),
    SeriesConfig(
        code="ons_awe_total_yoy",
        name="Average Weekly Earnings (total pay, YoY)",
        source="ons",
        dataset_id="lms",
        series_id="kac3",
        units="% (YoY)",
        frequency="M",
        sa_flag="SA",
        description="AWE total pay excluding arrears, whole economy, YoY 3-month avg growth, SA. KAC3 in LMS.",
        url_path="employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kac3/lms",
        source_url="https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kac3/lms",
        bulletin_url="https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/bulletins/uklabourmarket/latest",
        stale_after_days=45,
        release_keywords="UK labour market",
    ),
    SeriesConfig(
        code="ons_awe_regular",
        name="Average Weekly Earnings (regular pay)",
        source="ons",
        dataset_id="emp",
        series_id="kai7",
        units="£/week",
        frequency="M",
        sa_flag="SA",
        description="AWE regular pay excluding bonuses and arrears, whole economy, SA. Level in £/week. KAI7 in EMP.",
        url_path="employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kai7/emp",
        source_url="https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kai7/emp",
        release_keywords="UK labour market",
    ),
    SeriesConfig(
        code="ons_awe_regular_yoy",
        name="Average Weekly Earnings (regular pay, YoY)",
        source="ons",
        dataset_id="lms",
        series_id="kai9",
        units="% (YoY)",
        frequency="M",
        sa_flag="SA",
        description="AWE regular pay excluding bonuses and arrears, whole economy, YoY 3-month avg growth, SA. KAI9 in LMS.",
        url_path="employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kai9/lms",
        source_url="https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kai9/lms",
        bulletin_url="https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/bulletins/uklabourmarket/latest",
        stale_after_days=45,
        release_keywords="UK labour market",
    ),

    # --- Retail sales ---
    # j467 = all retailing, volume, SA (index 2022=100)
    SeriesConfig(
        code="ons_retail_vol",
        name="Retail sales volume",
        source="ons",
        dataset_id="drsi",
        series_id="j467",
        units="index (2022=100)",
        frequency="M",
        sa_flag="SA",
        description="Retail sales volume index, all retailing, SA",
        url_path="businessindustryandtrade/retailindustry/timeseries/j467/drsi",
        source_url="https://www.ons.gov.uk/businessindustryandtrade/retailindustry/timeseries/j467/drsi",
        bulletin_url="https://www.ons.gov.uk/businessindustryandtrade/retailindustry/bulletins/retailsales/latest",
        headline_label="retail sales volume",
        value_pattern=r"([-\d.]+)%",
        stale_after_days=45,
        release_keywords="retail sales",
    ),

    # --- Industrial production ---
    # k222 = total production industries, SA
    SeriesConfig(
        code="ons_ip",
        name="Industrial production",
        source="ons",
        dataset_id="diop",
        series_id="k222",
        units="index (2022=100)",
        frequency="M",
        sa_flag="SA",
        description="Index of production, total production industries, SA",
        url_path="economy/economicoutputandproductivity/output/timeseries/k222/diop",
        source_url="https://www.ons.gov.uk/economy/economicoutputandproductivity/output/timeseries/k222/diop",
        release_keywords="index of production",
    ),

    # --- Public finances ---
    SeriesConfig(
        code="ons_psnb",
        name="Public sector net borrowing (ex banks)",
        source="ons",
        dataset_id="pusf",
        series_id="nmfj",
        units="£bn",
        frequency="M",
        sa_flag="NSA",
        description="PSNB excluding public sector banks, not seasonally adjusted",
        url_path="economy/governmentpublicsectorandtaxes/publicsectorfinance/timeseries/nmfj/pusf",
        source_url="https://www.ons.gov.uk/economy/governmentpublicsectorandtaxes/publicsectorfinance/timeseries/nmfj/pusf",
        bulletin_url="https://www.ons.gov.uk/economy/governmentpublicsectorandtaxes/publicsectorfinance/bulletins/publicsectorfinances/latest",
        headline_label="public sector net borrowing",
        value_pattern=r"£([\d.]+)\s*billion",
        stale_after_days=45,
        release_keywords="public sector finances",
    ),
]

# ---------------------------------------------------------------------------
# Halifax House Price Index
# ---------------------------------------------------------------------------
# Source: https://www.halifax.co.uk/media-centre/house-price-index.html
# Latest figure only — history builds from first run forward.

HALIFAX_SERIES: list[SeriesConfig] = [

    SeriesConfig(
        code="halifax_hpi_price",
        name="Halifax house price (average)",
        source="halifax",
        dataset_id="halifax",
        series_id="price",
        units="£",
        frequency="M",
        sa_flag="SA",
        description="Halifax HPI average UK house price, seasonally adjusted, £",
        source_url="https://www.halifax.co.uk/media-centre/house-price-index.html",
        decimal_places=0,
    ),
    SeriesConfig(
        code="halifax_hpi_annual",
        name="Halifax house price (annual % change)",
        source="halifax",
        dataset_id="halifax",
        series_id="annual",
        units="% (YoY)",
        frequency="M",
        sa_flag="SA",
        description="Halifax HPI annual house price change, %",
        source_url="https://www.halifax.co.uk/media-centre/house-price-index.html",
    ),
    SeriesConfig(
        code="halifax_hpi_mom",
        name="Halifax house price (monthly % change)",
        source="halifax",
        dataset_id="halifax",
        series_id="mom",
        units="% (MoM)",
        frequency="M",
        sa_flag="SA",
        description="Halifax HPI monthly house price change, %",
        source_url="https://www.halifax.co.uk/media-centre/house-price-index.html",
    ),
]

# ---------------------------------------------------------------------------
# HMRC series
# ---------------------------------------------------------------------------
# Source: HMRC Tax and NICs Receipts for the UK (monthly ODS)
# Page:   https://www.gov.uk/government/statistics/hmrc-tax-and-nics-receipts-for-the-uk
# All values in £ million, cash basis, not seasonally adjusted.

HMRC_SERIES: list[SeriesConfig] = [

    SeriesConfig(
        code="hmrc_total",
        name="Total HMRC receipts",
        source="hmrc",
        dataset_id="hmrc",
        series_id="total_receipts",
        units="£mn",
        frequency="M",
        sa_flag="NSA",
        description="Total HMRC tax receipts, cash basis, £mn",
        source_url="https://www.gov.uk/government/statistics/hmrc-tax-and-nics-receipts-for-the-uk",
        release_keywords="HMRC tax receipts",
    ),
    SeriesConfig(
        code="hmrc_income_tax",
        name="Income tax receipts",
        source="hmrc",
        dataset_id="hmrc",
        series_id="income_tax",
        units="£mn",
        frequency="M",
        sa_flag="NSA",
        description="Income tax receipts (PAYE + Self-Assessment), cash basis, £mn",
        source_url="https://www.gov.uk/government/statistics/hmrc-tax-and-nics-receipts-for-the-uk",
        release_keywords="HMRC tax receipts",
    ),
    SeriesConfig(
        code="hmrc_nic",
        name="National Insurance receipts",
        source="hmrc",
        dataset_id="hmrc",
        series_id="nic",
        units="£mn",
        frequency="M",
        sa_flag="NSA",
        description="National Insurance Contributions receipts, cash basis, £mn",
        source_url="https://www.gov.uk/government/statistics/hmrc-tax-and-nics-receipts-for-the-uk",
        release_keywords="HMRC tax receipts",
    ),
    SeriesConfig(
        code="hmrc_vat",
        name="VAT receipts",
        source="hmrc",
        dataset_id="hmrc",
        series_id="vat",
        units="£mn",
        frequency="M",
        sa_flag="NSA",
        description="Value Added Tax receipts, cash basis, £mn",
        source_url="https://www.gov.uk/government/statistics/hmrc-tax-and-nics-receipts-for-the-uk",
        release_keywords="HMRC tax receipts",
    ),
    SeriesConfig(
        code="hmrc_corporation_tax",
        name="Corporation tax receipts",
        source="hmrc",
        dataset_id="hmrc",
        series_id="corporation_tax",
        units="£mn",
        frequency="M",
        sa_flag="NSA",
        description="Corporation tax receipts, cash basis, £mn",
        source_url="https://www.gov.uk/government/statistics/hmrc-tax-and-nics-receipts-for-the-uk",
        release_keywords="HMRC tax receipts",
    ),
    SeriesConfig(
        code="hmrc_sdlt",
        name="Stamp Duty Land Tax receipts",
        source="hmrc",
        dataset_id="hmrc",
        series_id="sdlt",
        units="£mn",
        frequency="M",
        sa_flag="NSA",
        description="Stamp Duty Land Tax receipts, cash basis, £mn",
        source_url="https://www.gov.uk/government/statistics/hmrc-tax-and-nics-receipts-for-the-uk",
        release_keywords="HMRC tax receipts",
    ),
]

# ---------------------------------------------------------------------------
# Bank of England series
# ---------------------------------------------------------------------------
# Via CSV endpoint: https://www.bankofengland.co.uk/boeapps/iadb/fromshowcolumns.asp?
#   csv.x=yes&Datefrom=01/Jan/1975&Dateto=now&SeriesCodes={code}&CSVF=TN&UsingCodes=Y

BOE_SERIES: list[SeriesConfig] = [

    SeriesConfig(
        code="boe_bank_rate",
        name="Bank Rate",
        source="boe",
        dataset_id="boe",
        series_id="IUDBEDR",
        units="%",
        frequency="M",
        sa_flag="",
        description="Official Bank Rate set by the Monetary Policy Committee",
        daily=True,  # BoE publishes this as a daily series; resampled to monthly
        source_url="https://www.bankofengland.co.uk/monetary-policy/the-interest-rate-bank-rate",
        decimal_places=2,
    ),
    SeriesConfig(
        code="boe_m4",
        name="M4 money supply",
        source="boe",
        dataset_id="boe",
        series_id="LPMVWYX",
        units="£mn",
        frequency="M",
        sa_flag="SA",
        description="M4 (broad money), seasonally adjusted",
        source_url="https://www.bankofengland.co.uk/statistics/money-and-credit",
    ),
    SeriesConfig(
        code="boe_mort_new_total",
        name="Mortgage rate — new (total)",
        source="boe",
        dataset_id="boe",
        series_id="CFMZ6JM",
        units="%",
        frequency="M",
        sa_flag="",
        description="Effective interest rate on new mortgage lending, all types. CFMZ6JM.",
        source_url="https://www.bankofengland.co.uk/statistics/visual-summaries/effective-interest-rates",
        decimal_places=2,
    ),
    SeriesConfig(
        code="boe_mort_new_2yr",
        name="Mortgage rate — new 2yr fixed",
        source="boe",
        dataset_id="boe",
        series_id="CFMZ6JX",
        units="%",
        frequency="M",
        sa_flag="",
        description="Effective interest rate on new fixed-rate mortgage lending, up to 2-year fix. CFMZ6JX.",
        source_url="https://www.bankofengland.co.uk/statistics/visual-summaries/effective-interest-rates",
        decimal_places=2,
    ),
    SeriesConfig(
        code="boe_mort_new_5yr",
        name="Mortgage rate — new 5yr fixed",
        source="boe",
        dataset_id="boe",
        series_id="CFMZ6K3",
        units="%",
        frequency="M",
        sa_flag="",
        description="Effective interest rate on new fixed-rate mortgage lending, 5-year fix. CFMZ6K3.",
        source_url="https://www.bankofengland.co.uk/statistics/visual-summaries/effective-interest-rates",
        decimal_places=2,
    ),
    SeriesConfig(
        code="boe_mort_stock_total",
        name="Mortgage rate — stock outstanding",
        source="boe",
        dataset_id="boe",
        series_id="CFMZ6K6",
        units="%",
        frequency="M",
        sa_flag="",
        description="Effective interest rate on stock of outstanding mortgage lending, all types. CFMZ6K6.",
        source_url="https://www.bankofengland.co.uk/statistics/visual-summaries/effective-interest-rates",
        decimal_places=2,
    ),
]

# ---------------------------------------------------------------------------
# OECD series (MEI Business Tendency Surveys — CBI Industrial Trends)
# ---------------------------------------------------------------------------
# Fetched via FRED's mirror of OECD MEI (OECD's own new API stops at 2021 for
# the UK): XR:C → BSXRLV02GBM086S, BCICP:C → BSCICP02GBM460S. See collectors/oecd.py.
# series_id format: "MEASURE:ACTIVITY"

OECD_SERIES: list[SeriesConfig] = [

    SeriesConfig(
        code="oecd_cbi_export_orders",
        name="Manufacturing export order books (CBI)",
        source="oecd",
        dataset_id="MEI_BTS_COS",
        series_id="XR:C",
        units="balance",
        frequency="M",
        sa_flag="",
        description="UK manufacturing export order books balance, % above/below normal. "
                    "CBI Industrial Trends Survey data via OECD. Negative = below normal.",
        source_url="https://www.cbi.org.uk/media-centre/articles/manufacturing-output-expected-to-stabilise-cbi-industrial-trends-survey/",
        decimal_places=1,
    ),
    SeriesConfig(
        code="oecd_cbi_business_confidence",
        name="Manufacturing business confidence (CBI)",
        source="oecd",
        dataset_id="MEI_BTS_COS",
        series_id="BCICP:C",
        units="balance",
        frequency="M",
        sa_flag="",
        description="UK manufacturing business confidence index, % balance. "
                    "CBI Industrial Trends Survey data via OECD. Negative = pessimistic.",
        source_url="https://www.cbi.org.uk/media-centre/articles/manufacturing-output-expected-to-stabilise-cbi-industrial-trends-survey/",
        decimal_places=1,
    ),
]

# ---------------------------------------------------------------------------
# BoE nominal spot gilt yield curve
# ---------------------------------------------------------------------------
# Source: Bank of England GLC Nominal Spot Yield Curve ZIP files
# Maturities: 2, 5, 10, 20, 30 years — stored as daily trading-day observations.

GILT_SERIES: list[SeriesConfig] = [

    SeriesConfig(
        code="gilt_2yr",
        name="Gilt yield — 2yr",
        source="gilts",
        dataset_id="boe_yield_curve",
        series_id="2",
        units="%",
        frequency="D",
        sa_flag="",
        description="UK nominal gilt spot yield, 2-year maturity. BoE GLC Nominal Spot Curve.",
        source_url="https://www.bankofengland.co.uk/statistics/yield-curves",
        decimal_places=2,
    ),
    SeriesConfig(
        code="gilt_5yr",
        name="Gilt yield — 5yr",
        source="gilts",
        dataset_id="boe_yield_curve",
        series_id="5",
        units="%",
        frequency="D",
        sa_flag="",
        description="UK nominal gilt spot yield, 5-year maturity. BoE GLC Nominal Spot Curve.",
        source_url="https://www.bankofengland.co.uk/statistics/yield-curves",
        decimal_places=2,
    ),
    SeriesConfig(
        code="gilt_10yr",
        name="Gilt yield — 10yr",
        source="gilts",
        dataset_id="boe_yield_curve",
        series_id="10",
        units="%",
        frequency="D",
        sa_flag="",
        description="UK nominal gilt spot yield, 10-year maturity. BoE GLC Nominal Spot Curve.",
        source_url="https://www.bankofengland.co.uk/statistics/yield-curves",
        decimal_places=2,
    ),
    SeriesConfig(
        code="gilt_20yr",
        name="Gilt yield — 20yr",
        source="gilts",
        dataset_id="boe_yield_curve",
        series_id="20",
        units="%",
        frequency="D",
        sa_flag="",
        description="UK nominal gilt spot yield, 20-year maturity. BoE GLC Nominal Spot Curve.",
        source_url="https://www.bankofengland.co.uk/statistics/yield-curves",
        decimal_places=2,
    ),
    SeriesConfig(
        code="gilt_30yr",
        name="Gilt yield — 30yr",
        source="gilts",
        dataset_id="boe_yield_curve",
        series_id="30",
        units="%",
        frequency="D",
        sa_flag="",
        description="UK nominal gilt spot yield, 30-year maturity. BoE GLC Nominal Spot Curve.",
        source_url="https://www.bankofengland.co.uk/statistics/yield-curves",
        decimal_places=2,
    ),
]

# ---------------------------------------------------------------------------
# BoE implied breakeven inflation rates
# ---------------------------------------------------------------------------
# Breakeven = nominal spot yield − real (index-linked) spot yield.
# Current month: BoE pre-computed inflation curve (latest-yield-curve-data.zip).
# History: computed from nominal and real curve 2025-present ZIPs.

BREAKEVEN_SERIES: list[SeriesConfig] = [

    SeriesConfig(
        code="breakeven_2yr",
        name="Breakeven inflation — 2.5yr",
        source="breakeven",
        dataset_id="boe_yield_curve",
        series_id="2.5",
        units="%",
        frequency="D",
        sa_flag="",
        description="Market-implied breakeven inflation rate, 2.5-year maturity. "
                    "Nominal minus real (index-linked) gilt spot yield. BoE GLC curves. "
                    "Note: index-linked gilt market starts at 2.5yr; no 2yr breakeven available.",
        source_url="https://www.bankofengland.co.uk/statistics/yield-curves",
        decimal_places=2,
    ),
    SeriesConfig(
        code="breakeven_5yr",
        name="Breakeven inflation — 5yr",
        source="breakeven",
        dataset_id="boe_yield_curve",
        series_id="5",
        units="%",
        frequency="D",
        sa_flag="",
        description="Market-implied breakeven inflation rate, 5-year maturity. "
                    "Nominal minus real (index-linked) gilt spot yield. BoE GLC curves.",
        source_url="https://www.bankofengland.co.uk/statistics/yield-curves",
        decimal_places=2,
    ),
    SeriesConfig(
        code="breakeven_10yr",
        name="Breakeven inflation — 10yr",
        source="breakeven",
        dataset_id="boe_yield_curve",
        series_id="10",
        units="%",
        frequency="D",
        sa_flag="",
        description="Market-implied breakeven inflation rate, 10-year maturity. "
                    "Nominal minus real (index-linked) gilt spot yield. BoE GLC curves.",
        source_url="https://www.bankofengland.co.uk/statistics/yield-curves",
        decimal_places=2,
    ),
    SeriesConfig(
        code="breakeven_20yr",
        name="Breakeven inflation — 20yr",
        source="breakeven",
        dataset_id="boe_yield_curve",
        series_id="20",
        units="%",
        frequency="D",
        sa_flag="",
        description="Market-implied breakeven inflation rate, 20-year maturity. "
                    "Nominal minus real (index-linked) gilt spot yield. BoE GLC curves.",
        source_url="https://www.bankofengland.co.uk/statistics/yield-curves",
        decimal_places=2,
    ),
    SeriesConfig(
        code="breakeven_30yr",
        name="Breakeven inflation — 30yr",
        source="breakeven",
        dataset_id="boe_yield_curve",
        series_id="30",
        units="%",
        frequency="D",
        sa_flag="",
        description="Market-implied breakeven inflation rate, 30-year maturity. "
                    "Nominal minus real (index-linked) gilt spot yield. BoE GLC curves.",
        source_url="https://www.bankofengland.co.uk/statistics/yield-curves",
        decimal_places=2,
    ),
    SeriesConfig(
        code="breakeven_5y5y",
        name="5yr5yr forward breakeven",
        source="breakeven_forward",
        dataset_id="boe_yield_curve",
        series_id="5:10",
        units="%",
        frequency="D",
        sa_flag="",
        description="Forward breakeven inflation rate: market-implied average RPI inflation "
                    "in years 5–10. Derived from BoE 5yr and 10yr spot breakevens. "
                    "Strips out near-term inflation noise; BoE's preferred market-based "
                    "measure of medium-term inflation expectations.",
        source_url="https://www.bankofengland.co.uk/statistics/yield-curves",
        decimal_places=2,
        explainer=(
            "<strong>What is the 5yr5yr forward breakeven?</strong><br><br>"
            "The spot breakeven rates (2.5yr, 5yr, 10yr etc.) each tell you the market's implied "
            "average inflation from <em>today</em> to that maturity. But they blend near-term "
            "and longer-term expectations together, making them sensitive to short-lived shocks "
            "(energy spikes, supply disruptions).<br><br>"
            "The <strong>5yr5yr forward</strong> isolates a specific window: the market-implied "
            "average inflation rate <em>between year 5 and year 10</em> from today. It is derived "
            "from the 5yr and 10yr spot rates:<br>"
            "<code>forward = ((1 + be_10yr)¹⁰ / (1 + be_5yr)⁵)^(1/5) − 1</code><br><br>"
            "Because it looks beyond the near-term, it strips out most of the noise from "
            "temporary price-level shocks. The Bank of England watches this closely as a signal "
            "of whether inflation expectations remain <em>anchored</em> at the medium-term horizon.<br><br>"
            "<strong>What level should it be?</strong> The BoE targets 2% CPI, but index-linked "
            "gilts are priced off RPI, which structurally runs ~1pp above CPI (the 'formula effect'). "
            "So a well-anchored forward breakeven should sit around <strong>2.8–3.2%</strong>. "
            "A sustained move above 3.2% would suggest the market doubts the BoE will return "
            "inflation to target over the medium term — a much more concerning signal than an "
            "elevated near-term spot breakeven, which may simply reflect a known, temporary shock."
        ),
    ),
]

# ---------------------------------------------------------------------------
# Fuel prices
# ---------------------------------------------------------------------------
# Petrol/diesel: DESNZ weekly averages (2003-present) + GOV.UK Fuel Finder
#   daily national median (current snapshot appended each pipeline run).
# Brent crude: FRED DCOILBRENTEU daily (1987-present).

_FUEL_SOURCE  = "https://www.gov.uk/government/statistics/weekly-road-fuel-prices"
_BRENT_SOURCE = "https://fred.stlouisfed.org/series/DCOILBRENTEU"

FUEL_SERIES: list[SeriesConfig] = [
    SeriesConfig(
        code="fuel_brent",
        name="Brent Crude",
        source="brent",
        dataset_id="fred",
        series_id="DCOILBRENTEU",
        units="USD/barrel",
        frequency="D",
        sa_flag="",
        description="Brent crude oil spot price. Daily. FRED / ICE.",
        source_url=_BRENT_SOURCE,
        decimal_places=2,
    ),
    SeriesConfig(
        code="fuel_petrol",
        name="Petrol (E10) — pence/litre",
        source="fuel_prices",
        dataset_id="desnz_fuel",
        series_id="petrol",
        units="pence/litre",
        frequency="D",
        sa_flag="",
        description="UK average unleaded petrol (E10/ULSP) pump price. "
                    "History: DESNZ weekly averages. Current: GOV.UK Fuel Finder national median.",
        source_url=_FUEL_SOURCE,
        decimal_places=1,
        explainer=(
            "<strong>UK Petrol &amp; Diesel Pump Prices</strong><br><br>"
            "Prices are expressed in <strong>pence per litre (ppl)</strong> and represent "
            "the full pump price paid by consumers, including fuel duty and VAT.<br><br>"
            "<strong>Fuel types:</strong><br>"
            "&bull; <em>Petrol (E10)</em> — standard unleaded petrol blended with up to 10% ethanol. "
            "E10 became the default grade at UK forecourts in September 2021.<br>"
            "&bull; <em>Diesel (B7)</em> — standard diesel blended with up to 7% biodiesel (FAME). "
            "Typically runs 20–40ppl higher than petrol due to refining costs and demand mix.<br><br>"
            "<strong>Data sources:</strong><br>"
            "Historical series (2003–present, weekly): DESNZ weekly road fuel prices — "
            "the official UK government average compiled from a survey of forecourts.<br>"
            "Current snapshot (daily): GOV.UK Fuel Finder API — national median computed from "
            "~500 reporting forecourts, updated within 30 minutes of price changes.<br><br>"
            "<strong>What drives pump prices?</strong><br>"
            "Approximately 50–60% of the pump price is fixed government charges "
            "(fuel duty: 52.95p/litre + 20% VAT on the total). The remaining 40–50% reflects "
            "the wholesale cost of crude oil (tracked by Brent crude below), refining margins, "
            "currency (GBP/USD — cheaper pound raises import costs), and retailer margin. "
            "Pump prices typically lag a Brent crude move by 2–3 weeks on the way up "
            "and somewhat longer on the way down ('rockets and feathers' effect)."
        ),
    ),
    SeriesConfig(
        code="fuel_diesel",
        name="Diesel (B7) — pence/litre",
        source="fuel_prices",
        dataset_id="desnz_fuel",
        series_id="diesel",
        units="pence/litre",
        frequency="D",
        sa_flag="",
        description="UK average diesel (B7/ULSD) pump price. "
                    "History: DESNZ weekly averages. Current: GOV.UK Fuel Finder national median.",
        source_url=_FUEL_SOURCE,
        decimal_places=1,
    ),
    SeriesConfig(
        code="fuel_petrol_ex_mway",
        name="Petrol (E10, ex-motorway) — pence/litre",
        source="fuel_prices",
        dataset_id="desnz_fuel",
        series_id="petrol_ex_mway",
        units="pence/litre",
        frequency="D",
        sa_flag="",
        description="UK petrol (E10) pump price excluding motorway service stations. "
                    "GOV.UK Fuel Finder national median, daily.",
        source_url=_FUEL_SOURCE,
        decimal_places=1,
        explainer=(
            "<strong>Petrol &amp; Diesel: Ex-Motorway Prices</strong><br><br>"
            "Motorway service stations are legally required to be accessible to drivers "
            "on long journeys, which limits competition and allows them to charge a significant "
            "premium — typically <strong>15–25ppl above the national average</strong>. "
            "Excluding them gives a cleaner picture of prices available to most drivers who "
            "can choose where to fill up.<br><br>"
            "Supermarkets (Tesco, Sainsbury's, Asda, Morrisons) typically undercut branded "
            "forecourts (Shell, Esso, BP) by 5–15ppl and are the main driver of the lower "
            "ex-motorway median."
        ),
    ),
    SeriesConfig(
        code="fuel_diesel_ex_mway",
        name="Diesel (B7, ex-motorway) — pence/litre",
        source="fuel_prices",
        dataset_id="desnz_fuel",
        series_id="diesel_ex_mway",
        units="pence/litre",
        frequency="D",
        sa_flag="",
        description="UK diesel (B7) pump price excluding motorway service stations. "
                    "GOV.UK Fuel Finder national median, daily.",
        source_url=_FUEL_SOURCE,
        decimal_places=1,
    ),
]

# ---------------------------------------------------------------------------
# Exchange rates — BoE IADB daily spot rates
# ---------------------------------------------------------------------------
# Source: https://www.bankofengland.co.uk/boeapps/database/
# All rates are expressed as units of foreign currency per GBP (spot, London close).
# daily=False → boe.fetch returns individual business-day observations (no resampling).
# frequency="D" → report.py formats dates as "%-d %b %Y".

_BOE_FX_SOURCE = "https://www.bankofengland.co.uk/boeapps/database/"

FX_SERIES: list[SeriesConfig] = [
    SeriesConfig(
        code="fx_gbpusd",
        name="GBP/USD",
        source="boe",
        dataset_id="boe_iadb",
        series_id="XUDLGBD",
        units="USD per GBP",
        frequency="D",
        sa_flag="",
        description="US dollars per pound sterling, spot rate. London close. BoE IADB.",
        source_url=_BOE_FX_SOURCE,
        decimal_places=4,
    ),
    SeriesConfig(
        code="fx_gbpeur",
        name="GBP/EUR",
        source="boe",
        dataset_id="boe_iadb",
        series_id="XUDLERS",
        units="EUR per GBP",
        frequency="D",
        sa_flag="",
        description="Euro per pound sterling, spot rate. London close. BoE IADB.",
        source_url=_BOE_FX_SOURCE,
        decimal_places=4,
    ),
    SeriesConfig(
        code="fx_gbpjpy",
        name="GBP/JPY",
        source="boe",
        dataset_id="boe_iadb",
        series_id="XUDLJYD",
        units="JPY per GBP",
        frequency="D",
        sa_flag="",
        description="Japanese yen per pound sterling, spot rate. London close. BoE IADB.",
        source_url=_BOE_FX_SOURCE,
        decimal_places=2,
    ),
    SeriesConfig(
        code="fx_gbpchf",
        name="GBP/CHF",
        source="boe",
        dataset_id="boe_iadb",
        series_id="XUDLSFD",
        units="CHF per GBP",
        frequency="D",
        sa_flag="",
        description="Swiss francs per pound sterling, spot rate. London close. BoE IADB.",
        source_url=_BOE_FX_SOURCE,
        decimal_places=4,
    ),
    SeriesConfig(
        code="fx_eri",
        name="Sterling ERI (Broad)",
        source="boe",
        dataset_id="boe_iadb",
        series_id="XUDLBK67",
        units="index (Jan 2005=100)",
        frequency="D",
        sa_flag="",
        description="Sterling effective exchange rate index, broad basket. Trade-weighted. BoE IADB.",
        source_url=_BOE_FX_SOURCE,
        decimal_places=2,
    ),
]

# ---------------------------------------------------------------------------
# FAO Food Price Index
# ---------------------------------------------------------------------------
# Source: https://www.fao.org/worldfoodsituation/foodpricesindex/en
# Base period: 2014–2016 = 100. Monthly, released ~first Friday of each month.
# Nominal: downloaded from monthly CSV.
# Real: downloaded from monthly Excel (nominal deflated by World Bank MUV index).

_FAO_SOURCE = "https://www.fao.org/worldfoodsituation/foodpricesindex/en"

_FAO_EXPLAINER = (
    "<strong>FAO Food Price Index (FFPI)</strong><br><br>"
    "The FFPI measures the monthly change in international prices of a basket "
    "of food commodities. It is a weighted average of five sub-indices covering "
    "cereals, vegetable oils, dairy, meat and sugar, with weights based on average "
    "export shares (2014–2016 base period = 100).<br><br>"
    "<strong>Nominal vs Real:</strong><br>"
    "The <em>nominal</em> index tracks actual USD market prices. A rise means food "
    "costs more in dollar terms today than in the base period — this is what drives "
    "import bills, food insecurity, and CPI pass-through in food-importing countries.<br><br>"
    "The <em>real</em> index deflates the nominal index by the World Bank's Manufactures "
    "Unit Value (MUV) index — the price of manufactured goods that food exporters import. "
    "It asks: is food expensive relative to <em>everything else</em>, or are all prices "
    "rising together? A rising real index suggests genuine structural scarcity or supply "
    "stress, not just dollar depreciation or general inflation.<br><br>"
    "<strong>Anchor level:</strong> The base value of 100 represents 2014–2016 average prices. "
    "Values above 100 indicate food is more expensive in real/nominal terms than that period. "
    "The 2022 peak (nominal ~160) was the highest since records began in 1990, driven by the "
    "Ukraine war and supply-chain disruptions.<br><br>"
    "<strong>Relevance for UK inflation:</strong> The FFPI is a leading indicator for UK food "
    "CPI with a lag of roughly 3–6 months as global commodity prices feed through to "
    "supermarket shelves. It is watched closely by the MPC when assessing food price "
    "contributions to headline inflation."
)

FAO_SERIES: list[SeriesConfig] = [

    SeriesConfig(
        code="fao_fpi_nominal",
        name="FAO Food Price Index — Nominal",
        source="fao_nominal",
        dataset_id="fao_fpi",
        series_id="fpi",
        units="index (2014–16=100)",
        frequency="M",
        sa_flag="",
        description="Overall FAO Food Price Index, nominal. Weighted average of Cereals, Oils, Dairy, Meat and Sugar sub-indices.",
        source_url=_FAO_SOURCE,
        decimal_places=1,
        explainer=_FAO_EXPLAINER,
    ),
    SeriesConfig(
        code="fao_fpi_real",
        name="FAO Food Price Index — Real",
        source="fao_real",
        dataset_id="fao_fpi",
        series_id="real_fpi",
        units="index (2014–16=100)",
        frequency="M",
        sa_flag="",
        description="Overall FAO Food Price Index, real (deflated by World Bank MUV index). Strips out general dollar inflation.",
        source_url=_FAO_SOURCE,
        decimal_places=1,
    ),
    SeriesConfig(
        code="fao_cereals",
        name="Cereals Price Index",
        source="fao_nominal",
        dataset_id="fao_fpi",
        series_id="cereals",
        units="index (2014–16=100)",
        frequency="M",
        sa_flag="",
        description="FAO Cereals Price Index. Covers wheat, maize, rice and coarse grains.",
        source_url=_FAO_SOURCE,
        decimal_places=1,
    ),
    SeriesConfig(
        code="fao_oils",
        name="Vegetable Oils Price Index",
        source="fao_nominal",
        dataset_id="fao_fpi",
        series_id="oils",
        units="index (2014–16=100)",
        frequency="M",
        sa_flag="",
        description="FAO Vegetable Oils Price Index. Covers palm, soy, sunflower and rapeseed oils.",
        source_url=_FAO_SOURCE,
        decimal_places=1,
    ),
    SeriesConfig(
        code="fao_dairy",
        name="Dairy Price Index",
        source="fao_nominal",
        dataset_id="fao_fpi",
        series_id="dairy",
        units="index (2014–16=100)",
        frequency="M",
        sa_flag="",
        description="FAO Dairy Price Index. Covers butter, skimmed milk powder, whole milk powder and cheese.",
        source_url=_FAO_SOURCE,
        decimal_places=1,
    ),
    SeriesConfig(
        code="fao_meat",
        name="Meat Price Index",
        source="fao_nominal",
        dataset_id="fao_fpi",
        series_id="meat",
        units="index (2014–16=100)",
        frequency="M",
        sa_flag="",
        description="FAO Meat Price Index. Covers bovine, poultry, ovine and pig meat.",
        source_url=_FAO_SOURCE,
        decimal_places=1,
    ),
    SeriesConfig(
        code="fao_sugar",
        name="Sugar Price Index",
        source="fao_nominal",
        dataset_id="fao_fpi",
        series_id="sugar",
        units="index (2014–16=100)",
        frequency="M",
        sa_flag="",
        description="FAO Sugar Price Index. Based on ICE and London daily sugar prices.",
        source_url=_FAO_SOURCE,
        decimal_places=1,
    ),
    SeriesConfig(
        code="fao_cereals_real",
        name="Cereals Price Index — Real",
        source="fao_real",
        dataset_id="fao_fpi",
        series_id="real_cereals",
        units="index (2014–16=100)",
        frequency="M",
        sa_flag="",
        description="FAO Cereals Price Index, real (deflated by World Bank MUV index).",
        source_url=_FAO_SOURCE,
        decimal_places=1,
    ),
    SeriesConfig(
        code="fao_oils_real",
        name="Vegetable Oils Price Index — Real",
        source="fao_real",
        dataset_id="fao_fpi",
        series_id="real_oils",
        units="index (2014–16=100)",
        frequency="M",
        sa_flag="",
        description="FAO Vegetable Oils Price Index, real (deflated by World Bank MUV index).",
        source_url=_FAO_SOURCE,
        decimal_places=1,
    ),
    SeriesConfig(
        code="fao_dairy_real",
        name="Dairy Price Index — Real",
        source="fao_real",
        dataset_id="fao_fpi",
        series_id="real_dairy",
        units="index (2014–16=100)",
        frequency="M",
        sa_flag="",
        description="FAO Dairy Price Index, real (deflated by World Bank MUV index).",
        source_url=_FAO_SOURCE,
        decimal_places=1,
    ),
    SeriesConfig(
        code="fao_meat_real",
        name="Meat Price Index — Real",
        source="fao_real",
        dataset_id="fao_fpi",
        series_id="real_meat",
        units="index (2014–16=100)",
        frequency="M",
        sa_flag="",
        description="FAO Meat Price Index, real (deflated by World Bank MUV index).",
        source_url=_FAO_SOURCE,
        decimal_places=1,
    ),
    SeriesConfig(
        code="fao_sugar_real",
        name="Sugar Price Index — Real",
        source="fao_real",
        dataset_id="fao_fpi",
        series_id="real_sugar",
        units="index (2014–16=100)",
        frequency="M",
        sa_flag="",
        description="FAO Sugar Price Index, real (deflated by World Bank MUV index).",
        source_url=_FAO_SOURCE,
        decimal_places=1,
    ),
]

# Combined registry dict keyed by series code
REGISTRY: dict[str, SeriesConfig] = {
    s.code: s for s in ONS_SERIES + HALIFAX_SERIES + HMRC_SERIES + BOE_SERIES + OECD_SERIES + GILT_SERIES + BREAKEVEN_SERIES + FX_SERIES + FUEL_SERIES + FAO_SERIES
}
