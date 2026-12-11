"""
日Ｋ加減碼倍率（size_mult）事件層。

相對核心多單 1.0x；只在檔位改變的收盤日打標。
規則僅用 Data[<=t]，無未來函數。
"""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd

EventKind = Literal["add", "hold", "reduce", "hard_reduce", ""]

# 檔位（由強到弱）；標籤用顯示字串
BUCKETS = (
    (1.8, "1.8x", "add"),
    (1.5, "1.5x", "add"),
    (1.0, "1.0x", "hold"),
    (0.8, "0.8x", "reduce"),
    (0.5, "0.5x", "hard_reduce"),
)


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
) -> float:
    """
    單日倍率（連續值，之後再量化到檔位）。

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
    atr_hot = atr_p >= 80.0
    weak_3d = r3 <= -0.02
    weak_day = r1 < 0

    # 強減：深回撤／高 Risk，或跌破 MA60 且已有壓力（避免牛市假跌破）
    if risk >= 55.0 or dd >= 0.12 or (below_ma60 and (dd >= 0.08 or weak_3d or risk >= 48.0)):
        return 0.5

    # 早減：比現行 Exposure 更靈敏，但改為複合確認（單破 MA20 不夠）
    early_reduce = False
    if dd >= 0.08:
        early_reduce = True
    elif below_ma20 and weak_3d and (dd >= 0.05 or (atr_hot and weak_day) or b >= 14.0):
        early_reduce = True
    elif below_ma20 and dd >= 0.06 and weak_day:
        early_reduce = True
    if early_reduce:
        return 0.8

    # 加碼：長線可做多 + 收復 MA20 + 動能轉正 + ATR 未極端
    long_ok = above_ma60 or washout_recent
    momentum_ok = above_ma20 and slope_up and r1 >= 0
    atr_ok = atr_p < 90.0
    if long_ok and momentum_ok and atr_ok:
        # washout 後強反彈給更高檔
        if washout_recent and r1 >= 0.02:
            return 1.8
        if washout_recent or (above_ma60 and slope_up and dd <= 0.02):
            return 1.5
        return 1.0

    # 基準：結構偏多且無減碼
    if above_ma20 and not below_ma60:
        return 1.0

    # 淺弱但不構成減碼事件檔：仍用 1.0（避免噪音減碼）
    return 1.0


def apply_size_events(
    df: pd.DataFrame,
    *,
    washout_dd: float = 0.12,
    washout_risk: float = 55.0,
    washout_lookback: int = 20,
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

    recent_dd: list[float] = []
    recent_risk: list[float] = []
    mults: list[float] = []
    buckets: list[float] = []
    labels: list[str] = []
    events: list[str] = []
    kinds: list[str] = []
    prev_bucket: float | None = None

    for i in range(n):
        row = out.iloc[i]
        dd = _f(row.get("dd_from_high20"), 0.0)
        risk = _f(row.get("risk_score"), 0.0)
        recent_dd.append(dd if np.isfinite(dd) else 0.0)
        recent_risk.append(risk if np.isfinite(risk) else 0.0)
        if len(recent_dd) > washout_lookback:
            recent_dd.pop(0)
            recent_risk.pop(0)
        washout_recent = max(recent_dd) >= washout_dd or max(recent_risk) >= washout_risk

        mult = compute_size_mult_row(
            close=_f(row.get("close")),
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
        )
        bucket, label, kind = _bucket_of(mult)
        mults.append(float(bucket))
        buckets.append(float(bucket))
        labels.append(label)

        if prev_bucket is None:
            events.append("")
            kinds.append("")
        elif abs(bucket - prev_bucket) > 1e-9:
            events.append(label)
            kinds.append(kind)
        else:
            events.append("")
            kinds.append("")
        prev_bucket = bucket

    out["size_mult"] = mults
    out["size_bucket"] = buckets
    out["size_label"] = labels
    out["size_event"] = events
    out["size_event_kind"] = kinds
    return out


def size_mult_to_exposure(mult: float) -> float:
    """回測用：倍率 → 0～1 曝險近似（1.0x → 0.70 核心；1.8x → 1.0）。"""
    m = _f(mult, 1.0)
    if not np.isfinite(m):
        return 0.70
    # 線性映射：0.5→0.35, 0.8→0.55, 1.0→0.70, 1.5→0.90, 1.8→1.00
    return float(np.clip(0.20 + 0.50 * m, 0.05, 1.0))
