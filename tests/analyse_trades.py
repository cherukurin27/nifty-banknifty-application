"""
tests/analyse_trades.py
========================
Deep trade-level analysis for Nifty / BankNifty backtest data.

Fetches live data, runs the full backtest, then systematically buckets every
trade across 8 dimensions to surface filter candidates:

  1. RSI sub-bands           (5-pt bands across the full RSI range used)
  2. ADX sub-bands           (5-unit bands: 20–25, 25–30, 30–33, 38–40)
  3. Entry time slots        (30-min windows across session)
  4. VWAP distance at entry  (% above/below VWAP)
  5. Hold duration           (how long the trade ran before exit)
  6. Exit type vs outcome    (SL hit vs EOD: WR and points for each)
  7. Day-of-week             (Monday–Friday edge breakdown)
  8. Supertrend age          (how many candles ST was in direction before entry)

Output:
  - Console: ranked candidate table sorted by "signal strength" score
  - CSV:     logs/trade_analysis_NIFTY.csv, logs/trade_analysis_BANKNIFTY.csv
  - JSON:    logs/trade_analysis_findings.json  (machine-readable for follow-up)

Usage:
    python tests/analyse_trades.py
    python tests/analyse_trades.py --days 370   # at 150+ trades
"""

from __future__ import annotations
import sys, os, json, datetime, argparse
# Force UTF-8 on Windows so box-drawing characters don't crash cp1252
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pandas as pd
import numpy as np

import config
from feed.angel_auth import get_session
from feed.data_feed import fetch_candles, fetch_vix_daily
from engine.backtester import run_backtest
from engine.indicators import add_indicators


DAYS_BACK = 186
MIN_TRADES_FOR_SIGNAL = 5   # bucket needs >= this many trades to be reportable
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")


# ─── bucket helpers ──────────────────────────────────────────────────────────

def _bucket(value: float, width: float, lo: float, hi: float) -> str | None:
    """Assign value to a fixed-width bucket label. Returns None if out of range."""
    if value < lo or value > hi:
        return None
    b = int((value - lo) / width)
    blo = round(lo + b * width, 1)
    bhi = round(blo + width, 1)
    return f"{blo:.0f}–{bhi:.0f}"


def _score(row: dict) -> float:
    """
    Signal-strength score for sorting candidates.
    Rewards: high net_pts, high WR deviation from 50%, large trade count,
             clean separation between wins and losses.
    Penalises: tiny sample size.
    """
    n     = row["trades"]
    wr    = row["win_rate"] / 100
    pts   = row["net_pts"]
    pf    = row["profit_factor"]
    boost = min(n / MIN_TRADES_FOR_SIGNAL, 3.0)   # sample confidence cap at 3×
    wr_dev = abs(wr - 0.50)
    return round((wr_dev * 20 + abs(pts) / 50 + (pf - 1.0) * 2) * boost * (1 if pts >= 0 else -0.5), 2)


def _bucket_stats(df: pd.DataFrame, col: str, label_fn) -> list[dict]:
    """
    Group trades by bucket label (from label_fn applied to col),
    compute WR / net pts / PF / avg win / avg loss per bucket.
    Returns list of dicts sorted by score descending.
    """
    rows = []
    df = df.copy()
    df["_bucket"] = df[col].apply(label_fn)
    for bucket, grp in df.groupby("_bucket"):
        if bucket is None or len(grp) < MIN_TRADES_FOR_SIGNAL:
            continue
        wins    = (grp["result"] == "WIN").sum()
        losses  = (grp["result"] == "LOSS").sum()
        pts     = round(float(grp["points"].sum()), 1)
        aw      = round(float(grp.loc[grp["result"] == "WIN",  "points"].mean() or 0), 1)
        al      = round(float(grp.loc[grp["result"] == "LOSS", "points"].mean() or 0), 1)
        pf_val  = round(abs(float(grp.loc[grp["result"] == "WIN", "points"].sum() or 0)) /
                        abs(float(grp.loc[grp["result"] == "LOSS", "points"].sum() or 0.001)), 2)
        wr      = round(wins / len(grp) * 100, 1)
        row     = {"bucket": bucket, "trades": len(grp),
                   "wins": int(wins), "losses": int(losses),
                   "win_rate": wr, "net_pts": pts,
                   "avg_win": aw, "avg_loss": al, "profit_factor": pf_val}
        row["score"] = _score(row)
        rows.append(row)
    return sorted(rows, key=lambda r: -abs(r["score"]))


# ─── enrichment ──────────────────────────────────────────────────────────────

