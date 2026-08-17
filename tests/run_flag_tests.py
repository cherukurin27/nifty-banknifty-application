"""
tests/run_flag_tests.py
Runs all optimization-flag tests in sequence against a SINGLE live data fetch.
Scores each configuration against pre-defined acceptance criteria (OOS PF, OOS WR,
MDD, Monte Carlo P95 MDD, monthly consistency).

Outputs: a JSON summary (flag-test-results.json) + pass/fail table to stdout.

Usage:
    python tests/run_flag_tests.py              # default: 186d (~130 trades)
    python tests/run_flag_tests.py --days 370   # 365d window — use when total
                                                # trades >= 150 across both symbols

    # Save candle data after fetch so subsequent runs are instant:
    python tests/run_flag_tests.py --days 370 --save-cache

    # Replay from saved candle cache (no API call):
    python tests/run_flag_tests.py --days 370 --use-cache

    # Run only specific tests (extend an existing JSON):
    python tests/run_flag_tests.py --days 370 --use-cache --tests T0 T22 T23 T20b T22_23

When to use 365d:
  The flag tests are statistically meaningful only when each test configuration
  produces enough OOS trades to be judged (≥ 20 OOS trades per symbol).
  At 186d: ~59 NIFTY + 72 BNKN trades → OOS slice = ~18 NIFTY / 22 BNKN (borderline).
  At 365d: expected ~120 NIFTY + 145 BNKN trades → OOS slice = ~36 / 44 (robust).
  Run with --days 370 when the last full-year backtest shows ≥ 150 total trades.

No config.py is modified — each test is run by passing override dicts to the
engine directly, leaving the production config completely untouched.
"""

from __future__ import annotations
import sys, os, json, datetime, argparse, pickle
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import config as _cfg
from engine.backtester import run_backtest, summary_stats
from engine.indicators import add_indicators

_ROOT = os.path.dirname(os.path.dirname(__file__))
_CACHE_PATH = os.path.join(_ROOT, ".candle_cache.pkl")

INSTRUMENTS = _cfg.INSTRUMENTS   # NIFTY + BANKNIFTY

# ─── Acceptance Criteria (pre-defined — judge BEFORE looking at net points) ─────
# A flag is KEPT only if ALL of the following hold vs the BASELINE for that symbol.
CRITERIA = {
    "oos_pf_min"          : 2.00,    # OOS PF must stay >= 2.0
    "oos_wr_drop_max"      : 3.0,    # OOS WR must not drop more than 3 percentage points
    "mdd_slack_pct"        : 0.05,   # MDD may worsen by at most 5% of its absolute baseline value
    "p95_mdd_must_improve" : True,   # Monte Carlo P95 MDD must improve (less negative) or stay same
    "monthly_consistency_must_hold": True,  # profitable months must not fall below baseline
}

