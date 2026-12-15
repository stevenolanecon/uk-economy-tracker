"""
Generate a self-contained HTML dashboard from the SQLite database.

Run:  python scripts/generate_report.py
Output: uk_economy/dashboard.html  (open in any browser, no server needed)

Charts use Chart.js (loaded from CDN), which is purpose-built for static HTML
and has no Python version-compatibility issues.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from .db import DB_PATH
from .registry import REGISTRY

OUTPUT_PATH = DB_PATH.parent.parent / "dashboard.html"

# ── Colour palette ─────────────────────────────────────────────────────────────
NAVY   = "#1a2744"
BLUE   = "#2563eb"
GREEN  = "#15803d"
RED    = "#b91c1c"
GREY   = "#64748b"
LGREY  = "#f1f5f9"
BORDER = "#e2e8f0"

GROUPS = {
    "Prices":           ["ons_cpi", "ons_cpih", "ons_rpi"],
    "GDP & Output":     ["ons_gdp_q", "ons_gdp_q_yoy", "ons_gdp_m", "ons_gdp_m_3m", "ons_gdp_level", "ons_retail_vol", "ons_ip"],
    "Labour Market":    ["ons_unemployment", "ons_employment", "ons_inactivity", "ons_awe_total", "ons_awe_total_yoy", "ons_awe_regular", "ons_awe_regular_yoy"],
    "Interest Rates":   ["gilt_2yr", "gilt_5yr", "gilt_10yr", "gilt_20yr", "gilt_30yr", "boe_bank_rate", "boe_mort_new_total", "boe_mort_new_2yr", "boe_mort_new_5yr", "boe_mort_stock_total"],
    "Inflation Expectations": ["breakeven_5y5y", "breakeven_2yr", "breakeven_5yr", "breakeven_10yr", "breakeven_20yr", "breakeven_30yr"],
    "House Prices":     ["halifax_hpi_price", "halifax_hpi_annual", "halifax_hpi_mom"],
    "Public Finances":  ["ons_psnb", "hmrc_total", "hmrc_income_tax", "hmrc_nic", "hmrc_vat", "hmrc_corporation_tax", "hmrc_sdlt"],
    "Business Surveys": ["oecd_cbi_export_orders", "oecd_cbi_business_confidence"],
    "Exchange Rates":   ["fx_eri", "fx_gbpusd", "fx_gbpeur", "fx_gbpjpy", "fx_gbpchf"],
    "Fuel Prices":      ["fuel_brent"],
    "Food Prices":      [],
}

# Groups rendered as nominal+real pairs on a single chart.
# Each entry is (nominal_code, real_code); the nominal series leads the section header.
PAIRED_GROUPS: dict[str, list[tuple[str, str]]] = {
    "Fuel Prices": [
        ("fuel_petrol",         "fuel_diesel"),
        ("fuel_petrol_ex_mway", "fuel_diesel_ex_mway"),
    ],
    "Food Prices": [
        ("fao_fpi_nominal",  "fao_fpi_real"),
        ("fao_cereals",      "fao_cereals_real"),
        ("fao_oils",         "fao_oils_real"),
        ("fao_dairy",        "fao_dairy_real"),
        ("fao_meat",         "fao_meat_real"),
        ("fao_sugar",        "fao_sugar_real"),
    ],
}

# ── DB helpers ─────────────────────────────────────────────────────────────────

def _connect() -> sqlite3.Connection:
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found at {DB_PATH}. Run the pipeline first.")
    return sqlite3.connect(DB_PATH)


def _load_series_meta(con: sqlite3.Connection) -> dict:
    df = pd.read_sql("SELECT * FROM series", con)
    return df.set_index("code").to_dict("index")


def _load_obs(con: sqlite3.Connection, series_db_id: int) -> pd.DataFrame:
    df = pd.read_sql(
        f"SELECT date, value, vintage_date FROM observations "
        f"WHERE series_id={series_db_id} ORDER BY date, vintage_date",
        con,
    )
    if df.empty:
        return df
    # Keep only the latest vintage per date, then reset index cleanly
    df = (
        df.sort_values(["date", "vintage_date"])
        .groupby("date", as_index=False)
        .last()
        .reset_index(drop=True)
    )
    df["date"] = pd.to_datetime(df["date"])
    return df.sort_values("date").reset_index(drop=True)


def _load_all_latest(con: sqlite3.Connection, meta: dict) -> list[dict]:
    from . import health
    fetch_health = health.load()
    rows = []
    for code, m in meta.items():
        obs = _load_obs(con, m["id"])
        if len(obs) < 2:
            continue
        latest = obs.iloc[-1]
        prev   = obs.iloc[-2]
        daily = m.get("frequency") == "D"
        quarterly = m.get("frequency") == "Q"
        if daily:
            date_str = latest["date"].strftime("%-d %b %Y")
        elif quarterly:
            date_str = _quarter_label(latest["date"])
        else:
            date_str = latest["date"].strftime("%b %Y")
        rows.append({
            "code":             code,
            "name":             m["name"],
            "units":            m["units"],
            "sa_flag":          m["sa_flag"] or "",
            "date":             date_str,
            "value":            latest["value"],
            "change":           latest["value"] - prev["value"],
            "next_release_date": m.get("next_release_date") or "",
            "stale":            health.is_stale(latest["date"].date(), m.get("frequency") or ""),
            "failing":          health.is_failing(fetch_health.get(code)),
            "health":           fetch_health.get(code) or {},
        })
    return rows


# ── Formatting ─────────────────────────────────────────────────────────────────

def _fmt(v: float, units: str, dp: int = 1) -> str:
    if units.startswith("%"):
        return f"{v:.{dp}f}%"
    elif "£/week" in units:
        return f"£{v:.0f}"
    elif "£mn" in units:
        return f"£{v:,.0f}mn"
    elif "£bn" in units:
        return f"£{v:.1f}bn"
    elif "thousand" in units:
        return f"{v:.1f}k"
    else:
        return f"{v:,.1f}"


def _arrow(chg: float) -> tuple[str, str]:
    if chg > 0:  return "▲", GREEN
    if chg < 0:  return "▼", RED
    return "▬", GREY


# ── Chart builder (Chart.js) ───────────────────────────────────────────────────

_chart_counter = 0

# Series codes where a zero reference line adds meaning
_ZERO_LINE_CODES = {
    "ons_gdp_q", "ons_gdp_q_yoy", "ons_gdp_m", "ons_gdp_m_3m",
    "ons_retail_vol", "ons_ip", "ons_psnb",
    "halifax_hpi_annual", "halifax_hpi_mom",
    "ons_awe_total_yoy", "ons_awe_regular_yoy",
    "boe_consumer_credit", "boe_m4",
}

# Series codes where the 2% inflation target is relevant (CPI only — BoE mandate)
_INFLATION_CODES = {"ons_cpi"}


def _annotations(code: str, labels: list) -> str:
    """Return a JSON object of chartjs-plugin-annotation annotations for a series."""
    anns: dict = {}

    # COVID-19 period shading (March 2020 – February 2021)
    covid_start, covid_end = "Mar 2020", "Feb 2021"
    if covid_start in labels and covid_end in labels:
        anns["covid"] = {
            "type": "box",
            "xMin": covid_start,
            "xMax": covid_end,
            "backgroundColor": "rgba(148,163,184,0.08)",
            "borderWidth": 0,
            "label": {
                "content": "COVID-19",
                "display": True,
                "position": "start",
                "font": {"size": 9},
                "color": "#94a3b8",
                "backgroundColor": "transparent",
                "padding": 2,
            },
        }

    # 2% Bank of England inflation target
    if code in _INFLATION_CODES:
        anns["inflationTarget"] = {
            "type": "line",
            "yMin": 2,
            "yMax": 2,
            "borderColor": "rgba(148,163,184,0.7)",
            "borderWidth": 1,
            "borderDash": [4, 4],
            "label": {
                "content": "2% target",
                "display": True,
                "position": "end",
                "font": {"size": 9},
                "color": "#94a3b8",
                "backgroundColor": "transparent",
                "padding": {"x": 4, "y": 2},
            },
        }

    # Zero reference line for series where zero is economically meaningful
    if code in _ZERO_LINE_CODES:
        anns["zeroLine"] = {
            "type": "line",
            "yMin": 0,
            "yMax": 0,
            "borderColor": "rgba(100,116,139,0.35)",
            "borderWidth": 1,
        }

    return json.dumps(anns)

_GILT_MATURITIES = [
    ("gilt_2yr",  "2yr"),
    ("gilt_5yr",  "5yr"),
    ("gilt_10yr", "10yr"),
    ("gilt_20yr", "20yr"),
    ("gilt_30yr", "30yr"),
]


def _yield_curve_chart(con: sqlite3.Connection) -> str:
    """Render a Chart.js yield curve snapshot: latest + 1-month-ago + 1-year-ago."""
    global _chart_counter
    _chart_counter += 1
    chart_id = f"chart_{_chart_counter}"

    labels = [m for _, m in _GILT_MATURITIES]
    labels_json = json.dumps(labels)

    def _curve_for_date(target: date) -> list[float | None]:
        vals = []
        for code, _ in _GILT_MATURITIES:
            row = con.execute(
                """
                SELECT o.value FROM observations o
                JOIN series s ON s.id = o.series_id
                WHERE s.code = ? AND o.date <= ?
                  AND o.vintage_date = (
                    SELECT MAX(o2.vintage_date) FROM observations o2
                    WHERE o2.series_id = o.series_id AND o2.date = o.date
                  )
                ORDER BY o.date DESC LIMIT 1
                """,
                (code, target.isoformat()),
            ).fetchone()
            vals.append(round(row[0], 3) if row else None)
        return vals

    today = date.today()
    latest_vals   = _curve_for_date(today)
    month_ago_dt  = today - timedelta(days=30)
    year_ago_dt   = today - timedelta(days=365)
    month_ago_vals = _curve_for_date(month_ago_dt)
    year_ago_vals  = _curve_for_date(year_ago_dt)

    # Actual dates retrieved (for legend labels)
    def _actual_date(target: date, code: str = "gilt_10yr") -> str:
        row = con.execute(
            """
            SELECT o.date FROM observations o
            JOIN series s ON s.id = o.series_id
            WHERE s.code = ? AND o.date <= ?
              AND o.vintage_date = (
                SELECT MAX(o2.vintage_date) FROM observations o2
                WHERE o2.series_id = o.series_id AND o2.date = o.date
              )
            ORDER BY o.date DESC LIMIT 1
            """,
            (code, target.isoformat()),
        ).fetchone()
        if row:
            return datetime.strptime(row[0], "%Y-%m-%d").strftime("%-d %b %Y")
        return str(target)

    latest_label    = _actual_date(today)
    month_ago_label = _actual_date(month_ago_dt)
    year_ago_label  = _actual_date(year_ago_dt)

    latest_json    = json.dumps(latest_vals)
    month_ago_json = json.dumps(month_ago_vals)
    year_ago_json  = json.dumps(year_ago_vals)

    return f"""
