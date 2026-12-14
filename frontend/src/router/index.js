import { createRouter, createWebHistory } from 'vue-router'
import OverviewView from '../views/OverviewView.vue'
import OutlookView from '../views/OutlookView.vue'
import TrendView from '../views/TrendView.vue'
import MomentumView from '../views/MomentumView.vue'
import BreadthView from '../views/BreadthView.vue'
import ExternalView from '../views/ExternalView.vue'
import ChipView from '../views/ChipView.vue'
import MonthlyView from '../views/MonthlyView.vue'
import SizeView from '../views/SizeView.vue'
import SizeChipLabView from '../views/SizeChipLabView.vue'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: OverviewView },
    { path: '/size', name: 'size', component: SizeView },
    // 實驗頁：不進導覽，直接開 /lab/size-chip
    { path: '/lab/size-chip', name: 'size-chip-lab', component: SizeChipLabView },
    { path: '/chip', name: 'chip', component: ChipView },
    { path: '/outlook', name: 'outlook', component: OutlookView },
    { path: '/trend', name: 'trend', component: TrendView },
    { path: '/momentum', name: 'momentum', component: MomentumView },
    { path: '/breadth', name: 'breadth', component: BreadthView },
    { path: '/external', name: 'external', component: ExternalView },
    { path: '/monthly', name: 'monthly', component: MonthlyView },
  ],
})
