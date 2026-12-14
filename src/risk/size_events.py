"""
日Ｋ加減碼倍率（size_mult）事件層。

相對核心多單 1.0x；只在檔位改變的收盤日打標。
規則僅用 Data[<=t]，無未來函數。

設計目標（槓桿風控、降頻）：
- 減碼可以較快（保命）
- 加回要確認＋最短持有，避免 1.5x↔1.0x 天天翻
"""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd

EventKind = Literal["add", "hold", "reduce", "hard_reduce", ""]

# 檔位（由強到弱）。降頻後取消 1.8x，加碼頂多 1.5x
BUCKETS = (
    (1.5, "1.5x", "add"),
    (1.0, "1.0x", "hold"),
    (0.8, "0.8x", "reduce"),
    (0.5, "0.5x", "hard_reduce"),
)

# 非緊急升降：至少隔這麼多交易日才允許再換檔
MIN_HOLD_DAYS = 5
# 加碼／由減碼加回：原始訊號需連續這麼多日
CONFIRM_UP_DAYS = 2


def _f(v, default=np.nan) -> float:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return float(default)
    try:
        x = float(v)
    except (TypeError, ValueError):
        return float(default)
    if np.isnan(x):
        return float(default)
    return x


def _bucket_of(mult: float) -> tuple[float, str, str]:
    """對應最近檔位（向下取檔）。"""
    for level, label, kind in BUCKETS:
        if mult + 1e-9 >= level:
            return level, label, kind
    return BUCKETS[-1]


def compute_size_mult_row(
    *,
    close: float,
    ma20: float,
    ma60: float,
    ma20_slope: float,
    ret1: float,
    ret3: float,
    dd_from_high20: float,
    atr_pctile: float,
    score_b: float,
    risk_score: float,
    washout_recent: bool,
    below_ma20_streak: int = 0,
    above_ma20_streak: int = 0,
) -> float:
    """
    單日「原始」目標倍率（尚未做滯後／最短持有）。

    優先級：強減 > 早減 > 加碼 > 基準 1.0
    """
    c = _f(close)
    m20 = _f(ma20)
    m60 = _f(ma60)
    slope = _f(ma20_slope, 0.0)
    r1 = _f(ret1, 0.0)
    r3 = _f(ret3, 0.0)
    dd = _f(dd_from_high20, 0.0)
    atr_p = _f(atr_pctile, 50.0)
    b = _f(score_b, 0.0)
    risk = _f(risk_score, 0.0)

    below_ma20 = np.isfinite(c) and np.isfinite(m20) and c < m20
    below_ma60 = np.isfinite(c) and np.isfinite(m60) and c < m60
    above_ma20 = np.isfinite(c) and np.isfinite(m20) and c > m20
    above_ma60 = np.isfinite(c) and np.isfinite(m60) and c > m60
    slope_up = slope >= 0
    atr_hot = atr_p >= 85.0
    weak_3d = r3 <= -0.025
    weak_day = r1 < 0

    # 強減：深回撤／高 Risk，或跌破 MA60 且壓力明確
    if risk >= 55.0 or dd >= 0.12 or (below_ma60 and (dd >= 0.09 or weak_3d or risk >= 50.0)):
        return 0.5

    # 早減：門檻提高，避免淺回檔就降
    early_reduce = False
    if dd >= 0.09:
        early_reduce = True
    elif below_ma20_streak >= 2 and weak_3d and (dd >= 0.06 or atr_hot or b >= 14.0):
        early_reduce = True
    elif below_ma20_streak >= 3 and dd >= 0.07 and weak_day:
        early_reduce = True
    if early_reduce:
        return 0.8

    # 加碼：收緊——要站穩 MA60＋MA20，且非過熱；washout 反彈不再一碰就 1.5x
    add_ok = (
        above_ma60
        and above_ma20_streak >= 2
        and slope_up
        and r1 >= 0
        and dd <= 0.03
        and atr_p < 85.0
        and b < 14.0
        and risk < 40.0
    )
    if add_ok:
        return 1.5

    # washout 後僅在「站回 MA20 連續 ≥2 日且收復動能」才給加碼，否則維持 1.0
    if washout_recent and above_ma20_streak >= 2 and slope_up and r1 >= 0 and atr_p < 90.0 and risk < 48.0:
        if above_ma60:
            return 1.5
        return 1.0

    if above_ma20 and not below_ma60:
        return 1.0

    return 1.0


