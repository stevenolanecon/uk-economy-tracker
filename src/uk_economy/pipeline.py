"""
Collection pipeline.

For each series in the registry:
  1. Fetch all observations from source API
  2. Validate (basic range check, non-empty)
  3. Write to DB — insert new vintages, detect revisions
  4. Report counts

Usage:
  python -m uk_economy.pipeline                    # all series
  python -m uk_economy.pipeline ons_cpi boe_bank_rate  # specific series
"""

import logging
import sys
from dataclasses import dataclass
from datetime import date

from . import health
from .collectors import boe, breakeven, brent, bulletin, fao, fuel_prices, gilts, halifax, hmrc, oecd, ons
from .collectors import release_calendar
from .commentary import update_commentary, update_market_notes, update_speech_summaries
from .db import Observation, Series, Source, get_session, seed_sources
from .registry import REGISTRY, SeriesConfig

log = logging.getLogger(__name__)


@dataclass
class RunResult:
    code: str
    n_new: int
    n_revised: int
    n_fetched: int
    error: str | None = None


def _ensure_series(session, config: SeriesConfig) -> Series:
    """Get or create the Series row for this config. Updates metadata if config changed."""
    row = session.query(Series).filter_by(code=config.code).first()
    if row:
        # Refresh metadata in case registry was corrected
        row.name        = config.name
        row.dataset_id  = config.dataset_id
        row.series_id   = config.series_id
        row.units       = config.units
        row.frequency   = config.frequency
        row.description = config.description
        session.flush()
        return row

    source = session.query(Source).filter_by(code=config.source).first()
    if not source:
        raise RuntimeError(f"Source '{config.source}' not found. Run seed_sources() first.")

    row = Series(
        code=config.code,
        name=config.name,
        source_id=source.id,
        dataset_id=config.dataset_id,
        series_id=config.series_id,
        units=config.units,
        frequency=config.frequency,
        sa_flag=config.sa_flag,
        description=config.description,
    )
    session.add(row)
    session.flush()
    return row


def _fetch(config: SeriesConfig) -> list[tuple[str, float]]:
    if config.source == "ons":
        if not config.url_path:
            raise ValueError(f"No url_path set for ONS series: {config.code}")
        return ons.fetch(config.url_path, config.frequency)
    elif config.source == "boe":
        return boe.fetch(config.series_id, daily=config.daily)
    elif config.source == "hmrc":
        return hmrc.fetch(config.series_id)
    elif config.source == "halifax":
        return halifax.fetch(config.series_id)
    elif config.source == "oecd":
        df = oecd.fetch_oecd_bts(config.series_id)
        return list(zip(df["date"].dt.strftime("%Y-%m-%d"), df["value"]))
    elif config.source == "gilts":
        return gilts.fetch(config.series_id)
    elif config.source == "breakeven":
        return breakeven.fetch(config.series_id)
    elif config.source == "breakeven_forward":
        return breakeven.fetch_forward(config.series_id)
    elif config.source == "brent":
        return brent.fetch()
    elif config.source == "fuel_prices":
        return fuel_prices.fetch(config.series_id)
    elif config.source == "fao_nominal":
        return fao.fetch_nominal(config.series_id)
    elif config.source == "fao_real":
        return fao.fetch_real(config.series_id)
    else:
        raise ValueError(f"Unknown source: {config.source}")


def _bulletin_fallback(
    config: SeriesConfig,
    observations: list[tuple[str, float]],
    vintage: str,
) -> list[tuple[str, float]]:
    """
    If the API data looks stale and a bulletin URL is configured, try to
    fetch the latest headline figure from the bulletin and inject it.

    Returns the (possibly augmented) observation list.
    """
    if not config.bulletin_url or not config.headline_label or not config.stale_after_days:
        return observations

    if observations:
        latest_date = max(d for d, _ in observations)
        latest_dt   = date.fromisoformat(latest_date)
        age_days    = (date.fromisoformat(vintage) - latest_dt).days
        if age_days < config.stale_after_days:
            return observations  # API data is fresh enough

    log.info(
        f"{config.code}: API data may be stale — trying bulletin fallback "
        f"({config.bulletin_url})"
    )
    result = bulletin.fetch(
        config.bulletin_url,
        config.headline_label,
        config.value_pattern,
    )
    if result is None:
        log.warning(f"{config.code}: bulletin fallback found nothing")
        return observations

    bull_date, bull_val = result

    # Only inject if the bulletin date is newer than what the API returned
    if observations and bull_date <= max(d for d, _ in observations):
        log.info(
            f"{config.code}: bulletin date {bull_date} not newer than API; skipping"
        )
        return observations

    log.info(f"{config.code}: bulletin injected {bull_val} for {bull_date}")
    return observations + [(bull_date, bull_val)]


