import { remarkStoredPortfolios } from '../lib/portfolioStore'

export interface HealthResponse {
  status: string
  python: string
}

export interface UniverseEntry {
  ticker: string
  short_name: string | null
  sector: string | null
  quote_type: string | null
  regular_market_price: number | null
  current_price: number | null
  last_close: number | null
  prior_close: number | null
  quote_fetched_at: string | null
  market_cap: number | null
  trailing_pe: number | null
  dividend_yield: number | null
  bar_count: number
  first_bar: string | null
  last_bar: string | null
  fetched_at: string | null
  added_at: string
}

export interface UniverseDetail extends UniverseEntry {
  long_name: string | null
  industry: string | null
  currency: string | null
  exchange: string | null
  previous_close: number | null
  forward_pe: number | null
  fifty_two_week_high: number | null
  fifty_two_week_low: number | null
  beta: number | null
  average_volume: number | null
}

export interface RefreshResult {
  ticker: string
  action: string
  last_session: string | null
  bars_before: number
  bars_after: number
  drift_detected: boolean
  detail: UniverseDetail
}

export interface PriceBar {
  date: string
  close: number | null
  adj_close: number | null
}

export interface HistoryResponse {
  ticker: string
  bars: PriceBar[]
}

export interface IndicatorSeries {
  key: string
  label: string
  points: (number | null)[]
}

export interface IndicatorsResponse {
  ticker: string
  dates: string[]
  series: IndicatorSeries[]
}

export interface PortfolioHolding {
  ticker: string
  weight: number
  first_bar: string
  last_close: number
}

export interface PortfolioSeriesResponse {
  dates: string[]
  value: number[]
  cash_value: number
  holdings: PortfolioHolding[]
  series: IndicatorSeries[]
  signals: SignalOut[]
}

export interface StripQuote {
  ticker: string
  name: string
  quote_type: string | null
  price: number | null
  change: number | null
  pct: number | null
}

export interface StripReturn {
  ticker: string
  pct: number
}

export interface StripGroup {
  label: string
  today: StripQuote[]
  five_day: StripReturn[]
  thirty_day: StripReturn[]
  ytd: StripReturn[]
}

export interface StripResponse {
  groups: StripGroup[]
  as_of: string | null
  quotes_stale: boolean
}

export interface TickerReturns {
  ticker: string
  five_day: number | null
  thirty_day: number | null
  ytd: number | null
}

export interface ReturnsResponse {
  returns: TickerReturns[]
  as_of: string | null
}

export interface SignalOut {
  signal: string
  label: string
  state: string | null
  last_trigger_date: string | null
  /** The indicator's current scalar reading where one exists: the RSI for `rsi_threshold`,
   *  the histogram for `macd_cross`, null for `sma_cross` — a crossover is a relationship
   *  between two lines, not a single number. Null whenever `state` is null. */
  value: number | null
}

export interface TickerSignals {
  ticker: string
  signals: SignalOut[]
  /** ATR(14) in the ticker's price units. Null together with `atr_pct`. */
  atr: number | null
  atr_pct: number | null
}

export interface SignalsResponse {
  signals: TickerSignals[]
  as_of: string | null
}

export interface NewsArticle {
  id: string
  title: string
  summary: string | null
  publisher: string | null
  url: string | null
  thumbnail_url: string | null
  pub_date: string | null
  source_ticker: string | null
}

export interface NewsSummary {
  text: string
  created_at: string
  model: string | null
  article_count: number | null
}

export interface NewsResponse {
  articles: NewsArticle[]
  as_of: string | null
  summary: NewsSummary | null
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE'
  body?: unknown
}

