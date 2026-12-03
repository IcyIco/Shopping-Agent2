<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { useShop } from '../stores'
import { dateText, errorText, type OrderDetail, type Sale } from '../types'
const route = useRoute(),
  shop = useShop(),
  order = ref<OrderDetail>(),
  sale = ref<Sale>(),
  kind = ref(''),
  reason = ref(''),
  err = ref(''),
  busy = ref(false),
  loading = ref(false)
let version = 0
async function load() {
  const n = ++version,
    id = String(route.params.id)
  loading.value = true
  err.value = ''
  order.value = undefined
  sale.value = undefined
  try {
    const [o, s] = await Promise.all([
      api<OrderDetail>('/orders/' + id),
      api<Sale>('/orders/' + id + '/after-sale'),
    ])
    if (n !== version) return
    order.value = o
    sale.value = s
    const draft = shop.draft?.order_id === id ? shop.draft : null
    kind.value = draft && s.available.includes(draft.kind) ? draft.kind : s.available[0] || ''
    reason.value = draft?.reason || ''
    if (draft) shop.draft = null
  } catch (e) {
    if (n === version) err.value = errorText(e)
  } finally {
    if (n === version) loading.value = false
  }
}
watch(() => route.params.id, load, { immediate: true })
async function act(action: 'apply' | 'advance' | 'cancel') {
  if (!sale.value || busy.value) return
  const id = sale.value.order_id,
    n = version
  busy.value = true
  err.value = ''
  try {
    const body =
      action === 'apply'
        ? { kind: kind.value, reason: reason.value }
        : { action, expected_stage: sale.value.case?.stage }
    const s = await api<Sale>(
      '/orders/' + id + '/after-sale',
      action === 'apply' ? 'POST' : 'PATCH',
      body,
    )
    if (n === version) {
      sale.value = s
      kind.value = s.available[0] || ''
      shop.inform('模拟售后进度已更新')
    }
  } catch (e) {
    if (n === version) err.value = errorText(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <RouterLink to="/account/orders" class="back">← 我的订单</RouterLink>
  <h1>订单详情</h1>
  <p v-if="loading">正在加载…</p>
  <p v-if="err" role="alert" class="error">
    {{ err }}
    <button @click="load">刷新</button>
  </p>
  <div v-if="order && sale" class="twocol">
    <section class="panel">
      <div class="row">
        <h2>{{ order.id }}</h2>
        <span class="pill">{{ order.status }}</span>
      </div>
      <small>{{ dateText(order.created_at) }}</small>
      <div class="line" v-for="i in order.items" :key="i.product_code">
        <b>{{ i.product_name }}</b>
        <p>{{ i.product_code }} · 成交单价 ¥{{ i.unit_price }} × {{ i.quantity }}</p>
      </div>
      <h3>物流记录</h3>
      <p v-if="!order.tracking.length" class="muted">暂无物流记录</p>
      <div class="line" v-for="t in order.tracking" :key="t.time + t.detail">
        {{ t.time }} · {{ t.detail }}
      </div>
    </section>
    <section class="panel">
      <h2>模拟售后</h2>
      <p class="muted">申请与进度仅用于教学演示，不产生实际退款或物流。</p>
      <div v-if="sale.case" class="line">
        <b>{{ sale.case.kind }} · {{ sale.case.stage }}</b>
        <p>{{ sale.case.reason }}</p>
        <small>{{ dateText(sale.case.updated_at) }}</small>
        <div class="row" v-if="['已提交', '处理中'].includes(sale.case.stage)">
          <button :disabled="busy" class="btn" @click="act('advance')">
            {{ sale.case.stage === '已提交' ? '模拟受理' : '模拟完成' }}
          </button>
          <button :disabled="busy" @click="act('cancel')">撤销申请</button>
        </div>
      </div>
      <form v-if="sale.available.length" class="stack" @submit.prevent="act('apply')">
        <label>
          申请类型
          <select v-model="kind">
            <option v-for="x in sale.available" :key="x">{{ x }}</option>
          </select>
        </label>
        <label>
          申请原因
          <textarea rows="3" v-model.trim="reason" maxlength="300" required></textarea>
        </label>
        <button class="btn" :disabled="busy">确认提交模拟申请</button>
      </form>
      <p v-else-if="!sale.case">当前订单状态无法申请售后。</p>
      <RouterLink :to="{ path: '/guide', query: { ask: '想咨询订单 ' + order.id + ' 的售后政策' } }">
        咨询售后导购 ↗
      </RouterLink>
    </section>
  </div>
</template>
