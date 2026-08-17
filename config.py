"""
config.py — Centralised configuration for the Nifty/Bank Nifty signal app.
All credentials and strategy parameters are defined here.
"""

# ─── Angel One Credentials ───────────────────────────────────────────────────
API_KEY      = "oH2OEG3x"
CLIENT_ID    = "N404899"
PASSWORD     = "1234"
TOTP_SECRET  = "5UF6ROFDPNJOR6JZM7KULMY4NA"

# ─── Instruments ─────────────────────────────────────────────────────────────
INSTRUMENTS = {
    "NIFTY": {
        "symbol"  : "Nifty 50",
        "token"   : "99926000",
        "exchange": "NSE",
    },
    "BANKNIFTY": {
        "symbol"  : "Nifty Bank",
        "token"   : "99926009",
        "exchange": "NSE",
    },
}

# ── Nifty 50 Stocks (verified tokens — disabled until per-stock tuning is done) ──
# Backtest results (90d, index params): RELIANCE +235pts, HDFCBANK +72pts,
# ICICIBANK +37pts, TCS +202pts, HCLTECH +116pts, INFY −44pts (net loss).
# Re-enable by moving entries into INSTRUMENTS after running:
#   python tests/analyse_bnkn_losses.py  (change sym to the stock)
#   python tests/validate_bnkn_improvements.py  (validate candidates)
STOCK_INSTRUMENTS = {
    "RELIANCE" : {"symbol": "RELIANCE",  "token": "2885",  "exchange": "NSE"},
    "HDFCBANK" : {"symbol": "HDFCBANK",  "token": "1333",  "exchange": "NSE"},
    "ICICIBANK": {"symbol": "ICICIBANK", "token": "4963",  "exchange": "NSE"},
    "INFY"     : {"symbol": "INFY",      "token": "1594",  "exchange": "NSE"},  # net loss — do not enable
    "TCS"      : {"symbol": "TCS",       "token": "11536", "exchange": "NSE"},
    "HCLTECH"  : {"symbol": "HCLTECH",   "token": "7229",  "exchange": "NSE"},
}

# ─── Stocks Dashboard instruments (Tab 4 — direct price BUY/SELL signals) ────
# Four high-liquidity Nifty 50 stocks tracked on 5-min candles.
# strategy: order of strategies evaluated per symbol.
#
# SBIN / AXISBANK — DISABLED: 90d backtest PF < 1.0, net negative.
#   SBIN:     PF 0.82, MDD −91 pts — re-enable after running dead-zone tuning.
#   AXISBANK: PF 0.76, MDD −126 pts — re-enable after per-stock ATR-SL tuning.
#   To re-enable: uncomment the entry and run python tests/run_st_backtest_report.py
STOCK_OPTIONS_INSTRUMENTS = {
    "HDFCBANK"   : {"symbol": "HDFCBANK",    "token": "1333",  "exchange": "NSE",
                    "strategy": ["vwap", "breakout", "ema"]},
    "ICICIBANK"  : {"symbol": "ICICIBANK",   "token": "4963",  "exchange": "NSE",
                    "strategy": ["breakout", "ema"]},   # vwap removed: VWAP combos = −30 pts / 180d
    "RELIANCE"   : {"symbol": "RELIANCE",    "token": "2885",  "exchange": "NSE",
                    "strategy": ["reversal", "breakout", "ema"],
                    "sell_only": True},   # BUY: 37% WR / -25.79 pts (180d, 27t) — BUY disabled
    "INFY"       : {"symbol": "INFY",        "token": "1594",  "exchange": "NSE",
                    "strategy": ["reversal", "ema", "breakout"],
                    "sell_only": True},   # BUY: EMA+Breakout = 11.1% WR / −34.5 pts (90d) — BUY disabled
    "BHARTIARTL" : {"symbol": "BHARTIARTL",  "token": "10604", "exchange": "NSE",
                    "strategy": ["breakout", "ema"]},        # vwap removed: BUY:VWAP+EMA=33%WR drain; MDD inflator (180d)
    "BAJFINANCE" : {"symbol": "BAJFINANCE",  "token": "317",   "exchange": "NSE",
                    "strategy": ["breakout", "vwap", "ema"]},
}

