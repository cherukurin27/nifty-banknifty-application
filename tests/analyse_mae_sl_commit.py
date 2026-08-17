"""
tests/analyse_mae_sl_commit.py
==============================
MAE/MFE early-commit analysis — Priority 5 experiment.

Hypothesis: 100% of SL hits are full-SL.  Check if 90% of those hits were
already "committed" (adverse excursion >= 80% of the SL distance) within the
first T+2 candles after entry.  If yes, a tighter initial SL would save most
of those losses without hurting winners.

What this script does:
  1. Runs the full backtest (from cache if --use-cache, else live fetch).
  2. Replays each SL-hit trade candle-by-candle to measure:
       - MAE at T+1 (1 candle after entry)
       - MAE at T+2 (2 candles after entry)
       - MAE at T+3 (3 candles after entry)
       - Final MAE at close (from the trade record)
       - SL distance = |entry - sl_at_entry|
       - "commit ratio" = MAE_Tk / SL_distance
  3. Reports the distribution of early-commit ratios across all SL-hit trades.
  4. Shows the "breakeven SL" — the tightest SL that would still have allowed
     the winning trades to survive, per symbol.

Usage:
    python tests/analyse_mae_sl_commit.py                    # 370d, live fetch
    python tests/analyse_mae_sl_commit.py --use-cache        # replay from cache
    python tests/analyse_mae_sl_commit.py --days 186         # shorter window

Output:
    Console: commitment table, tightest-safe-SL suggestion
    HTML:    mae-mfe-sl-commit-analysis.html  (in workspace root)
"""

from __future__ import annotations
import sys, os, argparse, pickle, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import numpy as np
import pandas as pd

import config
from engine.backtester import run_backtest
from engine.indicators import add_indicators
from engine.signal_engine import SIGNAL_BUY, SIGNAL_SELL

_ROOT       = os.path.dirname(os.path.dirname(__file__))
_CACHE_PATH = os.path.join(_ROOT, ".candle_cache.pkl")


# ─── candle cache helpers ─────────────────────────────────────────────────────

def _load_cache(days_back: int) -> dict | None:
    if not os.path.exists(_CACHE_PATH):
        return None
    try:
        with open(_CACHE_PATH, "rb") as f:
            payload = pickle.load(f)
        if payload.get("days_back") != days_back:
            print(f"  Cache days_back mismatch ({payload.get('days_back')} vs {days_back})")
            return None
        return payload["dfs"]
    except Exception as e:
        print(f"  Cache load error: {e}")
        return None


# ─── per-trade early-commit replay ───────────────────────────────────────────

def _replay_early_commit(trade: pd.Series, df_ind: pd.DataFrame) -> dict | None:
    """
    Given one SL-hit trade, replay against the indicator dataframe to measure
    MAE at T+1, T+2, T+3 (candle indices after entry candle).

    Returns a dict with commit ratios, or None if data is insufficient.
    """
    entry_dt  = pd.to_datetime(trade["entry_time"])
    direction = trade["direction"]
    entry_px  = float(trade["entry_price"])
    sl_dist   = abs(entry_px - float(trade["sl"]))
    if sl_dist <= 0:
        return None

    # Find entry candle index in df_ind
    dt_series = pd.to_datetime(df_ind["datetime"])
    # Use timezone-stripped comparison
    if dt_series.dt.tz is not None:
        dt_series_naive = dt_series.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    else:
        dt_series_naive = dt_series

    if entry_dt.tzinfo is not None:
        entry_dt = entry_dt.tz_convert("Asia/Kolkata").tz_localize(None)

    # Find nearest candle at or after entry time
    idx_arr = np.searchsorted(dt_series_naive.values, np.datetime64(entry_dt), side="left")
    if idx_arr >= len(df_ind):
        return None

    mae_at = {}
    for k in range(1, 4):   # T+1, T+2, T+3
        ci = idx_arr + k
        if ci >= len(df_ind):
            break
        row_k = df_ind.iloc[ci]
        if direction == SIGNAL_BUY:
            adverse = max(0.0, entry_px - float(row_k["low"]))
        else:
            adverse = max(0.0, float(row_k["high"]) - entry_px)
        # cumulative MAE up to candle k: take max so far (adverse excursion grows)
        prev = mae_at.get(k - 1, 0.0)
        mae_at[k] = max(prev, adverse)

    final_mae = float(trade.get("mae", 0.0))

    result = {
        "symbol"    : trade["symbol"],
        "direction" : direction,
        "entry_date": str(trade["date"]),
        "sl_dist"   : round(sl_dist, 2),
        "final_mae" : round(final_mae, 2),
    }
    for k in range(1, 4):
        if k in mae_at:
            ratio = round(mae_at[k] / sl_dist * 100, 1)
            result[f"mae_t{k}"]       = round(mae_at[k], 2)
            result[f"commit_pct_t{k}"] = ratio

    return result