function extractDetail(text: string): string | null {
  try {
    const parsed: unknown = JSON.parse(text)
    if (parsed !== null && typeof parsed === 'object' && 'detail' in parsed) {
      const detail = (parsed as { detail: unknown }).detail
      if (typeof detail === 'string') return detail
      // The macro upload's 429 is { detail: { message, unlocks_at } }.
      if (detail !== null && typeof detail === 'object' && 'message' in detail) {
        const message = (detail as { message: unknown }).message
        if (typeof message === 'string') return message
      }
    }
  } catch {
    // Not JSON — no detail to extract.
  }
  return null
}

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function isTransientStatus(status: number): boolean {
  return status === 502 || status === 503 || status === 504
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const baseUrl = import.meta.env.VITE_API_URL
  if (!baseUrl) {
    throw new Error('VITE_API_URL environment variable is not set')
  }

  const method = options.method ?? 'GET'
  const hasBody = options.body !== undefined
  const init: RequestInit = {
    method,
    headers: hasBody ? { 'Content-Type': 'application/json' } : undefined,
    body: hasBody ? JSON.stringify(options.body) : undefined,
  }

  // Retry only a GET against a transient failure — a dropped/refused connection (fetch itself
  // rejects) or a 502/503/504, which is what a uvicorn restart or a short Render deploy blip
  // looks like. Never POST, PUT, or DELETE: POST /universe is not idempotent, and a retried add would
  // double-fetch ten years of history. Never a 4xx or a 500 either — a 404 means the ticker
  // doesn't exist and retrying cannot change that, and a 500 means the app already raised.
  const retryDelaysMs = method === 'GET' ? [1000, 3000] : []

  for (let attempt = 0; ; attempt++) {
    const isLastAttempt = attempt >= retryDelaysMs.length

    let response: Response
    try {
      response = await fetch(`${baseUrl}${path}`, init)
    } catch (err) {
      if (isLastAttempt) throw err
      await sleep(retryDelaysMs[attempt])
      continue
    }

    if (!response.ok && isTransientStatus(response.status) && !isLastAttempt) {
      await sleep(retryDelaysMs[attempt])
      continue
    }

    const text = await response.text()

    if (!response.ok) {
      const detail = extractDetail(text)
      const message = detail
        ? `${detail} (${response.status})`
        : `Request failed with status ${response.status}: ${text}`
      throw new ApiError(response.status, message)
    }

    return text ? JSON.parse(text) : (undefined as T)
  }
}

export async function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>('/health')
}

export interface Preset {
  id: string
  name: string
  description: string
  /** Canonical Blue Eagle portfolio CSV; parse with parsePortfolioCsv. */
  csv: string
  created_at: string
  updated_at: string
}

export interface PresetInput {
  name: string
  description: string
  csv: string
}

export interface PresetsResponse {
  presets: Preset[]
}

export async function getPresets(): Promise<PresetsResponse> {
  return request<PresetsResponse>('/presets')
}

export async function createPreset(input: PresetInput): Promise<Preset> {
  return request<Preset>('/presets', { method: 'POST', body: input })
}

export async function updatePreset(id: string, input: PresetInput): Promise<Preset> {
  return request<Preset>(`/presets/${encodeURIComponent(id)}`, { method: 'PUT', body: input })
}

