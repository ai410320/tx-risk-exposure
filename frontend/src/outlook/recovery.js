/**
 * 防守 → 回補：依虧損幅度、可接受口數與當日 playbook／Exposure 產出檢查清單。
 * 不是獲利保證；用來避免討本與口數失控。
 */

const STORAGE_KEY = 'txRecoveryPlan_v1'

export function loadRecoveryInputs() {
  try {
    const raw = typeof localStorage !== 'undefined' ? localStorage.getItem(STORAGE_KEY) : null
    if (!raw) return defaultRecoveryInputs()
    const parsed = JSON.parse(raw)
    return {
      equity: clampNum(parsed.equity, 0, 1e9, 500000),
      drawdownPct: clampNum(parsed.drawdownPct, 0, 100, 15),
      maxLots: clampNum(parsed.maxLots, 1, 50, 2),
      riskPerTradePct: clampNum(parsed.riskPerTradePct, 0.25, 5, 1),
    }
  } catch {
    return defaultRecoveryInputs()
  }
}

export function saveRecoveryInputs(inputs) {
  if (typeof localStorage === 'undefined') return
  localStorage.setItem(STORAGE_KEY, JSON.stringify(inputs))
}

function defaultRecoveryInputs() {
  return {
    equity: 500000,
    drawdownPct: 15,
    maxLots: 2,
    riskPerTradePct: 1,
  }
}

function clampNum(v, min, max, fallback) {
  const n = Number(v)
  if (!Number.isFinite(n)) return fallback
  return Math.min(max, Math.max(min, n))
}

function roundLots(n) {
  if (!Number.isFinite(n) || n <= 0) return 0
  return Math.max(0, Math.round(n * 10) / 10)
}

/** 依帳損深度給防守節奏（不是行情預測） */
function severityFromDrawdown(ddPct) {
  if (ddPct >= 25) {
    return {
      id: 'severe',
      label: '重度回撤',
      tone: 'bear',
      rule: '先把操作當「保本＋修復」，禁止加槓桿討本；單筆風險先壓到 0.5%。',
      lotCapMult: 0.35,
      riskCap: 0.5,
    }
  }
  if (ddPct >= 12) {
    return {
      id: 'moderate',
      label: '中度回撤',
      tone: 'range',
      rule: '目標改成「止住曲線下滑」；口數跟 Exposure，不加碼攤平急殺。',
      lotCapMult: 0.55,
      riskCap: 0.75,
    }
  }
  if (ddPct >= 5) {
    return {
      id: 'mild',
      label: '輕度回撤',
      tone: 'neutral',
      rule: '仍可依系統做，但衛星倉／高槓桿先砍，核心跟 Exposure。',
      lotCapMult: 0.75,
      riskCap: 1,
    }
  }
  return {
    id: 'light',
    label: '小幅回撤／持平',
    tone: 'bull',
    rule: '維持正常紀律即可；不要為了「賺快一點」放大口數。',
    lotCapMult: 1,
    riskCap: 1,
  }
}

/** playbook phase → 回補階段 */
function stageFromPhase(phaseId) {
  if (phaseId === 'downtrend' || phaseId === 'weakening') {
    return {
      id: 'defend',
      label: '① 防守期',
      goal: '先止血：空手或極低曝險，不猜底、不追空當主策略。',
    }
  }
  if (phaseId === 'bear_bounce' || phaseId === 'bear_base') {
    return {
      id: 'observe',
      label: '② 觀察期',
      goal: '反彈當空方回補／震盪；只記點位與籌碼，不加滿多單。',
    }
  }
  if (phaseId === 'repair' || phaseId === 'digest' || phaseId === 'pullback') {
    return {
      id: 'probe',
      label: '③ 試單／分批回補',
      goal: '結構開始修復才用小部位試多；收盤站穩再加，失敗立刻縮回。',
    }
  }
  if (phaseId === 'uptrend' || phaseId === 'extend_hot') {
    return {
      id: 'recover',
      label: '④ 修復加回',
      goal: '趨勢轉多後才把曝險拉回系統建議；過熱段只抱核心、不加追價。',
    }
  }
  return {
    id: 'observe',
    label: '② 觀察期',
    goal: '方向不清時降頻，等均線與 Exposure 同時改善。',
  }
}

/**
 * @param {object} playbook buildPlaybook 回傳
 * @param {object} inputs { equity, drawdownPct, maxLots, riskPerTradePct }
 */
