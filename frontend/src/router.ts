import { createRouter, createWebHistory } from 'vue-router'
import { credentials } from './api'
export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'catalog', component: () => import('./pages/Catalog.vue') },
    { path: '/products/:id', name: 'product', component: () => import('./pages/Product.vue') },
    { path: '/orders/:id', meta: { private: true }, component: () => import('./pages/Order.vue') },
    { path: '/compare', component: () => import('./pages/Compare.vue') },
    { path: '/login', component: () => import('./pages/Login.vue') },
    { path: '/guide', meta: { private: true }, component: () => import('./pages/Guide.vue') },
    { path: '/account/:tab?', meta: { private: true }, component: () => import('./pages/Account.vue') },
    { path: '/:anything(.*)*', redirect: '/' },
  ],
  scrollBehavior(to, from) {
    return to.path !== from.path ? { top: 0 } : undefined
  },
})
router.beforeEach((to) => {
  if (to.meta.private && !credentials.get()) return { path: '/login', query: { next: to.fullPath } }
})
export const localNext = (v: unknown) => (typeof v === 'string' && /^\/(?![\/\\])/.test(v) ? v : '/')
