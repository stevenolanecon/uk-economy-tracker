"""
Streamlit dashboard — Phase 1.

Pages:
  Scorecard  — headline value, previous, change, date for all series
  Series     — time series chart + recent data table for a selected indicator

Run:  streamlit run src/uk_economy/dashboard/app.py
"""

import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from sqlalchemy import text

# Allow running from repo root or src/
sys.path.insert(0, str(Path(__file__).parents[3]))

from uk_economy.db import get_engine
from uk_economy.registry import REGISTRY

# ── Page config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="UK Economy Tracker",
    page_icon="🇬🇧",
    layout="wide",
)

# ── Helpers ───────────────────────────────────────────────────────────────────

@st.cache_resource
def engine():
    return get_engine()


@st.cache_data(ttl=300)
def load_series_list() -> pd.DataFrame:
    """All series rows from DB."""
    with engine().connect() as conn:
        return pd.read_sql("SELECT * FROM series ORDER BY name", conn)


@st.cache_data(ttl=300)
def load_observations(series_db_id: int) -> pd.DataFrame:
    """
    Latest-vintage observations for one series.
    Where multiple vintages exist for the same date, return only the most recent.
    """
    with engine().connect() as conn:
        df = pd.read_sql(
            text("""
                SELECT date, value, vintage_date
                FROM observations
                WHERE series_id = :sid
                ORDER BY date, vintage_date
            """),
            conn,
            params={"sid": series_db_id},
        )
    if df.empty:
        return df
    # Keep only the most recent vintage per date
    df = df.sort_values(["date", "vintage_date"]).groupby("date").last().reset_index()
    df["date"] = pd.to_datetime(df["date"])
    return df.sort_values("date")


def load_all_latest() -> pd.DataFrame:
    """One row per series: latest value, previous value, change."""
    series_df = load_series_list()
    rows = []
    for _, s in series_df.iterrows():
        obs = load_observations(s["id"])
        if obs.empty or len(obs) < 2:
            continue
        latest = obs.iloc[-1]
        prev = obs.iloc[-2]
        rows.append({
            "code": s["code"],
            "name": s["name"],
            "units": s["units"],
            "frequency": s["frequency"],
            "sa_flag": s["sa_flag"],
            "date": latest["date"].strftime("%b %Y"),
            "value": latest["value"],
            "prev_value": prev["value"],
            "change": latest["value"] - prev["value"],
            "series_db_id": s["id"],
        })
    return pd.DataFrame(rows)


def fmt_value(v: float, units: str) -> str:
    if units.startswith("%"):
        return f"{v:.1f}%"
    elif "£bn" in units:
        return f"£{v:.1f}bn"
    elif "thousand" in units:
        return f"{v:.1f}k"
    else:
        return f"{v:.1f}"


def direction_arrow(change: float) -> str:
    if change > 0:
        return "▲"
    elif change < 0:
        return "▼"
    return "▬"


def change_color(change: float) -> str:
    if change > 0:
        return "green"
    elif change < 0:
        return "red"
    return "grey"


# ── Sidebar ───────────────────────────────────────────────────────────────────
st.sidebar.title("UK Economy Tracker")
page = st.sidebar.radio("View", ["Scorecard", "Series detail"])
st.sidebar.markdown("---")
st.sidebar.caption("Data: ONS, Bank of England")

# ── Pages ─────────────────────────────────────────────────────────────────────

