<script setup>
import { computed, ref, watch } from 'vue'
import { useDashboardStore } from '../stores/dashboard'
import BaseChart from '../components/BaseChart.vue'
import { fmt, sizeSizingOption } from '../charts/options'
import { useNarrow } from '../charts/useNarrow'
import { biasClass, rowFromSeries } from '../outlook/regime'
import { buildPlaybook } from '../outlook/playbook'
import { buildMarginPlan } from '../outlook/marginRegime'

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

const playbook = computed(() => {
  if (selectedIndex.value < 0) return null
  const row = rowFromSeries(store.series, selectedIndex.value)
  return row ? buildPlaybook(row, store.series, selectedIndex.value) : null
})

const sizeLabel = computed(() => {
  const v = at('size_label')
  return v ? String(v) : null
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

const plan = computed(() =>
  buildMarginPlan(playbook.value, {
    sizeMult: sizeMult.value,
    sizeLabel: sizeLabel.value,
  }),
)

const option = computed(() =>
  sizeSizingOption(store.series, selectedDate.value, windowSize.value, narrow.value),
)

const recentEvents = computed(() => {
  const s = store.series
  if (!s?.date?.length) return []
  const out = []
  for (let i = s.date.length - 1; i >= 0 && out.length < 20; i -= 1) {
    const kind = s.size_event_kind?.[i]
    const label = s.size_event?.[i]
    if (!kind || !label) continue
    const row = rowFromSeries(s, i)
    const pb = row ? buildPlaybook(row, s, i) : null
    const mp = buildMarginPlan(pb, {
      sizeMult: s.size_mult?.[i],
      sizeLabel: s.size_label?.[i],
    })
    out.push({
      date: s.date[i],
      label: String(label),
      kind: String(kind),
      close: s.close?.[i],
      exposure: s.exposure?.[i],
      regime: mp?.regime?.label || '—',
      action: mp?.action?.label || '—',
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

function kindText(kind) {
  if (kind === 'add') return '加碼'
  if (kind === 'reduce') return '早減'
  if (kind === 'hard_reduce') return '強減'
  if (kind === 'hold') return '維持'
  return kind || '—'
}

function ddText(dd) {
  if (dd == null || Number.isNaN(Number(dd))) return '—'
  return `${(Number(dd) * 100).toFixed(1)}%`
}
</script>

<template>
  <h2 class="page-title">轉折／盤整／趨勢</h2>
  <p class="page-cap">
    給台指期保證金操作：先判斷現在是趨勢、盤整還是轉折，再決定減碼保命或分批加回。
    槓桿倍率與 Exposure 取嚴；不是預測保證。
    <span class="lab-entry">實驗頁：<router-link to="/lab/size-chip">籌碼閘控加減碼</router-link></span>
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

  <template v-if="plan">
    <div class="banner" :class="biasClass(plan.regime.tone)">
      {{ selectedDate }}｜狀態：{{ plan.regime.label }}｜動作：{{ plan.action.label }}
      <span class="muted">｜走法 {{ plan.pathTitle }}</span>
    </div>
    <p class="page-cap">{{ plan.regime.plain }}</p>

    <div class="card hero-action" :class="biasClass(plan.regime.tone)">
      <h3>保證金動作：{{ plan.action.label }}</h3>
      <p>{{ plan.action.detail }}</p>
      <div class="metrics" style="margin-top:12px">
        <div class="metric">
          <div class="label">市場狀態</div>
          <div class="value" style="font-size:18px">{{ plan.regime.label }}</div>
        </div>
        <div class="metric">
          <div class="label">Exposure 上限</div>
          <div class="value">{{ plan.exposurePct == null ? '—' : `${plan.exposurePct}%` }}</div>
        </div>
        <div class="metric">
          <div class="label">槓桿倍率</div>
          <div class="value">{{ plan.sizeLabel || '—' }}</div>
        </div>
        <div class="metric">
          <div class="label">Risk</div>
          <div class="value">{{ plan.risk == null ? '—' : plan.risk.toFixed(1) }}</div>
        </div>
        <div class="metric">
          <div class="label">距近高回撤</div>
          <div class="value">{{ ddText(plan.dd) }}</div>
        </div>
        <div class="metric">
          <div class="label">收盤</div>
          <div class="value">{{ fmt(at('close')) }}</div>
        </div>
      </div>
      <p v-if="sizeEvent" class="page-cap" style="margin-top:8px">
        本日倍率事件：{{ kindText(sizeKind) }} {{ sizeEvent }}
      </p>
      <p v-else class="page-cap" style="margin-top:8px">本日倍率未變動（沿用上一檔）。</p>
    </div>

    <div class="grid-2">
      <div class="card">
        <h3>關鍵位</h3>
        <div class="metrics">
          <div v-for="lv in plan.levels" :key="lv.key" class="metric">
            <div class="label">{{ lv.label }}</div>
            <div class="value" style="font-size:16px">{{ lv.value }}</div>
          </div>
        </div>
        <p class="page-cap" style="margin-top:10px"><strong>加碼參考：</strong>{{ plan.entry }}</p>
        <p class="page-cap"><strong>減碼／失敗線：</strong>{{ plan.exit }}</p>
      </div>
      <div class="card">
        <h3>今天怎麼做</h3>
        <ol class="size-steps">
          <li v-for="(c, i) in plan.checklist" :key="i">{{ c }}</li>
        </ol>
        <ul class="playbook-list" style="margin-top:10px">
          <li v-for="(d, i) in plan.doNow" :key="'n'+i">{{ d }}</li>
        </ul>
        <h4 class="playbook-h" style="margin-top:12px">不要做</h4>
        <ul class="playbook-list">
          <li v-for="(a, i) in plan.avoid" :key="'a'+i">{{ a }}</li>
        </ul>
      </div>
    </div>
  </template>
  <p v-else class="page-cap">尚無足夠資料判讀。請確認日Ｋ與 Risk 已載入。</p>

  <div class="size-legend">
    <span class="lg add">趨勢／可加</span>
    <span class="lg hold">盤整／維持</span>
    <span class="lg reduce">轉弱／早減</span>
    <span class="lg hard">下降／強減</span>
  </div>

  <div class="card chart-card">
    <h3>日Ｋ × 轉折標籤</h3>
    <p class="page-cap">
      上：K 線與較低頻的加減碼標籤；下：倍率曲線。用來對照「狀態何時切換」。
      操作以上方保證金動作為準。
    </p>
    <BaseChart :option="option" height="680px" @chart-click="onChartClick" @axis-click="onAxisClick" />
  </div>

  <div class="card">
    <h3>最近狀態切換（倍率事件）</h3>
    <p class="page-cap">點列可跳日期，對照當時市場狀態與保證金動作。</p>
    <table>
      <thead>
        <tr><th>日期</th><th>狀態</th><th>動作</th><th>倍率</th><th>收盤</th><th>Exposure</th></tr>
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
          <td>{{ e.regime }}</td>
          <td>{{ e.action }}</td>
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
.hero-action h3 {
  margin: 0 0 8px;
  font-size: 20px;
}
.hero-action.bias-bull {
  border-left: 4px solid #2e7d32;
}
.hero-action.bias-bear {
  border-left: 4px solid #c62828;
}
.hero-action.bias-range,
.hero-action.bias-neutral {
  border-left: 4px solid #f9a825;
}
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
.size-steps {
  margin: 0;
  padding-left: 1.2em;
  color: #334155;
  line-height: 1.55;
  font-size: 14px;
}
.playbook-list {
  margin: 0;
  padding-left: 1.2em;
  color: #334155;
  line-height: 1.55;
}
.playbook-h {
  margin: 0 0 6px;
  font-size: 13px;
  color: #475569;
}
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
.lab-entry {
  display: inline-block;
  margin-left: 6px;
  color: #64748b;
  font-size: 13px;
}
.lab-entry a {
  color: #1565c0;
}
</style>
