<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuth } from '../stores'
import { localNext } from '../router'
import { errorText } from '../types'
const auth = useAuth(),
  r = useRoute(),
  router = useRouter(),
  reg = ref(false),
  name = ref(''),
  pass = ref(''),
  busy = ref(false),
  error = ref('')
function chooseMode(register: boolean) {
  reg.value = register
  error.value = ''
}
async function submit() {
  busy.value = true
  error.value = ''
  try {
    await auth.signIn(name.value.trim(), pass.value, reg.value)
    await router.replace(localNext(r.query.next))
  } catch (e) {
    error.value = errorText(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <section class="auth-panel">
    <div class="brandmark">✳</div>
    <h1>{{ reg ? '创建寻物账号' : '欢迎回到寻物' }}</h1>
    <div class="switch">
      <button :class="{ active: !reg }" @click="chooseMode(false)">登录</button>
      <button :class="{ active: reg }" @click="chooseMode(true)">注册</button>
    </div>
    <form @submit.prevent="submit" class="stack">
      <label>
        用户名
        <input v-model="name" autocomplete="username" maxlength="100" required />
      </label>
      <label>
        密码
        <input
          type="password"
          v-model="pass"
          :minlength="reg ? 8 : 1"
          :autocomplete="reg ? 'new-password' : 'current-password'"
          :placeholder="reg ? '至少 8 个字符' : ''"
          required
        />
      </label>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button class="btn" :disabled="busy">{{ busy ? '请稍候…' : reg ? '注册并登录' : '登录' }}</button>
    </form>
  </section>
</template>
