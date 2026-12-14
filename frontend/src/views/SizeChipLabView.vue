<script setup>
import { computed, ref, watch } from 'vue'
import { useDashboardStore } from '../stores/dashboard'
import BaseChart from '../components/BaseChart.vue'
import { fmt, sizeSizingOption } from '../charts/options'
import { useNarrow } from '../charts/useNarrow'
import { applyChipSizeGate, roughSurvivalHits } from '../outlook/sizeChipExperiment'

const store = useDashboardStore()
const narrow = useNarrow()
const chartDates = computed(() => store.chartDatesFrom(store.series?.date || []))
const windowSize = computed(() => chartDates.value.length)
const selectedDate = ref('')

watch(
  chartDates,
  (dates) => {
    if (!dates.length) {
      selectedDate.value = ''
      return
    }
    if (!dates.includes(selectedDate.value)) selectedDate.value = dates.at(-1)
  },
  { immediate: true },
)

const gated = computed(() => {
  if (!store.series?.date?.length) return null
  return applyChipSizeGate(store.series)
})

const labSeries = computed(() => {
  if (!store.series || !gated.value) return null
  return {
    ...store.series,
    size_mult_base: store.series.size_mult,
    size_mult: gated.value.size_mult,
    size_label: gated.value.size_label,
    size_event: gated.value.size_event,
    size_event_kind: gated.value.size_event_kind,
  }
})

const selectedIndex = computed(() => {
  if (!selectedDate.value || !store.series?.date) return -1
  return store.series.date.indexOf(selectedDate.value)
})

function at(key) {
  const i = selectedIndex.value
  if (i < 0) return null
  return store.series[key]?.[i] ?? null
}

const baseMult = computed(() => {
  const v = at('size_mult')
  return v == null ? null : Number(v)
})
const labMult = computed(() => {
  const i = selectedIndex.value
  if (i < 0 || !gated.value) return null
  return gated.value.size_mult[i]
})
const labLabel = computed(() => {
  const i = selectedIndex.value
  if (i < 0 || !gated.value) return null
  return gated.value.size_label[i]
})
const labReason = computed(() => {
  const i = selectedIndex.value
  if (i < 0 || !gated.value) return ''
  return gated.value.chip_reason[i] || ''
})
const ceiling = computed(() => {
  const i = selectedIndex.value
  if (i < 0 || !gated.value) return null
  return gated.value.chip_ceiling[i]
})

const option = computed(() =>
  labSeries.value
    ? sizeSizingOption(labSeries.value, selectedDate.value, windowSize.value, narrow.value)
    : null,
)

const baseHits = computed(() => {
  if (!store.series?.date?.length) return null
  return roughSurvivalHits(store.series, store.series.size_mult)
})
const labHits = computed(() => {
  if (!store.series?.date?.length || !gated.value) return null
  return roughSurvivalHits(store.series, gated.value.size_mult)
})

const recentDiffs = computed(() => {
  if (!store.series?.date?.length || !gated.value) return []
  const s = store.series
  const g = gated.value
  const out = []
  for (let i = s.date.length - 1; i >= 0 && out.length < 25; i -= 1) {
    const base = Number(s.size_mult?.[i])
    const lab = Number(g.size_mult[i])
    if (!Number.isFinite(base) || !Number.isFinite(lab)) continue
    if (Math.abs(base - lab) < 1e-9 && !g.size_event[i]) continue
    if (Math.abs(base - lab) < 1e-9) continue
    out.push({
      date: s.date[i],
      base: `${base.toFixed(1)}x`,
      lab: g.size_label[i],
      reason: g.chip_reason[i] || '—',
      close: s.close?.[i],
      pcr: s.opt_foreign_pcr?.[i],
      spot: s.spot_foreign_net?.[i],
    })
  }
  return out
})

function pickDate(date) {
  if (typeof date === 'string' && chartDates.value.includes(date)) selectedDate.value = date
}

function onChartClick(params) {
  if (params?.componentType && params.componentType !== 'series') return
  let date = params?.name
  if (typeof date !== 'string' && params?.dataIndex != null) {
    date = chartDates.value[params.dataIndex]
  }
  if (typeof date === 'string' && !chartDates.value.includes(date) && Array.isArray(params?.value)) {
    date = params.value[0]
  }
  pickDate(date)
}

function onAxisClick({ date }) {
  pickDate(date)
}

function pct(rate) {
  if (rate == null || Number.isNaN(rate)) return '—'
  return `${(rate * 100).toFixed(0)}%`
}
</script>