def apply_size_events(
    df: pd.DataFrame,
    *,
    washout_dd: float = 0.12,
    washout_risk: float = 55.0,
    washout_lookback: int = 20,
    min_hold_days: int = MIN_HOLD_DAYS,
    confirm_up_days: int = CONFIRM_UP_DAYS,
) -> pd.DataFrame:
    """
    在已含指標（與可選 risk／score_B）的日K上計算 size_mult／事件。

    需要欄位：close, ma20, ma60；建議：ma20_slope, ret1, high_20, atr_pctile,
    score_B, risk_score。缺欄則用保守預設。
    """
    out = df.copy()
    n = len(out)
    if n == 0:
        out["size_mult"] = []
        out["size_bucket"] = []
        out["size_label"] = []
        out["size_event"] = []
        out["size_event_kind"] = []
        return out

    c = pd.to_numeric(out["close"], errors="coerce")
    if "ret1" not in out.columns:
        out["ret1"] = c.pct_change()
    if "ret3" not in out.columns:
        out["ret3"] = c.pct_change(3)
    if "high_20" not in out.columns and "high" in out.columns:
        out["high_20"] = pd.to_numeric(out["high"], errors="coerce").rolling(20, min_periods=20).max()
    if "dd_from_high20" not in out.columns:
        h20 = pd.to_numeric(out.get("high_20"), errors="coerce")
        out["dd_from_high20"] = (h20 - c) / h20.replace(0, np.nan)

    if "atr_pctile" not in out.columns:
        if "atr14" in out.columns:
            atr_ratio = pd.to_numeric(out["atr14"], errors="coerce") / c.replace(0, np.nan)
        elif "high" in out.columns and "low" in out.columns:
            h = pd.to_numeric(out["high"], errors="coerce")
            low = pd.to_numeric(out["low"], errors="coerce")
            tr = pd.concat([(h - low), (h - c.shift()).abs(), (low - c.shift()).abs()], axis=1).max(axis=1)
            atr14 = tr.rolling(14, min_periods=14).mean()
            atr_ratio = atr14 / c.replace(0, np.nan)
        else:
            atr_ratio = pd.Series(np.nan, index=out.index)
        out["atr_pctile"] = atr_ratio.rolling(252, min_periods=60).apply(
            lambda s: pd.Series(s).rank(pct=True).iloc[-1] * 100,
            raw=False,
        )

    if "ma20_slope" not in out.columns and "ma20" in out.columns:
        m20 = pd.to_numeric(out["ma20"], errors="coerce")
        out["ma20_slope"] = m20 / m20.shift(5) - 1

    ma20 = pd.to_numeric(out["ma20"], errors="coerce") if "ma20" in out.columns else pd.Series(np.nan, index=out.index)
    below_streak = 0
    above_streak = 0
    recent_dd: list[float] = []
    recent_risk: list[float] = []
    raw_hist: list[float] = []

    mults: list[float] = []
    buckets: list[float] = []
    labels: list[str] = []
    events: list[str] = []
    kinds: list[str] = []

    prev_bucket: float | None = None
    days_in_bucket = 0

    for i in range(n):
        row = out.iloc[i]
        close = _f(row.get("close"))
        m20v = _f(ma20.iloc[i]) if i < len(ma20) else np.nan
        if np.isfinite(close) and np.isfinite(m20v):
            if close < m20v:
                below_streak += 1
                above_streak = 0
            elif close > m20v:
                above_streak += 1
                below_streak = 0
            else:
                below_streak = 0
                above_streak = 0
        else:
            below_streak = 0
            above_streak = 0

        dd = _f(row.get("dd_from_high20"), 0.0)
        risk = _f(row.get("risk_score"), 0.0)
        recent_dd.append(dd if np.isfinite(dd) else 0.0)
        recent_risk.append(risk if np.isfinite(risk) else 0.0)
        if len(recent_dd) > washout_lookback:
            recent_dd.pop(0)
            recent_risk.pop(0)
        washout_recent = max(recent_dd) >= washout_dd or max(recent_risk) >= washout_risk

        raw = compute_size_mult_row(
            close=close,
            ma20=_f(row.get("ma20")),
            ma60=_f(row.get("ma60")),
            ma20_slope=_f(row.get("ma20_slope"), 0.0),
            ret1=_f(row.get("ret1"), 0.0),
            ret3=_f(row.get("ret3"), 0.0),
            dd_from_high20=dd,
            atr_pctile=_f(row.get("atr_pctile"), 50.0),
            score_b=_f(row.get("score_B"), 0.0),
            risk_score=risk,
            washout_recent=washout_recent,
            below_ma20_streak=below_streak,
            above_ma20_streak=above_streak,
        )
        raw_bucket, _, _ = _bucket_of(raw)
        raw_hist.append(float(raw_bucket))
        if len(raw_hist) > confirm_up_days:
            raw_hist.pop(0)

        # --- 滯後狀態機 ---
        if prev_bucket is None:
            chosen = float(raw_bucket)
        else:
            emergency_down = raw_bucket + 1e-9 < prev_bucket and raw_bucket <= 0.5 + 1e-9
            soft_down = raw_bucket + 1e-9 < prev_bucket and raw_bucket <= 0.8 + 1e-9
            want_up = raw_bucket > prev_bucket + 1e-9
            confirmed_up = want_up and len(raw_hist) >= confirm_up_days and all(
                x + 1e-9 >= raw_bucket for x in raw_hist[-confirm_up_days:]
            )
            can_change = days_in_bucket >= min_hold_days

            if emergency_down:
                # 強減：立刻降，不受最短持有限制
                chosen = float(raw_bucket)
            elif soft_down and (can_change or days_in_bucket >= 3):
                # 早減：可較快，但仍至少撐 3 日（除非已滿最短持有）
                chosen = float(raw_bucket)
            elif confirmed_up and can_change:
                chosen = float(raw_bucket)
            else:
                chosen = float(prev_bucket)

        bucket, label, kind = _bucket_of(chosen)
        mults.append(float(bucket))
        buckets.append(float(bucket))
        labels.append(label)

        if prev_bucket is None:
            events.append("")
            kinds.append("")
            days_in_bucket = 1
        elif abs(bucket - prev_bucket) > 1e-9:
            events.append(label)
            kinds.append(kind)
            days_in_bucket = 1
        else:
            events.append("")
            kinds.append("")
            days_in_bucket += 1
        prev_bucket = bucket

    out["size_mult"] = mults
    out["size_bucket"] = buckets
    out["size_label"] = labels
    out["size_event"] = events
    out["size_event_kind"] = kinds
    return out


def size_mult_to_exposure(mult: float) -> float:
    """回測用：倍率 → 0～1 曝險近似（1.0x → 0.70 核心；1.5x → 0.95）。"""
    m = _f(mult, 1.0)
    if not np.isfinite(m):
        return 0.70
    return float(np.clip(0.20 + 0.50 * m, 0.05, 1.0))
