import { defineStore } from 'pinia'
import { api, credentials } from './api'
import type { Card, Draft, Me, Product } from './types'

export const useShop = defineStore('shop', {
  state: () => ({
    compare: [] as Card[],
    favorites: [] as Product[],
    favoritesRequest: 0,
    draft: null as Draft | null,
    notice: '',
    noticeId: 0,
  }),
  actions: {
    inform(text: string) {
      this.notice = text
      const id = ++this.noticeId
      setTimeout(() => {
        if (this.noticeId === id) this.notice = ''
      }, 3200)
    },
    toggleCompare(p: Card) {
      const i = this.compare.findIndex((x) => x.id === p.id)
      if (i >= 0) this.compare.splice(i, 1)
      else if (this.compare.length < 4) this.compare.push(p)
      else this.inform('最多可同时对比四件商品')
    },
    async loadFavorites() {
      const token = credentials.get()
      if (!token) return
      const requestId = ++this.favoritesRequest
      const rows = await api<Product[]>('/me/favorites')
      if (this.favoritesRequest === requestId && credentials.get() === token) this.favorites = rows
    },
    async toggleFavorite(p: Card) {
      const token = credentials.get()
      const saved = this.favorites.some((x) => x.id === p.id)
      await api('/me/favorites/' + p.id, saved ? 'DELETE' : 'PUT')
      if (token === credentials.get()) {
        await this.loadFavorites()
        this.inform(saved ? '已移出收藏' : '已加入收藏')
      }
    },
    clearPrivate() {
      this.favoritesRequest++
      this.favorites = []
      this.compare = []
      this.draft = null
      this.notice = ''
      this.noticeId++
    },
  },
})
export const useAuth = defineStore('auth', {
  state: () => ({ me: null as Me | null, ready: false }),
  actions: {
    async restore() {
      const token = credentials.get()
      try {
        if (token) {
          const me = await api<Me>('/auth/me')
          if (token === credentials.get()) this.me = me
        }
      } finally {
        this.ready = true
      }
    },
    async signIn(username: string, password: string, register: boolean) {
      if (register) await api('/auth/register', 'POST', { username, password })
      const r = await api<{ access_token: string }>('/auth/login', 'POST', { username, password })
      useShop().clearPrivate()
      credentials.set(r.access_token)
      try {
        this.me = await api<Me>('/auth/me')
      } catch (e) {
        this.clear()
        throw e
      }
    },
    clear() {
      credentials.set('')
      this.me = null
      this.ready = true
      useShop().clearPrivate()
    },
  },
})