# ─── Strategy Parameters ─────────────────────────────────────────────────────
TIMEFRAME_MINUTES = 5

# Supertrend — used both for entry signal AND as primary trailing SL
ST_PERIOD     = 7
ST_MULTIPLIER = 3.0

# Supertrend confirmation candles — how many consecutive same-direction candles
# required before firing an entry signal.
# BUY  : ST must be GREEN for >= ST_CONFIRM_CANDLES consecutive candles
# SELL : ST must be RED   for >= ST_CONFIRM_CANDLES consecutive candles
#
# Evidence (90d, 18:36 run):
#   All 12 BUY losses exited within avg 50 min — all first-candle ST flip entries
#   that reversed immediately (false flip). BUY wins avg hold = 188 min.
#   Requiring 2 consecutive same-direction candles filters almost all false flips
#   without delaying genuine trend entries by more than 1 candle (5 minutes).
ST_CONFIRM_CANDLES = 2   # global default (BANKNIFTY: fresh flip 60% WR — keep at 2)

# Per-symbol ST confirmation override
# NIFTY 180d analysis: ST age 1–3 = 37% WR, −179 pts drain.
#                      ST age 4–6 = 67% WR, +1,038 pts edge.
# Originally set to 4 to filter false flips. Lowered to 3:
#   - With ADX 25–32 dead zone now active, the false flips that 4-candle confirm
#     was blocking are already eliminated at the ADX level.
#   - ST x4 causes NIFTY BUY to fire so late (after 20 min of GREEN) that the
#     entry is often near the local peak — all 3 current BUY trades are in RSI 53–57
#     because by the time ST fires x4, RSI is already past 57.
#   - 3 candles (15 min confirmed trend) is still conservative vs BankNifty (2).
# BANKNIFTY stays at 2 — fresh flip 60% WR, delaying entry costs more than it saves.
ST_CONFIRM_CANDLES_NIFTY = 3   # lowered from 4 — ADX dead zone now covers false flips

# EMA
EMA_FAST = 9
EMA_SLOW = 21

# RSI — entry band
# BUY  : Nifty  53–60  |  BankNifty 57–60
#   Nifty    : raised lower from 45 (RSI 45–53 had 34% WR — weak momentum, excluded)
#              upper was lowered to 57 but RSI 57–60 was re-enabled:
#                RSI 53–55 BUY = 60% WR (+202 pts) — best sub-band
#                RSI 55–57 BUY = 57% WR (+135 pts) — keep
#                RSI 57–60 BUY = previously 18% WR (9L/2W,-128pts) on OLD filters.
#                  Root cause: those 9 losses had ADX 25–32 (dead zone) or were on
#                  Tuesdays (expiry). Both are now blocked. Re-enabled via
#                  RSI_BUY_HIGH_NIFTY = 60 — tested with new dead zones active.
#   BankNifty lower bound raised 53→57:
#                RSI 54–57 BUY = 0% WR (4t, -788 pts) — eliminated
#                RSI 57–60 BUY = 50% WR (+1,897 pts) — keep
# SELL : 25–44  (tightened from 55)
#   RSI 45–48 SELL = 0% WR on NIFTY (4t, -122 pts) — dead zone removed
#   RSI 42–45 SELL = 0% WR on BNKN  (3t, -423 pts) — dead zone removed
#   RSI 36–39 SELL = 83% WR NIFTY / 80% WR BNKN — high-conviction zone preserved
RSI_PERIOD    = 14
RSI_BUY_LOW   = 53   # raised from 45 — weak-momentum zone (45–53) had 34% WR, now excluded
RSI_BUY_HIGH  = 57   # global default (used by BankNifty as fallback; NIFTY uses RSI_BUY_HIGH_NIFTY)

