import { useState } from 'react'
import { Link } from 'react-router-dom'
import { get, post, useApi, useStored } from '../api.js'
import { Badge, Empty, ErrorBox, Loading, Tabs, Triple } from '../components/ui.jsx'
import { Evidence } from './Traces.jsx'

export default function Review() {
  const [status, setStatus] = useState('pending')
  const [reviewer, setReviewer] = useStored('dcg.annotator', '')
  const [showVi, setShowVi] = useStored('dcg.showVi', true)
  const list = useApi(() => get('/api/review', { status }), [status])
  const critics = useApi(() => get('/api/critics'), [])
  const [seedCritic, setSeedCritic] = useState('')
  const [msg, setMsg] = useState(null)
  const offline = critics.data ? Object.entries(critics.data.offline).filter(([, v]) => v.construction).map(([k]) => k) : []

  const seed = async () => {
    setMsg(null)
    try {
      const r = await post('/api/review/seed', { critic: seedCritic || offline[0] })
      setMsg(`Đã thêm ${r.added} phép ghi bị chặn vào hàng đợi.`)
      list.reload()
    } catch (e) { setMsg(`Lỗi: ${e.message}`) }
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Duyệt phép ghi</h1>
          <div className="sub">Phép ghi bị critic chặn được đưa vào đây để người quyết định: cho ghi, hay giữ chặn.
            Mỗi quyết định trên mẫu benchmark cũng là một nhãn Construction.</div>
        </div>
        <div className="row small">
          <span className="muted">Người duyệt</span>
          <input style={{ width: 140 }} value={reviewer} onChange={(e) => setReviewer(e.target.value)} placeholder="tên" />
          <label className="check"><input type="checkbox" checked={showVi} onChange={(e) => setShowVi(e.target.checked)} />tiếng Việt</label>
        </div>
      </div>
      <div className="card">
        <div className="row">
          <span className="small">Nạp các phép ghi mà critic đã chặn khi chạy offline:</span>
          <select value={seedCritic} onChange={(e) => setSeedCritic(e.target.value)}>
            {offline.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          <button onClick={seed} disabled={!offline.length}>Nạp vào hàng đợi</button>
          {msg && <span className="small muted">{msg}</span>}
        </div>
        <div className="muted small" style={{ marginTop: 6 }}>Phép ghi gửi qua dịch vụ kiểm chứng (trang Thử kiểm chứng, agent dùng RemoteGates, hoặc agent chạy từ giao diện) mà bị chặn sẽ tự vào hàng đợi.</div>
      </div>
      <div style={{ marginTop: 12 }}>
        <Tabs value={status} onChange={setStatus} tabs={[
          ['pending', `Chờ duyệt (${list.data?.counts?.pending || 0})`],
          ['approved', `Đã cho ghi (${list.data?.counts?.approved || 0})`],
          ['rejected', `Giữ chặn (${list.data?.counts?.rejected || 0})`]]} />
      </div>
      {list.loading && <Loading />}
      <ErrorBox error={list.error} />
      {list.data && !list.data.items.length && <div className="card"><Empty>Không có mục nào.</Empty></div>}
      {list.data && list.data.items.map((r) => <ReviewCard key={r.id} r={r} reviewer={reviewer} showVi={showVi} onDone={list.reload} />)}
    </div>
  )
}

function ReviewCard({ r, reviewer, showVi, onDone }) {
  const [note, setNote] = useState(r.note || '')
  const [apply, setApply] = useState(true)
  const [err, setErr] = useState(null)
  const w = r.payload.write
  const decide = async (decision, label) => {
    setErr(null)
    try {
      await post(`/api/review/${r.id}`, { decision, label, reviewer, note, apply })
      onDone()
    } catch (e) { setErr(e) }
  }
  return (
    <div className="card">
      <div className="row between">
        <div style={{ fontSize: 15 }}><Triple head={w.head} rel={w.relation_name} tail={w.tail} relVi={showVi ? w.relation_vi : null} /></div>
        <span className="row small">
          <Badge kind="info">{r.source === 'offline' ? 'benchmark' : r.source}</Badge>
          {r.source === 'offline' ? <Link to={`/item/construction/${r.ref}`}>{r.ref}</Link> : <span className="mono muted">lời gọi #{r.ref}</span>}
        </span>
      </div>
      {r.payload.question && <div className="small muted" style={{ margin: '4px 0' }}>Câu hỏi: {r.payload.question}</div>}
      <div className="row small" style={{ margin: '6px 0' }}>
        <span className="muted">Critic {r.critic}:</span><Badge v={r.critic_verdict} /><b>{r.critic_reason_code}</b>
        <span className="muted">{r.critic_reason}</span>
      </div>
      {(r.payload.evidence || []).map((v, i) => <Evidence key={i} v={v} showVi={showVi} />)}
      {r.status === 'pending' ? (
        <div className="row" style={{ marginTop: 10 }}>
          <input style={{ flex: 1, minWidth: 200 }} placeholder="Ghi chú" value={note} onChange={(e) => setNote(e.target.value)} />
          <label className="check small"><input type="checkbox" checked={apply} onChange={(e) => setApply(e.target.checked)} />ghi vào đồ thị sống khi cho ghi</label>
          <button disabled={!reviewer} className="lab SUPPORTED" onClick={() => decide('approve', 'SUPPORTED')}>Cho ghi · SUPPORTED</button>
          <button disabled={!reviewer} className="lab" onClick={() => decide('reject', 'UNSUPPORTED')}>Giữ chặn · UNSUPPORTED</button>
          <button disabled={!reviewer} className="lab" onClick={() => decide('reject', 'WRONG')}>Giữ chặn · WRONG</button>
        </div>
      ) : (
        <div className="small" style={{ marginTop: 8 }}>
          <Badge v={r.decision_label} /> bởi <b>{r.reviewer}</b> lúc {r.decided_at}{r.note ? ` · ${r.note}` : ''}
          {r.applied_edge && <span className="muted"> · đã ghi vào đồ thị sống</span>}
        </div>
      )}
      {!reviewer && r.status === 'pending' && <div className="small muted" style={{ marginTop: 4 }}>Nhập tên người duyệt ở góc trên để quyết định.</div>}
      <ErrorBox error={err} />
    </div>
  )
}
