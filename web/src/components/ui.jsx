import { Link } from 'react-router-dom'

export function Badge({ v, children, kind }) {
  const label = children ?? v
  if (label === null || label === undefined || label === '') return <span className="badge">—</span>
  return <span className={`badge ${kind || v || ''}`}>{label}</span>
}

export function Loading({ what }) {
  return <div className="empty">Đang tải{what ? ` ${what}` : ''}…</div>
}

export function ErrorBox({ error }) {
  if (!error) return null
  return <div className="callout bad">Lỗi: {error.message || String(error)}</div>
}

export function Empty({ children }) {
  return <div className="empty">{children}</div>
}

export function Kpi({ label, value, detail, to }) {
  const body = (
    <div className="card kpi">
      <div className="l">{label}</div>
      <div className="v">{value ?? '—'}</div>
      {detail && <div className="d">{detail}</div>}
    </div>
  )
  return to ? <Link to={to} style={{ color: 'inherit', textDecoration: 'none' }}>{body}</Link> : body
}

export function Triple({ head, rel, tail, relVi, dir }) {
  return (
    <span className="triple">
      {dir === 'backward' ? <>{tail} <span className="rel">—{rel}→</span> {head}</> : <>{head} <span className="rel">—{rel}→</span> {tail}</>}
      {relVi && <span className="muted small" style={{ fontWeight: 400 }}> ({relVi})</span>}
    </span>
  )
}

export function Quote({ text, vi, meta, showVi }) {
  return (
    <div className="quote">
      {meta && <div className="muted small">{meta}</div>}
      <div>{text || <i className="muted">(không có nội dung)</i>}</div>
      {showVi && vi && <div className="vi">{vi}</div>}
    </div>
  )
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="tabs">
      {tabs.map(([k, t]) => (
        <button key={k} className={value === k ? 'on' : ''} onClick={() => onChange(k)}>{t}</button>
      ))}
    </div>
  )
}

export function Bar({ value, max }) {
  const pct = max ? Math.min(100, Math.round((100 * value) / max)) : 0
  return <div className="bar"><span style={{ width: `${pct}%` }} /></div>
}

export function fmt(x, d = 3) {
  if (x === null || x === undefined) return '—'
  if (typeof x === 'number') return x.toFixed(d).replace('.', ',')
  return x
}

export function pct(a, b) {
  if (!b) return '—'
  return `${Math.round((100 * a) / b)}%`
}

export function pathText(path) {
  if (!path || !path.length) return '(chưa đi bước nào)'
  return path.map((s, i) => {
    if (s.type === 'start') return `${i ? ' | ' : ''}[xuất phát] ${s.to}`
    const r = s.relation_name || s.relation
    return s.direction === 'backward' ? ` ←${r}— ${s.to}` : ` —${r}→ ${s.to}`
  }).join('')
}

export function PredList({ preds }) {
  const e = Object.entries(preds || {})
  if (!e.length) return <span className="muted">—</span>
  return (
    <div className="pill-list">
      {e.map(([k, v]) => (
        <span key={k} title={`${k}${v.reason ? `: ${v.reason}` : ''}${v.reason_code ? ` (${v.reason_code})` : ''}`}>
          <span className="muted small">{shortName(k)} </span><Badge v={v.pred} />
        </span>
      ))}
    </div>
  )
}

export function HumanList({ human }) {
  const e = Object.entries(human || {})
  if (!e.length) return <span className="muted">—</span>
  return (
    <div className="pill-list">
      {e.map(([k, v]) => <span key={k}><span className="muted small">{k} </span><Badge v={v} /></span>)}
    </div>
  )
}

export function shortName(n) {
  if (!n) return n
  if (n.startsWith('llm-')) return 'LLM'
  if (n === 'rule') return 'luật'
  return n
}
