<script setup lang="ts">
import { ref, watch } from 'vue'
import { useShop } from '../stores'
import { api } from '../api'
import { art, errorText, type Comparison } from '../types'
const shop = useShop(),
  items = ref<Comparison[]>([]),
  err = ref(''),
  busy = ref(false)
watch(
  () => shop.compare.map((x) => x.id),
  async (ids, _, cleanup) => {
    const ctl = new AbortController()
    cleanup(() => ctl.abort())
    items.value = []
    err.value = ''
    busy.value = false
    if (ids.length < 2) return
    busy.value = true
    try {
      items.value = await api('/compare', 'POST', { ids }, ctl.signal)
    } catch (e) {
      if (!ctl.signal.aborted) err.value = errorText(e)
    } finally {
      if (!ctl.signal.aborted) busy.value = false
    }
  },
  { immediate: true },
)
</script>
<template>
  <RouterLink class="back" to="/">← 继续选购</RouterLink>
  <h1>商品对比</h1>
  <p class="muted">选择 2 至 4 件商品，按同一组指标比较。</p>
  <div class="chips">
    <button v-for="p in shop.compare" :key="p.id" @click="shop.toggleCompare(p)">{{ p.name }} ×</button>
  </div>
  <p v-if="err" class="error">{{ err }}</p>
  <p v-else-if="busy">正在比较…</p>
  <p v-else-if="items.length < 2" class="empty">
    请再选择商品。
    <RouterLink to="/">返回商城 →</RouterLink>
  </p>
  <div v-else class="table-scroll">
    <table class="compare-table">
      <thead>
        <tr>
          <th>比较项目</th>
          <th v-for="x in items" :key="x.product.id">
            <img :src="'/visuals/' + art[x.product.category] + '.webp'" alt="" />
            <RouterLink :to="'/products/' + x.product.id">{{ x.product.name }}</RouterLink>
          </th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="key in [
            '价格',
            '库存',
            '优势',
            '选购取舍',
            ...new Set(items.flatMap((x) => Object.keys(x.product.specifications))),
          ]"
          :key="key"
        >
          <th>{{ key }}</th>
          <td v-for="x in items" :key="x.product.id">
            {{
              key === '价格'
                ? '¥' + x.product.price
                : key === '库存'
                  ? x.product.stock
                  : key === '优势'
                    ? x.strengths.join('；')
                    : key === '选购取舍'
                      ? x.considerations.join('；')
                      : x.product.specifications[key] || '未标注'
            }}
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
