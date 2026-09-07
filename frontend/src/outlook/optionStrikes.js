/**
 * 台指選擇權（TXO）參考履約價：依現價推 ATM／±2%／±5%。
 * 僅供對照，不是跟單下單訊號。
 */

export const PCR_LOW = 0.88
export const PCR_HIGH = 1.85
export const PCR_EXTREME = 2.25

/** TXO 常見間距：近價多為 100 點 */
export function roundStrike(price, step = 100) {
  if (price == null || !Number.isFinite(Number(price)) || Number(price) <= 0) return null
  const s = Math.max(1, Number(step) || 100)
  return Math.round(Number(price) / s) * s
}

export function buildStrikeLadder(spot, step = 100) {
  const px = Number(spot)
  if (!Number.isFinite(px) || px <= 0) return null
  const atm = roundStrike(px, step)
  if (atm == null) return null
  return {
    spot: Math.round(px),
    step,
    atm,
    callSoft: roundStrike(px * 1.02, step), // 淺價外 Call
    callFar: roundStrike(px * 1.05, step),
    putSoft: roundStrike(px * 0.98, step), // 淺價外 Put
    putFar: roundStrike(px * 0.95, step),
  }
}

/**
 * PCR 解讀（外資 Put 多方 OI / Call 多方 OI）
 * 低 PCR ≠ 自動「跟法人買 Call」
 */
export function interpretPcr(pcr) {
  const v = pcr == null || Number.isNaN(Number(pcr)) ? null : Number(pcr)
  if (v == null) {
    return {
      zone: 'unknown',
      label: 'PCR 無資料',
      tone: 'neutral',
      summary: '尚無外資選擇權 PCR，先看現貨／期貨同向與走勢判讀。',
      callHint: '先不要用 PCR 決定 Call／Put。',
    }
  }
  if (v >= PCR_EXTREME) {
    return {
      zone: 'extreme',
      label: `PCR ${v.toFixed(2)}｜極端偏高（≥${PCR_EXTREME}）`,
      tone: 'bear',
      summary: '賣權避險／恐慌偏重。系統會壓低多單曝險；這比較像「避險湧入」，不是單純空頭跟單訊號。',
      callHint: '不適合追 Call；若有多單先跟 Exposure 降碼，Put 頂多當避險保費。',
    }
  }
  if (v >= PCR_HIGH) {
    return {
      zone: 'high',
      label: `PCR ${v.toFixed(2)}｜偏高（≥${PCR_HIGH}）`,
      tone: 'bear',
      summary: '賣權相對買權偏多。回測後續偏弱、回撤偏深；偏「避險重」而非「該買 Call」。',
      callHint: '不加 Call；多單先防守，Put 僅小部位避險。',
    }
  }
  if (v <= PCR_LOW) {
    return {
      zone: 'low',
      label: `PCR ${v.toFixed(2)}｜偏低（≤${PCR_LOW}）`,
      tone: 'bull',
      summary:
        '買權配置相對多、避險偏少。回測後續偏強機率較高，但這是「氛圍偏多／避險少」，不是交易所告訴你該買哪個履約價。',
      callHint:
        '若走勢仍是長多／盤整偏多，可用「淺價外或平值 Call」當衛星加碼，不要因低 PCR 就追遠價外。高檔擁擠時仍防回撤。',
    }
  }
  return {
    zone: 'mid',
    label: `PCR ${v.toFixed(2)}｜中性區`,
    tone: 'neutral',
    summary: '介於 P20～P80，訊號弱。方向以均線結構、Risk／Exposure、現貨＋期貨是否同向為主。',
    callHint: 'PCR 中性時，Call／Put 都不要當主訊號；需要加碼看回測均線帶，需要避險看 Risk。',
  }
}

export function optionPlayRows(ladder, pcrInfo) {
  if (!ladder) return []
  const lowPcr = pcrInfo?.zone === 'low'
  return [
    {
      side: 'Call',
      strike: ladder.atm,
      style: '平值 ATM',
      role: lowPcr ? '衛星加碼首選（較穩、權利金較貴）' : '方向不明確時較不適合追',
      risk: '時間價值仍會耗損；勝率相對遠價外高、倍數較小',
    },
    {
      side: 'Call',
      strike: ladder.callSoft,
      style: '淺價外 +2%',
      role: lowPcr ? '可接受的加碼帶（槓桿略高）' : '僅在明確長多＋回測再考慮',
      risk: '需指數再漲約 2% 才進價內；近月耗損快',
    },
    {
      side: 'Call',
      strike: ladder.callFar,
      style: '遠價外 +5%',
      role: '不建議因低 PCR 跟買（彩票單）',
      risk: '最便宜也最易歸零；「賺比較多」前提是大漲且方向猜對',
    },
    {
      side: 'Put',
      strike: ladder.atm,
      style: '平值 ATM',
      role: '多單避險保費（降曝險用），非跟空',
      risk: '盤整期保費常耗光；部位宜小',
    },
    {
      side: 'Put',
      strike: ladder.putSoft,
      style: '淺價外 −2%',
      role: '較便宜的避險；高檔／PCR 偏高時才較有意義',
      risk: '保護力較 ATM 弱，需較大跌才有價值',
    },
    {
      side: 'Put',
      strike: ladder.putFar,
      style: '遠價外 −5%',
      role: '極便宜避險／尾端風險，不是主策略',
      risk: '多數時候歸零',
    },
  ]
}