<div class="yield-curve-wrap">
  <div class="yield-curve-title">UK Gilt Yield Curve</div>
  <canvas id="{chart_id}" height="90"></canvas>
</div>
<script>
(function() {{
  var ctx = document.getElementById('{chart_id}').getContext('2d');
  new Chart(ctx, {{
    type: 'line',
    data: {{
      labels: {labels_json},
      datasets: [
        {{
          label: '{latest_label}',
          data: {latest_json},
          borderColor: '{BLUE}',
          backgroundColor: '{BLUE}18',
          borderWidth: 2.5,
          pointRadius: 4,
          fill: true,
          tension: 0.3,
        }},
        {{
          label: '{month_ago_label}',
          data: {month_ago_json},
          borderColor: '{GREY}',
          borderWidth: 1.5,
          borderDash: [5, 3],
          pointRadius: 3,
          fill: false,
          tension: 0.3,
        }},
        {{
          label: '{year_ago_label}',
          data: {year_ago_json},
          borderColor: '{NAVY}55',
          borderWidth: 1.5,
          borderDash: [2, 4],
          pointRadius: 3,
          fill: false,
          tension: 0.3,
        }},
      ]
    }},
    options: {{
      responsive: true,
      plugins: {{
        legend: {{ display: true, labels: {{ boxWidth: 24, font: {{ size: 11 }} }} }},
        tooltip: {{
          callbacks: {{
            label: function(ctx) {{ return ctx.dataset.label + ': ' + ctx.parsed.y + '%'; }}
          }}
        }}
      }},
      scales: {{
        x: {{
          grid: {{ color: '#f1f5f9' }},
          border: {{ display: false }},
          ticks: {{ font: {{ size: 10 }}, color: '#94a3b8' }}
        }},
        y: {{
          grid: {{ color: '#f1f5f9', drawBorder: false }},
          border: {{ display: false }},
          ticks: {{ font: {{ size: 10 }}, color: '#94a3b8', callback: function(v) {{ return v + '%'; }} }},
          title: {{ display: false }}
        }}
      }}
    }}
  }});
}})();
</script>"""

def _quarter_label(dt) -> str:
    q = (dt.month - 1) // 3 + 1
    return f"Q{q} {dt.year}"


def _make_chart(obs: pd.DataFrame, code: str, units: str, years: int = 10, smooth: bool = False, daily: bool = False, quarterly: bool = False) -> str:
    global _chart_counter
    _chart_counter += 1
    chart_id = f"chart_{_chart_counter}"

    cutoff   = obs["date"].max() - pd.DateOffset(years=years)
    plot_df  = obs[obs["date"] >= cutoff].reset_index(drop=True)

    if daily:
        labels = plot_df["date"].dt.strftime("%d %b %Y").tolist()
    elif quarterly:
        labels = [_quarter_label(d) for d in plot_df["date"]]
    else:
        labels = plot_df["date"].dt.strftime("%b %Y").tolist()
    values = [round(v, 4) for v in plot_df["value"].tolist()]

    labels_json = json.dumps(labels)
    values_json = json.dumps(values)

    # Build second dataset for 12-month rolling average if requested
    smooth_dataset = ""
    legend_display = "false"
    if smooth:
        roll = (
            obs.set_index("date")["value"]
            .rolling(12, min_periods=6)
            .mean()
            .reset_index()
        )
        roll = roll[roll["date"] >= cutoff].reset_index(drop=True)
        smooth_vals = [None if pd.isna(v) else round(v, 4) for v in roll["value"].tolist()]
        smooth_json = json.dumps(smooth_vals)
        smooth_dataset = f""",{{
        label: '12m avg',
        data: {smooth_json},
        borderColor: '{RED}',
        borderWidth: 2,
        borderDash: [4, 3],
        pointRadius: 0,
        pointHoverRadius: 4,
        pointHoverBackgroundColor: '{RED}',
        fill: false,
        tension: 0
      }}"""
        legend_display = "true"

    units_escaped = units.replace("'", "\\'")
    ann_json = _annotations(code, labels)
    return f"""
<div class="chart-wrap">
  <canvas id="{chart_id}" height="110"></canvas>
</div>
<script>
(function() {{
  var ctx = document.getElementById('{chart_id}');
  new Chart(ctx, {{
    type: 'line',
    data: {{
      labels: {labels_json},
      datasets: [{{
        label: 'Monthly',
        data: {values_json},
        borderColor: '{NAVY}',
        borderWidth: 1.5,
        pointRadius: 0,
        pointHoverRadius: 4,
        pointHoverBackgroundColor: '{NAVY}',
        fill: false,
        tension: 0
      }}{smooth_dataset}]
    }},
    options: {{
      responsive: true,
      maintainAspectRatio: true,
      interaction: {{ mode: 'index', intersect: false }},
      plugins: {{
        legend: {{ display: {legend_display}, labels: {{ boxWidth: 20, font: {{ size: 11 }} }} }},
        tooltip: {{
          callbacks: {{
            label: function(ctx) {{ return ctx.dataset.label + ': ' + ctx.parsed.y + ' {units_escaped}'; }}
          }}
        }},
        annotation: {{ annotations: {ann_json} }}
      }},
      scales: {{
        x: {{
          grid: {{ display: false }},
          border: {{ display: false }},
          ticks: {{ maxTicksLimit: 6, font: {{ size: 10 }}, color: '#94a3b8' }}
        }},
        y: {{
          grid: {{ color: '#f1f5f9', drawBorder: false }},
          border: {{ display: false }},
          ticks: {{ font: {{ size: 10 }}, color: '#94a3b8', maxTicksLimit: 5 }},
          title: {{ display: false }}
        }}
      }}
    }}
  }});
}})();
</script>"""


# ── HTML components ────────────────────────────────────────────────────────────

def _next_release_str(date_str) -> str:
    if not date_str or not isinstance(date_str, str):
        return ""
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        return dt.strftime("%-d %b %Y")
    except ValueError:
        return date_str


def _scorecard_card(row: dict) -> str:
    arrow, color = _arrow(row["change"])
    dp = REGISTRY[row["code"]].decimal_places if row["code"] in REGISTRY else 1
    val_str = _fmt(row["value"], row["units"], dp)
    chg_str = _fmt(abs(row["change"]), row["units"], dp)
    sa = f'<span class="tag">{row["sa_flag"]}</span>' if row["sa_flag"] else ""
    next_rel = _next_release_str(row.get("next_release_date", ""))
    next_label = "Next MPC" if row["code"] == "boe_bank_rate" else "Next"
    next_html = f'<div class="card-next">{next_label}: {next_rel}</div>' if next_rel else ""
    status_html = ""
    if row.get("failing"):
        h = row.get("health", {})
        since = (h.get("failing_since") or "")[:10]
        last_ok = (h.get("last_success") or "")[:10] or "unknown"
        err = (h.get("last_error") or "").replace('"', "'")[:160]
        tip = f"Update has failed {h.get('consecutive_failures', '?')} runs in a row"
        tip += f" (since {since})" if since else ""
        tip += f". Last successful update: {last_ok}. Error: {err}"
        status_html += f'<span class="status status-failing" title="{tip}">Update failing</span>'
    if row.get("stale"):
        status_html += ('<span class="status status-stale" title="The latest figure is older '
                        'than normal for how often this series is published">Out of date</span>')
    if status_html:
        status_html = f'<div class="card-status">{status_html}</div>'
    card_cls = "card card-stale" if row.get("stale") or row.get("failing") else "card"
    return f"""