# ─── Test configurations ─────────────────────────────────────────────────────────
# Each entry: (test_id, label, overrides_dict)
# overrides_dict keys must match config attributes.
TESTS = [
    ("T0",  "Baseline (no flags)",              {}),
    ("T1",  "Stress EOD slippage",              {"_stress_slippage": True}),
    ("T2",  "NIFTY_BUY_DISABLED = True",        {"NIFTY_BUY_DISABLED": True}),
    ("T3a", "TIME_STOP_MINUTES = 60",           {"TIME_STOP_MINUTES": 60}),
    ("T3b", "TIME_STOP_MINUTES = 90",           {"TIME_STOP_MINUTES": 90}),
    ("T4",  "DAILY_REGIME_FILTER = True",       {"DAILY_REGIME_FILTER": True}),
    ("T5",  "ADX_THRESHOLD = 23",               {"ADX_THRESHOLD": 23}),
    ("T6",  "ADX_THRESHOLD_BNKN_BUY = 25",      {"ADX_THRESHOLD_BNKN_BUY": 25}),
    ("T7",  "ADX_RISING_REQUIRED = True",       {"ADX_RISING_REQUIRED": True}),
    # ── New candidates from deep trade analysis (2026-07-25) ──────────────────
    # T8: Block NIFTY SELL when ADX in 25–30 (12 trades, 16.7% WR, -346 pts)
    ("T8",  "NIFTY SELL ADX 25-30 dead zone",  {"NIFTY_SELL_ADX_DZ_LOW": 25,
                                                 "NIFTY_SELL_ADX_DZ_HIGH": 30}),
    # T9: Block BNKN BUY when ADX in 25–30 (7 trades, 28.6% WR, -598 pts)
    ("T9",  "BNKN BUY ADX 25-30 dead zone",   {"BNKN_BUY_ADX_DZ_LOW": 25,
                                                 "BNKN_BUY_ADX_DZ_HIGH": 30}),
    # T10: Raise BNKN SELL RSI lower bound 25→30 (7 trades, 14.3% WR, -332 pts)
    ("T10", "BNKN SELL RSI floor 25->30",       {"RSI_SELL_LOW_BANKNIFTY": 30}),
    # ── Candidates from 365d trade analysis (2026-07-25) ─────────────────────
    # T11: BNKN monthly expiry skip — last Tuesday of each month
    #      365d data: Thu was wrong proxy. True expiry = last Tue (NSE 2024 rule).
    #      Real expiry-day edge: ~13 last-Tuesdays in 365d — to be measured by test.
    ("T11", "BNKN monthly expiry skip (last Tue)", {"BNKN_MONTHLY_EXPIRY_SKIP": True}),
    # T12: NIFTY + BNKN SELL block ADX 30–35
    #      365d data: NIFTY SELL 28t/28.6%WR/-81pts; BNKN SELL 14t/21.4%WR/-387pts
    #      Cross-symbol confirmation — same dead zone on both, combined -468 pts.
    ("T12a", "NIFTY SELL ADX 30-35 dead zone",  {"NIFTY_SELL_ADX_DZ2_LOW": 30,
                                                   "NIFTY_SELL_ADX_DZ2_HIGH": 35}),
    ("T12b", "BNKN SELL ADX 30-35 dead zone",   {"BNKN_SELL_ADX_DZ_LOW": 30,
                                                  "BNKN_SELL_ADX_DZ_HIGH": 35}),
    # ── New candidates from 365d exit-time analysis (2026-07-25) ────────────
    # T14: Push BNKN SELL session start from 09:40 → 09:55
    #   365d data: BNKN 10:00 exit slot = 6 trades, 0W/6L, -845 pts.
    #   All entered 09:40-09:54 -- first 15-min opening whipsaw (same logic as NIFTY_SELL_START).
    #   Evidence from trades: 2025-07-28 09:40 ADX=25.3 -150, 2025-08-01 09:50 ADX=25.4 -150,
    #                         2025-08-07 09:40 ADX=26.9 -325 pts.
    ("T14", "BNKN SELL start 09:40->09:55",       {"BNKN_SELL_START": "09:55"}),
    # T15: Raise BNKN SELL ADX floor from 20 to 25
    #   365d data: BNKN SELL at ADX 20-25 = weak-momentum dead zone.
    #   Mirrors T9 logic (BNKN BUY blocked at ADX 25-30): low ADX = undirected market,
    #   SELL entries don't follow through -- price reverses after initial drop.
    #   2025-08-04: ADX=23.0, SL hit 2h 55min later, -148 pts.
    ("T15", "BNKN SELL ADX floor 20->25",          {"BNKN_SELL_ADX_MIN": 25}),
    # T14+T15 combined: test both together -- the two fixes may be complementary
    ("T14_15", "BNKN SELL start+ADX floor combo",  {"BNKN_SELL_START": "09:55",
                                                     "BNKN_SELL_ADX_MIN": 25}),
    # ── New candidates from cluster / ATR / gap / midday analysis (2026-07) ─────
    # T16: After N total SL-hits on the same symbol per day, stop new entries.
    #   Targets the MCL cluster problem: Jan–Mar 2026 chains of 3+ SL days.
    #   Circuit breaker (existing) only counts CONSECUTIVE full-cap hits; T16 counts
    #   ANY SL exit regardless of size, making it a harder daily stop.
    ("T16",    "Max 2 SL-hits per symbol per day",   {"MAX_SL_PER_SYMBOL_DAY": 2}),
    # T17: ATR expansion — only enter when ATR(14) > SMA(ATR, 20).
    #   Blocks low-range drift entries where ST flips on thin candles that reverse.
    ("T17",    "ATR expansion filter",               {"ATR_EXPANSION_FILTER": True}),
    # T18: ST flip delay — skip entry on the exact candle where ST flipped.
    #   NIFTY already requires 4 consecutive candles (ST_CONFIRM_CANDLES_NIFTY=4),
    #   so this mainly tests the effect on BANKNIFTY (currently confirm=2).
    ("T18",    "ST flip delay (skip fresh flip)",    {"ST_FLIP_DELAY": True}),
    # T19: Gap day filter — skip all entries on |gap%| > 0.8%.
    #   Large-gap days are mean-reversion days; trend-following systems typically fail.
    ("T19",    "Gap day filter |gap|>0.8%",          {"GAP_FILTER_PCT": 0.8}),
    ("T19b",   "Gap day filter |gap|>1.0%",          {"GAP_FILTER_PCT": 1.0}),
    # T20: BNKN SELL midday dead zone 11:45–13:00.
    #   Exit time analysis: BNKN SELL losers cluster in 12:00–13:30 exit slots,
    #   implying entries in 11:45–13:00 walk into the midday consolidation window.
    ("T20",    "BNKN SELL midday dead zone 11:45-13:00",
                                                     {"BNKN_SELL_MIDDAY_START": "11:45",
                                                      "BNKN_SELL_MIDDAY_END":   "13:00"}),
    # T21: ADX rising slope — only enter when ADX(t) > ADX(t-3).
    #   Many ADX 25–35 losses occur when ADX peaked 3–5 candles earlier.
    #   Rising ADX = trend is still gaining strength; flat/falling ADX = trend exhausting.
    ("T21",    "ADX rising filter ADX(t)>ADX(t-3)",  {"ADX_RISING_REQUIRED": True}),
    # Combo tests — check whether T16+T21 together outperform each alone
    ("T16_21", "Max SL/day + ADX rising combo",      {"MAX_SL_PER_SYMBOL_DAY": 2,
                                                       "ADX_RISING_REQUIRED": True}),
    ("T17_21", "ATR expansion + ADX rising combo",   {"ATR_EXPANSION_FILTER": True,
                                                       "ADX_RISING_REQUIRED": True}),
    # ── New candidates from MAE/MFE + exit-time analysis (2026-07-26) ────────
    # T22: Profit-efficiency exit at 14:30 if P&L < 0.25 × avg_loss.
    #   MAE/MFE analysis: 8 NIFTY + 13 BNKN EOD trades spent the whole day below
    #   threshold and finished negative anyway. Exit at 14:30 saves +120 / +937 pts.
    ("T22",    "Profit-efficiency exit 0.25R at 14:30",
                                                      {"PROFIT_EFFICIENCY_EXIT_R":    0.25,
                                                       "PROFIT_EFFICIENCY_EXIT_TIME": "14:30"}),
    # T23: Block NIFTY SELL entries 10:30–11:30.
    #   365d: 31 NIFTY SELL entries in 10:30–11:30, avg +4.7 pts (7.4× below hourly avg).
    #   Post-open drift zone — opening volatility gone, institutional flow not resumed.
    ("T23",    "NIFTY SELL dead zone 10:30-11:30",    {"NIFTY_SELL_SKIP_START": "10:30",
                                                        "NIFTY_SELL_SKIP_END":   "11:30"}),
    # T20b: Narrow BNKN SELL midday block from 11:45–13:00 → 12:45–13:00.
    #   Fine breakdown shows 11:45–12:45 is PROFITABLE (avg +36 to +82 pts, 44–47% WR).
    #   True dead zone is only 12:45–13:00 (28.6% WR). T20 is currently over-blocking.
    ("T20b",   "BNKN SELL midday block 12:45-13:00 (narrow)",
                                                      {"BNKN_SELL_MIDDAY_START": "12:45",
                                                       "BNKN_SELL_MIDDAY_END":   "13:00"}),
    # T22+T23 combo: both improve entry quality AND exit efficiency
    ("T22_23", "PE exit + NIFTY SELL dead zone combo",
                                                      {"PROFIT_EFFICIENCY_EXIT_R":    0.25,
                                                       "PROFIT_EFFICIENCY_EXIT_TIME": "14:30",
                                                       "NIFTY_SELL_SKIP_START": "10:30",
                                                       "NIFTY_SELL_SKIP_END":   "11:30"}),
    # ── Priority 2: T22 with tighter 0.15R threshold ─────────────────────────
    # T22 standalone failed NIFTY OOS WR (dropped 5.7 pts vs 3pt limit) because
    # 0.25R threshold was converting EOD winners into breakeven exits.
    # 0.15R = 15% of avg_loss — much tighter, only catches deeply negative EOD
    # trades while sparing small winners.  Tests if NIFTY OOS WR criterion passes
    # standalone without needing T23 as a companion.
    ("T22_0.15R", "Profit-efficiency exit 0.15R at 14:30 (tighter threshold)",
                                                       {"PROFIT_EFFICIENCY_EXIT_R":    0.15,
                                                        "PROFIT_EFFICIENCY_EXIT_TIME": "14:30"}),
    # ── Priority 3: VWAP entry gate ──────────────────────────────────────────
    # T24: Strengthen the existing VWAP filter (currently soft — price must be
    # on the correct side but the condition is already part of the 5-filter stack).
    # This tests a stricter gate: BUY only when price is > VWAP AND the distance
    # from VWAP is >= a minimum threshold (avoids "just crossed" noise entries).
    # VWAP_GATE_FILTER = True enables the minimum-distance gate.
    # VWAP_GATE_MIN_PCT = 0.05 = 0.05% minimum distance from VWAP to enter.
    ("T24",    "VWAP gate min-distance 0.05% filter",
                                                       {"VWAP_GATE_FILTER": True,
                                                        "VWAP_GATE_MIN_PCT": 0.05}),
    # ── Priority 4: RSI SELL no-trade band surgery ────────────────────────────
    # T25: Current SELL RSI range is 25–44 (NIFTY), 30–40 (BNKN).
    # Hypothesis: within SELL RSI 30–44, there is a consistent loser sub-band
    # that drains points without cutting the 30–36 high-conviction zone.
    # Test: block SELL entries when RSI is in 38–44 on NIFTY (the upper tail
    # of the SELL band that overlaps with "market still slightly bullish").
    # Evidence from 365d data: BNKN RSI 38–44 already removed (RSI_SELL_HIGH_BANKNIFTY=40).
    # This applies the same surgery to NIFTY.
    ("T25",    "NIFTY SELL RSI upper bound 44->38 (remove RSI 38-44)",
                                                       {"RSI_SELL_HIGH": 38}),
    # ── Priority 5: MAE-based SL tightening ──────────────────────────────────
    # T26: If 90%+ of SL hits were already fully committed (adverse excursion
    # >= 80% of the SL distance) within the first 2 candles of entry, a tighter
    # initial SL would save most of those losses without hitting winners early.
    # Test: reduce NIFTY SL cap from 45 → 35 pts; BNKN from 150 → 120 pts.
    # This tests whether the hard-cap backstop can be tightened without
    # cutting genuine winners that need room to develop.
    ("T26",    "Tighter SL caps NIFTY 45->35 BNKN 150->120",
                                                       {"SL_CAP_PTS": {"NIFTY": 35, "BANKNIFTY": 120}}),
]


