import { useState } from 'react'
import { Link } from 'react-router-dom'
import { get, post, useApi, useJob } from '../api.js'
import { Badge, Empty, ErrorBox, Loading, Tabs, fmt } from '../components/ui.jsx'

export default function Evaluation() {
  const [kind, setKind] = useState('traversal')
  const lb = useApi(() => get('/api/eval/leaderboard', { kind }), [kind])
  const ag = useApi(() => get('/api/eval/agreement', { kind }), [kind])
  const [pick, setPick] = useState(null)
  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Đánh giá critic</h1>
          <div className="sub">Mỗi critic được chấm bằng mọi bộ đáp án hiện có. Bấm vào một ô để xem các mẫu lệch.</div>
        </div>
      </div>
      <Tabs value={kind} onChange={(k) => { setKind(k); setPick(null) }} tabs={[['traversal', 'Traversal (cổng duyệt)'], ['construction', 'Construction (cổng ghi)']]} />
      {lb.loading && <Loading />}
      <ErrorBox error={lb.error} />
      {lb.data && <Leaderboard data={lb.data} onPick={setPick} pick={pick} />}
      {pick && <Disagreements kind={kind} {...pick} onClose={() => setPick(null)} />}
      {lb.data && kind === 'traversal' && <AgentSteps rows={lb.data.rows} />}
      {lb.data && kind === 'construction' && <ConstructionDetail rows={lb.data.rows} />}
      {ag.data && <Agreement data={ag.data} />}
      <RunCritic onDone={() => { lb.reload(); ag.reload() }} />
    </div>
  )
}