# ─── analysis per symbol ──────────────────────────────────────────────────────

def _analyse(sym: str, trades: pd.DataFrame, df_ind: pd.DataFrame) -> dict:
    sl_hits = trades[trades["exit_reason"] == "SL Hit"].reset_index(drop=True)
    if sl_hits.empty:
        print(f"  {sym}: no SL-hit trades found")
        return {}

    print(f"\n  {sym}: {len(sl_hits)} SL-hit trades — replaying early commit...")

    records = []
    for _, row in sl_hits.iterrows():
        rec = _replay_early_commit(row, df_ind)
        if rec:
            records.append(rec)

    if not records:
        print(f"  {sym}: could not replay any trades (index mismatch)")
        return {}

    df_rec = pd.DataFrame(records)

    print(f"\n  {sym} — MAE early-commit distribution ({len(df_rec)} SL-hit trades)")
    print(f"  {'Threshold':>10}  {'T+1 ≥ thr':>10}  {'T+2 ≥ thr':>10}  {'T+3 ≥ thr':>10}")
    print("  " + "-" * 48)

    thresholds = [60, 70, 80, 90, 95]
    commit_table = {}
    for thr in thresholds:
        row_stats = {}
        for k in range(1, 4):
            col = f"commit_pct_t{k}"
            if col in df_rec.columns:
                pct = round((df_rec[col] >= thr).mean() * 100, 1)
                row_stats[f"t{k}"] = pct
        commit_table[thr] = row_stats
        t1 = row_stats.get("t1", 0)
        t2 = row_stats.get("t2", 0)
        t3 = row_stats.get("t3", 0)
        print(f"  {thr:>9}%  {t1:>9.1f}%  {t2:>9.1f}%  {t3:>9.1f}%")

    # Find the SL distance that would have cut 90% of final-MAE losses
    # (i.e. 90th percentile of final_mae distribution)
    pct90_mae = round(float(np.percentile(df_rec["final_mae"], 90)), 1)
    pct50_mae = round(float(np.percentile(df_rec["final_mae"], 50)), 1)
    pct10_mae = round(float(np.percentile(df_rec["final_mae"], 10)), 1)
    avg_sl    = round(float(df_rec["sl_dist"].mean()), 1)
    print(f"\n  Average SL distance: {avg_sl} pts")
    print(f"  Final MAE P10/P50/P90: {pct10_mae} / {pct50_mae} / {pct90_mae} pts")
    print(f"  → Setting SL at {pct90_mae} pts would have caught 90% of SL-hit adverse excursions")

    # Winning trades: MFE distribution — safeguard for SL tightening
    winners = trades[trades["result"] == "WIN"]
    if not winners.empty:
        mae_win_p10 = round(float(np.percentile(winners["mae"].dropna(), 10)), 1)
        mae_win_p50 = round(float(np.percentile(winners["mae"].dropna(), 50)), 1)
        print(f"\n  Winners MAE P10/P50: {mae_win_p10} / {mae_win_p50} pts")
        print(f"  → A SL tighter than {mae_win_p10} pts would cut the 10% earliest-adverse winners")

    return {
        "sym"           : sym,
        "sl_hit_count"  : len(df_rec),
        "avg_sl_dist"   : avg_sl,
        "mae_p10"       : pct10_mae,
        "mae_p50"       : pct50_mae,
        "mae_p90"       : pct90_mae,
        "commit_table"  : commit_table,
        "winner_mae_p10": round(float(np.percentile(winners["mae"].dropna(), 10)), 1) if not winners.empty else None,
        "winner_mae_p50": round(float(np.percentile(winners["mae"].dropna(), 50)), 1) if not winners.empty else None,
    }


