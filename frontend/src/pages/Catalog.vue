<script setup lang="ts">
import { ref, watch, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, params } from '../api'
import { art, categories, errorText, type Product, type Page } from '../types'
import ProductCard from '../components/ProductCard.vue'
const route = useRoute(),
  router = useRouter(),
  category = ref(''),
  min = ref(''),
  max = ref(''),
  spec = ref(''),
  sort = ref('sales_desc'),
  page = ref(1)
const items = ref<Product[]>([]),
  total = ref(0),
  busy = ref(false),
  error = ref(''),
  open = ref(false)
let active: AbortController | undefined
async function load() {
  active?.abort()
  const ctl = new AbortController()
  active = ctl
  busy.value = true
  error.value = ''
  try {
    const data = await api<Page<Product>>(
      '/products?' +
        params({
          keyword: String(route.query.q || ''),
          category: category.value,
          min_price: min.value,
          max_price: max.value,
          spec: spec.value,
          sort: sort.value,
          page: page.value,
          page_size: 12,
        }),
      'GET',
      undefined,
      ctl.signal,
    )
    if (ctl === active) {
      items.value = data.items
      total.value = data.total
    }
  } catch (e) {
    if (!ctl.signal.aborted) {
      error.value = errorText(e)
      items.value = []
      total.value = 0
    }
  } finally {
    if (ctl === active) busy.value = false
  }
}
function apply() {
  router.push({
    path: '/',
    query: Object.fromEntries(
      Object.entries({
        q: route.query.q,
        category: category.value,
        min: min.value,
        max: max.value,
        spec: spec.value,
        sort: sort.value,
        page: page.value === 1 ? '' : String(page.value),
      }).filter(([, v]) => !!v),
    ),
  })
}
function first() {
  page.value = 1
  apply()
}
function setCategory(value: string) {
  category.value = value
  first()
}
function setSort(value: string) {
  sort.value = value
  first()
}
function goToPage(delta: number) {
  page.value += delta
  apply()
}
function reset() {
  router.push('/')
  open.value = false
}
watch(
  () => route.fullPath,
  () => {
    category.value = String(route.query.category || '')
    min.value = String(route.query.min || '')
    max.value = String(route.query.max || '')
    spec.value = String(route.query.spec || '')
    sort.value = String(route.query.sort || 'sales_desc')
    page.value = Math.max(1, Number(route.query.page) || 1)
    if (min.value || max.value || spec.value) open.value = true
    load()
  },
  { immediate: true },
)
onBeforeUnmount(() => active?.abort())
</script>
<template>
  <section v-if="!route.query.q && !category && page === 1" class="hero">
    <div class="hero-copy">
      <span class="hero-label">✳ 寻物导购</span>
      <h1>
        通勤路上，
        <br />
        听点自己的。
      </h1>
      <p>从佩戴方式到降噪表现，找到适合你的耳机。</p>
      <RouterLink
        class="btn light"
        :to="{ path: '/guide', query: { ask: '帮我选一款适合通勤的耳机' } }"
      >
        问问 AI 导购
        <span>↗</span>
      </RouterLink>
    </div>
    <div class="hero-photo">
      <img src="/visuals/headphones-hero.webp" alt="黄色背景上的头戴式耳机" />
    </div>
  </section>
  <section class="catalog-head">
    <div>
      <h1>{{ route.query.q ? '搜索结果' : category || '发现好物' }}</h1>
      <p v-if="route.query.q">“{{ route.query.q }}”</p>
    </div>
    <span class="muted">{{ busy ? '正在加载…' : total + ' 件商品' }}</span>
  </section>
  <div class="category-strip">
    <button :class="{ active: !category }" @click="setCategory('')">全部商品</button>
    <button
      v-for="c in categories"
      :key="c"
      :class="{ active: category === c }"
      @click="setCategory(c)"
    >
      <img :src="'/visuals/' + art[c] + '.webp'" alt="" />
      {{ c }}
    </button>
  </div>
  <div class="toolbar">
    <div class="seg">
      <button
        v-for="s in [
          ['sales_desc', '热销'],
          ['rating_desc', '好评'],
          ['price_asc', '价格 ↑'],
          ['price_desc', '价格 ↓'],
        ]"
        :key="s[0]"
        :class="{ active: sort === s[0] }"
        @click="setSort(s[0])"
      >
        {{ s[1] }}
      </button>
    </div>
    <button class="outline" :aria-expanded="open" @click="open = !open">
      条件筛选 {{ open ? '−' : '＋' }}
    </button>
  </div>
  <form v-if="open" class="row panel filters" @submit.prevent="first">
    <label>
      最低价
      <input type="number" step=".01" min="0" v-model="min" />
    </label>
    <label>
      最高价
      <input type="number" step=".01" min="0" v-model="max" />
    </label>
    <label>
      规格
      <input v-model.trim="spec" placeholder="连接=蓝牙" />
    </label>
    <button class="btn">应用</button>
    <button type="button" @click="reset">重置</button>
  </form>
  <p v-if="error" role="alert" class="error">
    {{ error }}
    <button @click="load">重试</button>
  </p>
  <p v-else-if="!busy && !items.length" class="empty">
    没有符合条件的商品。
    <button @click="reset">查看全部</button>
  </p>
  <div class="grid" :aria-busy="busy"><ProductCard v-for="p in items" :key="p.id" :p="p" /></div>
  <div v-if="total > 12" class="pages">
    <button :disabled="page === 1" @click="goToPage(-1)">上一页</button>
    <span>{{ page }} / {{ Math.ceil(total / 12) }}</span>
    <button :disabled="page * 12 >= total" @click="goToPage(1)">下一页</button>
  </div>
</template>
