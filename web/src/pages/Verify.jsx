import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { get, post, useApi } from '../api.js'
import { Badge, ErrorBox, Tabs } from '../components/ui.jsx'

const BLANK = {
  traversal: { question: '', path: [], action: { type: 'follow', from: '', relation_name: '', to: '', direction: 'forward' }, context: { action_evidence: [], path_evidence: [], paragraphs_read: {} } },
  construction: { write: { head: '', relation: 'P54', tail: '' }, evidence: [{ type: 'sentence', title: '', sid: 0 }], question: '' },
}

export default function Verify() {
  const [sp] = useSearchParams()
  const [kind, setKind] = useState('traversal')
  const [critic, setCritic] = useState('rule')
  const [body, setBody] = useState(JSON.stringify(BLANK.traversal, null, 2))
  const [itemId, setItemId] = useState(sp.get('item') || '')
  const [apply, setApply] = useState(false)
  const [res, setRes] = useState(null)
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const cat = useApi(() => get('/api/critics'), [])
  const calls = useApi(() => get('/api/verify/calls', { limit: 30 }), [res])
  const stats = useApi(() => get('/api/verify/stats'), [res])

  const loadExample = async (id) => {
    setErr(null)
    try {
      const ex = await get('/api/verify/example', { item_id: id })
      setKind(ex.kind)
      setBody(JSON.stringify(ex.body, null, 2))
      setItemId(id)
    } catch (e) { setErr(e) }
  }
  useEffect(() => { if (sp.get('item')) loadExample(sp.get('item')) /* eslint-disable-next-line */ }, [])

  const random = async (k) => {
    try {
      if (k === 'traversal') {
        const r = await get('/api/bench/traversal', { offset: Math.floor(Math.random() * 3500), limit: 1 })
        if (r.items[0]) loadExample(r.items[0].id)
      } else {
        const r = await get('/api/bench/construction')
        loadExample(r[Math.floor(Math.random() * r.length)].id)
      }
    } catch (e) { setErr(e) }
  }

  const send = async () => {
    setErr(null); setRes(null); setBusy(true)
    try {
      const b = JSON.parse(body)
      const url = kind === 'traversal' ? '/api/verify/traversal' : '/api/verify/write'
      setRes(await post(url, { ...b, critic, client: 'web', ...(kind === 'construction' ? { apply } : {}) }))
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Thử dịch vụ kiểm chứng</h1>
          <div className="sub">Gửi một bước đi hoặc một phép ghi tới dịch vụ và xem critic quyết định. Mọi lời gọi đều được lưu lại.</div>
        </div>
      </div>
      <div className="split wide-left">
        <div className="card">
          <Tabs value={kind} onChange={(k) => { setKind(k); setBody(JSON.stringify(BLANK[k], null, 2)); setRes(null) }}
            tabs={[['traversal', 'Cổng duyệt (/api/verify/traversal)'], ['construction', 'Cổng ghi (/api/verify/write)']]} />
          <div className="row" style={{ marginBottom: 8 }}>
            <span className="small muted">Critic</span>
            <input list="critics" style={{ width: 170 }} value={critic} onChange={(e) => setCritic(e.target.value)} />
            <datalist id="critics">{(cat.data?.catalog || []).map((c) => <option key={c.name} value={c.name}>{c.title}</option>)}<option value="llm:qwen3-coder" /></datalist>
            <span className="small muted">Lấy mẫu</span>
            <input style={{ width: 200 }} value={itemId} onChange={(e) => setItemId(e.target.value)} placeholder="t-… hoặc c-…" />
            <button className="sm" onClick={() => loadExample(itemId)} disabled={!itemId}>Nạp</button>
            <button className="sm" onClick={() => random(kind)}>Ngẫu nhiên</button>
          </div>
          <textarea rows={18} value={body} onChange={(e) => setBody(e.target.value)} spellCheck={false} />
          <div className="row" style={{ marginTop: 8 }}>
            {kind === 'construction' && <label className="check small"><input type="checkbox" checked={apply} onChange={(e) => setApply(e.target.checked)} />cho qua thì ghi vào đồ thị sống</label>}
            <span className="spacer" />
            <button className="primary" onClick={send} disabled={busy}>{busy ? 'Đang gửi…' : 'Gửi'}</button>
          </div>
          <ErrorBox error={err} />
          {res && (
            <div className="callout" style={{ marginTop: 10 }}>
              <div className="row"><b>Kết quả</b><Badge v={res.result.verdict} />{res.result.reason_code && <b>{res.result.reason_code}</b>}<span className="muted small">lời gọi #{res.call_id} · {res.critic}</span></div>
              {res.result.reason && <div className="small" style={{ marginTop: 4 }}>{res.result.reason}</div>}
              {res.queued_for_review && <div className="small" style={{ marginTop: 4 }}>Phép ghi bị chặn → đã vào hàng đợi duyệt.</div>}
              {res.applied && <div className="small" style={{ marginTop: 4 }}>Đã ghi vào đồ thị sống: {res.applied.edge_id} ({res.applied.status}).</div>}
            </div>
          )}
        </div>
        <div className="stack">
          <div className="card">
            <h3>Thống kê lời gọi</h3>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Cổng</th><th>Critic</th><th>Kết quả</th><th className="num">Số lần</th><th className="num">ms TB</th></tr></thead>
                <tbody>{(stats.data || []).map((s, i) => (
                  <tr key={i}><td>{s.kind}</td><td>{s.critic}</td><td>{s.verdict ? <Badge v={s.verdict} /> : <Badge kind="bad">lỗi</Badge>}</td><td className="num">{s.n}</td><td className="num">{s.ms}</td></tr>
                ))}</tbody>
              </table>
            </div>
          </div>
          <div className="card small">
            <h3>Dùng từ code</h3>
            <p className="muted">Bất kỳ agent Python nào cũng dùng được dịch vụ làm cổng:</p>
            <pre className="mono" style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{`from dcg.remote import RemoteGates
gates = RemoteGates("http://localhost:8000",
                    critic="llm")
v = gates.construction_gate(write, evidence,
                            provenance)`}</pre>
            <p className="muted" style={{ marginTop: 6 }}>Hoặc gọi HTTP trực tiếp; xem <a href="/docs" target="_blank" rel="noreferrer">/docs</a>.</p>
          </div>
        </div>
      </div>
      <div className="card" style={{ marginTop: 12 }}>
        <h2>Lịch sử gần đây</h2>
        <div className="table-wrap" style={{ maxHeight: 360 }}>
          <table>
            <thead><tr><th>#</th><th>Lúc</th><th>Cổng</th><th>Critic</th><th>Nguồn</th><th>Nội dung</th><th>Kết quả</th></tr></thead>
            <tbody>
              {(calls.data || []).map((c) => (
                <tr key={c.id}>
                  <td className="mono">{c.id}</td><td className="small muted nowrap">{c.created_at}</td><td>{c.kind}</td><td>{c.critic}</td><td className="small">{c.client}</td>
                  <td className="small">{c.kind === 'traversal'
                    ? `${c.request.action?.from || ''} —${c.request.action?.relation_name || c.request.action?.type}→ ${c.request.action?.to}`
                    : `${c.request.write?.head} —${c.request.write?.relation_name || c.request.write?.relation}→ ${c.request.write?.tail}`}</td>
                  <td>{c.error ? <span className="err small">{c.error}</span> : <><Badge v={c.verdict} /> <span className="small muted">{c.reason_code || c.reason}</span></>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
