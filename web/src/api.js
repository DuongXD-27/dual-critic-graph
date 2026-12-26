import { useCallback, useEffect, useRef, useState } from 'react'

const BASE = import.meta.env.VITE_API_BASE || ''

async function request(path, opts = {}) {
  const res = await fetch(BASE + path, {
    headers: opts.body ? { 'Content-Type': 'application/json' } : undefined,
    ...opts,
  })
  const text = await res.text()
  let data = null
  try { data = text ? JSON.parse(text) : null } catch { data = text }
  if (!res.ok) {
    const d = data && data.detail
    const msg = typeof d === 'string' ? d : (d && d.message) || (typeof data === 'string' ? data : res.statusText)
    const err = new Error(msg || `Lỗi ${res.status}`)
    err.status = res.status
    throw err
  }
  return data
}

export function qs(params = {}) {
  const p = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '' && v !== false) p.set(k, v)
  })
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const get = (path, params) => request(path + qs(params))
export const post = (path, body) => request(path, { method: 'POST', body: JSON.stringify(body || {}) })
export const enc = encodeURIComponent

/** Gọi API khi deps đổi; trả về { data, error, loading, reload }. */
export function useApi(fn, deps) {
  const [state, setState] = useState({ data: null, error: null, loading: true })
  const seq = useRef(0)
  const load = useCallback(() => {
    const my = ++seq.current
    setState((s) => ({ ...s, loading: true, error: null }))
    Promise.resolve()
      .then(fn)
      .then((data) => { if (my === seq.current) setState({ data, error: null, loading: false }) })
      .catch((error) => { if (my === seq.current) setState({ data: null, error, loading: false }) })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  useEffect(() => { load() }, [load])
  return { ...state, reload: load }
}

/** Theo dõi một tác vụ nền tới khi xong. */
export function useJob(jobId, onDone) {
  const [job, setJob] = useState(null)
  useEffect(() => {
    if (!jobId) return undefined
    let stop = false
    const tick = async () => {
      try {
        const j = await get(`/api/jobs/${jobId}`)
        if (stop) return
        setJob(j)
        if (j.status === 'done' || j.status === 'error') { onDone && onDone(j); return }
      } catch (e) { if (!stop) setJob({ status: 'error', message: e.message }) ; return }
      setTimeout(tick, 1500)
    }
    tick()
    return () => { stop = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId])
  return job
}

/** Giá trị nhớ trong trình duyệt (tên người gán...). Không bắt buộc: trình duyệt chặn thì dùng giá trị trong bộ nhớ. */
export function useStored(key, initial) {
  const [v, setV] = useState(() => {
    try { const x = localStorage.getItem(key); return x === null ? initial : JSON.parse(x) } catch { return initial }
  })
  const set = useCallback((x) => {
    setV(x)
    try { localStorage.setItem(key, JSON.stringify(x)) } catch { /* bỏ qua */ }
  }, [key])
  return [v, set]
}
