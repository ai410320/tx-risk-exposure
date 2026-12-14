#!/usr/bin/env python3
"""近十年台指期日Ｋ：加減碼事件回測（槓桿存活／回撤門檻）。

用法（專案根目錄）:
  .venv/bin/python scripts/backtest_size_events.py
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from src.backtest.engine import (  # noqa: E402
    run_exposure_backtest,
    score_size_event_hits,
    score_size_survival,
    size_event_hit_dict,
    size_survival_dict,
)
from src.data_fetcher import fetch_daily_bars  # noqa: E402
from src.risk.engine import build_risk_frame  # noqa: E402
from src.risk.size_events import apply_size_events, size_mult_to_exposure  # noqa: E402

REPORT_DIR = ROOT / "data" / "reports"
REPORT_PATH = REPORT_DIR / "size_events_10y.json"
DAILY_CACHE = ROOT / "data" / "cache" / "tx_daily_size_bt.csv"
START = "2016-01-01"


def _year_chunks(start: str, end: str) -> list[tuple[str, str]]:
    y0 = int(start[:4])
    y1 = int(end[:4])
    chunks = []
    for y in range(y0, y1 + 1):
        a = f"{y}-01-01" if y > y0 else start
        b = f"{y}-12-31" if y < y1 else end
        chunks.append((a, b))
    return chunks


def fetch_ten_year_daily(end: str | None = None, *, refresh: bool = False):
    import pandas as pd

    end = end or datetime.now().strftime("%Y-%m-%d")
    if DAILY_CACHE.exists() and not refresh:
        cached = pd.read_csv(DAILY_CACHE)
        cached["date"] = pd.to_datetime(cached["date"]).dt.tz_localize(None).dt.normalize()
        # cache 落後不超過 5 日可重用（避免每天重拉十年）
        if not cached.empty and (pd.Timestamp(end) - cached["date"].max()).days <= 5:
            print(f"use cache {DAILY_CACHE} n={len(cached)}", flush=True)
            return cached.sort_values("date").reset_index(drop=True)

    parts = []
    for a, b in _year_chunks(START, end):
        print(f"fetch {a} → {b} ...", flush=True)
        try:
            df = fetch_daily_bars(start_date=a, end_date=b, lookback_days=400, include_night=False)
        except Exception as exc:
            print(f"  warn: {exc}", flush=True)
            time.sleep(1.5)
            df = fetch_daily_bars(start_date=a, end_date=b, lookback_days=400, include_night=False)
        print(f"  rows={len(df)}", flush=True)
        if not df.empty:
            parts.append(df)
        time.sleep(0.4)
    if not parts:
        raise RuntimeError("無法取得任何 TX 日Ｋ")

    out = pd.concat(parts, ignore_index=True)
    out["date"] = pd.to_datetime(out["date"]).dt.tz_localize(None).dt.normalize()
    out = out.drop_duplicates("date").sort_values("date").reset_index(drop=True)
    DAILY_CACHE.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(DAILY_CACHE, index=False)
    print(f"wrote cache {DAILY_CACHE} n={len(out)}", flush=True)
    return out


def main() -> int:
    end = datetime.now().strftime("%Y-%m-%d")
    daily = fetch_ten_year_daily(end)
    print(f"daily span {daily['date'].min().date()} → {daily['date'].max().date()} n={len(daily)}")

    frame = build_risk_frame(daily, None, None, chip=None, include_external=False, include_chip=False)
    frame = apply_size_events(frame)
    frame["exposure"] = frame["size_mult"].map(size_mult_to_exposure)

    start_s = str(frame["date"].min().date())
    end_s = str(frame["date"].max().date())
    _, bt_sum = run_exposure_backtest(frame, start_s, end_s)
    direction_hits = score_size_event_hits(frame, forward_days=10, min_samples=30, hit_rate_floor=0.50)
    # 槓桿情境：後 10 日出現 ≥1.5% 不利回撤即視為減碼有擋到傷
    # 降頻版事件較少，樣本門檻用 20
    survival = score_size_survival(
        frame,
        bt_sum,
        forward_days=10,
        mae_threshold=0.015,
        min_samples=20,
        hit_rate_floor=0.50,
    )

    event_counts = (
        frame.loc[frame["size_event_kind"].astype(str).str.len() > 0, "size_event_kind"]
        .value_counts()
        .to_dict()
    )

    passed = bool(survival.pass_gate)
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "start": start_s,
        "end": end_s,
        "n_days": int(len(frame)),
        "event_counts": {str(k): int(v) for k, v in event_counts.items()},
        "gate_mode": "leverage_survival",
        "survival": size_survival_dict(survival),
        "direction_hits_reference": size_event_hit_dict(direction_hits),
        "pass": passed,
        "backtest": {
            "cagr_bh": bt_sum.cagr_bh,
            "cagr_strat": bt_sum.cagr_strat,
            "mdd_bh": bt_sum.mdd_bh,
            "mdd_strat": bt_sum.mdd_strat,
            "sharpe_bh": bt_sum.sharpe_bh,
            "sharpe_strat": bt_sum.sharpe_strat,
            "end_mult_bh": bt_sum.end_mult_bh,
            "end_mult_strat": bt_sum.end_mult_strat,
        },
        "gate": {
            "mode": "leverage_survival",
            "rule": survival.rule,
        },
        "note": (
            "過關：可將 size_mult／size_event 接入總覽日Ｋ。"
            if passed
            else "不過關：僅保留本報告，不接入正式 UI。"
        ),
        "integration": "pending_ui" if passed else "skipped",
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"wrote {REPORT_PATH}")
    return 0 if passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
