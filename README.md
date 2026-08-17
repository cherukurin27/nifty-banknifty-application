# Nifty & BankNifty Intraday Trading System

A robust, high-performance intraday algorithmic trading system for Nifty and BankNifty indices, integrated with Angel One SmartAPI. It features a Streamlit dashboard, headless CLI execution, live telegram/desktop alerts, and a comprehensive walk-forward backtesting suite with performance caching.

---

## High-Level Architecture & Strategy

The strategy utilizes a multi-indicator trend-following setup with defensive risk controls:
*   **Indicators:** Supertrend (Primary direction & trailing stop-loss), VWAP (Trend filter), ADX (Strength threshold), RSI (Overbought/Oversold momemtum), and EMA (Medium-term direction).
*   **Capital Protection:**
    *   **Max Daily SL-Hits Limit:** Halts new entries for any symbol that hits its stop-loss 2 times in a single day, shielding capital during rangebound, choppy whipsaws.
    *   **Gap Day Filter:** Avoids trade entry on extreme gap-up or gap-down days. BankNifty is restricted with a **1.0% Gap Filter** (whilst Nifty remains gap-unfiltered for optimal performance).
*   **Parity:** Exact mathematical alignment between the backtester and live execution engines ensures zero simulation-to-live slippage.

---

## Setup & Installation

1. **Install Dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Credentials Setup:**
   Configure your Angel One API credentials and TOTP key in `config.py`:
   ```python
   API_KEY     = "your_api_key"
   CLIENT_ID   = "your_client_id"
   PASSWORD    = "your_password"
   TOTP_SECRET = "your_totp_secret"
   ```

---

## How to Execute the Application

### 1. Web Dashboard (Streamlit)
Launch the interactive web UI containing live signals, backtester panel, and a trading journal:
```bash
streamlit run app.py
```
*   **Live Signals Tab:** Monitors current prices, renders indicators, tracks signal triggers, and fires Telegram/Desktop alerts on new signals. Auto-refreshes every 60 seconds.
*   **Backtest Tab:** Replays historical candle-by-candle data to plot equity curves, drawdowns, and trade logs.
*   **Journal Tab:** Tracks cumulative stats, metrics, and daily P&L.

### 2. Headless CLI Signals
To run live execution in a terminal or background service:
```bash
python run_signals.py
```
This script queries market data, tracks state across dates, evaluates entries/exits, and logs signals to `logs/signal_log.csv`.

---

## Running Backtests: Cache vs Live

The system provides flexible testing capabilities using either cached data or active live-fetches from the Angel One API.

### 1. Generating the Complete Walk-Forward Report (Live Data)
Fetches recent candle data from the API and generates a fully interactive, self-contained HTML performance report:
```bash
python tests/run_backtest_report.py
```
*   **Output:** Generates `nifty-bank-nifty-full-backtest-report.html` containing equity curves, monthly consistency heatmaps, and granular trade-by-trade metrics.

### 2. Quick Live Metrics Summary
Fetches recent candle data and prints a quick console breakdown of performance slices (30d, 60d, 90d, 180d) for Nifty and BankNifty:
```bash
python tests/recent_stats.py
```

### 3. Flag Optimization & Cache Control
Run the complete 35-configuration parameter sweep to evaluate structural changes against baseline acceptance criteria. This script features integrated caching:

*   **Fetch Live Data and Save to Cache:**
    ```bash
    python tests/run_flag_tests.py --save-cache
    ```
    Fetches the last 196 days of live data from the Angel One API and caches it locally as `.candle_cache.pkl`.

*   **Replay Entirely from Cache (Offline/Instant):**
    ```bash
    python tests/run_flag_tests.py --use-cache
    ```
    Instantly runs all optimization configurations using the cached candle data, bypassing API limits and running under 5 seconds.

*   **Compile Flag HTML Report:**
    After running flag tests, build a comprehensive, formatted HTML audit report:
    ```bash
    python tests/build_flag_report.py
    ```
    *   **Output:** Generates `nifty-banknifty-flag-test-report.html`.

---

## Disclaimer
*This project is for educational and research purposes only. Algorithmic trading involves substantial risk of loss. Use with live capital entirely at your own discretion.*