<div class="{card_cls}">
  <div class="card-name">{row['name']} {sa}</div>
  <div class="card-value">{val_str}</div>
  <div class="card-change" style="color:{color}">{arrow} {chg_str}</div>
  <div class="card-date">{row['date']} &bull; {row['units']}</div>
  {next_html}
  {status_html}
</div>"""


def _health_summary_html(rows: list[dict]) -> str:
    """One-line summary above the scorecard when any series is stale/failing."""
    stale = [r for r in rows if r.get("stale")]
    failing = [r for r in rows if r.get("failing")]
    if not stale and not failing:
        return ""
    parts = []
    if failing:
        parts.append(f"{len(failing)} series failing to update")
    if stale:
        parts.append(f"{len(stale)} out of date")
    names = ", ".join(sorted({r["name"] for r in failing + stale})[:8])
    return (f'<div class="health-summary"><strong>Data health:</strong> '
            f'{" · ".join(parts)} — {names}{"…" if len(set(r["code"] for r in failing + stale)) > 8 else ""}</div>')


SMOOTH_GROUPS = {"Public Finances"}

_SNAPSHOT_PATH = DB_PATH.parent / "fuel_snapshot.json"

_SCATTER_COLORS = {
    "motorway":   "#b91c1c",   # red
    "supermarket": "#15803d",  # green
    "other":      "#2563eb",   # blue
}


def _fuel_scatter_chart() -> str:
    """
    Render a scatter chart showing today's per-station pump price distribution
    for petrol (E10) and diesel (B7), with jitter and a median line overlay.
    Points are colour-coded by station type (motorway / supermarket / other).
    Returns "" if the snapshot file is missing or empty.
    """
    if not _SNAPSHOT_PATH.exists():
        return ""
    try:
        snap = json.loads(_SNAPSHOT_PATH.read_text())
    except Exception:
        return ""

    stations = snap.get("stations", [])
    if not stations:
        return ""

    snap_date = snap.get("date", "")

    import random as _random
    _random.seed(42)  # reproducible jitter

    # Build datasets: one per (fuel_type × station_type)
    # x = group offset + jitter, y = price
    # Groups: 0 = E10, 1 = B7
    datasets: list[dict] = []
    medians: dict[str, float] = {}  # "E10" / "B7"

    for fuel_key, group_x, label_prefix in [("E10", 0, "Petrol (E10)"), ("B7", 1, "Diesel (B7)")]:
        by_type: dict[str, list[float]] = {"motorway": [], "supermarket": [], "other": []}
        for st in stations:
            price = st.get(fuel_key)
            if price is None:
                continue
            stype = st.get("type", "other")
            by_type.setdefault(stype, []).append(price)

        all_prices = [p for pts in by_type.values() for p in pts]
        if all_prices:
            import statistics as _stats
            medians[fuel_key] = _stats.median(all_prices)

        for stype, prices in by_type.items():
            if not prices:
                continue
            color = _SCATTER_COLORS.get(stype, "#64748b")
            pts = [
                {"x": round(group_x + _random.uniform(-0.35, 0.35), 4), "y": p}
                for p in prices
            ]
            datasets.append({
                "label": f"{label_prefix} — {stype}",
                "data": pts,
                "backgroundColor": color + "88",  # alpha
                "borderColor": color,
                "borderWidth": 0.5,
                "pointRadius": 4,
                "pointHoverRadius": 6,
            })

    if not datasets:
        return ""

    # Build median annotation lines as extra datasets (type line, not scatter)
    for fuel_key, group_x in [("E10", 0), ("B7", 1)]:
        med = medians.get(fuel_key)
        if med is None:
            continue
        datasets.append({
            "label": f"Median {'E10' if fuel_key == 'E10' else 'B7'}: {med:.1f}p",
            "type": "line",
            "data": [
                {"x": group_x - 0.45, "y": med},
                {"x": group_x + 0.45, "y": med},
            ],
            "borderColor": "#1a2744",
            "borderWidth": 2.5,
            "borderDash": [6, 3],
            "pointRadius": 0,
            "fill": False,
        })

    global _chart_counter
    _chart_counter += 1
    chart_id = f"chart_{_chart_counter}"

    datasets_json = json.dumps(datasets)
    med_e10 = medians.get("E10")
    med_b7  = medians.get("B7")
    med_label = ""
    if med_e10 and med_b7:
        med_label = f"Petrol median: {med_e10:.1f}p &nbsp;|&nbsp; Diesel median: {med_b7:.1f}p"

    return f"""
<div class="yield-curve-wrap" style="margin-bottom:40px">
  <div class="yield-curve-title">Fuel Price Distribution — Today&apos;s Forecourt Snapshot
    <span style="font-size:0.8rem;font-weight:400;color:#64748b;margin-left:12px">{snap_date}</span>
  </div>
  {f'<p style="text-align:center;font-size:0.85rem;color:#1a2744;margin:4px 0 8px">{med_label}</p>' if med_label else ""}
  <div style="display:flex;justify-content:center;gap:16px;flex-wrap:wrap;font-size:0.78rem;margin-bottom:8px">
    <span><span style="display:inline-block;width:12px;height:12px;border-radius:50%;background:#b91c1c;margin-right:4px"></span>Motorway</span>
    <span><span style="display:inline-block;width:12px;height:12px;border-radius:50%;background:#15803d;margin-right:4px"></span>Supermarket</span>
    <span><span style="display:inline-block;width:12px;height:12px;border-radius:50%;background:#2563eb;margin-right:4px"></span>Other forecourt</span>
    <span><span style="display:inline-block;width:24px;height:3px;background:#1a2744;margin-right:4px;vertical-align:middle"></span>Median</span>
  </div>
  <canvas id="{chart_id}" height="110"></canvas>
</div>
<script>
(function(){{
  var ctx = document.getElementById('{chart_id}').getContext('2d');
  new Chart(ctx, {{
    type: 'scatter',
    data: {{ datasets: {datasets_json} }},
    options: {{
      responsive: true,
      animation: false,
      plugins: {{
        legend: {{ display: false }},
        tooltip: {{
          callbacks: {{
            label: function(item) {{
              return item.dataset.label + ': ' + item.parsed.y.toFixed(1) + 'p';
            }}
          }}
        }}
      }},
      scales: {{
        x: {{
          type: 'linear',
          min: -0.6,
          max: 1.6,
          ticks: {{
            callback: function(v) {{
              if (Math.abs(v) < 0.05) return 'Petrol (E10)';
              if (Math.abs(v - 1) < 0.05) return 'Diesel (B7)';
              return '';
            }},
            stepSize: 1,
          }},
          grid: {{ display: false }},
        }},
        y: {{
          title: {{ display: true, text: 'pence / litre' }},
          ticks: {{ callback: function(v) {{ return v.toFixed(0) + 'p'; }} }},
        }}
      }}
    }}
  }});
}})();
</script>"""


def _series_section(code: str, meta: dict, con: sqlite3.Connection, smooth: bool = False) -> str:
    if code not in meta:
        return ""
    m   = meta[code]
    obs = _load_obs(con, m["id"])
    if obs.empty:
        return ""

    cfg = REGISTRY.get(code)
    latest  = obs.iloc[-1]
    prev    = obs.iloc[-2] if len(obs) > 1 else None
    chg     = latest["value"] - prev["value"] if prev is not None else 0
    arrow, color = _arrow(chg)
    dp = cfg.decimal_places if cfg else 1
    val_str = _fmt(latest["value"], m["units"], dp)
    chg_str = _fmt(abs(chg), m["units"], dp)

    daily = m.get("frequency") == "D"
    quarterly = m.get("frequency") == "Q"
    if daily:
        date_fmt = "%-d %b %Y"
    elif quarterly:
        date_fmt = None  # use _quarter_label
    else:
        date_fmt = "%b %Y"
    chart = _make_chart(obs, code, m["units"], smooth=smooth, daily=daily, quarterly=quarterly)

    recent = obs.tail(20 if daily else 12).sort_values("date", ascending=False).copy()
    trows  = "".join(
        f'<tr><td>{_quarter_label(r["date"]) if quarterly else r["date"].strftime(date_fmt)}</td>'
        f'<td class="num">{_fmt(r["value"], m["units"], dp)}</td></tr>'
        for _, r in recent.iterrows()
    )
    source_link = ""
    bulletin_link = ""
    if cfg:
        if cfg.source_url:
            source_link = f'<a class="src-link" href="{cfg.source_url}" target="_blank" rel="noopener">Data source ↗</a>'
        if cfg.bulletin_url:
            bulletin_link = f'<a class="src-link" href="{cfg.bulletin_url}" target="_blank" rel="noopener">Latest bulletin ↗</a>'
    links_html = f'<div class="series-links">{source_link}{bulletin_link}</div>' if (source_link or bulletin_link) else ""

    return f"""