def _enrich(trades: pd.DataFrame, df_ind: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """
    Join indicator context from df_ind back to trades using entry_time.
    Adds: adx_at_entry, rsi_at_entry, vwap_at_entry, close_at_entry (already there),
          st_age_at_entry, hold_mins, vwap_dist_pct, time_slot, day_of_week.
    """
    t = trades.copy()
    t["entry_time"] = pd.to_datetime(t["entry_time"])
    t["exit_time"]  = pd.to_datetime(t["exit_time"])

    # Build a lookup: datetime → indicator row
    df_ind = df_ind.copy()
    df_ind["_dt"] = pd.to_datetime(df_ind["datetime"])
    ind_map = df_ind.set_index("_dt")

    # ── hold duration ─────────────────────────────────────────────────────────
    t["hold_mins"] = (t["exit_time"] - t["entry_time"]).dt.total_seconds() / 60

    # ── time slot (30-min buckets) ────────────────────────────────────────────
    def _slot(dt):
        m = (dt.hour * 60 + dt.minute)
        slot_m = (m // 30) * 30
        h, mn = divmod(slot_m, 60)
        return f"{h:02d}:{mn:02d}"

    t["time_slot"] = t["entry_time"].apply(_slot)

    # ── day of week ───────────────────────────────────────────────────────────
    dow_map = {0: "Mon", 1: "Tue", 2: "Wed", 3: "Thu", 4: "Fri"}
    t["day_of_week"] = t["entry_time"].dt.weekday.map(dow_map)

    # ── VWAP distance at entry (%) ────────────────────────────────────────────
    def _vwap_dist(row):
        try:
            ind_row = ind_map.loc[row["entry_time"]]
            vwap_v  = float(ind_row["vwap"])
            close   = float(row["entry_price"])
            if vwap_v == 0:
                return 0.0
            return round((close - vwap_v) / vwap_v * 100, 3)
        except (KeyError, TypeError):
            return 0.0

    t["vwap_dist_pct"] = t.apply(_vwap_dist, axis=1)

    # ── Supertrend age at entry (consecutive same-direction candles before entry) ─
    dt_idx = df_ind["_dt"].values
    st_sigs = df_ind["st_signal"].values

    def _st_age(entry_dt):
        pos = np.searchsorted(dt_idx, entry_dt, side="right") - 1
        if pos < 1:
            return 1
        sig = st_sigs[pos]
        age = 1
        for k in range(pos - 1, max(pos - 20, -1), -1):
            if st_sigs[k] == sig:
                age += 1
            else:
                break
        return age

    t["st_age"] = t["entry_time"].apply(_st_age)

    return t


# ─── analysis dimensions ─────────────────────────────────────────────────────

def _analyse_rsi(df: pd.DataFrame, direction: str | None = None) -> list[dict]:
    sub = df if direction is None else df[df["direction"] == direction]
    sub = sub.copy()
    sub["rsi_num"] = pd.to_numeric(sub["rsi"], errors="coerce")
    fn = lambda v: _bucket(v, 5, 20, 70)
    results = _bucket_stats(sub, "rsi_num", fn)
    for r in results:
        r["dimension"] = "RSI"
        r["direction"] = direction or "ALL"
    return results


def _analyse_adx(df: pd.DataFrame, direction: str | None = None) -> list[dict]:
    sub = df if direction is None else df[df["direction"] == direction]
    sub = sub.copy()
    sub["adx_num"] = pd.to_numeric(sub["adx"], errors="coerce")
    fn = lambda v: _bucket(v, 5, 15, 45)
    results = _bucket_stats(sub, "adx_num", fn)
    for r in results:
        r["dimension"] = "ADX"
        r["direction"] = direction or "ALL"
    return results


def _analyse_time_slot(df: pd.DataFrame, direction: str | None = None) -> list[dict]:
    sub = df if direction is None else df[df["direction"] == direction]
    results = _bucket_stats(sub, "time_slot", lambda v: v)
    for r in results:
        r["dimension"] = "TimeSlot"
        r["direction"] = direction or "ALL"
    return results


def _analyse_vwap_dist(df: pd.DataFrame, direction: str | None = None) -> list[dict]:
    sub = df if direction is None else df[df["direction"] == direction]
    fn = lambda v: _bucket(v, 0.3, -2.0, 2.0)
    results = _bucket_stats(sub, "vwap_dist_pct", fn)
    for r in results:
        r["dimension"] = "VWAP_dist%"
        r["direction"] = direction or "ALL"
    return results


def _analyse_hold(df: pd.DataFrame, direction: str | None = None) -> list[dict]:
    sub = df if direction is None else df[df["direction"] == direction]
    # buckets: <30min, 30–60, 60–90, 90–120, 120–180, 180–240, 240+
    def _hold_bucket(m):
        if   m <  30: return "<30 min"
        elif m <  60: return "30–60 min"
        elif m <  90: return "60–90 min"
        elif m < 120: return "90–120 min"
        elif m < 180: return "120–180 min"
        elif m < 240: return "180–240 min"
        else:          return "240+ min"
    results = _bucket_stats(sub, "hold_mins", _hold_bucket)
    for r in results:
        r["dimension"] = "Hold_Duration"
        r["direction"] = direction or "ALL"
    return results


def _analyse_dow(df: pd.DataFrame, direction: str | None = None) -> list[dict]:
    sub = df if direction is None else df[df["direction"] == direction]
    results = _bucket_stats(sub, "day_of_week", lambda v: v)
    for r in results:
        r["dimension"] = "DayOfWeek"
        r["direction"] = direction or "ALL"
    return results


def _analyse_st_age(df: pd.DataFrame, direction: str | None = None) -> list[dict]:
    sub = df if direction is None else df[df["direction"] == direction]
    # buckets: 1 candle, 2–3, 4–6, 7–10, 11+
    def _age_bucket(a):
        if   a == 1:  return "1 candle"
        elif a <= 3:  return "2–3 candles"
        elif a <= 6:  return "4–6 candles"
        elif a <= 10: return "7–10 candles"
        else:          return "11+ candles"
    results = _bucket_stats(sub, "st_age", _age_bucket)
    for r in results:
        r["dimension"] = "ST_Age"
        r["direction"] = direction or "ALL"
    return results


def _analyse_exit_type(df: pd.DataFrame) -> list[dict]:
    """Compare SL Hit vs EOD Exit: WR, net pts, avg win/loss."""
    rows = []
    for exit_type, grp in df.groupby("exit_reason"):
        if len(grp) < 2:
            continue
        wins   = (grp["result"] == "WIN").sum()
        losses = (grp["result"] == "LOSS").sum()
        pts    = round(float(grp["points"].sum()), 1)
        aw     = round(float(grp.loc[grp["result"] == "WIN",  "points"].mean() or 0), 1)
        al     = round(float(grp.loc[grp["result"] == "LOSS", "points"].mean() or 0), 1)
        pf_val = round(abs(float(grp.loc[grp["result"] == "WIN",  "points"].sum() or 0)) /
                       abs(float(grp.loc[grp["result"] == "LOSS", "points"].sum() or 0.001)), 2)
        wr     = round(wins / len(grp) * 100, 1)
        rows.append({"dimension": "ExitType", "direction": "ALL", "bucket": exit_type,
                     "trades": len(grp), "wins": int(wins), "losses": int(losses),
                     "win_rate": wr, "net_pts": pts, "avg_win": aw,
                     "avg_loss": al, "profit_factor": pf_val, "score": 0.0})
    return rows


# ─── print helpers ────────────────────────────────────────────────────────────

_SEP  = "-" * 88
_SEP2 = "=" * 60

def _print_section(title: str, rows: list[dict], top_n: int = 8):
    if not rows:
        print(f"  (no data)")
        return
    print(f"\n  {title}")
    print(f"  {'Bucket':<18} {'Dir':<5} {'N':>4} {'WR':>6} {'NetPts':>8} "
          f"{'AvgW':>7} {'AvgL':>7} {'PF':>5} {'Score':>7}")
    print("  " + "-" * 68)
    for r in rows[:top_n]:
        flag = "OK" if r["net_pts"] >= 0 else "XX"
        print(f"  {flag} {r['bucket']:<16} {r['direction']:<5} {r['trades']:>4} "
              f"{r['win_rate']:>5.1f}% {r['net_pts']:>+8.0f} "
              f"{r['avg_win']:>+7.0f} {r['avg_loss']:>+7.0f} "
              f"{r['profit_factor']:>5.2f} {r['score']:>+7.2f}")


# ─── main analysis per symbol ─────────────────────────────────────────────────

def analyse_symbol(sym: str, trades: pd.DataFrame, df_ind: pd.DataFrame) -> dict:
    print("\n" + _SEP2)
    print(f"  {sym}  --  {len(trades)} trades")
    print(_SEP2)

    # Enrich trades with indicator context
    enriched = _enrich(trades, df_ind, sym)

    # Save enriched CSV
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    csv_path = os.path.join(OUTPUT_DIR, f"trade_analysis_{sym}.csv")
    enriched.to_csv(csv_path, index=False)
    print(f"  CSV saved -> {csv_path}")

    findings: dict[str, list[dict]] = {}

    # ── Exit type (always show first — it's the core insight) ─────────────────
    print(f"\n{_SEP}")
    print(f"  EXIT TYPE BREAKDOWN")
    exit_rows = _analyse_exit_type(enriched)
    _print_section("All trades", exit_rows)
    findings["exit_type"] = exit_rows

    # ── RSI bands ─────────────────────────────────────────────────────────────
    print(f"\n{_SEP}")
    print(f"  RSI BANDS  (5-pt buckets — showing strongest edges)")
    for direction in ["BUY", "SELL"]:
        rsi_rows = _analyse_rsi(enriched, direction)
        _print_section(f"  RSI {direction}", rsi_rows)
        findings[f"rsi_{direction}"] = rsi_rows

    # ── ADX bands ─────────────────────────────────────────────────────────────
    print(f"\n{_SEP}")
    print(f"  ADX BANDS  (5-unit buckets — overextended vs trending)")
    for direction in ["BUY", "SELL"]:
        adx_rows = _analyse_adx(enriched, direction)
        _print_section(f"  ADX {direction}", adx_rows)
        findings[f"adx_{direction}"] = adx_rows

    # ── Entry time slots ──────────────────────────────────────────────────────
    print(f"\n{_SEP}")
    print(f"  ENTRY TIME SLOTS  (30-min windows)")
    for direction in ["BUY", "SELL"]:
        time_rows = _analyse_time_slot(enriched, direction)
        _print_section(f"  Slot {direction}", time_rows)
        findings[f"time_{direction}"] = time_rows

    # ── VWAP distance ─────────────────────────────────────────────────────────
    print(f"\n{_SEP}")
    print(f"  VWAP DISTANCE AT ENTRY  (% from VWAP)")
    for direction in ["BUY", "SELL"]:
        vwap_rows = _analyse_vwap_dist(enriched, direction)
        _print_section(f"  VWAP {direction}", vwap_rows)
        findings[f"vwap_{direction}"] = vwap_rows

    # ── Hold duration ─────────────────────────────────────────────────────────
    print(f"\n{_SEP}")
    print(f"  HOLD DURATION  (minutes held before exit)")
    hold_rows = _analyse_hold(enriched)
    _print_section("All trades", hold_rows)
    findings["hold_duration"] = hold_rows

    # ── Supertrend age ────────────────────────────────────────────────────────
    print(f"\n{_SEP}")
    print(f"  SUPERTREND AGE AT ENTRY  (consecutive same-direction candles)")
    for direction in ["BUY", "SELL"]:
        st_rows = _analyse_st_age(enriched, direction)
        _print_section(f"  ST Age {direction}", st_rows)
        findings[f"st_age_{direction}"] = st_rows

    # ── Day of week ───────────────────────────────────────────────────────────
    print(f"\n{_SEP}")
    print(f"  DAY OF WEEK")
    dow_rows = _analyse_dow(enriched)
    _print_section("All trades", dow_rows)
    findings["day_of_week"] = dow_rows

    # ── TOP CANDIDATES ranked by score ───────────────────────────────────────
    all_rows = []
    for key, rows in findings.items():
        for r in rows:
            r["sym"] = sym
            r["key"] = key
            all_rows.append(r)

    # Positive-score = edge to ADD filter (keep trades)
    # Negative-score = edge to REMOVE filter (exclude trades)
    ranked = sorted(all_rows, key=lambda r: r["score"], reverse=True)
    worst  = sorted(all_rows, key=lambda r: r["score"])

    print("\n" + _SEP2)
    print(f"  {sym} -- TOP 10 KEEP CANDIDATES (highest positive score)")
    print(f"  {'Dim':<14} {'Dir':<5} {'Bucket':<18} {'N':>4} {'WR':>6} {'NetPts':>8} {'Score':>7}")
    print("  " + "-" * 64)
    for r in [x for x in ranked if x["net_pts"] >= 0][:10]:
        print(f"  {r['dimension']:<14} {r['direction']:<5} {r['bucket']:<18} "
              f"{r['trades']:>4} {r['win_rate']:>5.1f}% {r['net_pts']:>+8.0f} {r['score']:>+7.2f}")

    print(f"\n  {sym} -- TOP 10 REMOVE CANDIDATES (worst negative score)")
    print(f"  {'Dim':<14} {'Dir':<5} {'Bucket':<18} {'N':>4} {'WR':>6} {'NetPts':>8} {'Score':>7}")
    print("  " + "-" * 64)
    for r in [x for x in worst if x["net_pts"] < 0][:10]:
        print(f"  {r['dimension']:<14} {r['direction']:<5} {r['bucket']:<18} "
              f"{r['trades']:>4} {r['win_rate']:>5.1f}% {r['net_pts']:>+8.0f} {r['score']:>+7.2f}")

    return findings


# ─── main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Deep trade analysis for Nifty/BankNifty backtest")
    parser.add_argument("--days", type=int, default=DAYS_BACK,
                        help=f"Days of history to fetch (default: {DAYS_BACK})")
    args = parser.parse_args()

    days = args.days
    instruments = config.INSTRUMENTS   # NIFTY + BANKNIFTY

    print("=" * 60)
    print("  Nifty / BankNifty — Deep Trade Analysis")
    print(f"  Window: {days}d  |  Min bucket size: {MIN_TRADES_FOR_SIGNAL} trades")
    print("=" * 60)

    api, _, _ = get_session()
    print("  Login OK\n")

    vix_by_date = fetch_vix_daily(api, days_back=days)

    all_findings: dict[str, dict] = {}

    for sym, cfg_inst in instruments.items():
        print(f"  Fetching {days}d candles for {sym} …", end=" ", flush=True)
        df = fetch_candles(api, cfg_inst["token"], cfg_inst["exchange"], days_back=days)
        if df.empty:
            print("NO DATA — skipping")
            continue
        print(f"{len(df)} candles")

        print(f"  Running backtest for {sym} …", end=" ", flush=True)
        trades, _ = run_backtest(df, sym, vix_by_date=vix_by_date)
        print(f"{len(trades)} trades")

        if trades.empty:
            print(f"  No trades for {sym} — skipping analysis")
            continue

        # We also need the indicator df for enrichment
        df_ind = add_indicators(df.copy(), extended=True)
        df_ind["symbol"] = sym

        findings = analyse_symbol(sym, trades, df_ind)
        all_findings[sym] = {k: v for k, v in findings.items()}

    # Save all findings to JSON
    json_path = os.path.join(OUTPUT_DIR, "trade_analysis_findings.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(all_findings, f, indent=2, default=str)
    print(f"\n\n  JSON findings saved -> {json_path}")

    # ── Cross-symbol summary ──────────────────────────────────────────────────
    print("\n" + _SEP2)
    print("  CROSS-SYMBOL SUMMARY -- High-confidence remove candidates")
    print("  (same bucket is a loser on BOTH symbols = strongest signal)")
    print(_SEP2)

    if len(all_findings) == 2:
        syms = list(all_findings.keys())
        dims = set()
        for s in syms:
            for k in all_findings[s]:
                for r in all_findings[s][k]:
                    dims.add((r["dimension"], r["direction"], r["bucket"]))

        cross = []
        for dim, dirn, bucket in sorted(dims):
            both = []
            for s in syms:
                for k in all_findings[s]:
                    match = [r for r in all_findings[s][k]
                             if r["dimension"] == dim
                             and r["direction"] == dirn
                             and r["bucket"] == bucket]
                    if match:
                        both.append((s, match[0]))
            if len(both) == 2 and all(b[1]["net_pts"] < 0 for b in both):
                total_loss = sum(b[1]["net_pts"] for b in both)
                total_n    = sum(b[1]["trades"]   for b in both)
                avg_wr     = round(sum(b[1]["win_rate"] for b in both) / 2, 1)
                if total_n >= MIN_TRADES_FOR_SIGNAL:
                    cross.append({"dim": dim, "dir": dirn, "bucket": bucket,
                                  "total_loss": round(total_loss, 0),
                                  "total_trades": total_n, "avg_wr": avg_wr})

        cross.sort(key=lambda r: r["total_loss"])
        print(f"\n  {'Dim':<14} {'Dir':<5} {'Bucket':<18} {'N':>5} {'AvgWR':>7} {'TotalLoss':>10}")
        print("  " + "-" * 62)
        for r in cross[:15]:
            print(f"  {r['dim']:<14} {r['dir']:<5} {r['bucket']:<18} "
                  f"{r['total_trades']:>5} {r['avg_wr']:>6.1f}% {r['total_loss']:>+10.0f}")

    print("\n  Done.\n")


if __name__ == "__main__":
    main()