# NIFTY-specific RSI BUY upper and lower bounds
# RSI 57–60 BUY previously had 18% WR on OLD config (no ADX dead zone, no Tuesday skip).
# Those 9 losses are now blocked by: ADX 25–32 dead zone + Tuesday expiry skip.
# Re-enabling 57–60 for NIFTY restores the RSI band to match BankNifty (both 53–60).
RSI_BUY_LOW_NIFTY  = 54   # NIFTY: raised from 53 — filters out weak setups and boosts BUY net pts
RSI_BUY_HIGH_NIFTY = 60   # NIFTY: re-opened from 57 — old losses now filtered by ADX+Tue fixes
RSI_SELL_LOW  = 25
RSI_SELL_HIGH = 44   # restored — RSI 46 test hurt NIFTY (WR 52%->46%, -296 pts); BNKN unaffected (uses own override)

# BankNifty-specific RSI SELL upper bound
# Analysis (180d, 118 BNKN trades): BNKN SELL RSI 38–44 = 33% WR, −341 pts on 27 trades.
# BNKN SELL RSI 30–38 = 50–53% WR, +3,373 pts combined — the productive zone.
# Lowering to 40 removes the RSI 40–44 weak zone without cutting RSI 30–40 edge.
RSI_SELL_HIGH_BANKNIFTY = 40   # tightened from 44 — BNKN SELL RSI 38–44 = 33% WR, −341 pts

# T29: BankNifty-specific RSI SELL lower bound
# Analysis (180d): BNKN SELL RSI 25–30 = 1W/7L = 12% WR, ~−1,088 pts — oversold bounce zone.
# Raising to 31 blocks entries when BNKN is already oversold (reversal risk, not continuation).
# NIFTY unaffected — continues to use RSI_SELL_LOW = 25.
RSI_SELL_LOW_BANKNIFTY = 31   # T29: raised from 25 — RSI 25–30 SELL = 12% WR, −1,088 pts

# BankNifty-specific RSI BUY lower and upper bounds
# Lower raised 53→57: RSI 54–57 BUY = 0% WR, -788 pts on 4 trades (winners start at RSI 57+)
# Upper (60): validated, no change — RSI 57–60 BUY = 50% WR, +1,897 pts
RSI_BUY_LOW_BANKNIFTY  = 58   # optimized from 57 — RSI 57 BUY = -161 pts eliminated, boosts BUY net pts
RSI_BUY_HIGH_BANKNIFTY = 60   # tighter upper bound — overbought zone starts earlier on BNKN

# ATR — used for target display
ATR_PERIOD     = 14
ATR_MULTIPLIER = 2.0

# ADX — market condition filter
# ADX_MAX lowered from 60 to 40: entries above ADX 40 showed 30–40% WR on both symbols
# (overextended trend — SL hit on first pullback). Saves Nifty +77 pts, BankNifty +126 pts DD.
ADX_PERIOD    = 14
ADX_THRESHOLD = 20   # minimum: market must be trending (shared floor for BUY and SELL)
ADX_MAX       = 40   # lowered from 60 — overextended moves (ADX>40) have poor WR

# ADX dead zone: NIFTY-specific 25–32 (low-moderate trend — false flips)
# 180d forensic (post Tuesday-expiry fix, 60 trades):
#   ADX 25–32: 19 trades, 15.8% WR, −461.3 pts  ← single biggest loss source
#   ADX other: 41 trades, 53.7% WR, +2,124.5 pts
# In ADX 25–32 the trend is weak/transitional — Supertrend fires on noise candles
# that reverse within 1–3 bars, producing mostly fast SL hits (8 of 9 fast hits
# have ADX in this range). Blocking this zone raises net from +1,663 to ~+2,124.
# BANKNIFTY is NOT affected — BNKN has its own characteristic and this was only
# validated on NIFTY data. The existing global dead zone (33–38) is removed for
# NIFTY because the new 25–32 range supersedes and extends it downward.
# The signal_engine already supports per-symbol dead zone via NIFTY_ADX_DEAD_ZONE_*;
# global ADX_DEAD_ZONE_* kept for BANKNIFTY backward-compat at 33–38.
ADX_DEAD_ZONE_LOW  = 33   # global dead zone (BankNifty — do not change)
ADX_DEAD_ZONE_HIGH = 38   # global dead zone (BankNifty — do not change)