# ─── Helpers ─────────────────────────────────────────────────────────────────────

def _apply_overrides(overrides: dict):
    """Temporarily patch config module attributes. Returns a restore dict."""
    restore = {}
    for k, v in overrides.items():
        if k.startswith("_"):
            continue  # private flags (e.g. _stress_slippage) — not config attrs
        if hasattr(_cfg, k):
            restore[k] = getattr(_cfg, k)
        setattr(_cfg, k, v)
    return restore


def _restore_config(restore: dict):
    for k, v in restore.items():
        setattr(_cfg, k, v)


def _oos_stats(trades_full, is_pct: float = 0.70):
    if trades_full.empty:
        return {}, {}
    import pandas as pd
    sorted_t = trades_full.sort_values("date").reset_index(drop=True)
    split    = int(len(sorted_t) * is_pct)
    is_t     = sorted_t.iloc[:split]
    oos_t    = sorted_t.iloc[split:]
    return summary_stats(is_t), summary_stats(oos_t)


def _monte_carlo(trades_full, n_sims: int = 1000, seed: int = 42):
    import numpy as np
    pts = trades_full["points"].values.astype(float)
    if len(pts) < 5:
        return {}
    rng = np.random.default_rng(seed)
    mdds = []
    for _ in range(n_sims):
        shuffled = rng.permutation(pts)
        cum  = shuffled.cumsum()
        peak = np.maximum.accumulate(cum)
        mdd  = float((cum - peak).min())
        mdds.append(mdd)
    mdds.sort()
    return {
        "mdd_p5"  : round(mdds[int(n_sims * 0.05)], 1),
        "mdd_p50" : round(mdds[int(n_sims * 0.50)], 1),
        "mdd_p95" : round(mdds[int(n_sims * 0.95)], 1),
    }


