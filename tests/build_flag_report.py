"""
tests/build_flag_report.py
Reads flag-test-results.json and builds a self-contained HTML comparison report.
Fully dynamic — picks up all test IDs present in the JSON (T1–T21, combos, etc.).
Run AFTER run_flag_tests.py has produced the JSON.

Usage:
    python tests/build_flag_report.py
"""

from __future__ import annotations
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

IN_PATH  = os.path.join(os.path.dirname(os.path.dirname(__file__)), "flag-test-results.json")
OUT_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                        "nifty-banknifty-flag-test-report.html")

# Overfit-risk labels — any test not listed falls back to "—"
RISK_LABELS: dict[str, tuple[str, str]] = {
    "T1"    : ("EOD Slippage Stress",            "Validation — no risk"),
    "T2"    : ("NIFTY_BUY_DISABLED",             "None (rule removal)"),
    "T3a"   : ("TIME_STOP = 60 min",             "Low"),
    "T3b"   : ("TIME_STOP = 90 min",             "Low"),
    "T4"    : ("DAILY_REGIME_FILTER 20-EMA",     "Low-Med"),
    "T5"    : ("ADX_THRESHOLD = 23",             "Medium"),
    "T6"    : ("ADX_BNKN_BUY = 25",              "Medium"),
    "T7"    : ("ADX_RISING = True",              "Medium-High"),
    "T8"    : ("NIFTY SELL ADX 25-30 DZ",        "Low"),
    "T9"    : ("BNKN BUY ADX 25-30 DZ",          "Low"),
    "T10"   : ("BNKN SELL RSI floor 25→30",      "Low"),
    "T11"   : ("BNKN monthly expiry skip",        "Low"),
    "T12a"  : ("NIFTY SELL ADX 30-35 DZ",        "Low"),
    "T12b"  : ("BNKN SELL ADX 30-35 DZ",         "Low"),
    "T14"   : ("BNKN SELL start 09:40→09:55",    "Low"),
    "T15"   : ("BNKN SELL ADX floor 20→25",      "Low"),
    "T14_15": ("T14+T15 combo",                  "Low"),
    "T16"   : ("Max 2 SL-hits/symbol/day",        "Low"),
    "T17"   : ("ATR expansion filter",            "Medium"),
    "T18"   : ("ST flip delay",                   "Low"),
    "T19"   : ("Gap day filter |gap|>0.8%",       "Low"),
    "T19b"  : ("Gap day filter |gap|>1.0%",       "Low"),
    "T20"      : ("BNKN SELL midday DZ 11:45-13:00",       "Low"),
    "T21"      : ("ADX rising ADX(t)>ADX(t-3)",            "Medium"),
    "T16_21"   : ("T16+T21 combo",                         "Medium"),
    "T17_21"   : ("T17+T21 combo",                         "Medium-High"),
    # ── Priority 1–5 experiments ──────────────────────────────────────────
    "T22"      : ("PE exit 0.25R at 14:30",                "Low"),
    "T23"      : ("NIFTY SELL dead zone 10:30–11:30",      "Low"),
    "T20b"     : ("BNKN SELL midday narrow 12:45–13:00",   "Low"),
    "T22_23"   : ("PE exit 0.25R + NIFTY SELL DZ combo",   "Low"),
    "T22_0.15R": ("PE exit 0.15R at 14:30 (tighter)",      "Low"),
    "T24"      : ("VWAP gate min-distance 0.05%",          "Low-Med"),
    "T25"      : ("NIFTY SELL RSI upper 44→38",            "Low"),
    "T26"      : ("Tighter SL caps NIFTY 45→35 BNKN 150→120", "Low-Med"),
}