<div class="series-block" id="{code}">
  <div class="series-header">
    <div>
      <div class="series-name">{m['name']}</div>
      <div class="series-meta">{m['units']} &bull; {m['sa_flag'] or 'NSA'} &bull; {m['description']}</div>
      {links_html}
    </div>
    <div class="series-latest">
      <span class="big-val">{val_str}</span>
      <span class="big-chg" style="color:{color}">{arrow} {chg_str}</span>
      <span class="series-date">{_quarter_label(latest['date']) if quarterly else latest['date'].strftime(date_fmt)}</span>
    </div>
  </div>
  {chart}
  {f'<details class="explainer-wrap"><summary>How to read this</summary><div class="explainer-body">{cfg.explainer}</div></details>' if cfg and cfg.explainer else ''}
  <details class="data-table-wrap">
    <summary>Recent data</summary>
    <table class="data-table">
      <thead><tr><th>Period</th><th>Value</th></tr></thead>
      <tbody>{trows}</tbody>
    </table>
  </details>
</div>"""


def _paired_series_section(code_a: str, code_b: str, meta: dict, con: sqlite3.Connection) -> str:
    """Render one section block with two series overlaid on a single chart (e.g. nominal + real)."""
    if code_a not in meta or code_b not in meta:
        return _series_section(code_a, meta, con) if code_a in meta else ""

    m_a = meta[code_a]
    m_b = meta[code_b]
    obs_a = _load_obs(con, m_a["id"])
    obs_b = _load_obs(con, m_b["id"])
    if obs_a.empty:
        return ""

    cfg_a = REGISTRY.get(code_a)
    dp = cfg_a.decimal_places if cfg_a else 1
    label_a = m_a["name"].split(" — ")[0]
    label_b = m_b["name"].split(" — ")[0]
    title_name = f"{label_a} & {label_b}"
    latest_a = obs_a.iloc[-1]
    prev_a   = obs_a.iloc[-2] if len(obs_a) > 1 else None
    chg_a    = latest_a["value"] - prev_a["value"] if prev_a is not None else 0
    arrow, color = _arrow(chg_a)
    val_str  = _fmt(latest_a["value"], m_a["units"], dp)
    chg_str  = _fmt(abs(chg_a), m_a["units"], dp)
    daily_a = m_a.get("frequency") == "D"
    date_str = latest_a["date"].strftime("%-d %b %Y" if daily_a else "%b %Y")

    latest_b_str = ""
    if not obs_b.empty:
        lb = obs_b.iloc[-1]
        lb_date = lb["date"].strftime("%-d %b %Y" if daily_a else "%b %Y")
        latest_b_str = f' &nbsp;<span style="color:{GREY};font-size:0.82em">{label_b}: {_fmt(lb["value"], m_b["units"], dp)} ({lb_date})</span>'

    # Build dual-line chart
    global _chart_counter
    _chart_counter += 1
    chart_id = f"chart_{_chart_counter}"
    years = 10
    cutoff = obs_a["date"].max() - pd.DateOffset(years=years)

    plot_a = obs_a[obs_a["date"] >= cutoff].reset_index(drop=True)
    daily_pair = m_a.get("frequency") == "D"
    date_fmt_pair = "%-d %b %Y" if daily_pair else "%b %Y"
    labels = plot_a["date"].dt.strftime(date_fmt_pair).tolist()
    vals_a = [round(v, 4) for v in plot_a["value"].tolist()]

    # Align series b to same labels
    if not obs_b.empty:
        plot_b = obs_b[obs_b["date"] >= cutoff].set_index("date")["value"]
        vals_b = [
            round(float(plot_b.get(d, float("nan"))), 4) if not pd.isna(plot_b.get(d, float("nan"))) else None
            for d in plot_a["date"]
        ]
    else:
        vals_b = [None] * len(vals_a)

    units_esc = m_a["units"].replace("'", "\\'")

    covid_ann = _annotations("", labels)  # COVID shading only (no code-specific lines)
    chart_html = f"""
<div class="chart-wrap">
  <canvas id="{chart_id}" height="110"></canvas>
</div>
<script>
(function() {{
  var ctx = document.getElementById('{chart_id}');
  new Chart(ctx, {{
    type: 'line',
    data: {{
      labels: {json.dumps(labels)},
      datasets: [
        {{
          label: '{label_a}',
          data: {json.dumps(vals_a)},
          borderColor: '{NAVY}',
          borderWidth: 1.8,
          pointRadius: 0,
          pointHoverRadius: 4,
          fill: false,
          tension: 0
        }},
        {{
          label: '{label_b}',
          data: {json.dumps(vals_b)},
          borderColor: '{BLUE}',
          borderWidth: 1.8,
          borderDash: [5, 3],
          pointRadius: 0,
          pointHoverRadius: 4,
          fill: false,
          tension: 0
        }}
      ]
    }},
    options: {{
      responsive: true,
      maintainAspectRatio: true,
      interaction: {{ mode: 'index', intersect: false }},
      plugins: {{
        legend: {{ display: true, labels: {{ boxWidth: 20, font: {{ size: 11 }} }} }},
        tooltip: {{
          callbacks: {{
            title: function(items) {{ return items[0].label; }},
            label: function(ctx) {{ return ctx.dataset.label + ': ' + ctx.parsed.y + ' {units_esc}'; }}
          }}
        }},
        annotation: {{ annotations: {covid_ann} }}
      }},
      scales: {{
        x: {{
          grid: {{ display: false }},
          border: {{ display: false }},
          ticks: {{ maxTicksLimit: 6, font: {{ size: 10 }}, color: '#94a3b8' }}
        }},
        y: {{
          grid: {{ color: '#f1f5f9', drawBorder: false }},
          border: {{ display: false }},
          ticks: {{ font: {{ size: 10 }}, color: '#94a3b8', maxTicksLimit: 5 }},
          title: {{ display: false }}
        }}
      }}
    }}
  }});
}})();
</script>"""

    # Combined data table
    merged = obs_a[["date", "value"]].rename(columns={"value": "nominal"})
    if not obs_b.empty:
        merged = merged.merge(
            obs_b[["date", "value"]].rename(columns={"value": "real"}),
            on="date", how="left"
        )
    else:
        merged["real"] = None
    recent = merged.tail(12).sort_values("date", ascending=False)
    trows = "".join(
        f'<tr><td>{r["date"].strftime("%b %Y")}</td>'
        f'<td class="num">{_fmt(r["nominal"], m_a["units"], dp)}</td>'
        f'<td class="num">{_fmt(r["real"], m_b["units"], dp) if pd.notna(r.get("real")) else "—"}</td></tr>'
        for _, r in recent.iterrows()
    )

    source_link = f'<a class="src-link" href="{cfg_a.source_url}" target="_blank" rel="noopener">Data source ↗</a>' if cfg_a and cfg_a.source_url else ""
    links_html = f'<div class="series-links">{source_link}</div>' if source_link else ""
    explainer_html = (
        f'<details class="explainer-wrap"><summary>How to read this</summary>'
        f'<div class="explainer-body">{cfg_a.explainer}</div></details>'
    ) if cfg_a and cfg_a.explainer else ""

    return f"""
<div class="series-block" id="{code_a}">
  <div class="series-header">
    <div>
      <div class="series-name">{title_name}</div>
      <div class="series-meta">{m_a["units"]} &bull; 2014–16=100 &bull; {m_a["description"].split(".")[0]}</div>
      {links_html}
    </div>
    <div class="series-latest">
      <span class="big-val">{val_str}</span>
      <span class="big-chg" style="color:{color}">{arrow} {chg_str}</span>
      <span class="series-date">Nominal &bull; {date_str}</span>
      {latest_b_str}
    </div>
  </div>
  {chart_html}
  {explainer_html}
  <details class="data-table-wrap">
    <summary>Recent data</summary>
    <table class="data-table">
      <thead><tr><th>Period</th><th>Nominal</th><th>Real</th></tr></thead>
      <tbody>{trows}</tbody>
    </table>
  </details>
</div>"""


# ── Projections page ───────────────────────────────────────────────────────────

def _proj_table(title: str, note: str, obr_headers: list[str], obr_row: list,
                boe_headers: list[str], boe_row: list) -> str:
    def _cell(v):
        if v is None:
            return '<td class="num proj-na">—</td>'
        return f'<td class="num">{v}%</td>'

    obr_th = "".join(f"<th>{h}</th>" for h in obr_headers)
    boe_th = "".join(f"<th>{h}</th>" for h in boe_headers)
    obr_cells = "".join(_cell(v) for v in obr_row)
    boe_cells = "".join(_cell(v) for v in boe_row)

    # If headers are identical, use a single header row; otherwise show both
    if obr_headers == boe_headers:
        head_html = f"<tr><th>Source</th>{obr_th}</tr>"
        obr_tr = f'<tr><td class="proj-src obr-src">OBR</td>{obr_cells}</tr>'
        boe_tr = f'<tr><td class="proj-src boe-src">BoE</td>{boe_cells}</tr>'
    else:
        head_html = (
            f'<tr><th>Source</th>{obr_th}</tr>'
            f'<tr class="boe-header-row"><th></th>{boe_th}</tr>'
        )
        obr_tr = f'<tr><td class="proj-src obr-src">OBR</td>{obr_cells}</tr>'
        boe_tr = f'<tr><td class="proj-src boe-src">BoE</td>{boe_cells}</tr>'

    return f"""