export async function deletePreset(id: string): Promise<void> {
  return request<void>(`/presets/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

export async function getUniverse(): Promise<UniverseEntry[]> {
  const entries = await request<UniverseEntry[]>('/universe')
  remarkStoredPortfolios(entries)
  return entries
}

export async function addTicker(ticker: string): Promise<UniverseDetail> {
  return request<UniverseDetail>('/universe', { method: 'POST', body: { ticker } })
}

export async function refreshTicker(ticker: string): Promise<RefreshResult> {
  return request<RefreshResult>(`/universe/${ticker}/refresh`, { method: 'POST' })
}

export interface DeleteResult {
  ticker: string
  bars_deleted: number
  fundamentals_deleted: number
  quotes_deleted: number
}

export async function deleteTicker(ticker: string): Promise<DeleteResult> {
  return request<DeleteResult>(`/universe/${ticker}`, { method: 'DELETE' })
}

export interface QuoteRefreshResult {
  refreshed: number
  fetched_at: string | null
}

export async function refreshQuotes(): Promise<QuoteRefreshResult> {
  return request<QuoteRefreshResult>('/universe/quotes/refresh', { method: 'POST' })
}

export async function getHistory(ticker: string): Promise<HistoryResponse> {
  return request<HistoryResponse>(`/universe/${ticker}/history`)
}

export async function getIndicators(ticker: string, include: string[]): Promise<IndicatorsResponse> {
  if (include.length === 0) return { ticker, dates: [], series: [] }
  const query = new URLSearchParams({ include: include.join(',') })
  return request<IndicatorsResponse>(`/universe/${ticker}/indicators?${query}`)
}

export type OptimizeRebalance = 'none' | 'monthly' | 'quarterly' | 'annual'

export interface OptimizeRequest {
  tickers: string[]
  weights: number[]
  mode: string
  lookback_days: number
  max_weight: number
  min_weight: number
  vol_target: number
  allow_short: boolean
  max_short: number
  rebalance: OptimizeRebalance
}

export interface PinnedHolding {
  ticker: string
  first_bar: string
  weight: number
  exceeds_max: boolean
}

export interface OptimizeCurves {
  dates: string[]
  current: number[]
  optimized: number[]
  benchmark: number[] | null
}

export interface FrontierPoint {
  vol: number
  ret: number
}

export interface Frontier {
  points: FrontierPoint[]
  cloud: FrontierPoint[]
  current: FrontierPoint
  optimized: FrontierPoint
  min_variance: FrontierPoint
  max_sharpe: FrontierPoint | null
  tickers: string[]
  excluded: string[]
}

export type OptimizeMetrics = Record<string, number | null>

export interface OptimizeResponse {
  tickers: string[]
  current_weights: Record<string, number>
  target_weights: Record<string, number>
  implied_trades: Record<string, number>
  pinned: PinnedHolding[]
  fit_start: string
  fit_end: string
  score_start: string
  score_limited_by: string | null
  curves: OptimizeCurves
  metrics: {
    current: OptimizeMetrics | null
    optimized: OptimizeMetrics | null
  }
  feasible: boolean
  mode: string
  rebalance: OptimizeRebalance
  lookback_days: number
  rf: number
  rf_source: 'live' | 'fallback'
  warnings: string[]
  frontier: Frontier | null
}

export async function optimizePortfolio(body: OptimizeRequest): Promise<OptimizeResponse> {
  return request<OptimizeResponse>('/portfolio/optimize', { method: 'POST', body })
}

export interface CompareRequest {
  tickers: string[]
  weights: number[]
  lookback_days: number
  max_weight: number
  min_weight: number
  vol_target: number | null
  rebalance: OptimizeRebalance
  folds?: number
}

export interface CompareMetrics {
  cagr: number | null
  vol: number | null
  sharpe: number | null
  max_dd: number | null
}

export interface CompareMode {
  mode: string
  error: string | null
  feasible: boolean | null
  target_weights: Record<string, number> | null
  traded: number | null
  in_sample: CompareMetrics | null
  point: FrontierPoint | null
  holdout_weights: Record<string, number> | null
  holdout: CompareMetrics | null
  holdout_error: string | null
}

export interface CompareCurrent {
  in_sample: CompareMetrics
  holdout: CompareMetrics | null
  point: FrontierPoint | null
}

export interface HoldoutWindow {
  fit_start: string
  fit_end: string
  score_start: string
  score_end: string
  tickers: string[]
  excluded: string[]
}

export interface CompareFoldMode {
  mode: string
  holdout: CompareMetrics | null
  error: string | null
}

export interface CompareFold {
  fold: number
  cut: string
  score_end: string
  fit_start: string | null
  fit_end: string | null
  score_start: string | null
  tickers: string[]
  excluded: string[]
  vol_target: number | null
  unavailable: string | null
  current: CompareMetrics | null
  modes: CompareFoldMode[]
}

export interface CompareFrontier {
  points: FrontierPoint[]
  cloud: FrontierPoint[]
  tickers: string[]
  excluded: string[]
}

export interface Correlation {
  tickers: string[]
  matrix: number[][]
  start: string
  end: string
  n_returns: number
  limited_by: string | null
  excluded: string[]
}

export interface CompareResponse {
  tickers: string[]
  current_weights: Record<string, number>
  pinned: string[]
  lookback_days: number
  rebalance: OptimizeRebalance
  rf: number
  rf_source: 'live' | 'fallback'
  fit_start: string
  fit_end: string
  score_start: string
  current: CompareCurrent
  modes: CompareMode[]
  folds: CompareFold[]
  vol_target: number
  holdout: HoldoutWindow | null
  holdout_unavailable: string | null
  frontier: CompareFrontier | null
  correlation: Correlation | null
  warnings: string[]
}

export async function comparePortfolio(body: CompareRequest): Promise<CompareResponse> {
  return request<CompareResponse>('/portfolio/compare', { method: 'POST', body })
}

export interface CapmHoldingConfig {
  freeze: boolean
  view: number
  min_weight: number
  max_weight: number
}

export interface CapmRequest {
  tickers: string[]
  weights: number[]
  lookback_days: number
  rf: number | null
  mrp: number
  market_ticker: string
  configs: Record<string, CapmHoldingConfig>
}

export interface CapmHolding {
  ticker: string
  current_weight: number
  target_weight: number
  beta: number
  capm_return: number
  view: number
  expected_return: number
  vol: number
  frozen: boolean
  pinned: boolean
  first_bar: string
}

export interface CapmResponse {
  tickers: string[]
  holdings: CapmHolding[]
  current_weights: Record<string, number>
  target_weights: Record<string, number>
  metrics: { expected_return: number; expected_vol: number; expected_sharpe: number | null; portfolio_beta: number }
  current_metrics: { expected_return: number; expected_vol: number; expected_sharpe: number | null; portfolio_beta: number }
  var_95: { daily: number; weekly: number; monthly: number; quarterly: number; annual: number }
  rf: number
  rf_source: 'live' | 'fallback' | 'manual'
  mrp: number
  market_ticker: string
  lookback_days: number
  fit_start: string
  fit_end: string
  score_start: string
  warnings: string[]
}

export async function capmPortfolio(body: CapmRequest): Promise<CapmResponse> {
  return request<CapmResponse>('/portfolio/capm', { method: 'POST', body })
}

export interface RiskRequest {
  tickers: string[]
  weights: number[]
  cash: number
  lookback_days: number
  market_ticker: string
}
export interface RiskHoldingOut {
  ticker: string
  weight: number
  invested_weight: number
  vol: number
  beta: number
  risk_share: number | null
}
export interface RiskResponse {
  tickers: string[]
  holdings: RiskHoldingOut[]
  market_ticker: string
  lookback_days: number
  start: string
  end: string
  n_returns: number
  cash_weight: number
  portfolio_vol: number
  portfolio_beta: number
  hhi: number
  effective_holdings: number
  top5_weight: number
  warnings: string[]
}
export async function riskPortfolio(body: RiskRequest): Promise<RiskResponse> {
  return request<RiskResponse>('/portfolio/risk', { method: 'POST', body })
}

export interface StressRequest { tickers: string[]; weights: number[]; cash: number; start: string; end: string; market_ticker: string }
export interface StressHoldingOut { ticker: string; weight: number; covered: boolean; asset_return: number | null; contribution: number | null }
export interface StressPointOut { date: string; value: number; market: number | null }
export interface StressResponse {
  tickers: string[]; holdings: StressHoldingOut[]; market_ticker: string; start: string; end: string; n_days: number
  cash_weight: number; coverage: number; portfolio_return: number; max_drawdown: number; worst_day: number; worst_day_date: string
  market_return: number | null; path: StressPointOut[]; warnings: string[]
}
export async function stressPortfolio(body: StressRequest): Promise<StressResponse> {
  return request<StressResponse>('/portfolio/stress', { method: 'POST', body })
}
export interface PerformanceRequest { tickers: string[]; weights: number[]; cash: number; start: string | null; end: string | null; market_ticker: string }
export interface PerformanceMetrics { cagr: number | null; vol: number | null; sharpe: number | null; max_dd: number | null; beta?: number | null; alpha?: number | null }
export interface PerformanceResponse { market_ticker: string; start: string; end: string; n_days: number; cash_weight: number; coverage: number; rf: number; rf_source: string; metrics: PerformanceMetrics; bench_metrics: PerformanceMetrics | null; path: StressPointOut[]; warnings: string[] }
export async function performancePortfolio(body: PerformanceRequest): Promise<PerformanceResponse> { return request<PerformanceResponse>('/portfolio/performance', { method: 'POST', body }) }
export type AttributionRequest = PerformanceRequest
export interface FactorLoading { key: 'market' | 'size' | 'value'; label: string; beta: number; t_stat: number | null }
export interface AttributionContributions { alpha: number; market: number; size: number; value: number; risk_free: number; compounding: number }
export interface AttributionResponse { market_ticker: string; start: string; end: string; factor_end: string; n_obs: number; cash_weight: number; coverage: number; period_return: number; alpha_daily: number; alpha_annual: number; r_squared: number | null; loadings: FactorLoading[]; contributions: AttributionContributions; source: string; warnings: string[] }
export async function attributionPortfolio(body: AttributionRequest): Promise<AttributionResponse> { return request<AttributionResponse>('/portfolio/attribution', { method: 'POST', body }) }

export interface MonteCarloRequest {
  tickers: string[]
  weights: number[]
  cash: number
  initial_value: number
  horizon_days: number
  num_simulations: number
  lookback_days: number
  model: string
}
export interface MonteCarloPathPoint { day: number; p5: number; p25: number; p50: number; p75: number; p95: number }
export interface MonteCarloTerminal {
  mean: number; median: number; p5: number; p25: number; p75: number; p95: number
  prob_loss: number; mean_return: number; median_return: number
}
export interface MonteCarloResponse {
  tickers: string[]; weights: Record<string, number>; cash_weight: number; model: string; seed: number
  horizon_days: number; num_simulations: number; initial_value: number; lookback_days: number
  fit_start: string; fit_end: string; n_returns: number; daily_mean: number; daily_vol: number
  paths: MonteCarloPathPoint[]; terminal: MonteCarloTerminal; warnings: string[]
}
export async function monteCarloPortfolio(body: MonteCarloRequest): Promise<MonteCarloResponse> {
  return request<MonteCarloResponse>('/portfolio/montecarlo', { method: 'POST', body })
}

export type ForecastRequest = MonteCarloRequest
export interface ForecastVolPoint { date: string; day: number; vol: number }
export interface ForecastVolForecastPoint { day: number; vol: number }
export interface ForecastHistoryPoint { date: string; day: number; value: number }
export interface ForecastResponse {
  tickers: string[]; weights: Record<string, number>; cash_weight: number; model: string; seed: number
  horizon_days: number; num_simulations: number; initial_value: number; lookback_days: number
  fit_start: string; fit_end: string; n_returns: number; daily_drift: number; current_vol: number | null; lookback_vol: number
  params: Record<string, number>; members: string[]; member_medians: Record<string, number>
  paths: MonteCarloPathPoint[]; terminal: MonteCarloTerminal; vol_forecast: ForecastVolForecastPoint[]
  vol_history: ForecastVolPoint[]; history: ForecastHistoryPoint[]; warnings: string[]
}
export async function forecastPortfolio(body: ForecastRequest): Promise<ForecastResponse> {
  return request<ForecastResponse>('/portfolio/forecast', { method: 'POST', body })
}

export interface CalibrationRequest {
  tickers: string[]
  weights: number[]
  cash: number
  lookback_days: number
  model: string
}
export interface CalibrationHorizon {
  horizon_days: number; windows: number; first_origin: string | null; last_origin: string | null
  inside_90: number | null; inside_50: number | null; below_90: number; above_90: number
  range_90: number[] | null; range_50: number[] | null; verdict_90: string; verdict_50: string
}
export interface CalibrationResponse {
  tickers: string[]; model: string; lookback_days: number; num_simulations: number
  horizons: CalibrationHorizon[]; warnings: string[]
}
export async function calibratePortfolio(body: CalibrationRequest): Promise<CalibrationResponse> {
  return request<CalibrationResponse>('/portfolio/calibration', { method: 'POST', body })
}

export async function getPortfolioSeries(
  tickers: string[], weights: number[], cash: number, include: string[],
): Promise<PortfolioSeriesResponse> {
  const query = new URLSearchParams({
    tickers: tickers.join(','),
    weights: weights.map(String).join(','),
    cash: String(cash),
    include: include.join(','),
  })
  return request<PortfolioSeriesResponse>(`/portfolio/series?${query}`)
}

export async function getStrip(): Promise<StripResponse> {
  return request<StripResponse>('/universe/strip')
}

export async function getReturns(tickers: string[]): Promise<ReturnsResponse> {
  if (tickers.length === 0) return { returns: [], as_of: null }
  const query = new URLSearchParams({ tickers: tickers.join(',') })
  return request<ReturnsResponse>(`/universe/returns?${query}`)
}

export async function getSignals(tickers: string[]): Promise<SignalsResponse> {
  if (tickers.length === 0) return { signals: [], as_of: null }
  const query = new URLSearchParams({ tickers: tickers.join(',') })
  return request<SignalsResponse>(`/universe/signals?${query}`)
}

export async function getNews(limit: number, maxPerTicker: number): Promise<NewsResponse> {
  return request<NewsResponse>(`/news?limit=${limit}&max_per_ticker=${maxPerTicker}`)
}

export interface OpsDatabaseStatus {
  connected: boolean
  revision: string | null
}

export interface OpsUniverseStatus {
  active_tickers: number
  total_bars: number
  newest_bar_date: string | null
  sweep_active: boolean
}

export interface OpsNewsStatus {
  article_count: number
  newest_fetched_at: string | null
}

export interface OpsBriefingStatus {
  exists: boolean
  model: string | null
  created_at: string | null
}

export interface OpsWindowsStatus {
  auto_refresh_last_claim: string | null
  news_refresh_last_claim: string | null
  current_window_start: string | null
}

export interface OpsStatus {
  database: OpsDatabaseStatus
  universe: OpsUniverseStatus
  news: OpsNewsStatus
  briefing: OpsBriefingStatus
  gemini_key_configured: boolean
  python: string
  windows: OpsWindowsStatus
}

export interface JobRun {
  id: number
  job_name: string
  started_at: string
  finished_at: string | null
  status: string
  duration_ms: number | null
  detail: Record<string, unknown> | null
}

export interface JobRunsResponse {
  job_runs: JobRun[]
}

export async function getOpsStatus(): Promise<OpsStatus> {
  return request<OpsStatus>('/ops/status')
}

export interface ForceRefreshStarted {
  started: boolean
  started_at: string
}

export interface SweepStatus {
  active: boolean
}

export async function forceUniverseRefresh(): Promise<ForceRefreshStarted> {
  return request<ForceRefreshStarted>('/ops/universe/refresh', { method: 'POST' })
}

export async function getSweepStatus(): Promise<SweepStatus> {
  return request<SweepStatus>('/universe/sweep_status')
}

export async function getJobRuns(limit: number): Promise<JobRunsResponse> {
  return request<JobRunsResponse>(`/ops/job_runs?limit=${limit}`)
}

// ── Macro tab (static scorecard snapshot from backend/hard_data) ─────────────────────────────

/** g / y / r = favorable / neutral / unfavorable; na = no data. */
export type ScorecardColor = 'g' | 'y' | 'r' | 'na'

export interface ScorecardCell {
  color: ScorecardColor
  /** Cell text as the scorecard prints it: '' for the color-only equity cells, '0.48*' on the econ grid. */
  text: string
  tip: string
}

export interface ScorecardRow {
  label: string
  /** The LEI Average row of the economic scorecard, set off with a rule above it. */
  composite: boolean
  cells: ScorecardCell[]
}

export interface Scorecard {
  title: string
  subtitle: string
  headers: string[]
  rows: ScorecardRow[]
  note: string
}

export interface QuadrantPrev {
  macro: number | null
  market: number | null
}

export interface QuadrantPoint {
  name: string
  flag: string
  macro: number
  market: number
  /** Keyed by comparison horizon: '1M', '3M'. */
  prev: Record<string, QuadrantPrev>
  pcts: Record<string, number | null>
}

export interface ChartRegion {
  name: string
  /** Series color slot, s1–s7, fixed by the market's position in its group. */
  cls: string
}

export interface ChartSeries {
  /** Days since 1970-01-01. */
  t: number[]
  v: number[]
}

export interface ChartMetric {
  id: string
  title: string
  sub: string
  decimals: number
  suffix: string
  rebase: boolean
  baseline: number | null
  monthly: boolean
  signed: boolean
  series: Record<string, ChartSeries>
}

export interface MacroGroup {
  key: string
  label: string
  equity: Scorecard
  econ: Scorecard
  quadrant: QuadrantPoint[]
  charts: { regions: ChartRegion[]; metrics: ChartMetric[] }
}

export interface MacroCoverage {
  key: string
  label: string
  n_used: number
  n_total: number
}

export interface MacroScorecardResponse {
  generated_at: string
  groups: MacroGroup[]
  // Absent from the bundled snapshot file and from snapshots built before contract 0224.
  coverage?: MacroCoverage[]
}

export async function getMacroScorecard(): Promise<MacroScorecardResponse> {
  return request<MacroScorecardResponse>('/macro/scorecard')
}

// ── Macro: Sectors & Themes (fixed snapshot from backend/hard_data, built by app/sector_snapshot.py) ──

/** g / y / r = top 3 / middle / bottom 3 within the universe. */
export type SectorStatus = 'g' | 'y' | 'r'

export interface SectorColumn {
  /** 'overall' or a pillar: momentum, revisions, trend, value (sectors only). */
  key: string
  label: string
}

export interface SectorCell {
  key: string
  cls: SectorStatus
  /** Best-first rank within the universe; ties share the better slot. */
  pos: number
  /** Hover text: the value behind the colour and its rank. */
  tip: string
}

export interface SectorRow {
  group: string
  name: string
  /** Number of companies, for themes only. */
  members: number | null
  cells: SectorCell[]
}

export interface SectorBarItem {
  group: string
  name: string
  short: string
  value: number | null
  text: string
  cls: SectorStatus
  pos: number
}

export interface SectorBar {
  key: string
  label: string
  /** Best value first. */
  items: SectorBarItem[]
}

export interface SectorRankRow {
  group: string
  name: string
  short: string
  /** Overall rank for each of rank_history.dates; null where the group has no row that week. */
  ranks: (number | null)[]
  status: (SectorStatus | null)[]
  latest: number | null
}

export interface SectorRankHistory {
  /** ISO dates, oldest first. */
  dates: string[]
  rows: SectorRankRow[]
}

export interface SectorHeatRow {
  group: string
  name: string
  short: string
  /** The S&P 500 row, drawn in bold. */
  benchmark: boolean
  /** 4-week net revision breadth at each month end; null where there is none. */
  values: (number | null)[]
  /** Diverging cell colour for each value, as '#RRGGBB'. */
  colors: (string | null)[]
}

export interface SectorHeatmap {
  /** ISO dates of the last data point in each month. */
  months: string[]
  rows: SectorHeatRow[]
}

export interface SectorLinePanel {
  group: string
  title: string
  /** ISO dates. */
  t: string[]
  v: number[]
  lo: number
  hi: number
  ticks: number[]
}

export interface SectorPePanel extends SectorLinePanel {
  /** The group's forward P/E and the S&P 500's at each t. */
  pe: number[]
  spx_pe: number[]
  mean: number
}

export interface SectorUniverse {
  /** 'Sectors' or 'Baskets' (the themes). */
  key: string
  label: string
  title: string
  subtitle: string
  /** ISO date the ranks are as of. */
  asof: string
  n: number
  columns: SectorColumn[]
  /** In rank order. */
  rows: SectorRow[]
  bars: SectorBar[]
  rank_history: SectorRankHistory
  breadth_heatmap: SectorHeatmap
  breadth_lines: SectorLinePanel[]
  pe_rel: SectorPePanel[]
}

export interface SectorSnapshot {
  generated_at: string
  universes: SectorUniverse[]
}

export async function getSectorSnapshot(): Promise<SectorSnapshot> {
  return request<SectorSnapshot>('/macro/sectors')
}

export interface MacroGate {
  allowed: boolean
  opens_window: boolean
  window_closes_at: string | null
  locked_until: string | null
}

export interface MacroVersion {
  id: number
  filename: string
  size_bytes: number
  data_through: string | null
  uploaded_by: string
  uploaded_at: string
  reverted_by: string | null
  reverted_at: string | null
  live: boolean
}

export interface MacroSlot {
  id: string
  label: string
  source: string
  filename: string
  market: string | null
  versions: MacroVersion[]
  gate: MacroGate
  can_revert: boolean
}

export interface MacroBuild {
  status: string
  started_at: string
  finished_at: string | null
  result: string | null
  error: string | null
}

export interface MacroPriceJob {
  state: 'idle' | 'running' | 'interrupted' | 'failed'
  phase: 'downloading' | 'retrying' | null
  chunk: number | null
  chunks: number | null
  started_at: string | null
  finished_at: string | null
  error: string | null
  requested_by: string | null
  next_manual_at: string | null
}

export interface MacroActivity {
  prices: MacroPriceJob
  rebuild_running: boolean
  /** A Sectors & Themes update is in progress. Optional: older responses and test literals omit it. */
  sector_running?: boolean
}

export interface MacroDataStatus {
  slots: MacroSlot[]
  slots_filled: number
  serving: 'uploads' | 'snapshot_file'
  snapshot_built_at: string | null
  last_build: MacroBuild | null
  prices: { tickers: number; newest_fetched_at: string | null }
  price_job: MacroPriceJob
}

export interface SectorPullOut {
  id: number
  /** Settings!B3 of the workbook, as YYYY-MM-DD. */
  pulled: string
  /** Settings!B4: where its look-back starts. */
  starts: string | null
  filename: string
  size_bytes: number
  uploaded_by: string
  uploaded_at: string
  deleted_by: string | null
  deleted_at: string | null
}

export interface SectorArchiveOut {
  loaded_by: string
  loaded_at: string
  size_bytes: number
}

export interface SectorDataStatus {
  /** The one-time archive; null until a developer has loaded it. */
  archive: SectorArchiveOut | null
  /** Newest pull date first, deleted ones included. */
  pulls: SectorPullOut[]
  gate: MacroGate
  last_update: MacroBuild | null
  update_running: boolean
  serving: 'uploads' | 'snapshot_file'
  snapshot_built_at: string | null
}

export class MacroUploadError extends ApiError {
  /** ISO time the slot opens again; set for a 429 only. */
  readonly unlocksAt: string | null

  constructor(status: number, message: string, unlocksAt: string | null) {
    super(status, message)
    this.name = 'MacroUploadError'
    this.unlocksAt = unlocksAt
  }
}

function unlocksAtOf(text: string): string | null {
  try {
    const parsed: unknown = JSON.parse(text)
    if (parsed !== null && typeof parsed === 'object' && 'detail' in parsed) {
      const detail = (parsed as { detail: unknown }).detail
      if (detail !== null && typeof detail === 'object' && 'unlocks_at' in detail) {
        const unlocksAt = (detail as { unlocks_at: unknown }).unlocks_at
        if (typeof unlocksAt === 'string') return unlocksAt
      }
    }
  } catch {
    // Not JSON — no unlock time.
  }
  return null
}

export async function getMacroData(): Promise<MacroDataStatus> {
  return request<MacroDataStatus>('/macro/data')
}

/** The upload is the raw file as the request body (the backend has no multipart parser). Never
 * retried: see request() for why a POST is not. */
export async function uploadMacroSlot(slotId: string, file: File, uploadedBy: string): Promise<MacroSlot> {
  const baseUrl = import.meta.env.VITE_API_URL
  if (!baseUrl) {
    throw new Error('VITE_API_URL environment variable is not set')
  }
  const query = new URLSearchParams({ uploaded_by: uploadedBy, filename: file.name })
  const response = await fetch(`${baseUrl}/macro/slots/${encodeURIComponent(slotId)}?${query}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/octet-stream' },
    body: file,
  })
  const text = await response.text()
  if (!response.ok) {
    const message = extractDetail(text) ?? `The upload failed (status ${response.status}).`
    throw new MacroUploadError(response.status, message, response.status === 429 ? unlocksAtOf(text) : null)
  }
  return JSON.parse(text) as MacroSlot
}