<template>
  <div class="lab-banner">實驗頁 · 不在導覽列 · 網址 <code>/lab/size-chip</code></div>
  <h2 class="page-title">籌碼閘控加減碼（實驗）</h2>
  <p class="page-cap">
    在正式 <strong>size_mult</strong> 上疊法人現貨／期貨／PCR，只准更嚴、不准因籌碼單獨加碼。
    對照線＝正式倍率；標籤＝閘控後。非正式策略，非正式十年報告。
  </p>

  <div class="toolbar">
    <label>
      查看日期
      <select v-model="selectedDate">
        <option v-for="d in chartDates" :key="d" :value="d">{{ d }}</option>
      </select>
    </label>
    <button type="button" class="linkish" :disabled="!chartDates.length" @click="selectedDate = chartDates.at(-1)">
      跳到最新
    </button>
  </div>

  <div v-if="gated" class="metrics">
    <div class="metric">
      <div class="label">正式倍率</div>
      <div class="value">{{ baseMult == null ? '—' : `${baseMult.toFixed(1)}x` }}</div>
    </div>
    <div class="metric">
      <div class="label">閘控後</div>
      <div class="value">{{ labLabel || '—' }}</div>
    </div>
    <div class="metric">
      <div class="label">籌碼天花板</div>
      <div class="value">{{ ceiling == null ? '—' : `${Number(ceiling).toFixed(1)}x` }}</div>
    </div>
    <div class="metric">
      <div class="label">外資現貨</div>
      <div class="value" style="font-size:16px">{{ at('spot_foreign_net') == null ? '—' : `${Number(at('spot_foreign_net')).toFixed(1)}億` }}</div>
    </div>
    <div class="metric">
      <div class="label">期貨淨OI變化</div>
      <div class="value" style="font-size:16px">{{ at('fut_foreign_oi_chg') == null ? '—' : fmt(at('fut_foreign_oi_chg')) }}</div>
    </div>
    <div class="metric">
      <div class="label">外資 PCR</div>
      <div class="value">{{ at('opt_foreign_pcr') == null ? '—' : Number(at('opt_foreign_pcr')).toFixed(2) }}</div>
    </div>
  </div>
  <p v-if="labReason" class="page-cap">本日閘控原因：{{ labReason }}</p>
  <p v-else-if="labMult != null && baseMult != null && Math.abs(labMult - baseMult) < 1e-9" class="page-cap">
    本日籌碼未壓過正式倍率。
  </p>

  <div v-if="gated" class="card">
    <h3>實驗規則</h3>
    <ul class="rules">
      <li v-for="(r, i) in gated.stats.rules" :key="i">{{ r }}</li>
    </ul>
    <div class="metrics" style="margin-top:12px">
      <div class="metric">
        <div class="label">被壓嚴天數</div>
        <div class="value">{{ gated.stats.tightenedDays }}</div>
      </div>
      <div class="metric">
        <div class="label">擋掉加碼天</div>
        <div class="value">{{ gated.stats.blockedAddDays }}</div>
      </div>
      <div class="metric">
        <div class="label">強制降檔天</div>
        <div class="value">{{ gated.stats.forcedCutDays }}</div>
      </div>
    </div>
  </div>

  <div v-if="baseHits && labHits" class="grid-2">
    <div class="card">
      <h3>正式 size_mult（本段粗算）</h3>
      <p class="page-cap">加碼後 {{ baseHits.forward }} 日存活命中；減碼後出現 ≥{{ (baseHits.mae * 100).toFixed(1) }}% 回撤算命中。</p>
      <p>加碼 {{ baseHits.addHit }}/{{ baseHits.addN }}（{{ pct(baseHits.addRate) }}）</p>
      <p>減碼 {{ baseHits.reduceHit }}/{{ baseHits.reduceN }}（{{ pct(baseHits.reduceRate) }}）</p>
    </div>
    <div class="card">
      <h3>籌碼閘控（本段粗算）</h3>
      <p class="page-cap">同一窗口、同一規則；籌碼歷史短於十年時僅供對照，非正式閘門。</p>
      <p>加碼 {{ labHits.addHit }}/{{ labHits.addN }}（{{ pct(labHits.addRate) }}）</p>
      <p>減碼 {{ labHits.reduceHit }}/{{ labHits.reduceN }}（{{ pct(labHits.reduceRate) }}）</p>
    </div>
  </div>

  <div v-if="option" class="card chart-card">
    <h3>日Ｋ × 閘控標籤</h3>
    <p class="page-cap">虛線＝正式倍率；實線／標籤＝籌碼閘控後。</p>
    <BaseChart :option="option" height="680px" @chart-click="onChartClick" @axis-click="onAxisClick" />
  </div>

  <div class="card">
    <h3>與正式倍率不同的日子</h3>
    <table>
      <thead>
        <tr>
          <th>日期</th>
          <th>正式</th>
          <th>閘控</th>
          <th>原因</th>
          <th>PCR</th>
          <th>現貨億</th>
          <th>收盤</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="e in recentDiffs"
          :key="e.date"
          class="click-row"
          :class="{ active: e.date === selectedDate }"
          @click="pickDate(e.date)"
        >
          <td>{{ e.date }}</td>
          <td>{{ e.base }}</td>
          <td>{{ e.lab }}</td>
          <td>{{ e.reason }}</td>
          <td>{{ e.pcr == null ? '—' : Number(e.pcr).toFixed(2) }}</td>
          <td>{{ e.spot == null ? '—' : Number(e.spot).toFixed(1) }}</td>
          <td>{{ fmt(e.close) }}</td>
        </tr>
        <tr v-if="!recentDiffs.length">
          <td colspan="7">本段無差異（籌碼未壓過正式倍率，或籌碼資料不足）。</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.lab-banner {
  margin: 0 0 10px;
  padding: 8px 12px;
  border-radius: 8px;
  background: #fff8e1;
  color: #6d4c41;
  font-size: 13px;
}
.lab-banner code {
  font-size: 12px;
  background: #ffecb3;
  padding: 1px 6px;
  border-radius: 4px;
}
.rules {
  margin: 0;
  padding-left: 1.2em;
  color: #334155;
  line-height: 1.55;
  font-size: 14px;
}
</style>