<div class="proj-block">
  <div class="proj-title">{title}</div>
  <div class="proj-note">{note}</div>
  <table class="proj-table">
    <thead>{head_html}</thead>
    <tbody>{obr_tr}{boe_tr}</tbody>
  </table>
</div>"""


def _projections_has_new() -> bool:
    """Return True if either OBR or BoE projection zip was downloaded within 14 days."""
    from datetime import date as _date
    from .projections import PROJ_DIR
    cutoff = (_date.today() - __import__("datetime").timedelta(days=14)).toordinal()
    for name in ("obr_efo_latest.zip", "boe_mpr_latest.zip"):
        p = PROJ_DIR / name
        if p.exists() and _date.fromtimestamp(p.stat().st_mtime).toordinal() >= cutoff:
            return True
    return False


def _build_projections_html() -> str:
    try:
        from .projections import load_projections, _quarterly_to_annual
        obr, boe = load_projections()
    except Exception as e:
        log.warning(f"Could not load projections: {e}")
        return '<p style="color:#64748b;padding:24px 0">Projections data unavailable.</p>'

    if not obr and not boe:
        return '<p style="color:#64748b;padding:24px 0">Projections data unavailable.</p>'

    show_years = ["2025", "2026", "2027", "2028"]

    # CPI: OBR uses fiscal years, BoE uses calendar year averages
    obr_cpi_fy = obr.get("cpi", {}) if obr else {}
    fy_headers = ["2024-25", "2025-26", "2026-27", "2027-28", "2028-29"]
    obr_cpi_row = [obr_cpi_fy.get(fy) for fy in fy_headers]
    boe_cpi_annual = _quarterly_to_annual(boe.get("cpi", {})) if boe else {}
    boe_cpi_headers = ["2024", "2025", "2026", "2027", "2028"]
    boe_cpi_row = [boe_cpi_annual.get(yr) for yr in boe_cpi_headers]

    # GDP and unemployment use shared calendar year headers
    obr_gdp = obr.get("gdp", {}) if obr else {}
    boe_gdp = _quarterly_to_annual(boe.get("gdp", {})) if boe else {}
    obr_unemp = obr.get("unemployment", {}) if obr else {}
    boe_unemp = boe.get("unemployment", {}) if boe else {}

    obr_label = obr["report"] if obr else "OBR"
    boe_label = boe["report"] if boe else "BoE"

    cpi_table = _proj_table(
        "CPI Inflation (%)",
        "OBR: fiscal year Apr–Mar. BoE: calendar year average of quarterly central projections.",
        fy_headers, obr_cpi_row,
        boe_cpi_headers, boe_cpi_row,
    )
    gdp_table = _proj_table(
        "GDP Growth (%, year-on-year)",
        "OBR: calendar year. BoE: average of quarterly YoY central projections.",
        show_years, [obr_gdp.get(y) for y in show_years],
        show_years, [boe_gdp.get(y) for y in show_years],
    )
    unemp_table = _proj_table(
        "Unemployment Rate (%, Q4)",
        "ILO definition, Q4 value. Calendar year basis for both sources.",
        show_years, [obr_unemp.get(y) for y in show_years],
        show_years, [boe_unemp.get(y) for y in show_years],
    )

    return f"""
<div class="proj-sources">
  <span class="badge badge-obr">OBR</span> {obr_label} &nbsp;&nbsp;
  <span class="badge badge-boe">BoE</span> {boe_label}
</div>
{cpi_table}{gdp_table}{unemp_table}"""


# ── Schedule page ──────────────────────────────────────────────────────────────

def _build_schedule_html(con: sqlite3.Connection) -> str:
    """Build the upcoming releases & events schedule for the next ~6 weeks."""
    from .collectors.cbi import next_expected_release
    from .collectors.mpc import fetch_mpc_dates
    from .collectors.pmi import fetch_pmi_dates
    from .collectors.release_calendar import fetch_upcoming_dates

    today = date.today()
    cutoff = today + timedelta(weeks=6)
    today_str = today.isoformat()
    cutoff_str = cutoff.isoformat()

    events: list[tuple[str, str, str]] = []  # (iso_date, label, category)

    # --- ONS release dates: query calendar directly for each unique keyword ---
    # Build keyword → display label mapping from registry
    keyword_to_label: dict[str, str] = {}
    for cfg in REGISTRY.values():
        if cfg.release_keywords and cfg.release_keywords not in keyword_to_label:
            # Use a short human-readable label derived from the keyword
            keyword_to_label[cfg.release_keywords] = cfg.release_keywords.title()

    seen: dict[str, set[str]] = {}  # date → set of labels
    for keyword, label in keyword_to_label.items():
        dates = fetch_upcoming_dates(keyword, today_str, cutoff_str)
        for d in dates:
            seen.setdefault(d, set()).add(label)

    for d, labels in seen.items():
        events.append((d, ", ".join(sorted(labels)), "release"))

    # --- MPC dates ---
    try:
        mpc_dates = fetch_mpc_dates()
        for d, label in mpc_dates:
            try:
                dt = date.fromisoformat(d)
            except ValueError:
                continue
            if dt < today or dt > cutoff:
                continue
            # Simplify label
            short = "MPC meeting"
            if "Monetary Policy Report" in label:
                short = "MPC meeting + Monetary Policy Report"
            events.append((d, short, "mpc"))
    except Exception as e:
        log.warning(f"Could not fetch MPC dates for schedule: {e}")

    # --- PMI dates ---
    try:
        pmi_dates = fetch_pmi_dates()
        for d, label in pmi_dates:
            try:
                dt = date.fromisoformat(d)
            except ValueError:
                continue
            if dt < today or dt > cutoff:
                continue
            events.append((d, label, "pmi"))
    except Exception as e:
        log.warning(f"Could not fetch PMI dates for schedule: {e}")

    # --- CBI Industrial Trends Survey ---
    # cbi.org.uk blocks automated access, so use the estimated release date
    # (see collectors/cbi.py) — marked "(est.)" since it's not an official date.
    try:
        nxt = next_expected_release(today)
        if today <= nxt <= cutoff:
            events.append((nxt.isoformat(), "CBI Industrial Trends Survey (est.)", "cbi"))
    except Exception as e:
        log.warning(f"Could not fetch CBI dates for schedule: {e}")

    # --- BoE upcoming speeches ---
    try:
        from .collectors.boe_speeches import fetch_upcoming_speech_dates
        for d, label in fetch_upcoming_speech_dates():
            try:
                dt = date.fromisoformat(d)
            except ValueError:
                continue
            if dt < today or dt > cutoff:
                continue
            events.append((d, label, "speech"))
    except Exception as e:
        log.warning(f"Could not fetch BoE speech dates for schedule: {e}")

    events.sort(key=lambda x: x[0])

    if not events:
        return '<p style="color:#64748b;padding:24px 0">No scheduled releases in the next 6 weeks.</p>'

    # Group by week
    rows_html = ""
    current_week = None
    for iso_date, label, category in events:
        dt = date.fromisoformat(iso_date)
        # Week label: "Week of Mon DD Mon"
        week_start = dt - timedelta(days=dt.weekday())
        week_label = f"w/c {week_start.strftime('%-d %B')}"
        if week_label != current_week:
            if current_week is not None:
                rows_html += "</div>"
            rows_html += f'<div class="schedule-week"><div class="week-label">{week_label}</div>'
            current_week = week_label

        day_str = dt.strftime("%A %-d %b")
        if category == "mpc":
            icon = "🏦"
            badge = f'<span class="badge badge-mpc">MPC</span>'
            label_html = f"{label} {badge}"
        elif category == "pmi":
            icon = "📈"
            badge = f'<span class="badge badge-pmi">PMI</span>'
            label_html = (
                f'<a href="https://www.pmi.spglobal.com/Public/Release/PressReleases?language=en" '
                f'target="_blank" rel="noopener" style="color:inherit;text-decoration:none">'
                f'{label}</a> {badge}'
            )
        elif category == "cbi":
            icon = "🏭"
            badge = f'<span class="badge badge-cbi">CBI</span>'
            label_html = (
                f'<a href="https://www.cbi.org.uk/media-centre/" '
                f'target="_blank" rel="noopener" style="color:inherit;text-decoration:none">'
                f'{label}</a> {badge}'
            )
        elif category == "speech":
            icon = "🎤"
            badge = f'<span class="badge badge-speech">Speech</span>'
            label_html = (
                f'<a href="https://www.bankofengland.co.uk/news/speeches" '
                f'target="_blank" rel="noopener" style="color:inherit;text-decoration:none">'
                f'{label}</a> {badge}'
            )
        else:
            icon = "📊"
            badge = f'<span class="badge badge-release">Release</span>'
            label_html = f"{label} {badge}"

        rows_html += f"""
<div class="schedule-row">
  <div class="sched-day">{icon} {day_str}</div>
  <div class="sched-label">{label_html}</div>