def _write_observations(
    session,
    series_row: Series,
    observations: list[tuple[str, float]],
    vintage: str,
) -> tuple[int, int]:
    """
    Upsert observations. Returns (n_new, n_revised).

    Logic:
    - New date never seen before → INSERT
    - Date seen before, value unchanged → skip
    - Date seen before, value changed → INSERT new vintage row
      (if today's vintage already exists for that date, UPDATE it in place)
    """
    # Load latest known value per date, and which dates already have today's vintage
    latest_value: dict[str, float] = {}
    todays_vintage: set[str] = set()

    for obs in session.query(Observation).filter_by(series_id=series_row.id).all():
        # Track the most recent value seen for each date (any vintage)
        latest_value[obs.date] = obs.value
        if obs.vintage_date == vintage:
            todays_vintage.add(obs.date)

    n_new = 0
    n_revised = 0

    for date_str, value in observations:
        prev = latest_value.get(date_str)

        if prev is None:
            # Genuinely new date
            session.add(Observation(
                series_id=series_row.id,
                date=date_str,
                value=value,
                vintage_date=vintage,
            ))
            n_new += 1

        elif abs(prev - value) > 1e-9:
            # Value has changed — revision
            if date_str in todays_vintage:
                # Today's vintage row already exists (e.g. switched data source
                # mid-day): update it in place rather than trying to insert again
                session.query(Observation).filter_by(
                    series_id=series_row.id,
                    date=date_str,
                    vintage_date=vintage,
                ).update({"value": value})
            else:
                session.add(Observation(
                    series_id=series_row.id,
                    date=date_str,
                    value=value,
                    vintage_date=vintage,
                ))
            n_revised += 1
        # else: same value, skip

    session.commit()
    return n_new, n_revised


def run_series(config: SeriesConfig, vintage: str, session) -> RunResult:
    try:
        observations = _fetch(config)
        if not observations:
            return RunResult(config.code, 0, 0, 0, "No observations returned")

        observations = _bulletin_fallback(config, observations, vintage)

        series_row = _ensure_series(session, config)
        n_new, n_revised = _write_observations(session, series_row, observations, vintage)
        return RunResult(config.code, n_new, n_revised, len(observations))

    except Exception as e:
        log.error(f"{config.code}: {e}")
        return RunResult(config.code, 0, 0, 0, str(e))


def _update_next_release_dates(session) -> None:
    """
    Query the ONS release calendar for each unique release_keywords value in the
    registry and store the next release date on the corresponding Series rows.
    Only runs for series that have already been inserted into the DB.
    """
    # Group series codes by keyword (skip empty keywords and non-ONS sources)
    keyword_to_codes: dict[str, list[str]] = {}
    for code, cfg in REGISTRY.items():
        if cfg.release_keywords:
            keyword_to_codes.setdefault(cfg.release_keywords, []).append(code)

    if not keyword_to_codes:
        return

    log.info("Fetching next release dates from ONS release calendar...")
    dates = release_calendar.fetch_all(keyword_to_codes)

    for code, date_str in dates.items():
        row = session.query(Series).filter_by(code=code).first()
        if row:
            row.next_release_date = date_str

    session.commit()


def run(codes: list[str] | None = None, extras: bool = True, notify: bool = True,
        is_retry: bool = False) -> list[RunResult]:
    """
    Run the pipeline for all or specified series codes.
    extras: also update the fuel snapshot, commentary, market notes and speeches.
    notify: send a macOS alert for new repeated failures (callers that retry
            can pass False and alert themselves once the retry is done).
    """
    vintage = date.today().isoformat()
    session = get_session()
    seed_sources(session)

    targets = {k: v for k, v in REGISTRY.items() if codes is None or k in codes}
    if not targets:
        log.warning(f"No matching series for codes: {codes}")
        return []

    results = []
    for code, config in targets.items():
        log.info(f"Fetching {code} ({config.name})...")
        result = run_series(config, vintage, session)
        results.append(result)

        if result.error:
            log.error(f"  FAILED: {result.error}")
        else:
            log.info(f"  OK — {result.n_fetched} fetched, {result.n_new} new, {result.n_revised} revised")

    _update_next_release_dates(session)
    session.close()

    # Track per-series fetch health and alert on new, repeated failures
    try:
        newly_failing = health.record(results, is_retry=is_retry)
        if notify:
            health.notify_problems(results, newly_failing)
    except Exception as e:
        log.warning(f"Health tracking failed: {e}")

    if not extras:
        return results

    # Save per-station Fuel Finder snapshot for the scatter chart
    any_fuel = codes is None or any(c.startswith("fuel_") for c in (codes or []))
    if any_fuel:
        try:
            fuel_prices.save_snapshot()
        except Exception as e:
            log.warning(f"Fuel Finder snapshot failed: {e}")

    # AI summaries are extras: a failure here (API outage, or OneDrive briefly
    # locking the database — "attempt to write a readonly database") must not
    # crash the run before the dashboard is rebuilt and published.
    for label, step in (("commentary", update_commentary),
                        ("market notes summaries", update_market_notes),
                        ("BoE speech summaries", update_speech_summaries)):
        log.info(f"Updating {label}...")
        try:
            step()
        except Exception as e:
            log.error(f"{label.capitalize()} update failed: {type(e).__name__}: {e}")

    return results


def print_summary(results: list[RunResult]) -> None:
    print("\n--- Pipeline summary ---")
    ok = [r for r in results if not r.error]
    failed = [r for r in results if r.error]
    print(f"  Success: {len(ok)}  |  Failed: {len(failed)}")
    if failed:
        print("\nFailed series:")
        for r in failed:
            print(f"  {r.code}: {r.error}")
    print()


def generate_dashboard() -> None:
    try:
        from .report import generate
        generate()
    except Exception as e:
        log.error(f"Dashboard generation failed: {e}")


def main(codes: list[str] | None = None, notify: bool = True) -> list[RunResult]:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )
    if codes is None:
        codes = sys.argv[1:] or None
    results = run(codes, notify=notify)
    print_summary(results)
    # Regenerate the HTML dashboard after every pipeline run
    generate_dashboard()
    return results


if __name__ == "__main__":
    main()