def _monthly_consistency(trades_full):
    import pandas as pd
    trades_full = trades_full.copy()
    trades_full["month"] = trades_full["date"].astype(str).str[:7]
    profitable = 0
    total = 0
    for month, grp in trades_full.groupby("month"):
        total += 1
        if grp["points"].sum() > 0:
            profitable += 1
    return profitable, total


def _stats_window(trades_full, days: int):
    """Return trades within the last `days` calendar days of the dataset."""
    max_date = trades_full["date"].max()
    cutoff   = (datetime.date.fromisoformat(max_date)
                - datetime.timedelta(days=days)).isoformat()
    return trades_full[trades_full["date"] >= cutoff]


def _run_one_test(test_id, label, overrides, dfs, analysis_days: int):
    """Run one test configuration. dfs = {sym: dataframe}."""
    stress = overrides.get("_stress_slippage", False)
    # For stress test: temporarily swap EOD_SLIPPAGE_PTS with the stress values
    if stress:
        overrides = dict(overrides)
        overrides["EOD_SLIPPAGE_PTS"] = getattr(_cfg, "EOD_SLIPPAGE_STRESS_PTS",
                                                 {"NIFTY": 6, "BANKNIFTY": 20})
    restore = _apply_overrides(overrides)

    # All config reads inside the engine happen at call time via `config.X` —
    # no module-level constants cache anything from config, so no reload needed.
    # Removing the reload cuts ~3s × 27 tests = ~80s off the total runtime.
    from engine.backtester import run_backtest as _run_backtest

    results = {}
    for sym, df in dfs.items():
        trades_full, _ = _run_backtest(df, sym)
        if trades_full.empty:
            results[sym] = None
            continue

        trades_full["date"] = trades_full["date"].astype(str)
        t_win = _stats_window(trades_full, analysis_days)

        s180    = summary_stats(t_win)
        is_s, oos_s = _oos_stats(t_win)
        mc      = _monte_carlo(t_win)
        prof_m, tot_m = _monthly_consistency(t_win)

        # BUY/SELL split
        by_dir = {}
        for d in ["BUY", "SELL"]:
            sub = t_win[t_win["direction"] == d]
            if not sub.empty:
                by_dir[d] = {
                    "trades": len(sub),
                    "wr"    : round(float((sub["result"] == "WIN").sum()) / len(sub) * 100, 1),
                    "net"   : round(float(sub["points"].sum()), 1),
                }

        # EOD vs SL split
        eod_t = t_win[t_win["exit_reason"] == "EOD Exit"]
        sl_t  = t_win[t_win["exit_reason"] == "SL Hit"]
        ts_t  = t_win[t_win["exit_reason"] == "Time Stop"]
        pe_t  = t_win[t_win["exit_reason"] == "Profit Efficiency Exit"]

        results[sym] = {
            "trades"      : s180.get("total_trades", 0),
            "wr"          : s180.get("win_rate_pct", 0),
            "net_pts"     : s180.get("total_points", 0),
            "pf"          : s180.get("profit_factor", 0),
            "rr"          : s180.get("risk_reward", 0),
            "mdd"         : s180.get("max_drawdown", 0),
            "mcl"         : s180.get("max_consec_loss", 0),
            "expectancy"  : s180.get("expectancy", 0),
            "ulcer"       : s180.get("ulcer_index", 0),
            "recovery_f"  : s180.get("recovery_factor", 0),
            "avg_win"     : s180.get("avg_win_pts", 0),
            "avg_loss"    : s180.get("avg_loss_pts", 0),
            "oos_wr"      : oos_s.get("win_rate_pct", 0),
            "oos_pf"      : oos_s.get("profit_factor", 0),
            "oos_net"     : oos_s.get("total_points", 0),
            "oos_trades"  : oos_s.get("total_trades", 0),
            "mc_p95"      : mc.get("mdd_p95", 0),
            "mc_p50"      : mc.get("mdd_p50", 0),
            "mc_p5"       : mc.get("mdd_p5", 0),
            "prof_months" : prof_m,
            "tot_months"  : tot_m,
            "by_dir"      : by_dir,
            "eod_exits"   : len(eod_t),
            "eod_pts"     : round(float(eod_t["points"].sum()), 1),
            "sl_exits"    : len(sl_t),
            "sl_pts"      : round(float(sl_t["points"].sum()), 1),
            "ts_exits"    : len(ts_t),
            "ts_pts"      : round(float(ts_t["points"].sum()), 1) if len(ts_t) > 0 else 0.0,
            "pe_exits"    : len(pe_t),
            "pe_pts"      : round(float(pe_t["points"].sum()), 1) if len(pe_t) > 0 else 0.0,
            "avg_loss_180": s180.get("avg_loss_pts", 0),
        }

    _restore_config(restore)
    return results