if page == "Scorecard":
    st.title("UK Economic Scorecard")

    try:
        df = load_all_latest()
    except Exception as e:
        st.error(f"Could not load data: {e}")
        st.info("Run the pipeline first:  `python scripts/run_pipeline.py`")
        st.stop()

    if df.empty:
        st.info("No data yet. Run the pipeline first:  `python scripts/run_pipeline.py`")
        st.stop()

    # Group by rough category
    groups = {
        "Prices": ["ons_cpi", "ons_cpih", "ons_rpi"],
        "Growth": ["ons_gdp_m", "ons_gdp_q", "ons_retail_vol", "ons_ip"],
        "Labour market": ["ons_unemployment", "ons_employment", "ons_awe_total", "ons_awe_regular"],
        "Money & credit": ["boe_bank_rate", "boe_mortgage_approvals", "boe_eff_mortgage_rate",
                           "boe_consumer_credit", "boe_m4"],
        "Public finances": ["ons_psnb"],
        "Housing": ["ons_hpi"],
    }

    for group_name, codes in groups.items():
        group_df = df[df["code"].isin(codes)]
        if group_df.empty:
            continue

        st.subheader(group_name)
        cols = st.columns(min(len(group_df), 4))

        for col, (_, row) in zip(cols, group_df.iterrows()):
            val_str = fmt_value(row["value"], row["units"])
            chg_str = fmt_value(abs(row["change"]), row["units"])
            arrow = direction_arrow(row["change"])
            color = change_color(row["change"])

            with col:
                st.metric(
                    label=row["name"],
                    value=val_str,
                    delta=f"{arrow} {chg_str}",
                    help=f"Reference period: {row['date']}  |  Units: {row['units']}  |  {row['sa_flag']}",
                )
        st.markdown("---")

elif page == "Series detail":
    st.title("Series detail")

    try:
        series_list = load_series_list()
    except Exception as e:
        st.error(f"Could not load series list: {e}")
        st.stop()

    if series_list.empty:
        st.info("No series in database. Run the pipeline first.")
        st.stop()

    name_to_id = dict(zip(series_list["name"], series_list["id"]))
    name_to_meta = series_list.set_index("name").to_dict("index")

    selected_name = st.selectbox("Select indicator", sorted(name_to_id.keys()))
    db_id = name_to_id[selected_name]
    meta = name_to_meta[selected_name]

    obs = load_observations(db_id)

    if obs.empty:
        st.warning("No observations available for this series.")
        st.stop()

    # Date range slider
    min_date = obs["date"].min().to_pydatetime()
    max_date = obs["date"].max().to_pydatetime()

    col1, col2 = st.columns([3, 1])
    with col1:
        years_back = st.slider("Years of history", 2, 30, 10)

    cutoff = pd.Timestamp(max_date) - pd.DateOffset(years=years_back)
    plot_df = obs[obs["date"] >= cutoff]

    # Chart
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=plot_df["date"],
        y=plot_df["value"],
        mode="lines",
        line=dict(color="#1a2744", width=2),
        name=selected_name,
    ))
    fig.update_layout(
        title=dict(text=selected_name, font=dict(size=16)),
        xaxis_title="",
        yaxis_title=meta["units"],
        hovermode="x unified",
        plot_bgcolor="white",
        paper_bgcolor="white",
        margin=dict(l=60, r=20, t=60, b=40),
        xaxis=dict(showgrid=False, zeroline=False),
        yaxis=dict(showgrid=True, gridcolor="#e2e8f0", zeroline=False),
    )
    st.plotly_chart(fig, use_container_width=True)

    # Metadata strip
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Latest", fmt_value(obs.iloc[-1]["value"], meta["units"]))
    c2.metric("Period", obs.iloc[-1]["date"].strftime("%b %Y"))
    c3.metric("Units", meta["units"])
    c4.metric("S/A", meta["sa_flag"] or "—")

    # Recent data table
    st.subheader("Recent observations")
    recent = obs.tail(24).copy().sort_values("date", ascending=False)
    recent["date"] = recent["date"].dt.strftime("%b %Y")
    recent["value"] = recent["value"].round(2)
    recent = recent[["date", "value", "vintage_date"]].rename(columns={
        "date": "Period", "value": "Value", "vintage_date": "Vintage date"
    })
    st.dataframe(recent, use_container_width=True, hide_index=True)

    # Revision history (if any)
    with engine().connect() as conn:
        rev_df = pd.read_sql(
            text("""
                SELECT date, value, vintage_date
                FROM observations
                WHERE series_id = :sid
                ORDER BY date, vintage_date
            """),
            conn,
            params={"sid": db_id},
        )

    multi_vintage = rev_df.groupby("date").filter(lambda x: len(x) > 1)
    if not multi_vintage.empty:
        with st.expander("Revision history"):
            st.dataframe(
                multi_vintage.sort_values(["date", "vintage_date"], ascending=[False, False]),
                use_container_width=True,
                hide_index=True,
            )