export async function revertMacroSlot(slotId: string, revertedBy: string): Promise<MacroSlot> {
  const query = new URLSearchParams({ reverted_by: revertedBy })
  return request<MacroSlot>(`/macro/slots/${encodeURIComponent(slotId)}/revert?${query}`, { method: 'POST' })
}

export async function getMacroActivity(): Promise<MacroActivity> {
  return request<MacroActivity>('/macro/activity')
}

/** Never retried (a POST). A 409 means a download is already running; a 429 carries `unlocksAt`. */
export async function startMacroPriceDownload(requestedBy: string): Promise<MacroActivity> {
  const baseUrl = import.meta.env.VITE_API_URL
  if (!baseUrl) {
    throw new Error('VITE_API_URL environment variable is not set')
  }
  const query = new URLSearchParams({ requested_by: requestedBy })
  const response = await fetch(`${baseUrl}/macro/prices/download?${query}`, { method: 'POST' })
  const text = await response.text()
  if (!response.ok) {
    const message = extractDetail(text) ?? `The download could not be started (status ${response.status}).`
    throw new MacroUploadError(response.status, message, response.status === 429 ? unlocksAtOf(text) : null)
  }
  return JSON.parse(text) as MacroActivity
}

export async function getSectorData(): Promise<SectorDataStatus> {
  return request<SectorDataStatus>('/macro/sectors/data')
}

