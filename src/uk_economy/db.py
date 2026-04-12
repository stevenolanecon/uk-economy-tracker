"""Database schema and session factory."""

import os
from pathlib import Path

from sqlalchemy import (
    Column, Float, ForeignKey, Integer, String, Text,
    UniqueConstraint, create_engine, text,
)
from sqlalchemy.orm import DeclarativeBase, Session, relationship

DATA_DIR = Path(__file__).parents[2] / "data"
DB_PATH = DATA_DIR / "uk_economy.db"


class Base(DeclarativeBase):
    pass


class Source(Base):
    __tablename__ = "sources"

    id = Column(Integer, primary_key=True)
    code = Column(String, unique=True, nullable=False)   # "ons", "boe"
    name = Column(String, nullable=False)
    base_url = Column(String)
    series = relationship("Series", back_populates="source")


class Series(Base):
    __tablename__ = "series"

    id = Column(Integer, primary_key=True)
    code = Column(String, unique=True, nullable=False)   # e.g. "ons_cpi"
    name = Column(String, nullable=False)
    source_id = Column(Integer, ForeignKey("sources.id"), nullable=False)
    dataset_id = Column(String)                          # ONS dataset code or "boe"
    series_id = Column(String, nullable=False)           # ONS/BoE series code
    units = Column(String)
    frequency = Column(String)                           # M, Q, A
    sa_flag = Column(String)                             # SA, NSA, WDA, ""
    description = Column(Text)
    next_release_date = Column(String, nullable=True)  # ISO date; populated by release calendar scraper

    source = relationship("Source", back_populates="series")
    observations = relationship("Observation", back_populates="series")


class Metadata(Base):
    """Key-value store for dashboard-level state (commentary, hashes, etc.)."""
    __tablename__ = "metadata"

    key   = Column(String, primary_key=True)
    value = Column(Text)
    updated_date = Column(String)


class Observation(Base):
    __tablename__ = "observations"
    __table_args__ = (
        UniqueConstraint("series_id", "date", "vintage_date"),
    )

    id = Column(Integer, primary_key=True)
    series_id = Column(Integer, ForeignKey("series.id"), nullable=False)
    date = Column(String, nullable=False)           # YYYY-MM-DD (first day of period)
    value = Column(Float)
    vintage_date = Column(String, nullable=False)   # YYYY-MM-DD when fetched

    series = relationship("Series", back_populates="observations")


def get_engine(db_path: Path = DB_PATH):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{db_path}", echo=False)
    Base.metadata.create_all(engine)
    # Migrate: add next_release_date column if it doesn't exist yet
    with engine.connect() as conn:
        cols = [r[1] for r in conn.execute(text("PRAGMA table_info(series)"))]
        if "next_release_date" not in cols:
            conn.execute(text("ALTER TABLE series ADD COLUMN next_release_date TEXT"))
            conn.commit()
    return engine


def get_session(db_path: Path = DB_PATH) -> Session:
    engine = get_engine(db_path)
    return Session(engine)


def seed_sources(session: Session):
    """Insert source rows if they don't exist yet."""
    sources = [
        {"code": "ons", "name": "Office for National Statistics",
         "base_url": "https://api.ons.gov.uk"},
        {"code": "boe", "name": "Bank of England",
         "base_url": "https://www.bankofengland.co.uk/boeapps/iadb"},
        {"code": "hmrc", "name": "HM Revenue & Customs",
         "base_url": "https://www.gov.uk/government/statistics/hmrc-tax-and-nics-receipts-for-the-uk"},
        {"code": "halifax", "name": "Halifax",
         "base_url": "https://www.halifax.co.uk/media-centre/house-price-index.html"},
        {"code": "oecd", "name": "OECD",
         "base_url": "https://stats.oecd.org"},
        {"code": "gilts", "name": "Bank of England (Yield Curves)",
         "base_url": "https://www.bankofengland.co.uk/statistics/yield-curves"},
        {"code": "breakeven", "name": "Bank of England (Breakeven Inflation)",
         "base_url": "https://www.bankofengland.co.uk/statistics/yield-curves"},
        {"code": "breakeven_forward", "name": "Bank of England (Forward Breakeven)",
         "base_url": "https://www.bankofengland.co.uk/statistics/yield-curves"},
        {"code": "fuel_prices", "name": "DESNZ / GOV.UK Fuel Finder",
         "base_url": "https://www.gov.uk/government/statistics/weekly-road-fuel-prices"},
        {"code": "brent", "name": "FRED — Brent Crude",
         "base_url": "https://fred.stlouisfed.org/series/DCOILBRENTEU"},
        {"code": "fao_nominal", "name": "FAO Food Price Index (Nominal)",
         "base_url": "https://www.fao.org/worldfoodsituation/foodpricesindex/en"},
        {"code": "fao_real", "name": "FAO Food Price Index (Real)",
         "base_url": "https://www.fao.org/worldfoodsituation/foodpricesindex/en"},
    ]
    for s in sources:
        existing = session.query(Source).filter_by(code=s["code"]).first()
        if not existing:
            session.add(Source(**s))
    session.commit()
