import sys, os, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import config
from feed.angel_auth import get_session
from feed.data_feed import fetch_candles, fetch_vix_daily
from engine.backtester import run_backtest, summary_stats

def print_stats(symbol, trades, days):
    if trades.empty:
        print(f"  {symbol} - {days}d: No trades")
        return
    max_date = pd.to_datetime(trades["date"].astype(str)).max()
    cutoff = (max_date - datetime.timedelta(days=days)).strftime("%Y-%m-%d")
    sub = trades[trades["date"].astype(str) >= cutoff]
    if sub.empty:
        print(f"  {symbol} - {days}d: No trades in this sub-period")
        return
    s = summary_stats(sub)
    print(f"  {symbol} - {days}d: {len(sub)} trades | {s.get('win_rate_pct', 0)}% WR | Net {s.get('total_points', 0):+.2f} pts | PF {s.get('profit_factor', 0):.2f} | MDD {s.get('max_drawdown', 0):.2f}")

if __name__ == "__main__":
    import pandas as pd
    api, _, _ = get_session()
    vix_by_date = fetch_vix_daily(api, days_back=196)
    
    for sym, cfg_inst in config.INSTRUMENTS.items():
        df = fetch_candles(api, cfg_inst["token"], cfg_inst["exchange"], days_back=196)
        if df.empty:
            continue
        # Strip today's partial (live) candles
        _today_str = datetime.date.today().isoformat()
        df = df[df["datetime"].astype(str).str[:10] < _today_str].copy()
        
        trades, _ = run_backtest(df, sym, vix_by_date=vix_by_date)
        print(f"\n=== {sym} recent performance ===")
        for d in [30, 60, 90, 180]:
            print_stats(sym, trades, d)
