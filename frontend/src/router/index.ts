import { createRouter, createWebHistory } from 'vue-router'

import CoverConsoleView from '@/views/CoverConsoleView.vue'
import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/cover-workflow', name: 'cover-workflow', component: CoverConsoleView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
