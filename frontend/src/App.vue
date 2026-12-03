<script setup lang="ts">
import { ref, onBeforeUnmount } from 'vue'
import { readEvents } from './stream'

const jwt = ref(''), session = ref(''), question = ref(''), answer = ref(''), status = ref('')
const steps = ref<string[]>([]), citations = ref<{id:string,title:string,excerpt:string}[]>([])
const busy = ref(false), runId = ref('')
let controller: AbortController | undefined
const experts: Record<string,string> = { guide: '导购', pricing: '比价', support: '订单与售后' }

function headers() {
  return { Authorization: 'Bearer ' + jwt.value.trim(), 'Content-Type': 'application/json' }
}
async function send() {
  if (busy.value || !jwt.value.trim() || !question.value.trim()) return
  busy.value = true
  runId.value = ''; answer.value = ''; steps.value = []; citations.value = []; status.value = '连接中'
  controller = new AbortController()
  let finished = false
  try {
    if (!session.value.trim()) {
      const r = await fetch('/api/sessions', {method:'POST', headers:headers(), body:'{}', signal:controller.signal})
      if (!r.ok) throw new Error('创建会话失败（' + r.status + '）')
      session.value = (await r.json()).id
    }
    const response = await fetch('/api/chat/stream', {method:'POST', headers:headers(), signal:controller.signal,
      body:JSON.stringify({session_id:session.value.trim(), message:question.value.trim()})})
    if (!response.ok) throw new Error('对话请求失败（' + response.status + '）')
    for await (const {name,data} of readEvents(response)) {
      if (name === 'start') { runId.value = data.run_id; status.value = '处理中' }
      if (name === 'plan') steps.value.push(...data.tasks.map((t:{expert:string,goal:string}) => experts[t.expert] + ' · ' + t.goal))
      if (name === 'tool_call') steps.value.push('正在调用 ' + data.name)
      if (name === 'tool_result') steps.value.push(data.name + ' · ' + data.status + ' · ' + data.ms + ' ms')
      if (name === 'token') answer.value += data.text
      if (name === 'replace') answer.value = data.text
      if (name === 'done') { citations.value = data.citations; status.value = data.degraded ? '已保存降级回答' : '已保存'; finished = true }
      if (name === 'error' || name === 'cancelled') {
        answer.value = ''; status.value = name === 'cancelled' ? '已中断' : '未提交，请刷新会话历史'; finished = true
      }
    }
    if (!finished) throw new Error('连接已结束，未收到完成回执')
  } catch (error) {
    answer.value = ''; status.value = controller?.signal.aborted ? '连接已关闭' : String(error)
  } finally {
    busy.value = false; controller = undefined
  }
}
async function stop() {
  if (!runId.value) { controller?.abort(); return }
  try {
    const r = await fetch('/api/chat/' + runId.value + '/cancel', {method:'POST', headers:headers()})
    if (r.status === 409) status.value = '正在提交'
    else if (!r.ok) controller?.abort()
  } catch { controller?.abort() }
}
onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <main>
    <header><h1>导购对话</h1><output aria-live="polite">{{ status }}</output></header>
    <form @submit.prevent="send">
      <div class="credentials">
        <label>访问令牌<input type="password" v-model="jwt" autocomplete="off" :disabled="busy" required></label>
        <label>会话 ID<input v-model="session" placeholder="留空创建会话" :disabled="busy"></label>
      </div>
      <label>购物问题<textarea rows="3" v-model="question" maxlength="2000" required :disabled="busy"></textarea></label>
      <button type="submit" :disabled="busy">发送</button>
      <button v-if="busy" type="button" class="secondary" @click="stop">中断</button>
    </form>
    <section v-if="answer"><h2>回答</h2><p class="answer">{{ answer }}</p>
      <blockquote v-for="c in citations" :key="c.id"><strong>{{ c.id }} · {{ c.title }}</strong><p>{{ c.excerpt }}</p></blockquote>
    </section>
    <details v-if="steps.length" open><summary>执行过程</summary><ol><li v-for="(step,i) in steps" :key="i">{{ step }}</li></ol></details>
  </main>
</template>

<style>
*{box-sizing:border-box}body{margin:0;background:#f5f5f0;color:#192930;font:16px/1.55 system-ui,sans-serif}
main{max-width:760px;margin:5vh auto;padding:24px}header,.credentials{display:flex;align-items:baseline;gap:18px}
header{justify-content:space-between;border-bottom:2px solid #254e48;margin-bottom:24px}h1{font-size:2rem;margin:0 0 12px}
output{color:#385b52}label{display:block;flex:1;min-width:0;font-weight:600}input,textarea{display:block;width:100%;margin:6px 0 18px;
border:1px solid #a7b8b3;border-radius:5px;background:#fff;padding:10px;font:inherit;color:inherit}
button{font:inherit;border:0;border-radius:5px;background:#22554b;color:white;padding:8px 24px;cursor:pointer}button:disabled{opacity:.5}
.secondary{margin-left:8px;background:#485659}section,details{border-top:1px solid #bbc8c2;margin-top:24px;padding-top:16px}
h2{font-size:1.15rem}summary{cursor:pointer;font-weight:600}.answer{white-space:pre-wrap}blockquote{margin:12px 0;padding-left:14px;border-left:3px solid #84a299}
@media(max-width:600px){.credentials{display:block}main{padding:16px}}
</style>