def _score(sym_result, baseline_sym):
    """
    Score a single symbol result against the baseline.
    Returns list of (criterion_name, passed, detail_str).
    """
    if sym_result is None or baseline_sym is None:
        return [("DATA", False, "No trade data")]

    checks = []

    # 1. OOS PF >= 2.0
    oos_pf = sym_result["oos_pf"]
    pf_inf = oos_pf == float("inf")
    pf_ok  = pf_inf or oos_pf >= CRITERIA["oos_pf_min"]
    checks.append(("OOS PF >= 2.0",
                   pf_ok,
                   f"OOS PF = {'∞' if pf_inf else f'{oos_pf:.2f}'} (baseline {baseline_sym['oos_pf']:.2f})"))

    # 2. OOS WR drop <= 3 pts
    oos_wr_drop = baseline_sym["oos_wr"] - sym_result["oos_wr"]
    wr_ok = oos_wr_drop <= CRITERIA["oos_wr_drop_max"]
    checks.append(("OOS WR drop <= 3pts",
                   wr_ok,
                   f"OOS WR {sym_result['oos_wr']:.1f}% (was {baseline_sym['oos_wr']:.1f}%, drop {oos_wr_drop:+.1f}pts)"))

    # 3. MDD: must not worsen by more than 5% of baseline absolute MDD
    base_mdd_abs = abs(baseline_sym["mdd"])
    new_mdd_abs  = abs(sym_result["mdd"])
    mdd_slack    = base_mdd_abs * CRITERIA["mdd_slack_pct"]
    mdd_ok       = new_mdd_abs <= base_mdd_abs + mdd_slack
    checks.append(("MDD no worse than +5%",
                   mdd_ok,
                   f"MDD {sym_result['mdd']:.1f} (was {baseline_sym['mdd']:.1f}, slack ±{mdd_slack:.0f})"))

    # 4. MC P95 MDD: must improve or stay same (less negative = better)
    p95_ok = sym_result["mc_p95"] >= baseline_sym["mc_p95"]
    checks.append(("MC P95 MDD improves",
                   p95_ok,
                   f"P95 MDD {sym_result['mc_p95']:.0f} (was {baseline_sym['mc_p95']:.0f})"))

    # 5. Monthly consistency must not fall below baseline
    base_cons = baseline_sym["prof_months"]
    new_cons  = sym_result["prof_months"]
    cons_ok   = new_cons >= base_cons
    checks.append(("Monthly consistency holds",
                   cons_ok,
                   f"{new_cons}/{sym_result['tot_months']} profitable months (was {base_cons}/{baseline_sym['tot_months']})"))

    return checks