export function buildRecoveryPlan(playbook, inputs) {
  const equity = clampNum(inputs?.equity, 0, 1e9, 500000)
  const drawdownPct = clampNum(inputs?.drawdownPct, 0, 100, 15)
  const maxLots = clampNum(inputs?.maxLots, 1, 50, 2)
  const riskPerTradePct = clampNum(inputs?.riskPerTradePct, 0.25, 5, 1)

  const severity = severityFromDrawdown(drawdownPct)
  const stage = stageFromPhase(playbook?.phase?.id)
  const exp = Number(playbook?.exposure)
  const expPct = Number.isFinite(exp) ? Math.round(exp * 100) : null
  const effectiveRiskPct = Math.min(riskPerTradePct, severity.riskCap)

  // 口數：系統 Exposure × 帳損縮放 × 自訂上限
  const expFrac = Number.isFinite(exp) ? Math.min(1, Math.max(0, exp)) : 0
  const softCap = maxLots * severity.lotCapMult
  let suggestedLots = roundLots(softCap * expFrac)

  if (stage.id === 'defend') suggestedLots = 0
  else if (stage.id === 'observe') suggestedLots = Math.min(suggestedLots, roundLots(softCap * 0.25))
  else if (stage.id === 'probe') suggestedLots = Math.min(suggestedLots, roundLots(softCap * 0.5))

  // 至少在 probe/recover 且 Exposure>0 時給到 0.5 口概念（用「半倉」語意）
  if (suggestedLots > 0 && suggestedLots < 0.5 && (stage.id === 'probe' || stage.id === 'recover')) {
    suggestedLots = 0.5
  }
  if (suggestedLots > maxLots) suggestedLots = maxLots

  const lossAmt = (equity * drawdownPct) / 100
  const riskBudget = (equity * effectiveRiskPct) / 100

  const checks = buildChecks({
    stage,
    severity,
    playbook,
    expPct,
    suggestedLots,
    maxLots,
    effectiveRiskPct,
  })

  const donts = [
    '不要用「虧多少就下更大口」討本',
    '不要在下降段／空頭反彈滿倉做多',
    '不要把遠價外選擇權當賺回工具',
    '單日連續加碼超過計畫口數就停手',
  ]

  return {
    severity,
    stage,
    expPct,
    suggestedLots,
    softCap: roundLots(softCap),
    maxLots,
    equity,
    drawdownPct,
    lossAmt,
    riskBudget,
    effectiveRiskPct,
    checks,
    donts,
    summary: summaryLine(stage, severity, suggestedLots, expPct),
  }
}

function summaryLine(stage, severity, lots, expPct) {
  const expTxt = expPct == null ? '—' : `${expPct}%`
  if (lots <= 0) {
    return `現階段：${stage.label}（${severity.label}）。建議口數 0；Exposure ${expTxt}，先完成防守檢查。`
  }
  return `現階段：${stage.label}（${severity.label}）。建議操作口數約 ${lots}（上限已依回撤縮放）；Exposure ${expTxt}。`
}

function buildChecks({ stage, severity, playbook, expPct, suggestedLots, maxLots, effectiveRiskPct }) {
  const phaseLabel = playbook?.phase?.label || '—'
  const stance = playbook?.stance?.label || '—'
  const entry = playbook?.entry || '—'
  const ma60 = playbook?.levels?.find((l) => l.key === 'hold')?.value
  const addBand = playbook?.levels?.find((l) => l.key === 'add')?.value

  const common = [
    {
      id: 'no_revenge',
      doneHint: false,
      text: `確認今日不是討本單：單筆風險 ≤ 帳戶 ${effectiveRiskPct}%`,
    },
    {
      id: 'follow_exp',
      doneHint: expPct != null && expPct <= 50,
      text:
        expPct == null
          ? '對齊系統 Exposure（本日無曝險數字時先空手／極輕）'
          : `對齊系統 Exposure（目前約 ${expPct}%）；實際口數 ≤ ${suggestedLots}／上限 ${maxLots}`,
    },
    {
      id: 'phase_ok',
      doneHint: true,
      text: `情勢＝${phaseLabel}｜操作＝${stance}｜回補階段＝${stage.label}`,
    },
  ]

  if (stage.id === 'defend') {
    return [
      ...common,
      { id: 'flat', doneHint: suggestedLots === 0, text: '多單降至 0 或僅剩極小殘倉；反彈不加碼' },
      { id: 'watch', doneHint: false, text: `只記錄：近低、MA20／MA60（防守約 ${ma60 ?? '—'}）、外資期貨空單是否續增` },
      { id: 'severity_rule', doneHint: false, text: severity.rule },
    ]
  }

  if (stage.id === 'observe') {
    return [
      ...common,
      { id: 'no_full_long', doneHint: suggestedLots <= maxLots * 0.25, text: '反彈／震盪：不加滿多；口數壓在試單級' },
      { id: 'levels', doneHint: false, text: `觀察能否站回 MA20，再挑戰 MA60（約 ${ma60 ?? '—'}）` },
      { id: 'chip', doneHint: false, text: '籌碼僅輔助：空單回補或 PCR 極端緩解再當加分，不是進場鍵' },
      { id: 'severity_rule', doneHint: false, text: severity.rule },
    ]
  }

  if (stage.id === 'probe') {
    return [
      ...common,
      {
        id: 'entry_band',
        doneHint: false,
        text: `只在劇本進場帶試單：${entry}${addBand && addBand !== '—' ? `（加碼帶 ${addBand}）` : ''}`,
      },
      {
        id: 'size',
        doneHint: suggestedLots > 0,
        text: `試單口數約 ${suggestedLots}（≤ 回撤縮放後上限）；收盤站穩才考慮第二筆`,
      },
      {
        id: 'fail_fast',
        doneHint: false,
        text: `失敗線：日收再失 MA60（約 ${ma60 ?? '—'}）→ 縮回防守，不加碼攤平`,
      },
      { id: 'severity_rule', doneHint: false, text: severity.rule },
    ]
  }

  // recover
  return [
    ...common,
    {
      id: 'scale_in',
      doneHint: suggestedLots > 0,
      text: `依 Exposure 分批加回，目標口數約 ${suggestedLots}；一次加滿禁止`,
    },
    {
      id: 'no_chase',
      doneHint: playbook?.phase?.id !== 'extend_hot',
      text:
        playbook?.phase?.id === 'extend_hot'
          ? '上升段過熱：只抱核心、砍衛星／追價單'
          : `回測加碼帶再加（${addBand ?? 'MA20～MA60'}），不追近高`,
    },
    {
      id: 'trail',
      doneHint: false,
      text: `續抱防守：日收有效跌破 MA60（約 ${ma60 ?? '—'}）先降回系統曝險`,
    },
    { id: 'severity_rule', doneHint: false, text: severity.rule },
  ]
}
