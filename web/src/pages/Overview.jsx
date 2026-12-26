import { Link } from 'react-router-dom'
import { get, useApi } from '../api.js'
import { Badge, Bar, ErrorBox, Kpi, Loading, fmt } from '../components/ui.jsx'

export default function Overview() {
  const { data: o, error, loading } = useApi(() => get('/api/overview'), [])
  if (loading) return <Loading what="tổng quan" />
  if (error) return <ErrorBox error={error} />
  const g = o.graph || {}
  const tb = o.benchmarks.traversal
  const cb = o.benchmarks.construction
  const webLabels = o.labels.web || []
  const pending = o.review.pending || 0
  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Tổng quan</h1>
          <div className="sub">Đồ thị chung, các lượt chạy agent, benchmark hai cổng và tiến độ gán nhãn.</div>
        </div>
      </div>

      <div className="grid cols-4">
        <Kpi label="Nút / cạnh (đồ thị gốc)" value={`${(g.nodes || 0).toLocaleString('vi')} / ${(g.edges || 0).toLocaleString('vi')}`}
          detail={`${g.title_nodes} nút tiêu đề · bậc TB ${fmt(g.mean_degree, 2)} · ${g.degree_one} nút bậc 1 · lưu trong ${({ neo4j: 'Neo4j', falkordb: 'FalkorDB', json: 'file JSON' })[g.store?.backend] || '?'}`} to="/graph" />
        <Kpi label="Benchmark Traversal" value={tb.n.toLocaleString('vi')}
          detail={`${tb.states} trạng thái · ${tb.labels.ACCEPT} ACCEPT / ${tb.labels.REJECT} REJECT / ${tb.labels.STOP} STOP`} to="/eval" />
        <Kpi label="Benchmark Construction" value={cb.n}
          detail={`${cb.phases.answer || 0} lúc trả lời · ${cb.phases.memory || 0} bước bộ nhớ`} to="/label" />
        <Kpi label="Phép ghi chờ duyệt" value={pending}
          detail={`${o.verify_calls} lời gọi dịch vụ kiểm chứng`} to="/review" />
      </div>

      <div className="grid cols-2" style={{ marginTop: 12 }}>
        <div className="card">
          <h2>Tiến độ gán nhãn</h2>
          <LabelRow title="Traversal — mẫu κ (Excel)" done={o.labels.excel_traversal} total={tb.kappa_sample} />
          <LabelRow title="Construction — 116 phép ghi (Excel, sau khi chạy import)" done={o.labels.excel_construction} total={cb.n} />
          {webLabels.map((w) => (
            <LabelRow key={`${w.kind}-${w.annotator}`} title={`${w.kind === 'traversal' ? 'Traversal' : 'Construction'} — ${w.annotator} (web)`}
              done={w.n} total={w.kind === 'traversal' ? tb.kappa_sample : cb.n} />
          ))}
          <div className="muted small" style={{ marginTop: 8 }}>
            Nhãn Excel được đọc từ file benchmark sau khi chạy <code>python scripts\build_benchmarks.py import</code>.
            Nhãn web lưu riêng theo tên người gán. <Link to="/label">Mở trang gán nhãn →</Link>
          </div>
        </div>

        <div className="card">
          <h2>Critic đã đánh giá offline</h2>
          {o.critics.length ? (
            <div className="pill-list">{o.critics.map((c) => <Badge key={c} kind="info">{c}</Badge>)}</div>
          ) : <div className="muted">Chưa có.</div>}
          <div className="hr" />
          <h3>Đồ thị sống của dịch vụ</h3>
          <div className="small">
            Khởi tạo từ <b>{o.live.source || '—'}</b>{o.live.created_at ? ` lúc ${o.live.created_at}` : ''} ·
            {' '}{o.live.writes || 0} cạnh đã ghi qua dịch vụ. <Link to="/agent">Quản lý →</Link>
          </div>
        </div>
      </div>

      <div className="card" style={{ marginTop: 12 }}>
        <h2>Các lượt chạy agent</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Lượt chạy</th><th>Chế độ</th><th>Cổng</th><th>Model</th><th className="num">Câu</th>
              <th className="num">Chứa đáp án</th><th className="num">EM</th><th className="num">Phép ghi</th><th>Bắt đầu</th></tr></thead>
            <tbody>
              {o.runs.map((r) => (
                <tr key={r.id}>
                  <td><Link to={`/traces/${r.id}`}>{r.id}</Link></td>
                  <td>{r.mode}</td><td>{r.gates}</td><td className="small">{r.model}</td>
                  <td className="num">{r.summary.n ?? r.n_questions ?? '—'}</td>
                  <td className="num">{r.summary.gold_in_answer ?? '—'}</td>
                  <td className="num">{fmt(r.summary.em)}</td>
                  <td className="num">{r.summary.writes_total ?? '—'}</td>
                  <td className="small muted nowrap">{r.started}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {g.hubs && (
        <div className="card" style={{ marginTop: 12 }}>
          <h2>Nút có nhiều cạnh nhất</h2>
          <div className="pill-list">
            {g.hubs.map((h) => <Link key={h.id} to={`/graph?node=${h.id}`}><Badge kind="info">{h.name} · {h.degree}</Badge></Link>)}
          </div>
        </div>
      )}
    </div>
  )
}

function LabelRow({ title, done, total }) {
  return (
    <div style={{ marginBottom: 10 }}>
      <div className="row between small"><span>{title}</span><span className="muted">{done}/{total}</span></div>
      <Bar value={done} max={total} />
    </div>
  )
}