</div>"""

    if current_week:
        rows_html += "</div>"

    return rows_html


_FURTHER_READING = [
    ("IFS",                   "https://ifs.org.uk/publications",                                                    "In-depth fiscal and economic research; leading authority on tax, public finances and living standards."),
    ("EY ITEM Club",          "https://www.ey.com/en_uk/economics",                                                "Independent quarterly UK economic forecast; one of the most closely watched non-government forecasters."),
    ("PwC UK Economic Outlook","https://www.pwc.co.uk/services/economics/insights/uk-economic-outlook.html",         "Quarterly macro outlook covering GDP, inflation, labour market and sector prospects."),
    ("Bank Underground",      "https://bankunderground.co.uk",                                                      "BoE staff blog — analytical posts on monetary policy, financial stability and macro research."),
    ("CBI Economics",         "https://www.cbi.org.uk/media-centre/",                                               "Business community perspective; Industrial Trends Survey, Distributive Trades Survey and policy responses."),
    ("CEPR / VoxEU",          "https://cepr.org/voxeu",                                                             "Policy-oriented academic economics research; European and global macro, trade and finance."),
]


def _notes_card(note: dict) -> str:
    """Render a single market note summary card."""
    summary  = note.get("summary", "")
    title    = note.get("title", note.get("display_name", ""))
    source   = note.get("display_name", "")
    url      = note.get("url", "#")
    date_str = note.get("date", "")

    if date_str:
        try:
            from datetime import datetime as _dt
            date_str = _dt.strptime(date_str, "%Y-%m-%d").strftime("%-d %B %Y")
        except ValueError:
            pass

    lines   = [l.strip() for l in summary.splitlines() if l.strip()]
    intro   = ""
    bullets = []
    for line in lines:
        stripped = line.lstrip("•-–* ").strip()
        if line[:1] in ("•", "-", "–", "*") or bullets:
            bullets.append(stripped)
        else:
            intro = stripped

    bullet_html = "".join(f"<li>{b}</li>" for b in bullets if b)
    intro_html  = f'<p class="notes-intro">{intro}</p>' if intro else ""

    return f"""
<div class="notes-card">
  <div class="notes-source">{source}</div>
  <div class="notes-title">{title}</div>
  <div class="notes-meta">{date_str} &bull; AI summary</div>
  {intro_html}
  <ul class="notes-bullets">{bullet_html}</ul>
  <a class="notes-link" href="{url}" target="_blank" rel="noopener">Read in full ↗</a>
</div>"""


def _build_marketnotes_html(market_notes: list[dict]) -> tuple[str, bool]:
    """
    Build the Market Notes tab HTML.
    Returns (html_string, has_new) where has_new is True if any note
    was updated within the last 7 days.
    """
    from datetime import date as _date, timedelta as _td
    cutoff = (_date.today() - _td(days=7)).isoformat()

    if not market_notes:
        cards_html = '<p class="notes-placeholder">No summaries available yet. Run the pipeline with ANTHROPIC_API_KEY set to generate them.</p>'
        has_new = False
    else:
        has_new = any(n.get("date", "") >= cutoff for n in market_notes)
        cards_html = "".join(_notes_card(n) for n in market_notes)

    further = "".join(
        f"""<div class="fr-item">
  <div class="fr-name"><a href="{url}" target="_blank" rel="noopener">{name} ↗</a></div>
  <div class="fr-desc">{desc}</div>
</div>"""
        for name, url, desc in _FURTHER_READING
    )

    return f"""
<p style="font-size:0.8rem;color:#64748b;margin-bottom:24px">
  AI-generated summaries, updated automatically when content changes.
  Source text is fetched directly from each publisher's website.
</p>
{cards_html}

<h3 class="fr-heading">Further Reading</h3>
<div class="fr-grid">{further}</div>""", has_new


def _speech_card(speech: dict, is_new: bool = False) -> str:
    """Render a single BoE speech summary card."""
    summary  = speech.get("summary", "")
    title    = speech.get("title", "")
    speaker  = speech.get("speaker", "Bank of England")
    url      = speech.get("url", "#")
    date_str = speech.get("date", "")

    if date_str:
        try:
            from datetime import datetime as _dt
            date_str = _dt.strptime(date_str, "%Y-%m-%d").strftime("%-d %B %Y")
        except ValueError:
            pass

    lines   = [l.strip() for l in summary.splitlines() if l.strip()]
    intro   = ""
    bullets = []
    for line in lines:
        stripped = line.lstrip("•-–* ").strip()
        if line[:1] in ("•", "-", "–", "*") or bullets:
            bullets.append(stripped)
        else:
            intro = stripped

    bullet_html = "".join(f"<li>{b}</li>" for b in bullets if b)
    intro_html  = f'<p class="notes-intro">{intro}</p>' if intro else ""
    new_badge   = '<span class="speech-new">New</span>' if is_new else ""
    speaker_disp = f'<span style="font-weight:500">{speaker}</span> &bull; ' if speaker else ""

    return f"""
<div class="notes-card">
  <div class="notes-source">Bank of England Speech</div>
  <div class="notes-title">{title}{new_badge}</div>
  <div class="notes-meta">{speaker_disp}{date_str} &bull; AI summary</div>
  {intro_html}
  <ul class="notes-bullets">{bullet_html}</ul>
  <a class="notes-link" href="{url}" target="_blank" rel="noopener">Read speech ↗</a>
</div>"""


def _build_speeches_html(speeches: list[dict]) -> tuple[str, bool]:
    """
    Build the BoE Speeches tab HTML.
    Returns (html_string, has_new) where has_new is True if any speech
    was published within the last 7 days.
    """
    from datetime import date as _date, timedelta as _td
    cutoff = (_date.today() - _td(days=7)).isoformat()

    if not speeches:
        cards_html = '<p class="notes-placeholder">No speech summaries available yet. Run the pipeline with ANTHROPIC_API_KEY set to generate them.</p>'
        has_new = False
    else:
        has_new = any(s.get("date", "") >= cutoff for s in speeches)
        cards_html = "".join(
            _speech_card(s, is_new=(s.get("date", "") >= cutoff))
            for s in speeches
        )

    return f"""
<p style="font-size:0.8rem;color:#64748b;margin-bottom:24px">
  AI-generated summaries of the six most recent Bank of England speeches,
  updated automatically when new speeches are published.
</p>
{cards_html}""", has_new


# ── Main generator ─────────────────────────────────────────────────────────────

def generate(output_path: Path = OUTPUT_PATH) -> Path:
    global _chart_counter
    _chart_counter = 0

    from .commentary import _load_all_commentary, load_all_market_notes, load_all_speech_summaries

    con          = _connect()
    meta         = _load_series_meta(con)
    all_latest   = _load_all_latest(con, meta)
    latest_by_code = {r["code"]: r for r in all_latest}
    generated_at = datetime.now().strftime("%d %B %Y, %H:%M")
    commentary   = _load_all_commentary()
    market_notes = load_all_market_notes()
    speeches     = load_all_speech_summaries()

    # Inject next MPC date into Bank Rate scorecard
    try:
        from .collectors.mpc import fetch_mpc_dates
        mpc_dates = fetch_mpc_dates()
        if mpc_dates and "boe_bank_rate" in latest_by_code:
            latest_by_code["boe_bank_rate"]["next_release_date"] = mpc_dates[0][0]
    except Exception:
        pass

    schedule_html                      = _build_schedule_html(con)
    projections_html                   = _build_projections_html()
    projections_has_new                = _projections_has_new()
    marketnotes_html, marketnotes_has_new = _build_marketnotes_html(market_notes)
    speeches_html, speeches_has_new    = _build_speeches_html(speeches)

    scorecard_html = _health_summary_html(
        [latest_by_code[c] for codes in GROUPS.values() for c in codes if c in latest_by_code]
    )
    for group_name, codes in GROUPS.items():
        cards = "".join(
            _scorecard_card(latest_by_code[c]) for c in codes if c in latest_by_code
        )
        if cards:
            scorecard_html += (
                f'<div class="group-label">{group_name}</div>'
                f'<div class="card-row">{cards}</div>'
            )

    # Build per-group tab content
    def _tab_id(name: str) -> str:
        import re as _re
        return "grp-" + _re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")

    group_tabs: list[tuple[str, str, str]] = []  # (group_name, tab_id, html)
    for group_name, codes in GROUPS.items():
        smooth = group_name in SMOOTH_GROUPS
        paired = "".join(
            _paired_series_section(ca, cb, meta, con)
            for ca, cb in PAIRED_GROUPS.get(group_name, [])
        )
        regular = "".join(_series_section(c, meta, con, smooth=smooth) for c in codes)
        sections = paired + regular
        if not sections:
            continue
        comment = commentary.get(group_name, "")
        comment_html = f'<p class="section-commentary">{comment}</p>' if comment else ""
        if group_name == "Interest Rates":
            prefix = _yield_curve_chart(con)
        elif group_name == "Fuel Prices":
            prefix = _fuel_scatter_chart()
        else:
            prefix = ""
        tab_html = f'{comment_html}{prefix}{sections}'
        group_tabs.append((group_name, _tab_id(group_name), tab_html))

    con.close()

    group_tab_buttons = "".join(
        f'<button class="tab-btn" onclick="showTab(\'{tid}\', this)">{gname}</button>'
        for gname, tid, _ in group_tabs
    )
    group_tab_panels = "".join(
        f"""<div id="tab-{tid}" class="tab-panel">
  <div class="container">
    <h2 class="section-title" style="margin-top:32px">{gname}</h2>
    {html}
    <div class="footer">Data: ONS, Bank of England, HMRC, Halifax, OECD &bull; Generated {generated_at}</div>
  </div>
