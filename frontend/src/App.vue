<script setup lang="ts">
import { ref, watch, onMounted, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuth, useShop } from './stores'
import { errorText } from './types'
const route = useRoute(),
  router = useRouter(),
  auth = useAuth(),
  shop = useShop(),
  keyword = ref('')
watch(
  () => route.query.q,
  (v) => (keyword.value = String(v || '')),
  { immediate: true },
)
function search() {
  router.push({ path: '/', query: keyword.value.trim() ? { q: keyword.value.trim() } : {} })
}
function expired() {
  auth.clear()
  shop.inform('登录已过期，请重新登录')
  if (route.meta.private) router.replace({ path: '/login', query: { next: route.fullPath } })
}
watch(
  () => auth.me?.id,
  (id) => {
    if (id) shop.loadFavorites().catch((e) => shop.inform(errorText(e)))
  },
)
onMounted(() => {
  window.addEventListener('auth-expired', expired)
  auth.restore().catch((e) => shop.inform(errorText(e)))
})
onBeforeUnmount(() => window.removeEventListener('auth-expired', expired))
</script>
<template>
  <header class="mast">
    <div class="mast-in">
      <RouterLink to="/" class="brand" aria-label="寻物首页">
        <i aria-hidden="true">✳</i>
        寻物
        <span>XUNWU</span>
      </RouterLink>
      <nav aria-label="主要导航">
        <RouterLink to="/">逛商城</RouterLink>
        <RouterLink to="/guide">AI 导购</RouterLink>
        <RouterLink to="/account/favorites">我的收藏</RouterLink>
      </nav>
      <form class="quicksearch" @submit.prevent="search">
        <span aria-hidden="true">⌕</span>
        <input v-model="keyword" aria-label="搜索商品" placeholder="搜索商品或型号" />
        <button aria-label="提交搜索">→</button>
      </form>
      <RouterLink class="sign" :to="auth.me ? '/account/preferences' : '/login'">
        {{ auth.me?.username || '登录 / 注册' }}
      </RouterLink>
    </div>
  </header>
  <main class="shell">
    <RouterView v-slot="{ Component }">
      <component :is="Component" :key="String(auth.me?.id || 'guest')" />
    </RouterView>
  </main>
  <div v-if="shop.compare.length && route.path != '/compare'" class="comparebar">
    <span>已选 {{ shop.compare.length }} / 4 件</span>
    <button @click="shop.compare = []">清空</button>
    <RouterLink class="btn" to="/compare">商品对比 →</RouterLink>
  </div>
  <div v-if="shop.notice" role="status" class="toast">{{ shop.notice }}</div>
  <footer>
    寻物 XUNWU
    <span>教学模拟商城</span>
  </footer>
</template>