# NIFTY-specific ADX dead zone: 25–32 (SELL only — BUY has different ADX profile)
# Evidence: ADX 25–32 = 19 trades, 15.8% WR, −461 pts over 180d (post Tue-expiry fix)
# 8 of 9 fast SL hits (<= 30 min) have ADX in this range — ALL were SELL trades.
# BUY in ADX 25–32 was NOT tested separately (insufficient BUY data under old config).
# Applying the dead zone to BUY also was blocking all potential BUY setups since
# ADX 25–32 is where trends are building — valid BUY territory.
# Set NIFTY_ADX_DEAD_ZONE_SELL_ONLY = True to restrict the dead zone to SELL direction.
NIFTY_ADX_DEAD_ZONE_LOW  = 25   # NIFTY: block SELL entries when ADX in [25, 32)
NIFTY_ADX_DEAD_ZONE_HIGH = 32   # NIFTY: raised from 33 — ADX 32–33 = only 1 trade
NIFTY_ADX_DEAD_ZONE_SELL_ONLY = True   # only applies to SELL — BUY allowed in ADX 25–32

# NIFTY SELL entry start: raised from 09:40 → 10:00
# 180d analysis: NIFTY SELL 09:40–10:00 = 6 fast losers (hold <30 min), −270 pts drained.
# Opening noise causes false Supertrend flips in first 30 min for SELL direction.
NIFTY_SELL_START = "10:00"   # no NEW NIFTY SELL entries before 10:00

# ─── India VIX Filter ────────────────────────────────────────────────────────
#
# Skips ALL entries (BUY + SELL) on days where India VIX is outside the
# productive volatility range.
#
#   VIX > VIX_SKIP_HIGH (e.g. 20): extreme fear / event-day — whipsaw moves,
#     SL hit on both sides regardless of direction. Gaps and reversals dominate.
#
#   VIX < VIX_SKIP_LOW (e.g. 11): extremely low volatility — moves are too
#     small to reach targets; mostly EOD exits near entry with tiny gains/losses.
#
# ⚠ LIMITATION: Angel One SmartAPI does NOT provide India VIX historical candle
#   data via getCandleData — all tokens (99919000 etc.) return 0 rows.
#   VIX is only available as a live quote. Backtesting this filter is not possible
#   with the current data source. The filter code is wired and ready — if VIX
#   historical data becomes available via another source, pass it as vix_by_date
#   to run_backtest(). Keep VIX_FILTER = False until then.
VIX_FILTER     = False   # cannot backtest — Angel One does not expose VIX candle history
VIX_SKIP_HIGH  = 20      # skip entries when daily VIX open >= this
VIX_SKIP_LOW   = 11      # skip entries when daily VIX open <= this
VIX_TOKEN      = "99919000"   # Angel One token for India VIX (live quote only)
VIX_EXCHANGE   = "NSE"

# ─── Opening Range Breakout (ORB) Filter ─────────────────────────────────────
#
# BUY entries are only allowed when close > first15_high (the high of the first
# 15 minutes, 09:15–09:30 IST).  This confirms that price has already broken
# above the opening range — entries during the range are more likely to reverse.
#
# SELL entries are NOT filtered — a breakdown below first15_low is already
# confirmed by Supertrend RED + price < VWAP + price < EMA21.
#
# Set ORB_FILTER = False to disable (old behaviour, no change to entry logic).
# ORB_SYMBOLS controls which instruments the filter applies to.
ORB_FILTER  = True    # enabled — testing against baseline
ORB_SYMBOLS = ["NIFTY", "BANKNIFTY"]