/** The pull is the raw file as the request body, as uploadMacroSlot sends one. Never retried (a POST). The server's
 * message already says what to fix for formulas, gaps, duplicates and a busy server; a 429 carries `unlocksAt`. */
export async function uploadSectorPull(file: File, uploadedBy: string): Promise<SectorDataStatus> {
  const baseUrl = import.meta.env.VITE_API_URL
  if (!baseUrl) {
    throw new Error('VITE_API_URL environment variable is not set')
  }
  const query = new URLSearchParams({ uploaded_by: uploadedBy, filename: file.name })
  const response = await fetch(`${baseUrl}/macro/sectors/pulls?${query}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/octet-stream' },
    body: file,
  })
  const text = await response.text()
  if (!response.ok) {
    const message = extractDetail(text) ?? `The upload failed (status ${response.status}).`
    throw new MacroUploadError(response.status, message, response.status === 429 ? unlocksAtOf(text) : null)
  }
  return JSON.parse(text) as SectorDataStatus
}

export async function deleteNewestSectorPull(deletedBy: string): Promise<SectorDataStatus> {
  const query = new URLSearchParams({ deleted_by: deletedBy })
  return request<SectorDataStatus>(`/macro/sectors/pulls/delete-newest?${query}`, { method: 'POST' })
}

export function sectorTemplateUrl(): string {
  return `${import.meta.env.VITE_API_URL}/macro/sectors/template`
}

export function macroTemplateUrl(slotId: string): string {
  return `${import.meta.env.VITE_API_URL}/macro/templates/${encodeURIComponent(slotId)}`
}

export function macroTemplatesZipUrl(): string {
  return `${import.meta.env.VITE_API_URL}/macro/templates.zip`
}