# ─── main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="MAE/MFE SL early-commit analysis")
    parser.add_argument("--days", type=int, default=370)
    parser.add_argument("--use-cache", action="store_true",
                        help="Load candle data from .candle_cache.pkl")
    args = parser.parse_args()

    WARMUP_EXTRA = 10
    days_back    = args.days + WARMUP_EXTRA

    print("=" * 70)
    print("  MAE/MFE SL Early-Commit Analysis — Nifty / BankNifty")
    print(f"  Window: {args.days}d  |  Hypothesis: 90% of SL hits committed in T+2 candles")
    print("=" * 70)

    # ── fetch / cache ─────────────────────────────────────────────────────────
    dfs = None
    if args.use_cache:
        dfs = _load_cache(days_back)
        if dfs:
            for sym, df in dfs.items():
                print(f"  [CACHE] {sym}: {len(df)} candles")
        else:
            print("  No valid cache — falling back to live fetch")

    if dfs is None:
        from feed.angel_auth import get_session
        from feed.data_feed import fetch_candles
        api, _, _ = get_session()
        print("  Login OK")
        dfs = {}
        for sym, inst in config.INSTRUMENTS.items():
            print(f"  Fetching {days_back}d candles for {sym} ...", end=" ", flush=True)
            df = fetch_candles(api, inst["token"], inst["exchange"], days_back=days_back)
            print(f"{len(df)} candles")
            dfs[sym] = df

    print()
    findings: dict[str, dict] = {}

    for sym, df in dfs.items():
        print(f"  Running backtest for {sym} ...", end=" ", flush=True)
        trades, _ = run_backtest(df, sym)
        print(f"{len(trades)} trades")
        if trades.empty:
            continue

        df_ind = add_indicators(df.copy())
        df_ind["symbol"] = sym

        result = _analyse(sym, trades, df_ind)
        if result:
            findings[sym] = result

    # ── summary ───────────────────────────────────────────────────────────────
    print("\n" + "=" * 70)
    print("  SUMMARY — SL tightening guidance")
    print("=" * 70)
    for sym, r in findings.items():
        current_cap = config.SL_CAP_PTS.get(sym, "ATR-based")
        print(f"\n  {sym}:  current cap = {current_cap} pts")
        print(f"    SL-hit trades: {r['sl_hit_count']}  |  avg SL distance: {r['avg_sl_dist']} pts")
        print(f"    SL-hit MAE P90: {r['mae_p90']} pts  → could tighten cap to {r['mae_p90']} pts")
        if r.get("winner_mae_p10") is not None:
            print(f"    Winners MAE P10: {r['winner_mae_p10']} pts  → do not tighten below this")
        commit_80 = r["commit_table"].get(80, {})
        t2_pct    = commit_80.get("t2", 0)
        print(f"    At 80% commit threshold: {t2_pct:.1f}% of SL hits were committed by T+2")
        if t2_pct >= 90:
            print(f"    ✓ HYPOTHESIS CONFIRMED — tighter SL is likely safe")
        else:
            print(f"    ✗ Hypothesis NOT confirmed at T+2 (only {t2_pct:.1f}% committed)")

    print("\n  Next step: run flag tests with T26 override")
    print("  python tests/run_flag_tests.py --days 370 --use-cache --tests T0 T26")
    print()


if __name__ == "__main__":
    main()