function Leaderboard({ data, onPick, pick }) {
  const refs = data.references
  if (!refs.length) {
    return <div className="card"><Empty>Chưa có bộ đáp án nào cho {data.kind}. Với Construction: gán nhãn rồi chạy <code>build_benchmarks.py import</code>, hoặc gán trên web.</Empty></div>
  }
  return (
    <div className="card">
      <h2>Bảng xếp hạng</h2>
      <p className="muted small">Mỗi ô: <b>macro-F1</b> · κ · số mẫu chung. Macro-F1 tính mọi nhãn ngang nhau nên không bị đánh lừa khi một nhãn chiếm đa số; κ = 0 nghĩa là không hơn đoán mò.</p>
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>Nguồn dự đoán</th>{refs.map((r) => <th key={r.name} className="num">Đáp án: {r.name}<div className="muted" style={{ fontWeight: 400 }}>{r.n} nhãn</div></th>)}</tr>
          </thead>
          <tbody>
            {data.rows.map((row) => (
              <tr key={row.name}>
                <td><b>{row.name}</b> <span className="muted small">{row.type === 'baseline' ? 'mốc' : row.type === 'rule' ? 'quy tắc' : 'critic'}</span></td>
                {refs.map((r) => {
                  const c = row.cells[r.name]
                  const on = pick && pick.predictor === row.name && pick.reference === r.name
                  return (
                    <td key={r.name} className="num" style={{ cursor: c ? 'pointer' : 'default', background: on ? 'var(--accent-soft)' : undefined }}
                      onClick={() => c && onPick({ predictor: row.name, reference: r.name })}>
                      {c ? <><b>{fmt(c.macro_f1)}</b> · {fmt(c.kappa)} <span className="muted small">· n={c.n}</span></> : <span className="muted">—</span>}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function Disagreements({ kind, predictor, reference, onClose }) {
  const d = useApi(() => get('/api/eval/disagreements', { kind, predictor, reference }), [kind, predictor, reference])
  return (
    <div className="card">
      <div className="row between">
        <h2 style={{ margin: 0 }}>Mẫu lệch: {predictor} so với {reference}</h2>
        <button className="sm" onClick={onClose}>Đóng</button>
      </div>
      {d.loading && <Loading />}
      <ErrorBox error={d.error} />
      {d.data && (
        <>
          <div className="muted small" style={{ margin: '6px 0' }}>{d.data.total} mẫu lệch{d.data.total > d.data.items.length ? ` (hiện ${d.data.items.length})` : ''}.</div>
          <div className="table-wrap" style={{ maxHeight: 420 }}>
            <table>
              <thead><tr><th>Mẫu</th><th>Câu hỏi</th><th>Cạnh</th><th>{reference}</th><th>{predictor}</th><th>Lý do của critic</th></tr></thead>
              <tbody>
                {d.data.items.map((x) => (
                  <tr key={x.id}>
                    <td className="nowrap"><Link to={`/item/${kind}/${x.id}`}>{x.id}</Link></td>
                    <td className="small">{x.question}</td>
                    <td className="small">{x.edge}</td>
                    <td><Badge v={x.reference} /></td>
                    <td><Badge v={x.prediction} /></td>
                    <td className="small muted">{x.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}

function AgentSteps({ rows }) {
  const r = rows.filter((x) => x.agent_steps)
  if (!r.length) return null
  return (
    <div className="card">
      <h2>Nếu gắn critic vào agent</h2>
      <p className="muted small">Trên các bước agent thật sự đã đi, theo nhãn quy tắc: critic chặn được bao nhiêu bước sai, và chặn nhầm bao nhiêu bước đúng.</p>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Critic</th><th className="num">Bước đã đi</th><th className="num">Chặn đúng bước sai</th><th className="num">Chặn nhầm bước đúng</th></tr></thead>
          <tbody>
            {r.map((x) => {
              const s = x.agent_steps
              return (
                <tr key={x.name}>
                  <td><b>{x.name}</b></td><td className="num">{s.n}</td>
                  <td className="num">{s.blocked_bad}/{s.rule_bad}</td>
                  <td className="num">{s.blocked_good}/{s.n - s.rule_bad}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function ConstructionDetail({ rows }) {
  const r = rows.filter((x) => x.reason_codes)
  if (!r.length) return null
  return (
    <div className="card">
      <h2>Lý do chặn và tỉ lệ chặn theo nhãn người</h2>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Critic</th><th>Mã lý do</th><th>Tỉ lệ chặn theo nhãn người (SUPPORTED · UNSUPPORTED · WRONG)</th></tr></thead>
          <tbody>
            {r.map((x) => (
              <tr key={x.name}>
                <td><b>{x.name}</b></td>
                <td><div className="pill-list">{Object.entries(x.reason_codes).sort((a, b) => b[1] - a[1]).map(([k, v]) => <Badge key={k} kind={k === 'SUPPORTED' ? 'ok' : 'bad'}>{k} {v}</Badge>)}</div></td>
                <td className="small">
                  {Object.entries(x.reject_rate_by_label || {}).map(([ref, v]) => (
                    <div key={ref}>{ref}: {['SUPPORTED', 'UNSUPPORTED', 'WRONG'].map((l) => `${v[l][0]}/${v[l][1]}`).join(' · ')}</div>
                  ))}
                  {!Object.keys(x.reject_rate_by_label || {}).length && <span className="muted">chưa có nhãn người</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small" style={{ marginTop: 6 }}>Critic tốt: chặn ít ở SUPPORTED, chặn gần hết ở UNSUPPORTED và WRONG.</p>
    </div>
  )
}

function Agreement({ data }) {
  return (
    <div className="card">
      <h2>Độ đồng thuận giữa các bộ đáp án</h2>
      {data.pairs.length ? (
        <div className="table-wrap">
          <table>
            <thead><tr><th>A</th><th>B</th><th className="num">Mẫu chung</th><th className="num">Tỉ lệ khớp</th><th className="num">κ</th><th>Ma trận (A → B)</th></tr></thead>
            <tbody>
              {data.pairs.map((p) => (
                <tr key={`${p.a}-${p.b}`}>
                  <td>{p.a}</td><td>{p.b}</td><td className="num">{p.n}</td><td className="num">{fmt(p.accuracy)}</td><td className="num"><b>{fmt(p.kappa)}</b></td>
                  <td className="small">{Object.entries(p.confusion).map(([k, v]) => <span key={k} className="nowrap">{k}: {v}; </span>)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <Empty>Cần ít nhất hai bộ đáp án có mẫu chung (vd. người gán thứ hai).</Empty>}
    </div>
  )
}

function RunCritic({ onDone }) {
  const [form, setForm] = useState({ critic: 'rule', name: '', only: '', limit: '', workers: 4, score_only: false })
  const [jobId, setJobId] = useState(null)
  const [err, setErr] = useState(null)
  const job = useJob(jobId, onDone)
  const jobs = useApi(() => get('/api/jobs'), [jobId, job?.status])
  const submit = async () => {
    setErr(null)
    try {
      const body = { ...form, limit: form.limit ? +form.limit : null, only: form.only || null, name: form.name || null }
      setJobId((await post('/api/eval/run', body)).job_id)
    } catch (e) { setErr(e) }
  }
  return (
    <div className="card">
      <h2>Chạy critic trên benchmark</h2>
      <p className="muted small">Critic luật chạy ngay. Critic LLM cần <code>OPENCODE_API_KEY</code> trong <code>.env</code>; dùng <code>llm:&lt;model&gt;</code> để thử họ model khác. Kết quả ghi vào <code>data/benchmarks/eval/&lt;tên&gt;/</code>.</p>
      <div className="row">
        <input style={{ width: 180 }} value={form.critic} onChange={(e) => setForm({ ...form, critic: e.target.value })} placeholder="rule | llm | llm:<model>" />
        <input style={{ width: 160 }} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="tên kết quả (tuỳ chọn)" />
        <select value={form.only} onChange={(e) => setForm({ ...form, only: e.target.value })}>
          <option value="">cả hai cổng</option><option value="traversal">chỉ Traversal</option><option value="construction">chỉ Construction</option>
        </select>
        <input style={{ width: 90 }} type="number" value={form.limit} onChange={(e) => setForm({ ...form, limit: e.target.value })} placeholder="giới hạn" />
        <label className="check"><input type="checkbox" checked={form.score_only} onChange={(e) => setForm({ ...form, score_only: e.target.checked })} />chỉ tính lại điểm</label>
        <button className="primary" onClick={submit}>Chạy</button>
      </div>
      <ErrorBox error={err} />
      {job && <div className="small" style={{ marginTop: 8 }}>Tác vụ {jobId}: <Badge kind={job.status === 'done' ? 'ok' : job.status === 'error' ? 'bad' : 'info'}>{job.status}</Badge> {job.message}</div>}
      {jobs.data && jobs.data.length > 0 && (
        <div className="table-wrap" style={{ marginTop: 10, maxHeight: 220 }}>
          <table>
            <thead><tr><th>Tác vụ</th><th>Loại</th><th>Tham số</th><th>Trạng thái</th><th>Lúc</th></tr></thead>
            <tbody>
              {jobs.data.map((j) => (
                <tr key={j.id}><td className="mono">{j.id}</td><td>{j.kind}</td><td className="small mono">{JSON.stringify(j.params)}</td>
                  <td><Badge kind={j.status === 'done' ? 'ok' : j.status === 'error' ? 'bad' : 'info'}>{j.status}</Badge> <span className="small muted">{j.message}</span></td>
                  <td className="small muted nowrap">{j.created_at}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