# ─── Session Filter (IST) ────────────────────────────────────────────────────
SESSION_START      = "09:40"   # skip opening 10-min noise (SELL further restricted via NIFTY_SELL_START)
SESSION_END        = "14:30"
FORCE_EXIT         = "15:15"
NO_NEW_ENTRY_AFTER = "13:00"   # lowered from 13:30 — 13:00–13:30 window WR=30% (BNKN) / 45% (Nifty)
                               # BankNifty was net −316 pts in that window; Nifty +29 pts on 11 trades

# NIFTY BUY dead zone: 11:30–12:30 IST
# 90-day analysis: 11:30–12:00 slot had 0 BUY wins in 3 trades, net=−122 pts.
#                  12:00–12:30 slot had 0 BUY wins in 1 trade,  net=−19 pts.
# Cause: lunch-hour low-volume drift — Supertrend flips GREEN on thin buying
#        that reverses immediately when institutional order flow resumes at 12:30+.
# SELL entries in this slot are NOT blocked — only BUY is affected.
NIFTY_BUY_SKIP_START = "11:30"   # no NEW NIFTY BUY entries from 11:30
NIFTY_BUY_SKIP_END   = "12:30"   # ... until 12:30 (exclusive)

# NIFTY SELL dead zone: 11:00–11:30 IST
# 180d forensic: 11:00–11:30 entry slot = 7 trades, 14.3% WR (1W/6L), −261.2 pts NET LOSS
# Cause: mid-morning pause — momentum has decayed from open, lunch sellers not yet active.
# Supertrend RED flips during this slot are predominantly noise reversals.
# Only blocks NIFTY SELL entries; BUY in same window is unaffected.
# Note: NIFTY_BUY_SKIP_START already covers 11:30+ for BUY — this closes the SELL gap.
NIFTY_SELL_SKIP_START = "11:00"  # no NEW NIFTY SELL entries from 11:00
NIFTY_SELL_SKIP_END   = "11:30"  # ... until 11:30 (exclusive)

# BankNifty dead zone: 10:00–11:30 IST (extended from 10:30)
# Original: 10:00–10:30 — 14 trades, WR=28.6%, net=−856 pts.
# Extension reason: 11:00 slot showed 0 BUY wins in 9 trades, net=−968 pts (18:13 run).
#   10:00 slot: 2 trades,  0W/2L, -246 pts
#   10:30 slot: 3 trades,  0W/3L, -525 pts
#   11:00 slot: 9 trades,  1W/8L, -968 pts  ← new — worst single slot in BNKN
#   11:30 slot: 2 trades,  0W/2L, -247 pts
# Combined 10:00–11:30: 16 trades, 1W/15L, -1,986 pts — all dead weight.
BNKN_SKIP_SLOT_START = "10:00"   # no NEW BankNifty entries from 10:00
BNKN_SKIP_SLOT_END   = "11:30"   # extended from 10:30 — 11:00 slot had 0 BUY wins in 9 trades

# ─── Trade Limits ─────────────────────────────────────────────────────────────
MAX_TRADES_PER_SYMBOL = 6

