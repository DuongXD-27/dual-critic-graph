import { useState } from 'react'
import { Link } from 'react-router-dom'
import { enc, get, post, useApi, useJob } from '../api.js'
import { Badge, ErrorBox, Triple } from '../components/ui.jsx'

export default function Agent() {
  const live = useApi(() => get('/api/live'), [])
  const graphs = useApi(() => get('/api/graphs'), [])
  const [resetSrc, setResetSrc] = useState('shared-v2')
  const [q, setQ] = useState('')
  const qs = useApi(() => get('/api/questions', { q, limit: 15 }), [q])
  const [form, setForm] = useState({ qid: '', question: '', critic: 'llm', memory: true })
  const [jobId, setJobId] = useState(null)
  const [err, setErr] = useState(null)
  const job = useJob(jobId, () => live.reload())
  const jobs = useApi(() => get('/api/jobs'), [job?.status])

  const reset = async () => {
    if (!window.confirm(`Khởi tạo lại đồ thị sống từ "${resetSrc}"? Các cạnh đã ghi qua dịch vụ sẽ mất (file đồ thị của repo không bị ảnh hưởng).`)) return
    try { await post('/api/live/reset', { source: resetSrc }); live.reload() } catch (e) { setErr(e) }
  }
  const run = async () => {
    setErr(null)
    try {
      const body = form.qid ? { qid: form.qid, critic: form.critic, memory: form.memory } : { question: form.question, critic: form.critic, memory: form.memory }
      setJobId((await post('/api/agent/run', body)).job_id)
    } catch (e) { setErr(e) }
  }
  const r = job?.result
  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Chạy agent</h1>
          <div className="sub">Cho agent trả lời một câu hỏi trên đồ thị sống, với critic thật sự chặn ở cả hai cổng (chế độ online).</div>
        </div>
      </div>
      <div className="grid cols-2">
        <div className="card">
          <h2>Câu hỏi</h2>
          <input style={{ width: '100%' }} placeholder="Tìm trong 200 câu HotpotQA…" value={q} onChange={(e) => setQ(e.target.value)} />
          <div style={{ maxHeight: 220, overflowY: 'auto', margin: '6px 0' }}>
            {(qs.data || []).map((x) => (
              <div key={x.qid} className={`ep-item ${form.qid === x.qid ? 'on' : ''}`} onClick={() => setForm({ ...form, qid: x.qid, question: '' })}>
                <div className="q">{x.question}</div><div className="small muted">{x.qtype} · đáp án: {x.answer}</div>
              </div>
            ))}
          </div>
          <div className="small muted">hoặc tự viết câu hỏi:</div>
          <input style={{ width: '100%' }} value={form.question} onChange={(e) => setForm({ ...form, question: e.target.value, qid: '' })} placeholder="Câu hỏi tuỳ ý (không có đáp án chuẩn)" />
          <div className="row" style={{ marginTop: 10 }}>
            <span className="small muted">Critic ở cả hai cổng</span>
            <input list="agent-critics" style={{ width: 160 }} value={form.critic} onChange={(e) => setForm({ ...form, critic: e.target.value })} />
            <datalist id="agent-critics"><option value="accept_all" /><option value="rule" /><option value="llm" /></datalist>
            <label className="check small"><input type="checkbox" checked={form.memory} onChange={(e) => setForm({ ...form, memory: e.target.checked })} />bước ghi bộ nhớ</label>
            <span className="spacer" />
            <button className="primary" disabled={!form.qid && !form.question.trim()} onClick={run}>Chạy</button>
          </div>
          <div className="muted small" style={{ marginTop: 6 }}>Cần <code>OPENCODE_API_KEY</code> trong <code>.env</code>. Phép ghi bị chặn vào hàng đợi duyệt; phép ghi được cho qua vào đồ thị sống.</div>
          <ErrorBox error={err} />
        </div>
        <div className="card">
          <h2>Đồ thị sống</h2>
          {live.data && (
            <div className="small">
              <div>Nguồn: <b>{live.data.source}</b> · khởi tạo {live.data.created_at}</div>
              <div>{live.data.nodes?.toLocaleString('vi')} nút · {live.data.edges?.toLocaleString('vi')} cạnh · {live.data.writes || 0} cạnh ghi qua dịch vụ · lưu trong {({ neo4j: 'Neo4j', falkordb: 'FalkorDB', json: 'file JSON' })[live.data.backend] || '?'}</div>
            </div>
          )}
          <div className="row" style={{ marginTop: 10 }}>
            <select value={resetSrc} onChange={(e) => setResetSrc(e.target.value)}>
              {(graphs.data || []).filter((g) => g.name !== 'live').map((g) => <option key={g.name} value={g.name}>{g.title}</option>)}
            </select>
            <button onClick={reset}>Khởi tạo lại</button>
            <Link className="btn" to="/graph?g=live">Xem đồ thị sống</Link>
          </div>
        </div>
      </div>

      {job && (
        <div className="card" style={{ marginTop: 12 }}>
          <div className="row"><h2 style={{ margin: 0 }}>Tác vụ {jobId}</h2><Badge kind={job.status === 'done' ? 'ok' : job.status === 'error' ? 'bad' : 'info'}>{job.status}</Badge></div>
          {job.status === 'error' && <div className="callout bad small" style={{ marginTop: 8 }}>{job.message}</div>}
          {r && (
            <div className="small" style={{ marginTop: 8 }}>
              <div><span className="muted">Trả lời:</span> {r.answer}</div>
              {r.gold && <div><span className="muted">Đáp án chuẩn:</span> {r.gold} {r.gold_in_answer ? <Badge kind="ok">đúng</Badge> : <Badge kind="bad">sai</Badge>}</div>}
              <div><span className="muted">Bước đi:</span> {r.follows} · critic: {r.critic}</div>
              {r.writes.map((w, i) => <div key={i}><Triple head={w.head} rel={w.relation_name || w.relation} tail={w.tail} /> <Badge v={w.status === 'added' ? 'ACCEPT' : w.status === 'rejected' ? 'REJECT' : undefined}>{w.status}</Badge> <span className="muted">{w.phase}</span></div>)}
              <div style={{ marginTop: 6 }}><Link to={`/traces/${r.run}/${enc(r.episode_id)}`}>Xem trace đầy đủ →</Link></div>
            </div>
          )}
        </div>
      )}

      <div className="card" style={{ marginTop: 12 }}>
        <h2>Các lượt chạy gần đây</h2>
        <div className="table-wrap" style={{ maxHeight: 300 }}>
          <table>
            <thead><tr><th>Tác vụ</th><th>Câu hỏi</th><th>Critic</th><th>Trạng thái</th><th>Lúc</th></tr></thead>
            <tbody>
              {(jobs.data || []).filter((j) => j.kind === 'agent').map((j) => (
                <tr key={j.id}>
                  <td className="mono">{j.id}</td><td className="small">{j.params.qid || j.params.question}</td><td>{j.params.critic}</td>
                  <td><Badge kind={j.status === 'done' ? 'ok' : j.status === 'error' ? 'bad' : 'info'}>{j.status}</Badge> <span className="small muted">{j.message}</span></td>
                  <td className="small muted nowrap">{j.created_at}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