# Human-readable verdict annotation per test (shown in summary)
VERDICT_NOTE: dict[str, str] = {
    "T3a"   : "NIFTY P95 MDD & monthly consistency failed",
    "T3b"   : "NIFTY P95 MDD failed; BNKN monthly fell",
    "T4"    : "BNKN monthly consistency 10→8",
    "T5"    : "P95 MDD worsened on both symbols",
    "T7"    : "NIFTY monthly 10→9; BNKN monthly 10→8",
    "T11"   : "BNKN P95 MDD -730→-754",
    "T14"   : "BNKN monthly 10→9",
    "T15"   : "BNKN monthly 10→9",
    "T14_15": "BNKN monthly 10→8",
    "T17"   : "Both symbols monthly 10→8 (removes valid ranging-month trades)",
    "T19"   : "NIFTY OOS-PF 5.21→3.92 (edge loss)",
    "T19b"  : "NIFTY P95 MDD marginal fail (-202 vs -201)",
    "T21"   : "NIFTY P95+monthly fail; BNKN monthly 10→8",
    "T16_21": "Dragged down by T21 failures",
    "T17_21": "Both symbols severely degraded",
    "T16"      : "All 5 criteria passed — no regression",
    "T18"      : "All 5 criteria passed — baseline unchanged",
    "T20"      : "BNKN MDD -928→-914, P95 -730→-665, monthly 10/13 held",
    # ── Priority 1–5 experiments ──────────────────────────────────────────
    "T22"      : "Standalone: NIFTY OOS WR drops 5.7pts (limit 3pts) — activate only with T23",
    "T23"      : "NIFTY OOS PF 3.50→4.69, MDD -470→-360, P95 -268→-214. Zero BNKN impact.",
    "T20b"     : "T20 was over-blocking 37 profitable trades (+2,201pts). True dead zone 12:45–13:00 only.",
    "T22_23"   : "All 10 criteria passed. NIFTY MDD -470→-360, P95 -268→-190. BNKN MDD -1235→-727, monthly 8→10/13.",
    "T22_0.15R": "Tighter threshold fixes standalone NIFTY OOS WR failure. All 10 criteria passed offline.",
    "T24"      : "VWAP min-distance gate. Pre-test: NIFTY near-VWAP SELL profitable (+745pts) — result uncertain.",
    "T25"      : "REJECTED offline: NIFTY RSI 38–44 SELL = +1,004pts, WR 42.9%. OOS WR drops 6.4pts.",
    "T26"      : "SL tightening. NIFTY avg SL loss 43.1pts (close to 45pt cap). BNKN avg 116.8pts. Run analyse_mae_sl_commit.py first.",
}


# ── helpers ────────────────────────────────────────────────────────────────────

def _pf(v):
    if v == float("inf") or str(v).lower() in ("infinity", "inf"):
        return "∞"
    try:
        return f"{float(v):.2f}"
    except Exception:
        return str(v)


def _c(val, thresh=0, pos="pos", neg="neg"):
    try:
        return pos if float(val) >= thresh else neg
    except Exception:
        return ""


def _delta(nv, bv, higher_better=True):
    try:
        d = float(nv) - float(bv)
        if abs(d) < 0.05:
            return "<span class='same'>±0</span>"
        sign = "+" if d > 0 else ""
        cls  = ("pos" if d > 0 else "neg") if higher_better else ("neg" if d > 0 else "pos")
        return f"<span class='{cls}'>{sign}{d:.1f}</span>"
    except Exception:
        return "—"


# ── HTML builder ───────────────────────────────────────────────────────────────