# ─── Weekly Trend Filter (higher-timeframe regime) ───────────────────────────
#
# Only blocks NIFTY BUY entries when the weekly trend is bearish.
# SELL entries are unaffected on both symbols (SELL works in bear markets).
# BNKN is excluded: BNKN BUY showed +2,938 pts at 180d even through the Jan–Mar
# bear period — its gap-up/EOD behaviour is not directionally correlated with weekly trend.
#
# Rule: block NIFTY BUY when weekly EMA_FAST < EMA_SLOW (downtrend on weekly timeframe).
# Data evidence: NIFTY BUY Jan–Mar 2026 = 16.7–33% WR, combined −350 pts.
#   Those months NIFTY weekly fast EMA was below slow EMA throughout.
#   Jul 2026 (fast > slow after recovery): NIFTY BUY WR improves significantly.
#
# Weekly candles are derived by resampling the 5-min data already fetched —
# no extra API call required.
#
# EMA periods: 5/10 (reduced from 10/20).
#   Root cause of original 10/20: with only 196 days (~28 weekly bars) fetched,
#   EMA(20) on weekly candles needs 20 bars to stabilise — it was unreliable and
#   incorrectly blocked ALL BUY entries from end-Mar through Jul 2026 (31 valid
#   setups blocked). EMA(5/10) stabilises within 10 weekly bars and is accurate
#   across the full window. Impact verified: NIFTY SELL = zero change,
#   BANKNIFTY = zero change (not in WEEKLY_TREND_SYMBOLS).
WEEKLY_TREND_FILTER       = True    # False = disabled (old behaviour)
WEEKLY_TREND_SYMBOLS      = ["NIFTY"]   # only blocks NIFTY BUY — SELL and BNKN unaffected
WEEKLY_EMA_FAST           = 5       # reduced from 10 — stable within 10 weekly bars
WEEKLY_EMA_SLOW           = 10      # reduced from 20 — reliable across 196-day fetch window

# ─── Daily Circuit Breaker ───────────────────────────────────────────────────
#
# Stops new entries for the rest of the day after N consecutive full SL-hits.
# Targets the MCL=12 problem: the worst losing streaks are multiple bad entries
# on the same day when the market is in a whipsaw regime.
#
# Rule: if the last N trades today were ALL full SL-hits (exit_reason="SL Hit"
#   AND points <= -SL_CAP_PTS threshold), stop new entries until next day.
#
# Set to 0 to disable. 2 is the recommended value — allows one re-entry after
# a single SL, but stops after two consecutive full caps on the same day.
#
# Evidence: the NIFTY MCL=12 streak ran across multiple days in Feb–Mar 2026.
# A per-day limit of 2 would have cut it to ~4–5 at most, saving ~4–6 losses.
DAILY_CIRCUIT_BREAKER     = 2       # restored from 1 — CB=1 cut too many NIFTY winners (WR 52%->46%, -300pts)
                                    # CB=2 allows one re-entry which occasionally recovers; better net overall
CIRCUIT_BREAKER_THRESHOLD = 0.85    # fraction of SL cap — "full hit" if loss >= this × cap

# ─── Daily Gap Filter (T19) ──────────────────────────────────────────────────
# Skips all new entries on days where the opening gap percentage exceeds this threshold.
# Highly effective on BankNifty (1.0% filter boosts WR to 55.9%, net pts by +298 pts).
# Nifty is kept unfiltered (None) as its trend continuation is not gap-dependent.
GAP_FILTER_PCT = {
    "NIFTY": None,
    "BANKNIFTY": 1.0,
}

# ─── Max Daily SL-hits (T16) ──────────────────────────────────────────────────
# Stops taking entries after N stop-losses on the same day for that symbol.
# Protects against capital blowouts during whipsaw regimes.
MAX_SL_PER_SYMBOL_DAY = {
    "NIFTY": 2,
    "BANKNIFTY": 2,
}

# ─── Expiry Day Filter ────────────────────────────────────────────────────────
# Nifty weekly options expire every TUESDAY (NSE moved expiry from Thursday to
# Tuesday effective Oct 2024). Gamma / pin-risk noise on expiry day creates
# whipsaw entries. 180d forensic: 16 Tue trades, 50% WR, +588.7 pts BUT
# dominated by fast SL hits (5 of 11 fast-SL-hits are on Tuesday) and the
# consecutive-loss streaks both start on a Tuesday — expiry-day noise confirmed.
# BankNifty remains unaffected (do not touch).
SKIP_EXPIRY_DAY = {
    "NIFTY"    : 1,      # 1 = Tuesday (Python weekday: Mon=0, Tue=1) — weekly expiry
    "BANKNIFTY": None,   # do not touch BankNifty
}

