/**
 * 實驗：在正式 size_mult 之上，用法人現貨／期貨／PCR 做「只准更嚴」閘控。
 * 不上正式導覽；僅 /lab/size-chip 使用。
 *
 * 原則：籌碼不發明加碼，只阻擋過熱加碼／在偏空時強制降檔。
 */

import { PCR_EXTREME, PCR_HIGH } from './optionStrikes'

const BUCKETS = [
  { mult: 1.5, label: '1.5x', kind: 'add' },
  { mult: 1.0, label: '1.0x', kind: 'hold' },
  { mult: 0.8, label: '0.8x', kind: 'reduce' },
  { mult: 0.5, label: '0.5x', kind: 'hard_reduce' },
]

function num(v) {
  if (v == null || Number.isNaN(Number(v))) return null
  return Number(v)
}

function bucketOf(mult) {
  const m = num(mult) ?? 1.0
  for (const b of BUCKETS) {
    if (m + 1e-9 >= b.mult) return b
  }
  return BUCKETS[BUCKETS.length - 1]
}

/** 當日籌碼允許的最高檔（數字越小越嚴） */
export function chipCeiling(row) {
  const spot = num(row.spot_foreign_net)
  const spot5 = num(row.spot_foreign_net_5d)
  const oiChg = num(row.fut_foreign_oi_chg)
  const pcr = num(row.opt_foreign_pcr)
  const bias = num(row.chip_bias)

  let ceiling = 1.5
  const reasons = []

  // 強空確認 → 最高 0.5x
  if ((pcr != null && pcr >= PCR_EXTREME) || (spot != null && spot <= -80 && oiChg != null && oiChg <= -1000)) {
    ceiling = Math.min(ceiling, 0.5)
    reasons.push(
      pcr != null && pcr >= PCR_EXTREME
        ? `PCR ${pcr.toFixed(2)}≥${PCR_EXTREME}`
        : `現貨≤-80億且期貨淨OI大減`,
    )
  } else if (
    (bias != null && bias <= -1.5) ||
    (pcr != null && pcr >= PCR_HIGH) ||
    (spot5 != null && spot5 <= -200)
  ) {
    ceiling = Math.min(ceiling, 0.8)
    reasons.push(
      pcr != null && pcr >= PCR_HIGH
        ? `PCR ${pcr.toFixed(2)}≥${PCR_HIGH}`
        : bias != null && bias <= -1.5
          ? `籌碼偏空 ${bias.toFixed(1)}`
          : `外資5日賣超 ${spot5.toFixed(0)}億`,
    )
  } else if (
    (bias != null && bias <= -0.5) ||
    (spot != null && spot < 0 && oiChg != null && oiChg < -500)
  ) {
    // 不允許加到 1.5x
    ceiling = Math.min(ceiling, 1.0)
    reasons.push(
      bias != null && bias <= -0.5
        ? `籌碼偏空 ${bias.toFixed(1)}，禁止加碼`
        : `現貨賣＋期貨淨空增，禁止加碼`,
    )
  }

  return { ceiling, reasons }
}

/**
 * @param {object} series dashboard series
 * @returns {{ size_mult, size_label, size_event, size_event_kind, chip_reason, stats }}
 */
export function applyChipSizeGate(series) {
  const n = series?.date?.length || 0
  const size_mult = new Array(n).fill(null)
  const size_label = new Array(n).fill(null)
  const size_event = new Array(n).fill('')
  const size_event_kind = new Array(n).fill('')
  const chip_reason = new Array(n).fill('')
  const chip_ceiling = new Array(n).fill(null)

  let tightened = 0
  let blockedAdd = 0
  let forcedCut = 0

  for (let i = 0; i < n; i += 1) {
    const base = num(series.size_mult?.[i]) ?? 1.0
    const row = {
      spot_foreign_net: series.spot_foreign_net?.[i],
      spot_foreign_net_5d: series.spot_foreign_net_5d?.[i],
      fut_foreign_oi_chg: series.fut_foreign_oi_chg?.[i],
      opt_foreign_pcr: series.opt_foreign_pcr?.[i],
      chip_bias: series.chip_bias?.[i],
    }
    const { ceiling, reasons } = chipCeiling(row)
    const gated = Math.min(base, ceiling)
    const b = bucketOf(gated)
    size_mult[i] = b.mult
    size_label[i] = b.label
    chip_ceiling[i] = ceiling
    chip_reason[i] = reasons.join('；')

    if (gated + 1e-9 < base) {
      tightened += 1
      if (base >= 1.5 - 1e-9 && gated <= 1.0 + 1e-9) blockedAdd += 1
      if (gated <= 0.8 + 1e-9 && base > gated + 1e-9) forcedCut += 1
    }

    if (i === 0) continue
    const prev = size_mult[i - 1]
    if (Math.abs(b.mult - prev) > 1e-9) {
      size_event[i] = b.label
      size_event_kind[i] = b.kind
    }
  }

  const baseEvents = countKinds(series.size_event_kind)
  const labEvents = countKinds(size_event_kind)

  return {
    size_mult,
    size_label,
    size_event,
    size_event_kind,
    chip_reason,
    chip_ceiling,
    stats: {
      days: n,
      tightenedDays: tightened,
      blockedAddDays: blockedAdd,
      forcedCutDays: forcedCut,
      baseEvents,
      labEvents,
      rules: [
        `PCR≥${PCR_EXTREME} 或（現貨≤-80億且期貨OI大減）→ 最高 0.5x`,
        `PCR≥${PCR_HIGH}／籌碼偏空≤-1.5／外資5日大賣 → 最高 0.8x`,
        `籌碼偏空≤-0.5 或現貨賣＋期貨淨空 → 禁止 1.5x`,
        '只准比正式 size_mult 更嚴，不單獨因籌碼加碼',
      ],
    },
  }
}

function countKinds(arr) {
  const out = { add: 0, reduce: 0, hard_reduce: 0, hold: 0 }
  if (!arr) return out
  for (const k of arr) {
    if (k && out[k] != null) out[k] += 1
  }
  return out
}

/** 在可見區間內粗算「減碼後 10 日是否出現 ≥1.5% 不利回撤」等簡易存活命中（實驗用，非正式十年報告） */
export function roughSurvivalHits(series, sizeMultArr, { forward = 10, mae = 0.015 } = {}) {
  const closes = series?.close || []
  const n = closes.length
  let addN = 0
  let addHit = 0
  let redN = 0
  let redHit = 0

  for (let i = 1; i < n - 1; i += 1) {
    const prev = num(sizeMultArr[i - 1])
    const cur = num(sizeMultArr[i])
    if (prev == null || cur == null) continue
    const c0 = num(closes[i])
    if (c0 == null) continue

    let minC = c0
    let lastC = c0
    const end = Math.min(n - 1, i + forward)
    for (let j = i + 1; j <= end; j += 1) {
      const c = num(closes[j])
      if (c == null) continue
      minC = Math.min(minC, c)
      lastC = c
    }
    const maeDown = (minC - c0) / c0
    const up = lastC > c0

    if (cur > prev + 1e-9) {
      addN += 1
      if (up || maeDown > -mae) addHit += 1
    } else if (cur < prev - 1e-9) {
      redN += 1
      if (maeDown <= -mae) redHit += 1
    }
  }

  return {
    addN,
    addHit,
    addRate: addN ? addHit / addN : null,
    reduceN: redN,
    reduceHit: redHit,
    reduceRate: redN ? redHit / redN : null,
    forward,
    mae,
  }
}
