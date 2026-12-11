<script setup>
import { computed, ref, watch } from 'vue'
import { useDashboardStore } from '../stores/dashboard'
import BaseChart from '../components/BaseChart.vue'
import { fmt, sizeSizingOption } from '../charts/options'
import { useNarrow } from '../charts/useNarrow'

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

const selectedIndex = computed(() => {
  if (!selectedDate.value || !store.series?.date) return -1
  return store.series.date.indexOf(selectedDate.value)
})

function at(key) {
  const i = selectedIndex.value
  if (i < 0) return null
  return store.series[key]?.[i] ?? null
}

const sizeLabel = computed(() => {
  const v = at('size_label')
  return v ? String(v) : '—'
})
const sizeMult = computed(() => {
  const v = at('size_mult')
  return v == null ? null : Number(v)
})
const sizeEvent = computed(() => {
  const v = at('size_event')
  return v ? String(v) : ''
})
const sizeKind = computed(() => {
  const v = at('size_event_kind')
  return v ? String(v) : ''
})
const exposure = computed(() => {
  const v = at('exposure')
  return v == null ? null : Number(v)
})

const guide = computed(() => {
  const m = sizeMult.value
  if (m == null) return '尚無倍率資料。'
  if (m <= 0.5) return '強減：口數先降到平常滿倉的一半左右，或更低。'
  if (m <= 0.8) return '早減：先減約兩成，不要加碼攤平。'
  if (m >= 1.5) return '加碼參考：只有 Exposure 也允許時才分批加。'
  return '基準：維持核心多單口數。'
})

const option = computed(() =>
  sizeSizingOption(store.series, selectedDate.value, windowSize.value, narrow.value),
)

const recentEvents = computed(() => {
  const s = store.series
  if (!s?.date?.length) return []
  const out = []
  for (let i = s.date.length - 1; i >= 0 && out.length < 30; i -= 1) {
    const kind = s.size_event_kind?.[i]
    const label = s.size_event?.[i]
    if (!kind || !label) continue
    out.push({
      date: s.date[i],
      label: String(label),
      kind: String(kind),
      close: s.close?.[i],
      exposure: s.exposure?.[i],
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
  // scatter 點的 name 可能是「目前 0.5x」
  if (typeof date === 'string' && !chartDates.value.includes(date) && Array.isArray(params?.value)) {
    date = params.value[0]
  }
  pickDate(date)
}

function onAxisClick({ date }) {
  pickDate(date)
}

function kindText(kind) {
  if (kind === 'add') return '加碼'
  if (kind === 'reduce') return '早減'
  if (kind === 'hard_reduce') return '強減'
  if (kind === 'hold') return '維持'
  return kind || '—'
}
</script>

<template>
  <h2 class="page-title">槓桿加減碼（日Ｋ標籤）</h2>
  <p class="page-cap">
    專門看倍率標籤：綠＝可考慮加、灰＝維持、橘＝早減、紅＝強減。
    下圖另有倍率折線。口數請再跟系統 Exposure 取嚴；這不是下單保證。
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

  <div class="metrics">
    <div class="metric">
      <div class="label">選定日</div>
      <div class="value" style="font-size:18px">{{ selectedDate || '—' }}</div>
    </div>
    <div class="metric">
      <div class="label">目前倍率</div>
      <div class="value" style="font-size:22px">{{ sizeLabel }}</div>
    </div>
    <div class="metric">
      <div class="label">事件</div>
      <div class="value" style="font-size:16px">
        {{ sizeEvent ? `${kindText(sizeKind)} ${sizeEvent}` : '本日未變動' }}
      </div>
    </div>
    <div class="metric">
      <div class="label">Exposure</div>
      <div class="value">{{ exposure == null ? '—' : `${Math.round(exposure * 100)}%` }}</div>
    </div>
    <div class="metric">
      <div class="label">收盤</div>
      <div class="value">{{ fmt(at('close')) }}</div>
    </div>
  </div>
  <p class="page-cap">{{ guide }}</p>

  <div class="size-legend">
    <span class="lg add">1.5x／1.8x 加碼</span>
    <span class="lg hold">1.0x 維持</span>
    <span class="lg reduce">0.8x 早減</span>
    <span class="lg hard">0.5x 強減</span>
  </div>

  <div class="card chart-card">
    <h3>日Ｋ × 加減碼標籤</h3>
    <p class="page-cap">上：K 線與標籤；下：倍率曲線。可拖時間軸；點圖切日期。</p>
    <BaseChart :option="option" height="720px" @chart-click="onChartClick" @axis-click="onAxisClick" />
  </div>

  <div class="card">
    <h3>最近事件</h3>
    <p class="page-cap">點列可切換上方日期。</p>
    <table>
      <thead>
        <tr><th>日期</th><th>事件</th><th>收盤</th><th>Exposure</th></tr>
      </thead>
      <tbody>
        <tr
          v-for="e in recentEvents"
          :key="e.date + e.label + e.kind"
          class="click-row"
          :class="{ active: e.date === selectedDate }"
          @click="pickDate(e.date)"
        >
          <td>{{ e.date }}</td>
          <td>
            <span class="size-pill" :class="e.kind">{{ kindText(e.kind) }} {{ e.label }}</span>
          </td>
          <td>{{ fmt(e.close) }}</td>
          <td>{{ e.exposure == null ? '—' : `${Math.round(Number(e.exposure) * 100)}%` }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.size-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 0 0 12px;
}
.size-legend .lg {
  font-size: 12px;
  padding: 4px 8px;
  border-radius: 6px;
  background: #f1f5f9;
  color: #334155;
}
.size-legend .lg.add { background: #e8f5e9; color: #1b5e20; }
.size-legend .lg.reduce { background: #fff3e0; color: #e65100; }
.size-legend .lg.hard { background: #ffebee; color: #b71c1c; }
.size-pill {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
}
.size-pill.add { background: #e8f5e9; color: #1b5e20; }
.size-pill.reduce { background: #fff3e0; color: #e65100; }
.size-pill.hard_reduce { background: #ffebee; color: #b71c1c; }
.size-pill.hold { background: #eceff1; color: #455a64; }
</style>
