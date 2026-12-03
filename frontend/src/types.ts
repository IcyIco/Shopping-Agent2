export const categories = ['耳机', '键盘', '鼠标', '背包', '水杯', '充电宝'] as const
export type Category = (typeof categories)[number]
export const art: Record<string, string> = {
  耳机: 'audio',
  键盘: 'keys',
  鼠标: 'mouse',
  背包: 'bag',
  水杯: 'cup',
  充电宝: 'power',
}
export interface Card {
  id: string
  name: string
  category: string
  price: string
  stock: number
}
export interface Product extends Card {
  sales: number
  rating: number
  tags: string[]
  colors: string[]
}
export interface Detail extends Product {
  specifications: Record<string, string>
  description: string | null
  review_summary: string | null
  selling_points: { title: string; text: string; image: string; alt: string }[]
}
export interface Page<T> {
  items: T[]
  page: number
  page_size: number
  total: number
}
export interface Coupon {
  id: string
  name: string
  category: string | null
  discount: string
  min_spend: string
}
export interface Quote {
  product_id: string
  quantity: number
  unit_price: string
  subtotal: string
  discount: string
  payable: string
  applied: Coupon[]
  eligible: Coupon[]
}
export interface Comparison {
  product: Detail
  strengths: string[]
  considerations: string[]
}
export interface Prefs {
  budget: string | null
  brands: string[]
  categories: string[]
  note: string
}
export interface Order {
  id: string
  status: string
  created_at: string
}
export interface OrderDetail extends Order {
  items: { product_code: string; product_name: string; quantity: number; unit_price: string }[]
  tracking: { time: string; detail: string }[]
}
export interface Sale {
  order_id: string
  available: string[]
  case: null | { id: string; stage: string; kind: string; reason: string; updated_at: string }
}
export interface ChatSession {
  id: string
  title: string | null
  last_active_at: string
}
export interface Citation {
  id: string
  title: string
  excerpt: string
  citation: string
}
export interface Step {
  stage: string
  name?: string
  status?: string
  ms?: number
  experts?: string[]
}
export interface Draft {
  order_id: string
  kind: string
  reason: string
}
export interface Meta {
  run_id?: string
  cards?: Card[]
  citations?: Citation[]
  quotes?: Quote[]
  comparisons?: Comparison[]
  actions?: Draft[]
  trace?: Step[]
  feedback?: string | null
  tool_calls?: unknown[]
  degraded?: boolean
}
export interface Message {
  id: string
  role: string
  content: string | null
  position: number
  payload: Meta
}
export interface Me {
  id: string
  username: string
}
export function dateText(s: string) {
  return new Date(s).toLocaleString('zh-CN', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}
export function errorText(e: unknown) {
  return e instanceof Error ? e.message : '请求失败，请重试'
}
