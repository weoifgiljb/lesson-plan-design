import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'
import { ElMessage } from 'element-plus'

import { passwordChangeRedirect, roleRedirect } from '@/router/auth-guard'
import { NOT_FOUND_ROUTE_NAME } from '@/router/visibility'
import { useSessionStore } from '@/stores/session'
import AppShell from '@/layouts/AppShell.vue'
import ForbiddenView from '@/views/ForbiddenView.vue'
import ChangePasswordView from '@/views/ChangePasswordView.vue'
import LoginView from '@/views/LoginView.vue'
import RegisterView from '@/views/RegisterView.vue'
import NotFoundView from '@/views/NotFoundView.vue'

declare module 'vue-router' {
  interface RouteMeta {
    title?: string
    section?: string
    public?: boolean
    roles?: string[]
  }
}

const isDev = import.meta.env.DEV

const children: RouteRecordRaw[] = [
  { path: '', redirect: '/dashboard' },
  {
    path: 'dashboard',
    component: () => import('@/views/DashboardView.vue'),
    meta: { title: '概览', section: '工作台' },
  },
  {
    path: 'notifications',
    component: () => import('@/views/NotificationsView.vue'),
    meta: { title: '通知', section: '工作台' },
  },
  {
    path: 'tasks',
    component: () => import('@/views/TasksView.vue'),
    meta: { title: '任务', section: '教案', roles: ['teacher', 'lead'] },
  },
  {
    path: 'plans',
    component: () => import('@/views/PlansView.vue'),
    meta: { title: '教案库', section: '教案' },
  },
  {
    path: 'studio',
    component: () => import('@/views/PlanStudioView.vue'),
    meta: { title: '教案生成工作台', section: '教案', roles: ['teacher', 'lead'] },
  },
  {
    path: 'exports',
    component: () => import('@/views/ExportsView.vue'),
    meta: { title: '导出中心', section: '教案', roles: ['teacher', 'lead'] },
  },
  {
    path: 'stats',
    component: () => import('@/views/StatsView.vue'),
    meta: { title: '统计', section: '数据' },
  },
  {
    path: 'admin',
    component: () => import('@/views/AdminView.vue'),
    meta: { title: '管理', section: '管理', roles: ['admin'] },
  },
  {
    path: 'samples',
    component: () => import('@/views/SamplesView.vue'),
    meta: { title: '样例库', section: '数据' },
  },
  {
    path: 'reviews',
    component: () => import('@/views/ReviewsView.vue'),
    meta: { title: '审查中心', section: '教案', roles: ['teacher', 'lead'] },
  },
  {
    path: 'plans/:id',
    component: () => import('@/views/PlanDetailView.vue'),
    meta: { title: '教案详情', section: '教案' },
  },
  {
    path: 'plans/:id/content',
    component: () => import('@/views/PlanContentView.vue'),
    meta: { title: '教案正文', section: '教案' },
  },
]

if (isDev) {
  children.push({
    path: 'styleguide',
    component: () => import('@/views/StyleGuideView.vue'),
    meta: { public: true, title: '设计验收', section: '设计' },
  })
}

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    component: LoginView,
    meta: { public: true, title: '登录' },
  },
  {
    path: '/register',
    component: RegisterView,
    meta: { public: true, title: '注册' },
  },
  {
    path: '/change-password',
    component: ChangePasswordView,
    meta: { title: '修改口令', section: '账号' },
  },
  {
    path: '/',
    component: AppShell,
    children,
  },
  {
    path: '/403',
    component: ForbiddenView,
    meta: { public: true, title: '无权访问' },
  },
  {
    path: '/:pathMatch(.*)*',
    name: NOT_FOUND_ROUTE_NAME,
    component: NotFoundView,
    meta: { public: true, title: '页面不存在' },
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior(to, _from, savedPosition) {
    if (savedPosition) return savedPosition
    const reduceMotion =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
    if (to.hash) return { el: to.hash, top: 24, behavior: reduceMotion ? 'auto' : 'smooth' }
    return { top: 0 }
  },
})

router.beforeEach(async (to) => {
  if (to.meta.public) return true
  const session = useSessionStore()
  if (!session.user) {
    const ok = await session.load()
    if (!ok) return { path: '/login', query: { redirect: to.fullPath } }
  }
  const passwordTarget = passwordChangeRedirect(to, session.user)
  if (passwordTarget) return passwordTarget
  const forbidden = roleRedirect(session.user, to.meta.roles)
  if (forbidden) return forbidden
  return true
})

router.afterEach((to, from, failure) => {
  // UI-12：只在真正换页时清上一页遗留的 toast；同路径只改 query 的导航（如 /plans?upload=1 清理）
  // 与失败/被取消的导航不能误杀本页刚弹出的引导/成功提示。
  // 需要跨页显示的提示请在 await push 之后调用 sealSuccess。
  if (!failure && to.path !== from.path) ElMessage.closeAll()
  document.title = to.meta.title ? `${to.meta.title} · 校本教案平台` : '校本教案平台'
})

export default router
