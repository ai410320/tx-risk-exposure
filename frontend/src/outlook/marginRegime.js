/**
 * 台指期保證金視角：先判趨勢／盤整／轉折，再給可執行動作。
 * 建立在 playbook phase + size_mult + Exposure 之上。
 */

function num(v) {
  if (v == null || Number.isNaN(Number(v))) return null
  return Number(v)
}

/** phase.id → 市場狀態（給保證金操作者看） */
export function regimeFromPhase(phaseId) {
  switch (phaseId) {
    case 'uptrend':
      return {
        id: 'trend_up',
        label: '上升趨勢',
        tone: 'bull',
        plain: '長短線同向偏多。重點是續抱核心、回測再加，不要追高把保證金用滿。',
      }
    case 'extend_hot':
      return {
        id: 'trend_hot',
        label: '上升趨勢（過熱）',
        tone: 'bull',
        plain: '仍偏多但乖離／Risk 偏高。高檔先減槓桿，留保證金給回撤。',
      }
    case 'digest':
      return {
        id: 'chop',
        label: '盤整／消化',
        tone: 'range',
        plain: '方向不清。盤整期少做、口數偏輕，避免來回磨保證金。',
      }
    case 'pullback':
      return {
        id: 'pullback',
        label: '多頭回檔',
        tone: 'range',
        plain: '長線仍多、短線轉弱。先分清是回測整理還是翻空；不到加碼帶不追。',
      }
    case 'repair':
      return {
        id: 'repair',
        label: '反彈修復（轉折觀察）',
        tone: 'neutral',
        plain: '短線轉強但長線未定。可能是轉折，也可能是空方反彈；倉位宜輕、等站穩。',
      }
    case 'weakening':
      return {
        id: 'weaken',
        label: '轉弱／轉折向下',
        tone: 'bear',
        plain: '結構偏轉弱。優先減碼保保證金，不要用加碼攤平扛下跌段。',
      }
    case 'bear_bounce':
      return {
        id: 'bear_bounce',
        label: '空頭反彈',
        tone: 'bear',
        plain: '長線仍空下的反彈。偏技術性，不適合當新多單起漲點。',
      }
    case 'bear_base':
      return {
        id: 'bear_base',
        label: '空方震盪',
        tone: 'bear',
        plain: '下跌後震盪，築底或續跌未定。等長線改善再談加回。',
      }
    case 'downtrend':
      return {
        id: 'trend_down',
        label: '下降趨勢',
        tone: 'bear',
        plain: '長短線偏空。先降到極低曝險／空手，留保證金等結構翻多。',
      }
    default:
      return {
        id: 'unclear',
        label: '結構不明',
        tone: 'neutral',
        plain: '訊號不夠清楚。先用 Exposure 控口數，降頻操作。',
      }
  }
}

/**
 * @param {object} playbook buildPlaybook 結果
 * @param {{ sizeMult?: number|null, sizeLabel?: string|null }} size
 */
export function buildMarginPlan(playbook, size = {}) {
  if (!playbook?.phase) return null
  const regime = regimeFromPhase(playbook.phase.id)
  const exp = num(playbook.exposure)
  const expPct = exp == null ? null : Math.round(exp * 100)
  const sizeMult = num(size.sizeMult)
  const sizeLabel = size.sizeLabel || (sizeMult == null ? '—' : `${sizeMult}x`)
  const risk = num(playbook.risk) ?? 0
  const dd = num(playbook.dd)

  let action = {
    code: 'hold_core',
    label: '續抱核心',
    detail: '維持核心多單，不把保證金用滿。',
  }

  const id = playbook.phase.id
  if (id === 'downtrend' || (exp != null && exp <= 0.25)) {
    action = {
      code: 'cash',
      label: '空手／極低曝險',
      detail: '優先降碼保保證金；不猜底、不加碼攤平急殺。',
    }
  } else if (id === 'weakening' || id === 'bear_bounce' || id === 'bear_base' || (sizeMult != null && sizeMult <= 0.5)) {
    action = {
      code: 'cut',
      label: '減碼保保證金',
      detail: '先把口數降到系統允許範圍；反彈當減碼／觀望，不是加倉點。',
    }
  } else if (id === 'extend_hot' || (sizeMult != null && sizeMult <= 0.8 && id !== 'uptrend')) {
    action = {
      code: 'trim',
      label: '先減槓桿',
      detail: '高檔或轉弱初期：砍衛星／高槓桿，留保證金給回撤。',
    }
  } else if (id === 'digest' || id === 'pullback') {
    action = {
      code: 'light_chop',
      label: '盤整輕倉',
      detail: '降操作頻率；不到加碼帶不加，破防守線先降。',
    }
  } else if (id === 'repair' || (sizeMult != null && sizeMult >= 1.5 && (id === 'uptrend' || id === 'repair'))) {
    if (id === 'repair') {
      action = {
        code: 'probe',
        label: '輕倉試轉折',
        detail: '可能轉折但未確認：小部位觀察，站穩 MA60 再加。',
      }
    } else {
      action = {
        code: 'scale_in',
        label: '分批加回',
        detail: '趨勢偏多且倍率允許：依 Exposure 分批加，一次加滿禁止。',
      }
    }
  } else if (id === 'uptrend') {
    action = {
      code: 'hold_core',
      label: '趨勢續抱',
      detail: '上升段抱核心；回測均線帶再加，不追近高。',
    }
  }

  // Exposure 更嚴時覆蓋動作語氣
  if (exp != null && exp <= 0.35 && action.code !== 'cash') {
    action = {
      ...action,
      detail: `${action.detail}（Exposure 約 ${expPct}%，以系統曝險為上限。）`,
    }
  }

  const checklist = [
    `市場狀態：${regime.label}`,
    `保證金動作：${action.label}`,
    expPct == null ? '對齊系統 Exposure' : `Exposure 上限約 ${expPct}%（口數不可超過）`,
    sizeMult == null ? '尚無槓桿倍率' : `槓桿倍率 ${sizeLabel}（與 Exposure 取嚴）`,
    playbook.entry ? `加碼參考：${playbook.entry}` : null,
    playbook.exit ? `減碼／失敗線：${playbook.exit}` : null,
  ].filter(Boolean)

  const avoid = [
    '不要用加碼攤平扛整段下跌（保證金會先不夠）',
    '盤整期不要高頻進出',
    '空頭反彈不要當新多單起漲',
    'Exposure 與倍率取嚴，不取寬',
  ]

  return {
    regime,
    action,
    checklist,
    avoid,
    pathTitle: playbook.outlook?.path?.title || '—',
    pathSummary: playbook.outlook?.path?.summary || '',
    entry: playbook.entry,
    exit: playbook.exit,
    levels: playbook.levels || [],
    doNow: playbook.doNow || [],
    risk,
    exposure: exp,
    exposurePct: expPct,
    sizeMult,
    sizeLabel,
    dd,
    phaseId: id,
  }
}
