<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuth, useShop } from '../stores'
import { api } from '../api'
import { categories, dateText, errorText, type Order, type Page, type Prefs } from '../types'
import ProductCard from '../components/ProductCard.vue'
const route = useRoute(),
  router = useRouter(),
  shop = useShop(),
  auth = useAuth(),
  tab = computed(() => String(route.params.tab || 'preferences'))
const prefs = ref<Prefs>({ budget: null, brands: [], categories: [], note: '' }),
  brands = ref(''),
  budget = ref(''),
  orders = ref<Order[]>([]),
  page = ref(1),
  total = ref(0),
  busy = ref(false),
  saving = ref(false),
  err = ref('')
function populate(p: Prefs) {
  prefs.value = p
  brands.value = p.brands.join('、')
  budget.value = p.budget || ''
}
let version = 0
async function load() {
  const n = ++version
  busy.value = true
  err.value = ''
  try {
    if (tab.value === 'preferences') {
      const v = await api<Prefs>('/me/preferences')
      if (n === version) populate(v)
    } else if (tab.value === 'favorites') await shop.loadFavorites()
    else if (tab.value === 'orders') {
      const v = await api<Page<Order>>('/orders?page_size=12&page=' + page.value)
      if (n === version) {
        orders.value = v.items
        total.value = v.total
      }
    } else await router.replace('/account/preferences')
  } catch (e) {
    if (n === version) err.value = errorText(e)
  } finally {
    if (n === version) busy.value = false
  }
}
watch(
  tab,
  () => {
    page.value = 1
    load()
  },
  { immediate: true },
)
async function save(clear = false) {
  saving.value = true
  err.value = ''
  try {
    if (clear) {
      await api('/me/preferences', 'DELETE')
      populate({ budget: null, brands: [], categories: [], note: '' })
    } else
      populate(
        await api('/me/preferences', 'PUT', {
          ...prefs.value,
          budget: budget.value || null,
          brands: brands.value
            .split(/[、,，]/)
            .map((v) => v.trim())
            .filter(Boolean),
        }),
      )
    shop.inform(clear ? '偏好已删除' : '偏好已保存，以后对话可使用')
  } catch (e) {
    err.value = errorText(e)
  } finally {
    saving.value = false
  }
}
function goToPage(delta: number) {
  page.value += delta
  load()
}
function logout() {
  auth.clear()
  router.replace('/')
}
</script>
<template>
  <div class="page-title">
    <div>
      <small>我的寻物</small>
      <h1>{{ auth.me?.username || '个人中心' }}</h1>
    </div>
    <button class="outline" @click="logout">退出登录</button>
  </div>
  <nav class="tabs">
    <RouterLink to="/account/preferences">导购偏好</RouterLink>
    <RouterLink to="/account/favorites">商品收藏</RouterLink>
    <RouterLink to="/account/orders">订单与售后</RouterLink>
  </nav>
  <p v-if="err" role="alert" class="error">
    {{ err }}
    <button @click="load">重试</button>
  </p>
  <p v-if="busy">正在加载…</p>
  <section v-else-if="tab === 'preferences'" class="panel narrow">
    <h2>导购偏好</h2>
    <p class="muted">保存后，新的导购会话也可使用这些偏好。每次提问的具体要求优先。</p>
    <form class="stack" @submit.prevent="save()">
      <label>
        常用预算上限（元）
        <input type="number" min="0" max="1000000" step=".01" v-model="budget" placeholder="不设上限" />
      </label>
      <label>
        偏好品牌
        <input v-model="brands" placeholder="多个品牌用顿号分隔" />
      </label>
      <fieldset>
        <legend>关注类目</legend>
        <div class="chips">
          <label class="inline" v-for="c in categories" :key="c">
            <input type="checkbox" v-model="prefs.categories" :value="c" />
            {{ c }}
          </label>
        </div>
      </fieldset>
      <label>
        其他选购习惯
        <textarea
          v-model="prefs.note"
          maxlength="500"
          rows="3"
          placeholder="例如更在意便携性"
        ></textarea>
      </label>
      <div class="row">
        <button class="btn" :disabled="saving">保存偏好</button>
        <button type="button" :disabled="saving" @click="save(true)">删除偏好</button>
      </div>
    </form>
  </section>
  <section v-else-if="tab === 'favorites'">
    <h2>
      商品收藏
      <small>{{ shop.favorites.length }}</small>
    </h2>
    <div v-if="shop.favorites.length" class="grid">
      <ProductCard v-for="p in shop.favorites" :key="p.id" :p="p" />
    </div>
    <p v-else class="empty">
      还没有收藏。
      <RouterLink to="/">逛逛商城 →</RouterLink>
    </p>
  </section>
  <section v-else>
    <h2>订单与售后</h2>
    <p v-if="!orders.length" class="empty">暂无订单。教学订单归属于对应的模拟账号。</p>
    <RouterLink class="order-row" v-for="o in orders" :key="o.id" :to="'/orders/' + o.id">
      <div>
        <strong>{{ o.id }}</strong>
        <p>{{ dateText(o.created_at) }}</p>
      </div>
      <span class="pill">{{ o.status }}</span>
      <span>查看订单 →</span>
    </RouterLink>
    <div v-if="total > 12" class="pages">
      <button :disabled="page === 1" @click="goToPage(-1)">上一页</button>
      {{ page }}
      <button :disabled="page * 12 >= total" @click="goToPage(1)">下一页</button>
    </div>
  </section>
</template>