# ─── T27: BANKNIFTY Thursday SELL RSI gate ───────────────────────────────────
# Forensic analysis (132 trades, 2025-07 to 2026-07):
#   Thu SELL RSI 36–40: 15 trades, 20% WR, −940 pts   ← dead zone
#   Thu SELL RSI 28–36: 12 trades, 50% WR, +417 pts   ← preserved
#   Same RSI 36–40 on Mon/Fri: 55–66% WR — works fine on other days.
# Set to 36 to activate; None = disabled (no behaviour change).
BNKN_THU_SELL_RSI_MAX = 36     # T27: block Thu SELL when RSI >= 36 (20% WR, −940 pts dead zone)

# ─── T28: BANKNIFTY No SELL re-entry same day after SL hit ───────────────────
# Forensic analysis (132 trades, 2025-07 to 2026-07):
#   2026-02-01: double SELL SL on same day = −300 pts
#   2026-05-15: double SELL SL on same day = −300 pts
# Zero winners removed by this rule. Set True to activate.
BNKN_NO_SELL_REENTRY_AFTER_SL = True    # T28: block BNKN SELL re-entry same day after SL hit

# ─── NIFTY No SELL re-entry same day after SL hit ────────────────────────────
# 180d forensic (post Tue-expiry fix, 60 trades):
#   2026-02-01 (Sun): 2 SELL SL hits same day = −90 pts
#   2026-02-06 (Fri): 2 SELL SL hits same day = −90 pts
# No winners removed by this rule — all double-SL days have 0 SELL wins on 2nd entry.
# Mirrors T28 logic already proven for BankNifty.
NIFTY_NO_SELL_REENTRY_AFTER_SL = True   # block NIFTY SELL re-entry same day after any SELL SL hit

# ─── NIFTY No BUY re-entry same day after BUY SL hit ────────────────────────
# Forensic analysis (9 BUY trades, post all fixes):
#   2026-07-09 (Thu): BUY SL hit 10:35 (−45) → re-entered 11:20 → EOD −81.7 pts
#   Combined double BUY SL day = −126.7 pts; 0 winners on 2nd BUY entry.
# Mirrors NIFTY SELL and BankNifty T28 logic. sl_hit_buy_today flag tracked in backtester.
NIFTY_NO_BUY_REENTRY_AFTER_SL = True    # block NIFTY BUY re-entry same day after any BUY SL hit

# ─── Exit Logic ──────────────────────────────────────────────────────────────
#
#  EXIT PRIORITY ORDER (per candle):
#   1. Freeze SL at candle open — snapshot before any trail update
#   2. SL Hit          — candle low/high crosses sl_frozen; exit at sl_frozen
#   3. Supertrend trail SL — update only when no SL hit this candle
#              BUY : sl = max(sl, st_value)  — trail rises with price
#              SELL: sl = min(sl, st_value)  — trail falls with price
#              This IS the profit protector — exits ONLY when trend REVERSES
#   4. Hard SL cap     — absolute backstop (Nifty: fixed 55 pts; BNKN: 2×ATR)
#   5. EOD force exit  — 15:15 IST (± EOD_SLIPPAGE_PTS)
#   6. Reverse signal  — 2 consecutive opposite candles confirmed
#
#  Three and only three exit conditions:
#    a) SL is hit (trend reversed, price fell/rose to the trailing SL)
#    b) Opposite signal fires (trend flipped — close and reverse)
#    c) 15:15 IST (intraday force close — no overnight positions)
#

# EOD slippage — realistic market-order slippage at 15:15 force exit.
# Applied adversely: BUY exits lower, SELL exits higher.
# Set to 0 to disable (matches old behaviour).
EOD_SLIPPAGE_PTS = {
    "NIFTY"    : 2,
    "BANKNIFTY": 8,
}

