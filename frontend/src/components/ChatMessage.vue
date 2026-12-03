<script setup lang="ts">
import { computed } from 'vue'
import MarkdownIt from 'markdown-it'
import { useRouter } from 'vue-router'
import { useShop } from '../stores'
import { type Draft, type Message } from '../types'
import ProductCard from './ProductCard.vue'
const md = new MarkdownIt({ html: false, linkify: false, breaks: true }).disable(['image'])
md.validateLink = (s: string) => /^https?:\/\//i.test(s)
const props = defineProps<{ m: Message; pending?: boolean }>(),
  emit = defineEmits<{ feedback: [id: string, value: string | null] }>()
const shop = useShop(),
  router = useRouter(),
  html = computed(() => md.render(props.m.content || ''))
function apply(d: Draft) {
  shop.draft = d
  router.push('/orders/' + d.order_id)
}
</script>
<template>
  <article :class="['bubble', m.role]">
    <small>{{ m.role === 'user' ? '你' : '✳ 寻物导购' }}</small>
    <p v-if="m.role === 'user'">{{ m.content }}</p>
    <div v-else class="markdown" v-html="html"></div>
    <div v-if="m.payload.cards?.length" class="chat-cards">
      <ProductCard v-for="p in m.payload.cards" :key="p.id" :p="p" />
    </div>
    <div v-if="(m.payload.comparisons?.length || 0) > 1" class="table-scroll">
      <table class="compare-table">
        <caption>本轮商品对比</caption>
        <thead>
          <tr>
            <th>商品</th>
            <th>价格 / 库存</th>
            <th>优势与取舍</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="c in m.payload.comparisons" :key="c.product.id">
            <th>{{ c.product.name }}</th>
            <td>¥{{ c.product.price }} / {{ c.product.stock }}</td>
            <td>{{ [...c.strengths, ...c.considerations].join('；') }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <dl v-for="q in m.payload.quotes" :key="q.product_id" class="facts">
      <dt>{{ q.product_id }} × {{ q.quantity }}</dt>
      <dd>优惠 ¥{{ q.discount }} · 应付 ¥{{ q.payable }}</dd>
    </dl>
    <details v-if="m.payload.citations?.length">
      <summary>引用来源（{{ m.payload.citations.length }}）</summary>
      <blockquote v-for="c in m.payload.citations" :key="c.citation">
        <b>{{ c.id }} · {{ c.title }}</b>
        <p>{{ c.excerpt }}</p>
        <small>{{ c.citation }}</small>
      </blockquote>
    </details>
    <button v-for="d in m.payload.actions" :key="d.order_id" class="outline" @click="apply(d)">
      核对 {{ d.order_id }} 售后草稿 →
    </button>
    <details v-if="m.payload.trace?.some((t) => t.stage === 'tool' || t.stage === 'plan')">
      <summary>本轮执行记录</summary>
      <ul>
        <li
          v-for="(t, i) in m.payload.trace.filter((t) => t.stage === 'tool' || t.stage === 'plan')"
          :key="i"
        >
          {{
            t.stage === 'tool'
              ? t.name + ' · ' + t.status + ' · ' + t.ms + ' ms'
              : '专家分工 · ' + (t.experts || []).join('、')
          }}
        </li>
      </ul>
    </details>
    <div class="feedback" v-if="m.role === 'assistant' && !pending && m.id">
      <button
        v-for="v in ['useful', 'unhelpful']"
        :key="v"
        :aria-pressed="m.payload.feedback === v"
        @click="emit('feedback', m.id, m.payload.feedback === v ? null : v)"
      >
        {{ v === 'useful' ? '有帮助' : '需改进' }}
      </button>
    </div>
  </article>
</template>