def _build_html(data: dict) -> str:
    baseline      = data["baseline"]
    scoring       = data["scoring"]
    criteria      = data["criteria"]
    generated     = data["generated"]
    analysis_days = data.get("analysis_days", 370)
    window_label  = f"{analysis_days}d"
    syms          = list(baseline.keys())

    # Ordered list of test IDs from scoring (preserves insertion order)
    all_ids = list(scoring.keys())

    # ── Criteria rows ──────────────────────────────────────────────────────────
    crit_rows = f"""
      <tr><td>OOS Profit Factor</td><td>≥ {criteria['oos_pf_min']}</td></tr>
      <tr><td>OOS Win Rate drop</td><td>≤ {criteria['oos_wr_drop_max']} percentage points</td></tr>
      <tr><td>Max Drawdown</td><td>May worsen ≤ {int(criteria['mdd_slack_pct']*100)}% of baseline MDD</td></tr>
      <tr><td>Monte Carlo P95 MDD</td><td>Must improve or stay same (less negative)</td></tr>
      <tr><td>Monthly consistency</td><td>Profitable months must not fall below baseline</td></tr>"""

    # ── Baseline rows ──────────────────────────────────────────────────────────
    base_rows = ""
    for sym in syms:
        b = baseline[sym]
        base_rows += f"""
        <tr>
          <td><b>{sym}</b></td>
          <td>{b['trades']}</td>
          <td class='{_c(b["wr"],40)}'>{b['wr']}%</td>
          <td class='{_c(b["net_pts"])}'>{b['net_pts']:+,.0f}</td>
          <td class='{_c(b["pf"],1.5)}'>{_pf(b['pf'])}</td>
          <td class='neg'>{b['mdd']:,.0f}</td>
          <td>{b['mcl']}</td>
          <td class='{_c(b["oos_wr"],40)}'>{b['oos_wr']:.1f}%</td>
          <td class='{_c(b["oos_pf"],2.0)}'>{_pf(b['oos_pf'])}</td>
          <td class='neg'>{b['mc_p95']:.0f}</td>
          <td>{b['prof_months']}/{b['tot_months']}</td>
          <td>{b['avg_win']:+.0f} / {b['avg_loss']:+.0f}</td>
          <td>{b['eod_exits']} / <span class='pos'>{b['eod_pts']:+,.0f}</span></td>
          <td>{b['sl_exits']} / <span class='neg'>{b['sl_pts']:+,.0f}</span></td>
        </tr>"""

    # ── Per-test cards ─────────────────────────────────────────────────────────
    test_cards = ""
    for tid in all_ids:
        sc       = scoring[tid]
        label    = sc.get("label", tid)
        verdict  = sc.get("verdict", "?")
        _, risk  = RISK_LABELS.get(tid, (label, "—"))
        note     = VERDICT_NOTE.get(tid, "")
        v_cls    = "verdict-keep" if verdict == "KEEP" else "verdict-reject"
        v_icon   = "✅ KEEP" if verdict == "KEEP" else "❌ REJECT"

        # metrics comparison
        metric_rows = ""
        for sym in syms:
            sym_data = sc["symbols"].get(sym, {})
            r = sym_data.get("result", {})
            b = baseline[sym]
            if not r:
                metric_rows += f"<tr><td colspan='14'>{sym}: no trade data</td></tr>"
                continue
            sc_cls = "sym-pass" if sym_data.get("all_pass") else "sym-fail"
            metric_rows += f"""
            <tr class='{sc_cls}'>
              <td><b>{sym}</b></td>
              <td>{r['trades']} {_delta(r['trades'], b['trades'])}</td>
              <td>{r['wr']}% {_delta(r['wr'], b['wr'])}</td>
              <td>{r['net_pts']:+,.0f} {_delta(r['net_pts'], b['net_pts'])}</td>
              <td>{_pf(r['pf'])} {_delta(r['pf'], b['pf'])}</td>
              <td>{r['mdd']:,.0f} {_delta(r['mdd'], b['mdd'], higher_better=False)}</td>
              <td>{r['mcl']} {_delta(r['mcl'], b['mcl'], higher_better=False)}</td>
              <td class='{_c(r["oos_wr"],40)}'>{r['oos_wr']:.1f}% {_delta(r['oos_wr'], b['oos_wr'])}</td>
              <td class='{_c(r["oos_pf"],2.0)}'>{_pf(r['oos_pf'])} {_delta(r['oos_pf'], b['oos_pf'])}</td>
              <td class='neg'>{r['mc_p95']:.0f} {_delta(r['mc_p95'], b['mc_p95'])}</td>
              <td>{r['prof_months']}/{r['tot_months']}</td>
              <td>{r['avg_win']:+.0f} / {r['avg_loss']:+.0f}</td>
              <td>{r['eod_exits']} / <span class='pos'>{r['eod_pts']:+,.0f}</span></td>
              <td>{r['sl_exits']} / <span class='neg'>{r['sl_pts']:+,.0f}</span></td>
            </tr>"""

        # criteria checks
        check_rows = ""
        for sym in syms:
            sym_data = sc["symbols"].get(sym, {})
            for cname, cpass, cdetail in sym_data.get("checks", []):
                mark = "✓" if cpass else "✗"
                cls  = "check-pass" if cpass else "check-fail"
                check_rows += (f"<tr class='{cls}'>"
                               f"<td>{sym}</td><td>{mark} {cname}</td><td>{cdetail}</td></tr>")

        # BUY/SELL split
        dir_rows = ""
        for sym in syms:
            r = sc["symbols"].get(sym, {}).get("result", {})
            b = baseline[sym]
            for d in ["BUY", "SELL"]:
                rd = r.get("by_dir", {}).get(d, {})
                bd = b.get("by_dir", {}).get(d, {})
                if rd:
                    dir_cls = "pos" if rd.get("net", 0) >= 0 else "neg"
                    dir_rows += (f"<tr><td>{sym}</td><td>{d}</td>"
                                 f"<td>{rd['trades']} {_delta(rd['trades'], bd.get('trades', 0))}</td>"
                                 f"<td>{rd['wr']}% {_delta(rd['wr'], bd.get('wr', 0))}</td>"
                                 f"<td class='{dir_cls}'>{rd['net']:+,.0f} {_delta(rd['net'], bd.get('net', 0))}</td></tr>")

        note_html = f"<p class='note'><b>Note:</b> {note}</p>" if note else ""
        dir_html  = (f"<h3>BUY/SELL Split</h3>"
                     f"<table><thead><tr><th>Sym</th><th>Side</th><th>Trades</th>"
                     f"<th>WR</th><th>Net Pts</th></tr></thead>"
                     f"<tbody>{dir_rows}</tbody></table>") if dir_rows else ""

        test_cards += f"""
        <div class="test-card" id="test-{tid}">
          <div class="test-header {v_cls}">
            <span class="test-id">[{tid}]</span>
            <span class="test-label">{label}</span>
            <span class="test-risk">Overfit risk: {risk}</span>
            <span class="verdict-badge">{v_icon}</span>
          </div>
          {note_html}
          <h3>Metrics vs Baseline</h3>
          <div style="overflow-x:auto">
          <table><thead><tr>
            <th>Sym</th><th>Trades</th><th>WR</th><th>Net Pts</th><th>PF</th>
            <th>MDD</th><th>MCL</th><th>OOS WR</th><th>OOS PF</th>
            <th>P95 MDD</th><th>Cons.</th><th>Avg W/L</th>
            <th>EOD exits/pts</th><th>SL exits/pts</th>
          </tr></thead><tbody>{metric_rows}</tbody></table>
          </div>
          <h3>Acceptance Criteria</h3>
          <table class="check-tbl"><thead><tr>
            <th>Symbol</th><th>Criterion</th><th>Result</th>
          </tr></thead><tbody>{check_rows}</tbody></table>
          {dir_html}
        </div>"""

    # ── Summary verdict table ──────────────────────────────────────────────────
    keep_ids   = [t for t in all_ids if scoring[t]["verdict"] == "KEEP"]
    reject_ids = [t for t in all_ids if scoring[t]["verdict"] == "REJECT"]

    summary_rows = ""
    for tid in all_ids:
        sc      = scoring[tid]
        verdict = sc.get("verdict", "?")
        v_cls   = "pos" if verdict == "KEEP" else "neg"
        _, risk = RISK_LABELS.get(tid, (sc.get("label", tid), "—"))
        note    = VERDICT_NOTE.get(tid, "")

        sym_cols = []
        for sym in syms:
            sd = sc["symbols"].get(sym, {})
            r  = sd.get("result", {})
            if r:
                flag = "✓" if sd.get("all_pass") else "✗"
                sym_cols.append(
                    f"<span class='{'pos' if sd.get('all_pass') else 'neg'}'>{flag}</span> "
                    f"{sym}: OOS-PF {_pf(r.get('oos_pf', 0))} | "
                    f"WR {r.get('oos_wr', 0):.1f}% | "
                    f"P95 {r.get('mc_p95', 0):.0f} | "
                    f"Mo {r.get('prof_months', 0)}/{r.get('tot_months', 0)}"
                )
        summary_rows += (
            f"<tr>"
            f"<td><b><a href='#test-{tid}'>[{tid}]</a></b></td>"
            f"<td>{sc.get('label', tid)}</td>"
            f"<td>{risk}</td>"
            f"<td class='{v_cls}'><b>{'✅ KEEP' if verdict == 'KEEP' else '❌ REJECT'}</b></td>"
            f"<td style='font-size:11px;line-height:1.8'>{'<br>'.join(sym_cols)}</td>"
            f"<td style='font-size:11px;color:#555'>{note}</td>"
            f"</tr>"
        )

    # ── Keeper / action box ────────────────────────────────────────────────────
    if keep_ids:
        keep_str = ", ".join(keep_ids)
        combo_html = f"""
        <div class="combo-box">
          <b>✅ Passed ({len(keep_ids)}):</b> {keep_str}<br>
          <b>❌ Rejected ({len(reject_ids)}):</b> {", ".join(reject_ids)}<br><br>
          <b>Next step:</b> Flags marked KEEP have been activated in <code>config.py</code>.
          Run <code>python tests/run_backtest_report.py --days 370</code> to generate
          an updated full backtest report with the combined active config.
        </div>"""
    else:
        combo_html = """
        <div class="combo-box combo-warn">
          <b>No flags passed all 5 criteria.</b> Baseline is well-optimised — keep as-is.
        </div>"""

    # ── Nav links ──────────────────────────────────────────────────────────────
    nav_links = "".join(f'<a href="#test-{t}">[{t}]</a>' for t in all_ids)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Flag Test Report — Nifty / BankNifty {window_label}</title>
