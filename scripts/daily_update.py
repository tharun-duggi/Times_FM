"""Daily data job run by .github/workflows/daily-update.yml.

Steps (one per time slot, local time):
  prices  - append the latest daily closes for the watchlist to data/daily_closes.csv
  report  - write a markdown summary of recent price moves to reports/
  log     - append a status line to logs/activity.log

Each step always leaves a change behind (at minimum a log line), so every
run produces one commit.

Usage: python scripts/daily_update.py {prices|report|log|pending}

"pending" prints the steps whose time slot has passed today but which have
not run yet today, so a run after the Mac wakes from sleep catches up.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
WATCHLIST = ROOT / "scripts" / "watchlist.txt"
CLOSES = ROOT / "data" / "daily_closes.csv"
REPORTS = ROOT / "reports"
LOG = ROOT / "logs" / "activity.log"
COLUMNS = ["date", "ticker", "close", "currency"]


# Hour (local time) from which each step is due.
SLOTS = {"prices": 9, "report": 15, "log": 21}
LOG_KEYS = {"prices": "prices:", "report": "report:", "log": "status:"}


def now() -> datetime:
    return datetime.now().astimezone()


def log(message: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as fh:
        fh.write(f"{now():%Y-%m-%d %H:%M %Z}  {message}\n")


def watchlist() -> list[str]:
    lines = WATCHLIST.read_text().splitlines()
    return [ln.strip().upper() for ln in lines if ln.strip() and not ln.startswith("#")]


def load_closes() -> "pd.DataFrame":
    import pandas as pd

    if CLOSES.exists():
        return pd.read_csv(CLOSES, dtype={"date": str, "ticker": str})
    return pd.DataFrame(columns=COLUMNS)


def step_prices() -> None:
    import pandas as pd
    import yfinance as yf

    rows, failed = [], []
    for ticker in watchlist():
        try:
            t = yf.Ticker(ticker)
            hist = t.history(period="5d", interval="1d", auto_adjust=True)
            if hist.empty:
                raise ValueError("no data")
            currency = (t.fast_info or {}).get("currency") if hasattr(t, "fast_info") else None
            for ts, close in hist["Close"].dropna().items():
                rows.append([ts.strftime("%Y-%m-%d"), ticker, round(float(close), 4), currency])
        except Exception as exc:  # network / unknown symbol / Yahoo throttling
            failed.append(f"{ticker} ({exc})")

    old = load_closes()
    merged = pd.concat([old, pd.DataFrame(rows, columns=COLUMNS)], ignore_index=True)
    merged = merged.drop_duplicates(["date", "ticker"], keep="last").sort_values(["date", "ticker"])
    added = len(merged) - len(old)
    CLOSES.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(CLOSES, index=False)

    msg = f"prices: {added} new rows for {len(watchlist()) - len(failed)} tickers"
    if failed:
        msg += f"; failed: {', '.join(failed)}"
    log(msg)
    print(msg)


def step_report() -> None:
    df = load_closes()
    stamp = now()
    lines = [f"# Daily market report - {stamp:%Y-%m-%d}", "", f"_Generated {stamp:%Y-%m-%d %H:%M %Z}_", ""]
    if df.empty:
        lines.append("No price data collected yet.")
    else:
        lines += ["| Ticker | Last date | Close | 1-day change | 5-day change |", "|---|---|---:|---:|---:|"]
        for ticker, g in df.sort_values("date").groupby("ticker"):
            closes = g["close"].astype(float).tolist()
            last = closes[-1]

            def pct(n: int) -> str:
                return f"{(last / closes[-1 - n] - 1) * 100:+.2f}%" if len(closes) > n else "n/a"

            lines.append(f"| {ticker} | {g['date'].iloc[-1]} | {last:,.2f} | {pct(1)} | {pct(5)} |")
    lines += ["", "Educational data only, not financial advice."]
    text = "\n".join(lines) + "\n"

    day_file = REPORTS / f"{stamp:%Y}" / f"{stamp:%m-%d}.md"
    day_file.parent.mkdir(parents=True, exist_ok=True)
    day_file.write_text(text)
    (REPORTS / "latest.md").write_text(text)
    log(f"report: wrote {day_file.relative_to(ROOT)}")
    print(f"wrote {day_file}")


def step_log() -> None:
    df = load_closes()
    days = df["date"].nunique() if not df.empty else 0
    msg = f"status: {len(df)} price rows across {days} trading days, {len(watchlist())} tickers tracked"
    log(msg)
    print(msg)


def pending() -> list[str]:
    today = f"{now():%Y-%m-%d}"
    done_lines = [ln for ln in LOG.read_text().splitlines() if ln.startswith(today)] if LOG.exists() else []
    return [
        step
        for step, hour in SLOTS.items()
        if now().hour >= hour and not any(LOG_KEYS[step] in ln for ln in done_lines)
    ]


STEPS = {"prices": step_prices, "report": step_report, "log": step_log}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in (*STEPS, "pending"):
        sys.exit(f"usage: {sys.argv[0]} {{{'|'.join(STEPS)}|pending}}")
    if sys.argv[1] == "pending":
        print(" ".join(pending()))
    else:
        STEPS[sys.argv[1]]()
