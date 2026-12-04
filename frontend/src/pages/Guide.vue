<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, nextTick } from 'vue'
import { useRoute } from 'vue-router'
import { api, request, ApiError } from '../api'
import { readEvents } from '../stream'
import { type ChatSession, type Page, type Message, errorText, dateText } from '../types'
import ChatMessage from '../components/ChatMessage.vue'
const route = useRoute(),
  sessions = ref<ChatSession[]>([]),
  sid = ref(''),
  messages = ref<Message[]>([]),
  draft = ref(String(route.query.ask || '')),
  error = ref(''),
  status = ref(''),
  busy = ref(false),
  loading = ref(false),
  pending = ref<Message>(),
  question = ref(''),
  progress = ref<string[]>([]),
  edit = ref(''),
  title = ref(''),
  page = ref(1),
  total = ref(0),
  end = ref<HTMLElement>()
let generation = 0,
  listVersion = 0,
  run = '',
  controller: AbortController | undefined,
  disposed = false
const experts: Record<string, string> = {
  guide: '选购专家',
  pricing: '优惠专家',
  support: '订单与售后专家',
}
function scroll() {
  nextTick(() => end.value?.scrollIntoView({ block: 'nearest' }))
}
async function list() {
  const n = ++listVersion
  const p = await api<Page<ChatSession>>('/sessions?page_size=20&page=' + page.value)
  if (n === listVersion && !disposed) {
    sessions.value = p.items
    total.value = p.total
  }
}
async function flip(delta: number) {
  page.value += delta
  try {
    await list()
  } catch (e) {
    error.value = errorText(e)
  }
}
function interrupt() {
  const id = run
  run = ''
  if (id) void api('/chat/' + id + '/cancel', 'POST').catch(() => {})
  controller?.abort()
  controller = undefined
}
function reset() {
  generation++
  interrupt()
  busy.value = false
  loading.value = false
  pending.value = undefined
  question.value = ''
  status.value = ''
  error.value = ''
  progress.value = []
  edit.value = ''
}
async function history(id: string, n: number) {
  let cursor: number | null = 0
  const result: Message[] = []
  while (cursor !== null && generation === n) {
    const data: { items: Message[]; next_after: number | null } = await api(
      '/sessions/' + id + '/messages?limit=100&after_position=' + cursor,
    )
    result.push(
      ...data.items.filter(
        (m) =>
          m.role === 'user' || (m.role === 'assistant' && m.content && !m.payload.tool_calls?.length),
      ),
    )
    cursor = data.next_after
  }
  if (generation === n) {
    messages.value = result
    scroll()
  }
}
async function select(id: string) {
  if (sid.value === id && !error.value) return
  reset()
  sid.value = id
  messages.value = []
  draft.value = ''
  const n = generation
  loading.value = true
  try {
    await history(id, n)
  } catch (e) {
    if (n === generation) error.value = errorText(e)
  } finally {
    if (n === generation) loading.value = false
  }
}
async function create() {
  const n = generation
  const s = await api<ChatSession>('/sessions', 'POST', {
    title: draft.value.trim().slice(0, 48) || '新会话',
  })
  if (n !== generation) return ''
  sid.value = s.id
  page.value = 1
  await list()
  return s.id
}
async function newChat() {
  if (loading.value) return
  reset()
  sid.value = ''
  messages.value = []
  draft.value = ''
  const n = generation
  loading.value = true
  try {
    await create()
  } catch (e) {
    if (n === generation) error.value = errorText(e)
  } finally {
    if (n === generation) loading.value = false
  }
}
function beginRename() {
  title.value = sessions.value.find((s) => s.id === sid.value)?.title || ''
  edit.value = 'title'
}
async function change(remove: boolean) {
  const id = sid.value,
    n = generation
  if (!id || busy.value || loading.value) return
  loading.value = true
  try {
    await api(
      '/sessions/' + id,
      remove ? 'DELETE' : 'PATCH',
      remove ? undefined : { title: title.value.trim() },
    )
    if (n !== generation) return
    edit.value = ''
    if (remove) {
      reset()
      sid.value = ''
      messages.value = []
      page.value = 1
    }
    await list()
  } catch (e) {
    if (n === generation) error.value = errorText(e)
  } finally {
    if (n === generation) loading.value = false
  }
}
async function stop() {
  if (!busy.value) return
  const id = sid.value,
    old = question.value,
    epoch = generation
  const active = run
  if (active) {
    try {
      await api('/chat/' + active + '/cancel', 'POST')
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) return
    }
    if (epoch !== generation || !busy.value) return
    run = ''
  }
  reset()
  draft.value = old
  status.value = '已中断，可修改问题后重发'
  const n = generation
  if (id)
    try {
      await history(id, n)
    } catch (e) {
      if (n === generation) error.value = errorText(e)
    }
}
async function send() {
  const text = draft.value.trim()
  if (!text || busy.value || loading.value) return
  const n = generation
  busy.value = true
  error.value = ''
  status.value = '正在连接'
  progress.value = []
  question.value = text
  let startedRun = ''
  try {
    const id = sid.value || (await create())
    if (n !== generation || !id) return
    draft.value = ''
    controller = new AbortController()
    pending.value = { id: '', role: 'assistant', content: '', position: 0, payload: {} }
    scroll()
    const res = await request(
      '/chat/stream',
      'POST',
      { session_id: id, message: text },
      controller.signal,
    )
    let complete = false
    for await (const { name, data } of readEvents(res)) {
      if (n !== generation) return
      if (name === 'start') {
        startedRun = data.run_id
        run = startedRun
      }
      if (name === 'route')
        progress.value.push(
          '需求识别 · ' +
            ({
              recommend: '选购推荐',
              product: '商品咨询',
              coupon: '优惠试算',
              order: '我的订单',
              knowledge: '商城知识',
              mixed: '综合咨询',
              direct: '直接交流',
              clarify: '确认需求',
            }[String(data.intent)] || '导购'),
        )
      if (name === 'plan') {
        const names = data.tasks.map((t: { expert: string }) => experts[t.expert] || '导购')
        if (names.length) progress.value.push('任务规划 · ' + names.join('、'))
      }
      if (name === 'expert') progress.value.push((experts[data.expert] || '导购') + '开始查询')
      if (name === 'tool_call') progress.value.push('调用 ' + data.name)
      if (name === 'tool_result') progress.value.push(data.name + ' · ' + data.status)
      if (name === 'token' || name === 'replace') {
        status.value = '正在回答'
        pending.value.content =
          name === 'replace' ? data.text : (pending.value.content || '') + data.text
        scroll()
      }
      if (name === 'done') {
        complete = true
        pending.value.payload = data
        run = ''
        status.value = data.degraded ? '本轮使用了降级回答' : ''
      }
      if (name === 'cancelled') {
        draft.value = text
        status.value = '已中断，可修改问题后重发'
        return
      }
      if (name === 'error') throw Error('本轮未保存，请重新发送')
    }
    if (!complete) throw Error('连接中断，请核对会话记录后重试')
    await history(id, n)
    if (n === generation) {
      pending.value = undefined
      question.value = ''
      await list()
    }
  } catch (e) {
    if (n === generation) {
      error.value = errorText(e)
      draft.value = text
      status.value = ''
      if (sid.value)
        try {
          await history(sid.value, n)
          if (
            startedRun &&
            n === generation &&
            messages.value.some((m) => m.payload.run_id === startedRun)
          ) {
            draft.value = ''
            error.value = ''
            status.value = '已从会话历史恢复完整回答'
          }
        } catch {
          /* Keep the original failure visible. */
        }
    }
  } finally {
    if (n === generation) {
      busy.value = false
      run = ''
      pending.value = undefined
      question.value = ''
      controller = undefined
    }
  }
}
async function feedback(id: string, rating: string | null) {
  const session = sid.value
  try {
    await api('/sessions/' + session + '/messages/' + id + '/feedback', 'PUT', { rating })
    if (session === sid.value) {
      const msg = messages.value.find((m) => m.id === id)
      if (msg) msg.payload.feedback = rating
    }
  } catch (e) {
    error.value = errorText(e)
  }
}
onMounted(async () => {
  const n = generation
  try {
    await list()
    if (
      n === generation &&
      !disposed &&
      !busy.value &&
      !loading.value &&
      !sid.value &&
      !draft.value &&
      sessions.value.length
    )
      await select(sessions.value[0].id)
  } catch (e) {
    if (!disposed) error.value = errorText(e)
  }
})
onBeforeUnmount(() => {
  disposed = true
  reset()
  listVersion++
})
</script>
<template>
  <div class="guide-layout">
    <aside class="panel history">
      <h2>历史会话</h2>
      <button class="btn" @click="newChat">＋ 新建会话</button>
      <div class="session-list">
        <button
          v-for="s in sessions"
          :key="s.id"
          :class="{ active: sid === s.id }"
          @click="select(s.id)"
        >
          <b>{{ s.title || '未命名会话' }}</b>
          <small>{{ dateText(s.last_active_at) }}</small>
        </button>
      </div>
      <div v-if="total > 20" class="pages">
        <button :disabled="page <= 1" @click="flip(-1)">上一页</button>
        <button :disabled="page * 20 >= total" @click="flip(1)">下一页</button>
      </div>
    </aside>
    <section class="panel dialogue">
      <header class="chat-head">
        <div>
          <small>✳ 寻物</small>
          <h1>AI 导购</h1>
        </div>
        <div v-if="sid" class="row">
          <button :disabled="busy || loading" @click="beginRename">重命名</button>
          <button :disabled="busy || loading" @click="edit = 'delete'">删除会话</button>
        </div>
      </header>
      <form v-if="edit === 'title'" class="row" @submit.prevent="change(false)">
        <label>
          会话标题
          <input required maxlength="80" v-model.trim="title" />
        </label>
        <button class="outline" :disabled="loading">保存标题</button>
        <button type="button" @click="edit = ''">取消</button>
      </form>
      <div v-if="edit === 'delete'" class="row">
        <p>删除此会话及全部消息？</p>
        <button class="outline" :disabled="loading" @click="change(true)">确认删除</button>
        <button @click="edit = ''">保留</button>
      </div>
      <div class="transcript" aria-label="对话记录">
        <p v-if="loading">正在加载会话…</p>
        <div v-if="!loading && !busy && !messages.length" class="welcome">
          <i>✳</i>
          <h2>今天想找什么？</h2>
          <p>告诉我使用场景、预算，或想比较的商品。</p>
          <div class="chips">
            <button
              v-for="s in ['推荐通勤耳机', '帮我比较 P101 和 P102', '查看我的订单']"
              :key="s"
              @click="draft = s"
            >
              {{ s }}
            </button>
          </div>
        </div>
        <ChatMessage v-for="m in messages" :key="m.id" :m="m" @feedback="feedback" />
        <div v-if="question" class="bubble user">
          <small>你</small>
          <p>{{ question }}</p>
        </div>
        <details v-if="busy && progress.length" open class="progress">
          <summary>执行进度</summary>
          <ul>
            <li v-for="(p, i) in progress" :key="i">{{ p }}</li>
          </ul>
        </details>
        <ChatMessage v-if="pending?.content" :m="pending" pending />
        <div ref="end"></div>
      </div>
      <div role="status" class="muted">{{ status }}</div>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <form class="compose" @submit.prevent="send">
        <textarea
          v-model="draft"
          aria-label="导购问题"
          placeholder="输入选购需求或继续追问…"
          rows="2"
          maxlength="2000"
          @keydown.enter.exact="
            (e) => {
              if (!e.isComposing) {
                e.preventDefault()
                send()
              }
            }
          "
        ></textarea>
        <button v-if="busy" class="outline" type="button" @click="stop">中断回答</button>
        <button v-else class="btn" :disabled="loading || !draft.trim()">发送 ↑</button>
      </form>
    </section>
  </div>
</template>