<style>
  *{{box-sizing:border-box;margin:0;padding:0}}
  body{{font-family:-apple-system,"Segoe UI",system-ui,sans-serif;font-size:13px;
       line-height:1.6;background:#fff;color:#1f2328}}
  .wrap{{max-width:1020px;margin:0 auto;padding:24px 16px}}
  h1{{font-size:20px;margin-bottom:4px}}
  h2{{font-size:15px;font-weight:700;margin:26px 0 8px;
      border-bottom:2px solid #3b82d4;padding-bottom:4px}}
  h3{{font-size:13px;font-weight:600;margin:10px 14px 4px;color:#444}}
  .muted{{color:#57606a;font-size:12px;margin-bottom:10px}}
  .note{{font-size:12px;color:#555;margin:6px 14px;padding:5px 9px;
         background:#fffde7;border-left:3px solid #f9a825;border-radius:3px}}
  table{{width:100%;border-collapse:collapse;font-size:12px;margin-bottom:8px}}
  th{{background:#f7f8fa;text-align:left;padding:5px 7px;border:1px solid #e5e7eb;
      font-weight:600;white-space:nowrap}}
  td{{padding:4px 7px;border:1px solid #e5e7eb;white-space:nowrap}}
  tr:nth-child(even) td{{background:#fafafa}}
  .pos{{color:#1a7a1a;font-weight:600}}
  .neg{{color:#b22222;font-weight:600}}
  .same{{color:#57606a;font-size:11px}}
  .test-card{{border:1px solid #e5e7eb;border-radius:6px;margin-bottom:18px;overflow:hidden}}
  .test-header{{display:flex;align-items:center;gap:10px;padding:9px 14px;flex-wrap:wrap}}
  .verdict-keep{{background:#e8f5e9;border-bottom:2px solid #43a047}}
  .verdict-reject{{background:#fde8e8;border-bottom:2px solid #e53935}}
  .test-id{{font-weight:700;font-size:14px;min-width:44px}}
  .test-label{{font-weight:600;flex:1}}
  .test-risk{{font-size:11px;color:#57606a;background:#f0f0f0;
              padding:2px 7px;border-radius:3px;white-space:nowrap}}
  .verdict-badge{{font-weight:700;font-size:13px;margin-left:auto;white-space:nowrap}}
  .check-tbl td:nth-child(2){{font-weight:600}}
  .check-pass td{{color:#1a7a1a}}
  .check-fail td{{color:#b22222}}
  .sym-pass{{background:#f3fff3!important}}
  .sym-fail{{background:#fff3f3!important}}
  .criteria-tbl td:first-child{{font-weight:600;white-space:nowrap}}
  .combo-box{{background:#f0faf0;border:1px solid #43a047;border-radius:6px;
              padding:12px 16px;margin:12px 0 18px;font-size:13px;line-height:1.8}}
  .combo-warn{{background:#fff3cd;border-color:#f9a825}}
  nav{{background:#f7f8fa;border:1px solid #e5e7eb;border-radius:6px;
       padding:8px 14px;margin-bottom:18px;display:flex;gap:8px;flex-wrap:wrap;
       align-items:center}}
  nav a{{color:#3b82d4;text-decoration:none;font-weight:500;font-size:12px;
         padding:1px 4px;border-radius:3px}}
  nav a:hover{{background:#e8f0fd}}
  .section-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(460px,1fr));gap:18px;
                 margin-bottom:24px}}
  .stat-card{{background:#f7f8fa;border:1px solid #e5e7eb;border-radius:6px;
              padding:12px 16px}}
  .stat-card h3{{margin:0 0 6px;font-size:13px;color:#3b82d4}}
  footer{{margin-top:36px;padding-top:12px;border-top:1px solid #e5e7eb;
          text-align:center;font-size:11px;color:#57606a}}
</style>
</head>
<body>
<div class="wrap">
  <h1>Optimization Flag Test Report — {window_label} Analysis Window</h1>
  <p class="muted">Generated: {generated}&nbsp;&nbsp;|&nbsp;&nbsp;
    {window_label} walk-forward · 5-min candles · Angel One live data&nbsp;&nbsp;|&nbsp;&nbsp;
    1,000 Monte Carlo simulations per test&nbsp;&nbsp;|&nbsp;&nbsp;
    {len(all_ids)} tests × {len(syms)} symbols
  </p>

  <nav>
    <b style="font-size:12px;color:#444">Jump to:</b>
    <a href="#criteria">Criteria</a>
    <a href="#baseline">Baseline</a>
    {nav_links}
    <a href="#summary">Summary</a>
  </nav>

  <section id="criteria">
    <h2>Pre-Defined Acceptance Criteria</h2>
    <p class="muted">A flag is KEPT only if ALL five criteria are met for BOTH symbols simultaneously.
      Net total points is intentionally excluded — a filter that passes all 5 criteria but reduces
      net points is still valid (fewer trades, same quality edge).</p>
    <table class="criteria-tbl" style="max-width:600px">
      <thead><tr><th>Criterion</th><th>Threshold</th></tr></thead>
      <tbody>{crit_rows}</tbody>
    </table>
  </section>

  <section id="baseline">
    <h2>Baseline (T0) — Current active config, no experimental flags</h2>
    <div style="overflow-x:auto">
    <table><thead><tr>
      <th>Symbol</th><th>Trades</th><th>WR</th><th>Net Pts</th><th>PF</th>
      <th>MDD</th><th>MCL</th><th>OOS WR</th><th>OOS PF</th>
      <th>P95 MDD</th><th>Cons.</th><th>Avg W/L</th>
      <th>EOD exits/pts</th><th>SL exits/pts</th>
    </tr></thead><tbody>{base_rows}</tbody></table>
    </div>
  </section>

  <h2>Test Results</h2>
  {test_cards}

  <section id="summary">
    <h2>Summary Verdict — All Tests</h2>
    {combo_html}
    <div style="overflow-x:auto">
    <table><thead><tr>
      <th>Test</th><th>Flag / Change</th><th>Overfit Risk</th>
      <th>Verdict</th><th>Symbol Detail</th><th>Reason</th>
    </tr></thead><tbody>{summary_rows}</tbody></table>
    </div>
  </section>

  <footer>Made with IBM Bob</footer>
</div>
</body>
</html>"""


def main():
    if not os.path.exists(IN_PATH):
        print(f"ERROR: {IN_PATH} not found.")
        print("Run: python tests/run_flag_tests.py  first.")
        sys.exit(1)

    with open(IN_PATH, encoding="utf-8") as f:
        data = json.load(f)

    html = _build_html(data)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Flag test report saved -> {OUT_PATH}")


if __name__ == "__main__":
    main()