# Hard SL cap — absolute backstop when Supertrend trail is too wide
# NIFTY    : fixed 55 pts → testing 45 pts
#            90d analysis: 4 BUY trades hit full -55pt cap = -220 pts wasted
#            RSI 62–65 removal reduces wide-entry trades; tighter cap prevents max blowouts
#            ATR range is 20–45 pts; 45pt cap still above typical ATR, rarely triggered
# BANKNIFTY: hard 150 pts cap — added on top of 2×ATR(14) dynamic floor
#            Analysis (backtest data): 51 trades exceeded 150 pts loss, saving +2,380 pts.
#            Natural ATR-based SL cluster is 125–150 pts; cap at 150 doesn't cut genuine SLs.
#            Worst 5 trades alone (−259 to −368 pts) cost −1,495 pts — all now capped at −150.
# STOCKS   : 2 × ATR(14)   — same dynamic cap logic as BankNifty; each stock's ATR is different
#            (RELIANCE ATR ≈ 8–15 pts, HDFCBANK ≈ 5–12, TCS ≈ 15–30 — fixed cap would be wrong)
SL_CAP_PTS = {
    "NIFTY"    : 45,    # Default Nifty hard cap (used for SELL trades)
    "BANKNIFTY": 150,   # hard cap added — 51 trades > 150 pts loss; saves +2,380 pts vs pure 2×ATR
}
SL_CAP_PTS_NIFTY_BUY = 30 # Optimized asymmetric hard cap for Nifty BUY trades; cuts grinding longs early
ATR_SL_MULT_BANKNIFTY = 2.0   # Default BankNifty SL starts at entry ± ATR×this; capped at SL_CAP_PTS["BANKNIFTY"]
ATR_SL_MULT_BANKNIFTY_BUY = 1.5  # Optimized asymmetric SL multiplier for BUY trades; cuts grinding longs early

# ATR SL multiplier for Nifty 50 stocks (same formula as BankNifty: cap = ATR × mult)
# Starting value 2.0 — run 90-day backtest per stock and tune if needed.
# Stocks with higher beta (ICICIBANK, HCLTECH) may benefit from 2.5×.
ATR_SL_MULT_STOCKS = {
    "RELIANCE"   : 2.0,
    "HDFCBANK"   : 2.0,   # 1.5× tested but WR fell 55%→42% — tight SL stops out winners; keep 2.0×
    "ICICIBANK"  : 2.0,
    "INFY"       : 2.0,
    "TCS"        : 2.0,
    "HCLTECH"    : 2.0,
}

# Hard SL cap in points for individual stocks (optional — only set where ATR overestimates risk)
# BHARTIARTL: 2×ATR regularly reaches 9–13 pts on this ₹1800–2000 stock; the 4 losses >10 pts
#             and 16 losses in 5–10 pts range are the sole MDD driver (180d analysis).
#             Cap at 8 pts: covers the median ATR but clamps outlier drawdowns.
ST_SL_CAP_PTS: dict[str, float] = {
    "BHARTIARTL": 8.0,
}

# ─── Telegram Alerts (optional) ──────────────────────────────────────────────
# Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to enable Telegram notifications.
# Leave them as empty strings "" to disable (desktop-only alerts).
#
# How to get them:
#   1. Message @BotFather on Telegram → /newbot → copy the token
#   2. Message @userinfobot on Telegram → it replies with your chat_id
TELEGRAM_BOT_TOKEN = "8572140416:AAG5K_1O1u_3gejMmob0Rc1dQ3D74Qzep7M"
TELEGRAM_CHAT_ID   = "2116308916"

# ─── Paths ────────────────────────────────────────────────────────────────────
LOG_DIR    = "logs"
ALERT_DIR  = "alerts"
TRADE_LOG  = "logs/trade_log.csv"
SIGNAL_LOG = "logs/signal_log.csv"

# ─── Optional Breakeven Trail (Dormant Switch) ────────────────────────────────
# Set to None (default) to disable early breakeven protection.
# To activate, set to a float value representing ATR multiplier (e.g. 1.2).
# Once the trade goes +1.2× ATR into profit, the stop-loss is automatically
# moved to the entry price to secure a completely "no-loss" trade.
BREAKEVEN_ATR_TRIGGER = None