# ─── Candle cache helpers ─────────────────────────────────────────────────────

def _save_candle_cache(dfs: dict, days_back: int):
    payload = {"days_back": days_back, "dfs": dfs}
    with open(_CACHE_PATH, "wb") as f:
        pickle.dump(payload, f)
    print(f"  Candle cache saved -> {_CACHE_PATH}")


def _load_candle_cache(days_back: int) -> dict | None:
    if not os.path.exists(_CACHE_PATH):
        return None
    try:
        with open(_CACHE_PATH, "rb") as f:
            payload = pickle.load(f)
        if payload.get("days_back") != days_back:
            print(f"  Cache days_back mismatch ({payload.get('days_back')} vs {days_back}) — ignoring cache")
            return None
        return payload["dfs"]
    except Exception as e:
        print(f"  Cache load error: {e} — will fetch live")
        return None


# ─── Main ────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Flag Test Runner — Nifty/BankNifty")
    parser.add_argument(
        "--days", type=int, default=186,
        help=(
            "Calendar days of data to fetch and analyse (default: 186). "
            "Use 370 when total trades across both symbols reach 150+. "
            "The analysis window equals min(--days, days_fetched). "
            "Extra days above the analysis window provide indicator warm-up only."
        )
    )
    parser.add_argument(
        "--use-cache", action="store_true",
        help="Load candle data from .candle_cache.pkl instead of hitting the API."
    )
    parser.add_argument(
        "--save-cache", action="store_true",
        help="Save fetched candle data to .candle_cache.pkl for future --use-cache runs."
    )
    parser.add_argument(
        "--tests", nargs="+", metavar="TEST_ID",
        help=(
            "Run only these test IDs (e.g. --tests T0 T22 T23 T20b). "
            "When provided alongside an existing flag-test-results.json, "
            "the new results are MERGED into the existing file so prior "
            "tests are not overwritten.  T0 (baseline) is always run."
        )
    )
    args = parser.parse_args()

    # Fetch a few extra days beyond the analysis window for indicator warm-up
    WARMUP_EXTRA = 10
    days_back     = args.days + WARMUP_EXTRA
    analysis_days = args.days    # the window used for scoring

    # ── Determine which tests to run ─────────────────────────────────────────
    if args.tests:
        requested = set(args.tests)
        requested.add("T0")    # baseline always needed for scoring
        active_tests = [(tid, lbl, ov) for tid, lbl, ov in TESTS if tid in requested]
        extend_mode  = True    # merge into existing JSON rather than overwrite
    else:
        active_tests = TESTS
        extend_mode  = False

    print("=" * 70)
    print("  Flag Test Runner — Nifty / BankNifty Optimization")
    print(f"  {len(active_tests)} configurations x {len(INSTRUMENTS)} symbols"
          + (" [EXTEND mode]" if extend_mode else ""))
    print(f"  Fetch window : {days_back}d  |  Analysis window : {analysis_days}d")
    if analysis_days >= 365:
        print("  [365d mode] Expect ~120 NIFTY + ~145 BNKN trades — robust OOS slice")
    else:
        print("  [186d mode] Expect ~59 NIFTY + ~72 BNKN trades — borderline OOS slice")
    print("=" * 70)

    # ── Candle data: cache or live ────────────────────────────────────────────
    dfs = None
    if args.use_cache:
        dfs = _load_candle_cache(days_back)
        if dfs:
            for sym, df in dfs.items():
                print(f"  [CACHE] {sym}: {len(df)} candles")
        else:
            print("  No valid cache found — falling back to live fetch")

    if dfs is None:
        from feed.angel_auth import get_session
        from feed.data_feed import fetch_candles
        api, _, _ = get_session()
        print("  Login OK")
        dfs = {}
        for sym, cfg_inst in INSTRUMENTS.items():
            print(f"  Fetching {days_back}d candles for {sym} ...", end=" ", flush=True)
            df = fetch_candles(api, cfg_inst["token"], cfg_inst["exchange"], days_back=days_back)
            print(f"{len(df)} candles")
            dfs[sym] = df
        if args.save_cache:
            _save_candle_cache(dfs, days_back)

    print()

    all_results = {}
    for test_id, label, overrides in active_tests:
        print(f"  [{test_id}] {label} ...", end=" ", flush=True)
        results = _run_one_test(test_id, label, overrides, dfs, analysis_days)
        all_results[test_id] = {"label": label, "overrides": overrides, "results": results}
        for sym, r in results.items():
            if r:
                print(f"  {sym}: {r['trades']}t WR{r['wr']}% Net{r['net_pts']:+.0f} OOS-PF{r['oos_pf']:.2f}",
                      end="")
        print()

    # ── Score all tests against baseline (T0) ───────────────────────────────
    print("\n" + "=" * 70)
    print("  SCORING vs BASELINE (T0)")
    print("=" * 70)

    baseline = all_results["T0"]["results"]
    scored = {}

    for test_id, label, _ in active_tests:
        if test_id == "T0":
            continue
        res    = all_results[test_id]["results"]
        scored[test_id] = {"label": label, "symbols": {}}

        for sym in INSTRUMENTS:
            checks = _score(res.get(sym), baseline.get(sym))
            all_pass = all(c[1] for c in checks)
            scored[test_id]["symbols"][sym] = {
                "all_pass": all_pass,
                "checks"  : [(c[0], c[1], c[2]) for c in checks],
                "result"  : res.get(sym, {}),
            }

        # Overall verdict: must pass for ALL symbols
        overall = all(
            scored[test_id]["symbols"][sym]["all_pass"]
            for sym in INSTRUMENTS
        )
        scored[test_id]["verdict"] = "KEEP" if overall else "REJECT"

        verdict_str = "KEEP" if overall else "REJECT"
        print(f"\n  [{test_id}] {label} => {verdict_str}")
        for sym in INSTRUMENTS:
            sym_data = scored[test_id]["symbols"][sym]
            for cname, cpass, cdetail in sym_data["checks"]:
                mark = "PASS" if cpass else "FAIL"
                print(f"      [{mark}] {cname}: {cdetail}")

    # ── Save / merge JSON ─────────────────────────────────────────────────────
    out_path = os.path.join(_ROOT, "flag-test-results.json")

    if extend_mode and os.path.exists(out_path):
        # Load existing results and merge new tests in
        with open(out_path, "r", encoding="utf-8") as f:
            existing = json.load(f)
        existing_tests   = existing.get("tests",   {})
        existing_scoring = existing.get("scoring", {})
        # Overwrite only the tests we actually ran (T0 baseline is updated too)
        existing_tests.update(all_results)
        existing_scoring.update(scored)
        # Re-write baseline from the freshly-run T0
        existing["baseline"] = {sym: baseline[sym] for sym in INSTRUMENTS if baseline.get(sym)}
        existing["tests"]    = existing_tests
        existing["scoring"]  = existing_scoring
        existing["generated"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        out = existing
        print(f"\n  Merged {len(active_tests)-1} new test(s) into existing {out_path}")
    else:
        out = {
            "generated"     : datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "analysis_days" : analysis_days,
            "criteria"      : CRITERIA,
            "baseline"      : {sym: baseline[sym] for sym in INSTRUMENTS if baseline.get(sym)},
            "tests"         : all_results,
            "scoring"       : scored,
        }

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, default=str)
    print(f"  Results saved -> {out_path}")
    print("  Run python tests/build_flag_report.py to generate the HTML report.\n")


if __name__ == "__main__":
    main()
