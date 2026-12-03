<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { art, errorText, type Card, type Product } from '../types'
import { useShop, useAuth } from '../stores'
const props = defineProps<{ p: Card | Product }>(),
  shop = useShop(),
  auth = useAuth(),
  router = useRouter(),
  route = useRoute(),
  busy = ref(false)
const saved = computed(() => shop.favorites.some((x) => x.id === props.p.id)),
  selected = computed(() => shop.compare.some((x) => x.id === props.p.id))
async function fav() {
  if (!auth.me) {
    router.push({ path: '/login', query: { next: route.fullPath } })
    return
  }
  busy.value = true
  try {
    await shop.toggleFavorite(props.p)
  } catch (e) {
    shop.inform(errorText(e))
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <article class="product-card">
    <div :class="'tile tone-' + art[p.category]">
      <RouterLink :to="'/products/' + p.id" :aria-label="'查看 ' + p.name">
        <img :src="'/visuals/' + art[p.category] + '.webp'" alt="品类示意" loading="lazy" />
      </RouterLink>
      <button
        class="heart"
        :class="{ saved }"
        :aria-label="(saved ? '取消收藏 ' : '收藏 ') + p.name"
        :aria-pressed="saved"
        @click="fav"
        :disabled="busy"
      >
        {{ saved ? '♥' : '♡' }}
      </button>
    </div>
    <div class="product-body">
      <small>{{ p.category }} · {{ p.id }}</small>
      <RouterLink class="product-name" :to="'/products/' + p.id">{{ p.name }}</RouterLink>
      <div v-if="'tags' in p" class="tags">
        <span v-for="tag in p.tags.slice(0, 2)" :key="tag">{{ tag }}</span>
      </div>
      <div class="price-row">
        <b>¥{{ p.price }}</b>
        <button class="tiny" :aria-pressed="selected" @click="shop.toggleCompare(p)">
          {{ selected ? '✓ 已选' : '＋ 对比' }}
        </button>
      </div>
    </div>
  </article>
</template>
