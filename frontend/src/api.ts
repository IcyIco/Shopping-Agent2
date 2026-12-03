const KEY = 'xunwu.access'
export const credentials = {
  get: () => sessionStorage.getItem(KEY) || '',
  set: (v: string) => (v ? sessionStorage.setItem(KEY, v) : sessionStorage.removeItem(KEY)),
}
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message)
  }
}
export async function request(path: string, method = 'GET', body?: unknown, signal?: AbortSignal) {
  const token = credentials.get()
  const response = await fetch('/api' + path, {
    method,
    signal,
    headers: {
      ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...(token ? { Authorization: 'Bearer ' + token } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    if (
      response.status === 401 &&
      token &&
      credentials.get() === token &&
      !path.startsWith('/auth/login')
    ) {
      credentials.set('')
      window.dispatchEvent(new Event('auth-expired'))
    }
    const data = await response.json().catch(() => ({}))
    const detail =
      typeof data.detail === 'string'
        ? data.detail
        : Array.isArray(data.detail)
          ? data.detail
              .map(
                (e: { loc?: string[]; msg: string }) => (e.loc || []).slice(1).join('.') + ' ' + e.msg,
              )
              .join('；')
          : '请求失败（' + response.status + '）'
    throw new ApiError(response.status, detail)
  }
  return response
}
export async function api<T>(
  path: string,
  method = 'GET',
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const r = await request(path, method, body, signal)
  return r.status === 204 ? (undefined as T) : ((await r.json()) as T)
}
export function params(values: Record<string, string | number | undefined>) {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(values)) if (v !== undefined && v !== '') p.set(k, String(v))
  return p.toString()
}
