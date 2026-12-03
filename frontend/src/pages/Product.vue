<script setup lang="ts">
import { ref, watch, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { art, errorText, type Coupon, type Detail, type Quote } from '../types'
import { useShop, useAuth } from '../stores'
const route = useRoute(),
  router = useRouter(),
  shop = useShop(),
  auth = useAuth(),
  p = ref<Detail>(),
  quote = ref<Quote>(),
  eligible = ref<Coupon[]>([]),
  qty = ref(1),
  manual = ref(false),
  chosen = ref<string[]>([]),
  error = ref(''),
  qerror = ref(''),
  busy = ref(false)
let epoch = 0,
  qid = 0
async function price() {
  if (!p.value) return
  const i = ++qid
  busy.value = true
  qerror.value = ''
  try {
    const v = await api<Quote>('/coupons/quote', 'POST', {
      product_id: p.value.id,
      quantity: qty.value,
      coupons: manual.value ? chosen.value : null,
    })
    if (i === qid) {
      quote.value = v
      eligible.value = v.eligible
    }
  } catch (e) {
    if (i === qid) {
      qerror.value = errorText(e)
      quote.value = undefined
    }
  } finally {
    if (i === qid) busy.value = false
  }
}
function resetQuote(automatic: boolean) {
  if (automatic) manual.value = false
  chosen.value = []
  price()
}
async function load() {
  const n = ++epoch
  ++qid
  p.value = undefined
  quote.value = undefined
  eligible.value = []
  error.value = ''
  qty.value = 1
  manual.value = false
  chosen.value = []
  try {
    const v = await api<Detail>('/products/' + encodeURIComponent(String(route.params.id)))
    if (n === epoch) {
      p.value = v
      await price()
    }
  } catch (e) {
    if (n === epoch) error.value = errorText(e)
  }
}
watch(() => route.params.id, load, { immediate: true })
onBeforeUnmount(() => {
  epoch++
  qid++
})
async function fav() {
  if (!auth.me) return router.push({ path: '/login', query: { next: route.fullPath } })
  if (p.value)
    try {
      await shop.toggleFavorite(p.value)
    } catch (e) {
      shop.inform(errorText(e))
    }
}
</script>
<template>
  <RouterLink class="back" to="/">← 返回商城</RouterLink>
  <p v-if="error" class="error">{{ error }}</p>
  <p v-else-if="!p">正在加载商品…</p>
  <template v-else>
    <section class="detail-top">
      <div :class="'detail-art tone-' + art[p.category]">
        <img :src="'/visuals/' + art[p.category] + '.webp'" :alt="p.category + '品类示意'" />
      </div>
      <div>
        <small>{{ p.category }} · {{ p.id }}</small>
        <h1>{{ p.name }}</h1>
        <div class="tags">
          <span v-for="t in p.tags" :key="t">{{ t }}</span>
        </div>
        <p class="bigprice">¥{{ p.price }}</p>
        <p>库存 {{ p.stock }} · 销量 {{ p.sales }} · 好评率 {{ p.rating }}%</p>
        <div class="row">
          <button class="btn" @click="fav">
            {{ shop.favorites.some((x) => x.id === p!.id) ? '取消收藏' : '收藏商品' }}
          </button>
          <button class="outline" @click="shop.toggleCompare(p)">
            {{ shop.compare.some((x) => x.id === p!.id) ? '移出对比' : '加入对比' }}
          </button>
          <RouterLink :to="{ path: '/guide', query: { ask: '请介绍 ' + p.id + ' 的使用场景' } }">
            咨询导购 ↗
          </RouterLink>
        </div>
      </div>
    </section>
    <div class="twocol">
      <section class="panel">
        <h2>商品详情</h2>
        <p>{{ p.description }}</p>
        <dl class="facts">
          <template v-for="(v, k) in p.specifications" :key="k">
            <dt>{{ k }}</dt>
            <dd>{{ v }}</dd>
          </template>
          <dt>颜色</dt>
          <dd>{{ p.colors.join(' / ') }}</dd>
        </dl>
        <h3>使用反馈</h3>
        <p>{{ p.review_summary }}</p>
        <figure v-for="s in p.selling_points" :key="s.title">
          <img :src="s.image" :alt="s.alt" />
          <figcaption>
            <b>{{ s.title }}</b>
            · {{ s.text }}
          </figcaption>
        </figure>
      </section>
      <section class="panel">
        <h2>优惠试算</h2>
        <form class="stack" @submit.prevent="price">
          <label>
            数量
            <input
              v-model.number="qty"
              type="number"
              min="1"
              max="99"
              required
              @change="resetQuote(true)"
            />
          </label>
          <label class="inline">
            <input type="checkbox" v-model="manual" @change="resetQuote(false)" />
            自行选券
          </label>
          <div v-if="manual">
            <label v-for="c in eligible" :key="c.id" class="inline">
              <input type="checkbox" v-model="chosen" :value="c.id" />
              {{ c.name }}
            </label>
          </div>
          <button class="outline" :disabled="busy">重新计算</button>
        </form>
        <p v-if="qerror" class="error">{{ qerror }}</p>
        <dl v-if="quote" class="facts">
          <dt>小计</dt>
          <dd>¥{{ quote.subtotal }}</dd>
          <dt>优惠</dt>
          <dd>−¥{{ quote.discount }}</dd>
          <dt>预计应付</dt>
          <dd>
            <b>¥{{ quote.payable }}</b>
          </dd>
        </dl>
        <p class="muted">{{ quote?.applied.map((c) => c.name).join(' ＋ ') || '当前未使用优惠券' }}</p>
      </section>
    </div>
  </template>
</template>
