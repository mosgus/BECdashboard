from datetime import date as date_, datetime

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Float, Index, Integer, JSON, LargeBinary, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class PriceBar(Base):
    """A single day's OHLCV bar for a ticker. Cache data only — no relation to any
    universe/curated-ticker table, so de-listing a ticker never destroys its price history."""

    __tablename__ = "price_bars"
    __table_args__ = (Index("ix_price_bars_date", "date"),)

    ticker: Mapped[str] = mapped_column(String, primary_key=True)
    date: Mapped[date_] = mapped_column(Date, primary_key=True)
    open: Mapped[float | None] = mapped_column(Float)
    high: Mapped[float | None] = mapped_column(Float)
    low: Mapped[float | None] = mapped_column(Float)
    close: Mapped[float | None] = mapped_column(Float)
    adj_close: Mapped[float | None] = mapped_column(Float)
    volume: Mapped[int | None] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TickerFundamentals(Base):
    """Latest known fundamentals snapshot for a ticker. ETFs genuinely lack several of these
    fields (sector, industry, market_cap, beta, currentPrice) — all nullable except the key
    and fetched_at."""

    __tablename__ = "ticker_fundamentals"

    ticker: Mapped[str] = mapped_column(String, primary_key=True)
    short_name: Mapped[str | None] = mapped_column(String)
    long_name: Mapped[str | None] = mapped_column(String)
    sector: Mapped[str | None] = mapped_column(String)
    industry: Mapped[str | None] = mapped_column(String)
    currency: Mapped[str | None] = mapped_column(String)
    exchange: Mapped[str | None] = mapped_column(String)
    quote_type: Mapped[str | None] = mapped_column(String)
    regular_market_price: Mapped[float | None] = mapped_column(Float)
    previous_close: Mapped[float | None] = mapped_column(Float)
    market_cap: Mapped[int | None] = mapped_column(BigInteger)
    trailing_pe: Mapped[float | None] = mapped_column(Float)
    forward_pe: Mapped[float | None] = mapped_column(Float)
    dividend_yield: Mapped[float | None] = mapped_column(Float)
    fifty_two_week_high: Mapped[float | None] = mapped_column(Float)
    fifty_two_week_low: Mapped[float | None] = mapped_column(Float)
    beta: Mapped[float | None] = mapped_column(Float)
    average_volume: Mapped[int | None] = mapped_column(BigInteger)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NewsSummary(Base):
    """An LLM-generated market briefing over the currently stored headlines. No foreign key to
    news_articles, same rule as everywhere else in this codebase: cached/derived data never
    cascades. Kept as a short history (not a single row) so a failed regeneration still has a
    prior row to fall back to instead of the page going blank — see app/briefing.py."""

    __tablename__ = "news_summaries"
    __table_args__ = (Index("ix_news_summaries_created_at", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str | None] = mapped_column(String)
    article_count: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AppState(Base):
    """A deliberately generic key -> timestamp store for "when did X last happen" questions.
    Contract 0036 writes the "auto_refresh" key; the next such question should reuse this
    table rather than adding an eighth one."""

    __tablename__ = "app_state"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    value_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class UniverseTicker(Base):
    """Curated universe membership — a flag, not a cascade. Neither price_bars nor
    ticker_fundamentals reference this table in either direction: the old app's cascade
    meant de-listing a ticker silently destroyed its price history (REBUILD.md)."""

    __tablename__ = "universe_tickers"

    ticker: Mapped[str] = mapped_column(String, primary_key=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)


class TickerQuote(Base):
    """The latest live intraday price per ticker — a different lifecycle from price_bars
    (expires in minutes, not sessions), which is why it is its own table rather than a row
    shape mixed into price_bars. No foreign key to universe_tickers, same rule as price_bars:
    cached market data must not depend on a curated list."""

    __tablename__ = "ticker_quotes"

    ticker: Mapped[str] = mapped_column(String, primary_key=True)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NewsArticle(Base):
    """Deduplicated news articles for the whole universe. Yahoo's own article id is the dedup
    key rather than (ticker, ...) because `.news` is associated with a ticker, not about it
    (contract 0030) — the same story regularly surfaces under more than one ticker's feed. No
    foreign key to universe_tickers, same rule as price_bars and ticker_quotes: cached market
    data must not depend on a curated list."""

    __tablename__ = "news_articles"
    __table_args__ = (Index("ix_news_articles_pub_date", "pub_date"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    publisher: Mapped[str | None] = mapped_column(String)
    url: Mapped[str | None] = mapped_column(String)
    thumbnail_url: Mapped[str | None] = mapped_column(String)
    pub_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_ticker: Mapped[str | None] = mapped_column(
        String,
        comment=(
            "Provenance only, not a relevance claim — the ticker whose feed surfaced this "
            "article first. Kept stable across refreshes: on conflict the existing value wins "
            "rather than the newest one."
        ),
    )
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class JobRun(Base):
    """One row per automatic-refresh attempt (contract 0044) — "universe_refresh" or
    "news_refresh". Distinct from AppState, which only ever holds the last claim timestamp:
    this is an append-only history so "/ops" can answer "did the 09:30 refresh run, and did it
    work?" instead of that going only to Render's stdout.

    No UNIQUE(job_name, asof_date) like the reference app had — this runs up to three times a
    day per job, one row per attempt, not per day. See app/jobrun.py."""

    __tablename__ = "job_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String, nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    detail: Mapped[dict | None] = mapped_column(JSON)


class Preset(Base):
    """An admin-managed portfolio preset. `csv` is the canonical Blue Eagle portfolio CSV
    (header `ticker,weight_pct,shares` or `ticker,shares`); the frontend parses it."""

    __tablename__ = "presets"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(String, nullable=False, default="")
    csv: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class FF3Factor(Base):
    """One trading day of Ken French's daily Fama-French 3 factors (contract 0167), stored as decimals
    (the source file is in percent). Replaced wholesale by app/ff3.py on each successful refresh."""

    __tablename__ = "ff3_factors"

    date: Mapped[date_] = mapped_column(Date, primary_key=True)
    mkt_rf: Mapped[float] = mapped_column(Float, nullable=False)
    smb: Mapped[float] = mapped_column(Float, nullable=False)
    hml: Mapped[float] = mapped_column(Float, nullable=False)
    rf: Mapped[float] = mapped_column(Float, nullable=False)


class MacroUpload(Base):
    """One validated upload of a Macro input slot (contract 0202), kept as a signed version. Rows are
    never edited except to mark a revert, and are deleted only by app/macro_store.py's eviction.
    `opens_window` marks the upload that started the slot's correction window."""

    __tablename__ = "macro_uploads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slot_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    data_through: Mapped[date_ | None] = mapped_column(Date)
    uploaded_by: Mapped[str] = mapped_column(String, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    opens_window: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reverted_by: Mapped[str | None] = mapped_column(String)
    reverted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MacroPriceSeries(Base):
    """One constituent ticker's close prices for the Macro scorecard (contract 0203). `days` are integer
    days since 1970-01-01, ascending; `closes` is the same length and holds no NaN. One row per ticker
    because the ticker is the unit of download and of resume. See app/macro_prices.py."""

    __tablename__ = "macro_price_series"

    ticker: Mapped[str] = mapped_column(String, primary_key=True)
    days: Mapped[list] = mapped_column(JSON, nullable=False)
    closes: Mapped[list] = mapped_column(JSON, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MacroSnapshot(Base):
    """A built Macro page payload (contract 0204). `body` is the exact JSON bytes the API serves, and
    `inputs_key` names the live uploads and price version it was built from, so a differing current key
    means the snapshot is stale. app/macro_build.py keeps the newest few."""

    __tablename__ = "macro_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    built_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    inputs_key: Mapped[str] = mapped_column(String, nullable=False)
    body: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class SectorArchive(Base):
    """The one-time Sectors & Themes archive (contract 0233): a pickle of sector_inputs.ParsedArchive, parsed once by a
    developer's machine (app/sector_archive_load.py), since parsing it needs ~380 MB. The newest row is the live
    archive. The workbooks themselves are not stored, so a parser change means loading the archive again."""

    __tablename__ = "sector_archive"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    parsed: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    parse_version: Mapped[int] = mapped_column(Integer, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    loaded_by: Mapped[str] = mapped_column(String, nullable=False)
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SectorPull(Base):
    """One weekly Sectors & Themes pull (contract 0233), kept forever: each is the only record of its date's membership
    and earnings trend. `content` is the uploaded workbook, so a pull can be parsed again after a parser change; `parsed`
    is a pickle of sector_inputs.ParsedPull made by a child process. A deleted pull is soft-deleted. `opens_window` marks
    the upload that started the correction window (see app/macro_store.py's rule, reused by app/sector_store.py)."""

    __tablename__ = "sector_pulls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pulled: Mapped[date_] = mapped_column(Date, nullable=False, index=True)
    starts: Mapped[date_ | None] = mapped_column(Date)
    filename: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    parsed: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    parse_version: Mapped[int] = mapped_column(Integer, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    opens_window: Mapped[bool] = mapped_column(Boolean, nullable=False)
    deleted_by: Mapped[str | None] = mapped_column(String)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SectorStateRow(Base):
    """The consolidated Sectors & Themes state (contract 0234): a pickle of sector_state.SectorState, the archive with every
    weekly pull folded in, which the rebuild reads instead of every pull. `pull_ids` (JSON, oldest pull date first) says
    which pulls are folded in, so a reader can tell whether the state is a prefix of the live pulls without unpickling it.
    app/sector_state.py keeps the newest two rows."""

    __tablename__ = "sector_states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    blob: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False)
    pull_ids: Mapped[str] = mapped_column(String, nullable=False)
    archive_id: Mapped[int | None] = mapped_column(Integer)  # the sector_archive row this state was folded onto (contract 0235)
    pulled_through: Mapped[date_ | None] = mapped_column(Date)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    built_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SectorSnapshot(Base):
    """A built Sectors & Themes page payload (contract 0235). `body` is the exact JSON bytes the API serves, and `inputs_key`
    names the archive, state version and live pulls it was built from ("<archive id>:<state version>:<pull ids>"), so a
    differing current key means the page is stale. app/sector_pipeline_db.py keeps the newest few."""

    __tablename__ = "sector_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    built_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    inputs_key: Mapped[str] = mapped_column(String, nullable=False)
    body: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
