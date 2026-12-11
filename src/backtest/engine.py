"""簡化回測：訊號 t 收盤 → 曝險用於 t+1 報酬。"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd


@dataclass
class BacktestSummary:
    start: str
    end: str
    cagr_bh: float
    cagr_strat: float
    mdd_bh: float
    mdd_strat: float
    sharpe_bh: float
    sharpe_strat: float
    end_mult_bh: float
    end_mult_strat: float


@dataclass
class SizeEventHitSummary:
    forward_days: int
    add_n: int
    add_hits: int
    add_hit_rate: float
    reduce_n: int
    reduce_hits: int
    reduce_hit_rate: float
    min_samples: int
    pass_gate: bool


@dataclass
class SizeSurvivalSummary:
    """槓桿多單風控視角：回撤／存活，不是猜漲跌。"""

    forward_days: int
    mae_threshold: float
    add_n: int
    add_hits: int
    add_hit_rate: float
    reduce_n: int
    reduce_hits: int
    reduce_hit_rate: float
    min_samples: int
    mdd_bh: float
    mdd_strat: float
    sharpe_bh: float
    sharpe_strat: float
    mdd_improved: bool
    sharpe_ok: bool
    events_ok: bool
    pass_gate: bool
    rule: str


def _stats(rets: pd.Series) -> tuple[float, float, float, float]:
    rets = rets.dropna()
    if rets.empty:
        return float("nan"), float("nan"), float("nan"), float("nan")
    eq = (1 + rets).cumprod()
    dd = eq / eq.cummax() - 1
    years = max(len(rets) / 252, 1e-9)
    cagr = float(eq.iloc[-1] ** (1 / years) - 1)
    vol = float(rets.std() * np.sqrt(252))
    sharpe = float(rets.mean() * 252 / vol) if vol else float("nan")
    return cagr, float(dd.min()), sharpe, float(eq.iloc[-1])


def run_exposure_backtest(frame: pd.DataFrame, start: str, end: str) -> tuple[pd.DataFrame, BacktestSummary]:
    """
    frame 需含 date, close, exposure。
    報酬近似：close-to-close（無開盤價時的務實近似；正式應改 t+1 open）。
    """
    df = frame.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.normalize()
    df = df[(df["date"] >= start) & (df["date"] <= end)].sort_values("date").reset_index(drop=True)
    df["ret"] = pd.to_numeric(df["close"], errors="coerce").pct_change()
    df["strat_ret"] = df["exposure"].shift(1) * df["ret"]
    df["bh_equity"] = (1 + df["ret"].fillna(0)).cumprod()
    df["strat_equity"] = (1 + df["strat_ret"].fillna(0)).cumprod()

    cagr_bh, mdd_bh, sharpe_bh, end_bh = _stats(df["ret"])
    cagr_s, mdd_s, sharpe_s, end_s = _stats(df["strat_ret"])
    summary = BacktestSummary(
        start=start,
        end=end,
        cagr_bh=cagr_bh,
        cagr_strat=cagr_s,
        mdd_bh=mdd_bh,
        mdd_strat=mdd_s,
        sharpe_bh=sharpe_bh,
        sharpe_strat=sharpe_s,
        end_mult_bh=end_bh,
        end_mult_strat=end_s,
    )
    return df, summary


def score_size_event_hits(
    frame: pd.DataFrame,
    *,
    forward_days: int = 10,
    min_samples: int = 30,
    hit_rate_floor: float = 0.50,
) -> SizeEventHitSummary:
    """
    加減碼事件後 N 日命中率。
    加碼勝：close[t+N] > close[t]
    減碼勝：close[t+N] < close[t]（含 hard_reduce）
    """
    df = frame.copy().reset_index(drop=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    kinds = df["size_event_kind"].fillna("").astype(str)
    n = len(df)
    add_n = add_hits = 0
    reduce_n = reduce_hits = 0

    for i in range(n):
        kind = kinds.iloc[i]
        if not kind or kind == "hold":
            continue
        j = i + forward_days
        if j >= n:
            continue
        c0 = close.iloc[i]
        c1 = close.iloc[j]
        if pd.isna(c0) or pd.isna(c1):
            continue
        if kind == "add":
            add_n += 1
            if float(c1) > float(c0):
                add_hits += 1
        elif kind in ("reduce", "hard_reduce"):
            reduce_n += 1
            if float(c1) < float(c0):
                reduce_hits += 1

    add_rate = float(add_hits / add_n) if add_n else float("nan")
    reduce_rate = float(reduce_hits / reduce_n) if reduce_n else float("nan")
    pass_gate = (
        add_n >= min_samples
        and reduce_n >= min_samples
        and add_rate >= hit_rate_floor
        and reduce_rate >= hit_rate_floor
    )
    return SizeEventHitSummary(
        forward_days=forward_days,
        add_n=add_n,
        add_hits=add_hits,
        add_hit_rate=add_rate,
        reduce_n=reduce_n,
        reduce_hits=reduce_hits,
        reduce_hit_rate=reduce_rate,
        min_samples=min_samples,
        pass_gate=bool(pass_gate),
    )


def size_event_hit_dict(summary: SizeEventHitSummary) -> dict:
    return asdict(summary)


def _forward_mae(close: pd.Series, low: pd.Series | None, i: int, forward_days: int) -> float:
    """從訊號收盤起算，未來 N 日最大不利幅度（≤0）。用 low 若有，否則用 close。"""
    j = min(i + forward_days, len(close) - 1)
    if j <= i:
        return float("nan")
    c0 = close.iloc[i]
    if pd.isna(c0) or float(c0) <= 0:
        return float("nan")
    window = None
    if low is not None:
        window = pd.to_numeric(low.iloc[i + 1 : j + 1], errors="coerce")
    if window is None or window.isna().all():
        window = pd.to_numeric(close.iloc[i + 1 : j + 1], errors="coerce")
    if window.isna().all():
        return float("nan")
    return float(window.min() / float(c0) - 1.0)


def score_size_survival(
    frame: pd.DataFrame,
    bt_summary: BacktestSummary,
    *,
    forward_days: int = 10,
    mae_threshold: float = 0.02,
    min_samples: int = 30,
    hit_rate_floor: float = 0.50,
) -> SizeSurvivalSummary:
    """
    槓桿存活門檻：
    1) 策略 MDD 浅於抱牢，且 Sharpe ≥ 抱牢
    2) 減碼事件：後 N 日出現 ≥ mae_threshold 的不利回撤（減碼擋得到傷）
    3) 加碼事件：後 N 日收漲，或不利回撤淺於 mae_threshold（加碼沒立刻被打爆）
    """
    df = frame.copy().reset_index(drop=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce") if "low" in df.columns else None
    kinds = df["size_event_kind"].fillna("").astype(str)
    n = len(df)

    add_n = add_hits = 0
    reduce_n = reduce_hits = 0
    for i in range(n):
        kind = kinds.iloc[i]
        if not kind or kind == "hold":
            continue
        j = i + forward_days
        if j >= n:
            continue
        c0 = close.iloc[i]
        c1 = close.iloc[j]
        if pd.isna(c0) or pd.isna(c1):
            continue
        mae = _forward_mae(close, low, i, forward_days)
        if np.isnan(mae):
            continue

        if kind == "add":
            add_n += 1
            # 加碼存活：後來有賺，或沒被立刻打出大回撤
            if float(c1) > float(c0) or mae > -mae_threshold:
                add_hits += 1
        elif kind in ("reduce", "hard_reduce"):
            reduce_n += 1
            # 減碼有用：後續確實出現值得躲避的回撤
            if mae <= -mae_threshold:
                reduce_hits += 1

    add_rate = float(add_hits / add_n) if add_n else float("nan")
    reduce_rate = float(reduce_hits / reduce_n) if reduce_n else float("nan")
    mdd_improved = bool(bt_summary.mdd_strat > bt_summary.mdd_bh)  # 較不負
    sharpe_ok = bool(
        np.isfinite(bt_summary.sharpe_strat)
        and np.isfinite(bt_summary.sharpe_bh)
        and bt_summary.sharpe_strat + 1e-12 >= bt_summary.sharpe_bh
    )
    events_ok = (
        add_n >= min_samples
        and reduce_n >= min_samples
        and add_rate >= hit_rate_floor
        and reduce_rate >= hit_rate_floor
    )
    pass_gate = bool(mdd_improved and sharpe_ok and events_ok)
    rule = (
        f"MDD_strat>MDD_bh & Sharpe_strat>=Sharpe_bh; "
        f"reduce: fwd{forward_days}d MAE<=-{mae_threshold:.1%}; "
        f"add: fwd close up OR MAE>-{mae_threshold:.1%}; both hit>={hit_rate_floor:.0%} n>={min_samples}"
    )
    return SizeSurvivalSummary(
        forward_days=forward_days,
        mae_threshold=mae_threshold,
        add_n=add_n,
        add_hits=add_hits,
        add_hit_rate=add_rate,
        reduce_n=reduce_n,
        reduce_hits=reduce_hits,
        reduce_hit_rate=reduce_rate,
        min_samples=min_samples,
        mdd_bh=float(bt_summary.mdd_bh),
        mdd_strat=float(bt_summary.mdd_strat),
        sharpe_bh=float(bt_summary.sharpe_bh),
        sharpe_strat=float(bt_summary.sharpe_strat),
        mdd_improved=mdd_improved,
        sharpe_ok=sharpe_ok,
        events_ok=events_ok,
        pass_gate=pass_gate,
        rule=rule,
    )


def size_survival_dict(summary: SizeSurvivalSummary) -> dict:
    return asdict(summary)