</div>"""
        for gname, tid, html in group_tabs
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>UK Economy Tracker</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/chartjs-plugin-annotation@3/dist/chartjs-plugin-annotation.min.js"></script>
<style>
  :root {{
    --navy: {NAVY}; --blue: {BLUE}; --green: {GREEN};
    --red: {RED}; --grey: {GREY}; --lgrey: {LGREY}; --border: {BORDER};
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 14px; color: #0f172a; background: #f8fafc;
  }}

  .site-header {{
    background: var(--navy); color: white; padding: 18px 32px;
    display: flex; justify-content: space-between; align-items: center;
    position: sticky; top: 0; z-index: 100;
  }}
  .site-header h1 {{ font-size: 1.1rem; font-weight: 600; letter-spacing: 0.02em; }}
  .site-header .updated {{ font-size: 0.78rem; opacity: 0.7; }}

  .tab-bar {{
    background: white; border-bottom: 1px solid var(--border);
    padding: 0 32px; display: flex; gap: 0;
    overflow-x: auto; scrollbar-width: none; white-space: nowrap;
  }}
  .tab-bar::-webkit-scrollbar {{ display: none; }}
  .tab-btn {{
    padding: 12px 20px; font-size: 0.85rem; font-weight: 600;
    color: var(--grey); background: none; border: none; cursor: pointer;
    border-bottom: 3px solid transparent; margin-bottom: -1px;
  }}
  .tab-btn.active {{ color: var(--navy); border-color: var(--blue); }}
  .tab-btn:hover {{ color: var(--navy); }}

  .tab-panel {{ display: none; }}
  .tab-panel.active {{ display: block; }}

  .nav-bar {{
    background: var(--lgrey); border-bottom: 1px solid var(--border);
    padding: 0 32px; overflow-x: auto; white-space: nowrap; scrollbar-width: none;
  }}
  .nav-bar a {{
    display: inline-block; padding: 8px 12px; font-size: 0.78rem;
    color: var(--grey); text-decoration: none;
  }}
  .nav-bar a:hover {{ color: var(--navy); }}

  /* Schedule page */
  .schedule-week {{ margin-bottom: 28px; }}
  .week-label {{
    font-size: 0.72rem; font-weight: 700; text-transform: uppercase;
    letter-spacing: 0.08em; color: var(--grey);
    margin-bottom: 10px; padding-bottom: 6px;
    border-bottom: 1px solid var(--border);
  }}
  .schedule-row {{
    display: flex; align-items: baseline; gap: 16px;
    padding: 8px 0; border-bottom: 1px solid var(--lgrey);
  }}
  .sched-day {{ min-width: 160px; font-size: 0.85rem; font-weight: 600; color: var(--navy); }}
  .sched-label {{ font-size: 0.85rem; color: #374151; }}
  .badge {{
    display: inline-block; font-size: 0.65rem; font-weight: 700;
    padding: 2px 6px; border-radius: 3px; text-transform: uppercase;
    letter-spacing: 0.04em; vertical-align: middle; margin-left: 6px;
  }}
  .badge-mpc {{ background: #eff6ff; color: #1d4ed8; }}
  .badge-release {{ background: #f0fdf4; color: #15803d; }}
  .badge-pmi {{ background: #fff7ed; color: #c2410c; }}
  .badge-cbi {{ background: #f0fdf4; color: #166534; }}
  .badge-speech {{ background: #fdf2f8; color: #9d174d; }}
  .tab-notify {{
    display: inline-block; width: 7px; height: 7px; border-radius: 50%;
    background: #ef4444; margin-left: 5px; vertical-align: middle;
    margin-bottom: 2px;
  }}
  .speech-new {{
    display: inline-block; font-size: 0.6rem; font-weight: 700;
    padding: 1px 5px; border-radius: 3px; text-transform: uppercase;
    letter-spacing: 0.05em; background: #fef2f2; color: #dc2626;
    vertical-align: middle; margin-left: 8px;
  }}

  /* Projections page */
  .proj-sources {{ margin-bottom: 24px; font-size: 0.85rem; color: #374151; }}
  .badge-obr {{ background: #fef3c7; color: #92400e; }}
  .badge-boe {{ background: #ede9fe; color: #5b21b6; }}
  .proj-block {{
    background: white; border: 1px solid var(--border); border-radius: 8px;
    padding: 20px 24px; margin-bottom: 16px;
  }}
  .proj-title {{ font-size: 0.95rem; font-weight: 700; color: var(--navy); margin-bottom: 4px; }}
  .proj-note {{ font-size: 0.72rem; color: var(--grey); margin-bottom: 12px; }}
  .proj-table {{
    width: 100%; border-collapse: collapse; font-size: 0.85rem;
  }}
  .proj-table th {{
    background: var(--lgrey); padding: 7px 12px; text-align: center;
    font-weight: 600; font-size: 0.75rem; color: var(--grey);
    text-transform: uppercase; letter-spacing: 0.04em;
  }}
  .proj-table th:first-child {{ text-align: left; }}
  .proj-table td {{ padding: 8px 12px; border-bottom: 1px solid var(--border); }}
  .proj-table tr:last-child td {{ border-bottom: none; }}
  .proj-table .num {{ text-align: center; font-variant-numeric: tabular-nums; font-weight: 600; }}
  .proj-na {{ color: var(--grey); font-weight: 400; }}
  .proj-src {{ font-weight: 700; font-size: 0.78rem; white-space: nowrap; }}
  .obr-src {{ color: #92400e; }}
  .boe-src {{ color: #5b21b6; }}
  .boe-header-row th {{ background: #f5f3ff; color: #5b21b6; }}

  .container {{ max-width: 1100px; margin: 0 auto; padding: 32px; }}

  .section-title {{
    font-size: 1.15rem; font-weight: 700; color: var(--navy);
    margin: 32px 0 16px; padding-bottom: 8px; border-bottom: 2px solid var(--border);
  }}
  .group-label {{
    font-size: 0.72rem; font-weight: 700; text-transform: uppercase;
    letter-spacing: 0.08em; color: var(--grey); margin: 24px 0 10px;
  }}
  .card-row {{ display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 8px; }}
  .card {{
    background: white; border: 1px solid var(--border); border-radius: 8px;
    padding: 16px 18px; min-width: 160px; flex: 1 1 160px; max-width: 220px;
  }}
  .card-name {{ font-size: 0.78rem; color: var(--grey); margin-bottom: 6px; line-height: 1.3; }}
  .card-value {{ font-size: 1.5rem; font-weight: 700; color: var(--navy); line-height: 1.1; }}
  .card-change {{ font-size: 0.8rem; font-weight: 600; margin-top: 4px; }}
  .card-date {{ font-size: 0.7rem; color: var(--grey); margin-top: 4px; }}
  .card-next {{ font-size: 0.7rem; color: var(--grey); margin-top: 2px; font-style: italic; }}
  .card-stale {{ border-color: #fcd34d; }}
  .card-status {{ margin-top: 6px; display: flex; gap: 4px; flex-wrap: wrap; }}
  .status {{
    display: inline-block; font-size: 0.62rem; font-weight: 700; padding: 2px 6px;
    border-radius: 3px; text-transform: uppercase; letter-spacing: 0.04em; cursor: help;
  }}
  .status-stale {{ background: #fef3c7; color: #92400e; }}
  .status-failing {{ background: #fee2e2; color: #991b1b; }}
  .health-summary {{
    background: #fffbeb; border: 1px solid #fcd34d; color: #78350f; border-radius: 6px;
    padding: 8px 12px; font-size: 0.8rem; margin: 16px 0 4px;
  }}
  .tag {{
    background: var(--lgrey); color: var(--grey); border-radius: 3px;
    padding: 1px 4px; font-size: 0.65rem; font-weight: 600; vertical-align: middle;
  }}

  .section-commentary {{
    font-size: 0.9rem; color: #374151; line-height: 1.6;
    margin: 0 0 20px; padding: 12px 16px;
    background: #f8fafc; border-left: 3px solid var(--blue);
    border-radius: 0 4px 4px 0;
  }}
  .group-heading {{
    font-size: 1.1rem; font-weight: 700; color: var(--navy);
    margin: 48px 0 16px; padding-bottom: 8px; border-bottom: 2px solid var(--border);
  }}
  .series-block {{
    background: white; border: 1px solid var(--border); border-radius: 8px;
    padding: 20px 24px; margin-bottom: 16px; scroll-margin-top: 80px;
  }}
  .series-header {{
    display: flex; justify-content: space-between;
    align-items: flex-start; margin-bottom: 14px;
  }}
  .series-name {{ font-size: 0.95rem; font-weight: 700; color: var(--navy); }}
  .series-meta {{ font-size: 0.72rem; color: var(--grey); margin-top: 3px; }}
  .series-links {{ margin-top: 6px; display: flex; gap: 12px; flex-wrap: wrap; }}
  .src-link {{
    font-size: 0.72rem; color: var(--blue); text-decoration: none;
    border: 1px solid var(--border); border-radius: 4px; padding: 2px 7px;
  }}
  .src-link:hover {{ background: var(--lgrey); }}
  .series-latest {{ text-align: right; }}
  .big-val {{ font-size: 1.5rem; font-weight: 700; color: var(--navy); }}
  .big-chg {{ font-size: 0.85rem; font-weight: 600; margin-left: 8px; }}
  .series-date {{ display: block; font-size: 0.7rem; color: var(--grey); margin-top: 2px; }}
  .chart-wrap {{ margin: 8px 0; }}

  .yield-curve-wrap {{
    background: var(--white); border: 1px solid var(--border);
    border-radius: 8px; padding: 16px 20px; margin-bottom: 28px;
  }}
  .yield-curve-title {{
    font-size: 0.85rem; font-weight: 600; color: var(--navy);
    margin-bottom: 12px; text-transform: uppercase; letter-spacing: 0.05em;
  }}
  .explainer-wrap {{ margin-top: 12px; }}
  .explainer-wrap summary {{
    font-size: 0.78rem; color: var(--grey); cursor: pointer;
    padding: 6px 0; user-select: none;
  }}
  .explainer-body {{
    margin-top: 8px; padding: 12px 14px;
    background: var(--lgrey); border-left: 3px solid var(--blue);
    border-radius: 4px; font-size: 0.8rem; line-height: 1.6;
    color: var(--text);
  }}
  .explainer-body code {{
    font-family: monospace; font-size: 0.78rem;
    background: rgba(0,0,0,0.06); padding: 2px 5px; border-radius: 3px;
  }}
  .data-table-wrap {{ margin-top: 12px; }}
  .data-table-wrap summary {{
    font-size: 0.78rem; color: var(--blue); cursor: pointer;
    padding: 6px 0; user-select: none;
  }}
  .data-table {{
    width: 100%; border-collapse: collapse; font-size: 0.8rem; margin-top: 8px;
  }}
  .data-table th {{
    background: var(--lgrey); padding: 6px 10px; text-align: left;
    font-weight: 600; font-size: 0.72rem; color: var(--grey);
    text-transform: uppercase; letter-spacing: 0.04em;
  }}
  .data-table td {{ padding: 5px 10px; border-bottom: 1px solid var(--border); }}
  .data-table .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .data-table tr:last-child td {{ border-bottom: none; }}

  .footer {{
    margin: 64px 0 32px; padding-top: 20px;
    border-top: 1px solid var(--border); font-size: 0.75rem; color: var(--grey);
  }}

  /* Market Notes */
  .notes-card {{
    background: white; border: 1px solid var(--border); border-radius: 8px;
    padding: 24px 28px; margin-bottom: 24px; max-width: 800px;
  }}
  .notes-source {{
    font-size: 0.72rem; font-weight: 700; text-transform: uppercase;
    letter-spacing: 0.06em; color: var(--blue); margin-bottom: 6px;
  }}
  .notes-title {{
    font-size: 1.1rem; font-weight: 700; color: var(--navy); margin-bottom: 4px;
  }}
  .notes-meta {{
    font-size: 0.75rem; color: var(--grey); margin-bottom: 16px;
  }}
  .notes-intro {{
    font-size: 0.9rem; color: #1e293b; line-height: 1.6; margin-bottom: 14px;
  }}
  .notes-bullets {{
    list-style: none; padding: 0; margin: 0;
  }}
  .notes-bullets li {{
    font-size: 0.875rem; color: #374151; line-height: 1.55;
    padding: 7px 0 7px 18px; border-bottom: 1px solid var(--lgrey);
    position: relative;
  }}
  .notes-bullets li:last-child {{ border-bottom: none; }}
  .notes-bullets li::before {{
    content: "▸"; position: absolute; left: 0; color: var(--blue);
    font-size: 0.75rem; top: 9px;
  }}
  .notes-link {{
    display: inline-block; margin-top: 16px; font-size: 0.78rem;
    color: var(--blue); text-decoration: none; border: 1px solid var(--border);
    border-radius: 4px; padding: 4px 10px;
  }}
  .notes-link:hover {{ background: var(--lgrey); }}
  .notes-placeholder {{
    color: var(--grey); font-size: 0.875rem; font-style: italic; padding: 16px 0;
  }}

  /* Further Reading */
  .fr-heading {{
    font-size: 0.8rem; font-weight: 700; text-transform: uppercase;
    letter-spacing: 0.07em; color: var(--grey);
    margin: 40px 0 16px; padding-top: 24px; border-top: 1px solid var(--border);
  }}
  .fr-grid {{
    display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
    gap: 12px; max-width: 900px;
  }}
  .fr-item {{
    background: white; border: 1px solid var(--border); border-radius: 8px;
    padding: 14px 16px;
  }}
  .fr-name a {{
    font-size: 0.875rem; font-weight: 600; color: var(--navy);
    text-decoration: none;
  }}
  .fr-name a:hover {{ color: var(--blue); }}
  .fr-desc {{
    font-size: 0.78rem; color: var(--grey); margin-top: 5px; line-height: 1.45;
  }}

  @media (max-width: 640px) {{
    .container {{ padding: 16px; }}
    .site-header {{ padding: 14px 16px; }}
    .card {{ max-width: 100%; }}
    .series-header {{ flex-direction: column; gap: 10px; }}
    .series-latest {{ text-align: left; }}
  }}
</style>
</head>
<body>

<header class="site-header">
  <h1>🇬🇧 UK Economy Tracker</h1>
  <span class="updated">Updated {generated_at}</span>
</header>

<div class="tab-bar">
  <button class="tab-btn active" onclick="showTab('scorecard', this)">Scorecard</button>
  <button class="tab-btn" onclick="showTab('schedule', this)">Schedule</button>
  {group_tab_buttons}
  <button class="tab-btn" onclick="showTab('projections', this)">Projections{'<span class="tab-notify"></span>' if projections_has_new else ''}</button>
  <button class="tab-btn" onclick="showTab('marketnotes', this)">Market Notes{'<span class="tab-notify"></span>' if marketnotes_has_new else ''}</button>
  <button class="tab-btn" onclick="showTab('speeches', this)">BoE Speeches{'<span class="tab-notify"></span>' if speeches_has_new else ''}</button>
</div>

<div id="tab-scorecard" class="tab-panel active">
  <div class="container">
    {scorecard_html}
    <div class="footer">
      Data: ONS, Bank of England, HMRC, Halifax, OECD &bull; Generated {generated_at}
    </div>
  </div>
</div>

{group_tab_panels}

<div id="tab-schedule" class="tab-panel">
  <div class="container">
    <h2 class="section-title" style="margin-top:32px">Upcoming Releases &amp; Events</h2>
    <p style="font-size:0.8rem;color:#64748b;margin-bottom:24px">Next 6 weeks &bull; ONS statistical releases, Bank of England MPC meetings, and S&amp;P Global UK PMI releases</p>
    {schedule_html}
    <div class="footer">
      Release dates: ONS Release Calendar &bull; MPC dates: Bank of England &bull; PMI dates: <a href="https://www.pmi.spglobal.com/Public/Home/PDF/UK_Rel_Dates" target="_blank" rel="noopener" style="color:inherit">S&amp;P Global UK PMI schedule ↗</a> &bull; Generated {generated_at}
    </div>
  </div>
</div>

<div id="tab-projections" class="tab-panel">
  <div class="container">
    <h2 class="section-title" style="margin-top:32px">Economic Projections</h2>
    <p style="font-size:0.8rem;color:#64748b;margin-bottom:24px">Central forecasts from the OBR and Bank of England. Data refreshed automatically when new reports are published.</p>
    {projections_html}
    <div class="footer">
      Sources: OBR Economic and Fiscal Outlook &bull; Bank of England Monetary Policy Report &bull; Generated {generated_at}
    </div>
  </div>
</div>

<div id="tab-marketnotes" class="tab-panel">
  <div class="container">
    <h2 class="section-title" style="margin-top:32px">Market Notes</h2>
    {marketnotes_html}
    <div class="footer">
      Source: NatWest Chief Economist &bull; Summary generated by Claude &bull; Generated {generated_at}
    </div>
  </div>
</div>

<div id="tab-speeches" class="tab-panel">
  <div class="container">
    <h2 class="section-title" style="margin-top:32px">BoE Speeches</h2>
    {speeches_html}
    <div class="footer">
      Source: <a href="https://www.bankofengland.co.uk/news/speeches" target="_blank" rel="noopener" style="color:inherit">Bank of England speeches ↗</a> &bull; Summaries generated by Claude &bull; Generated {generated_at}
    </div>
  </div>
</div>

<script>
function showTab(name, btn) {{
  document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  btn.classList.add('active');
}}
</script>
</body>
</html>"""

    output_path.write_text(html, encoding="utf-8")
    print(f"Dashboard written to: {output_path}")
    return output_path
