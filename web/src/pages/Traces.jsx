import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { enc, get, post, useApi } from '../api.js'
import GraphView from '../components/GraphView.jsx'
import { Badge, Empty, ErrorBox, HumanList, Loading, PredList, Quote, Tabs, Triple, pathText } from '../components/ui.jsx'

export default function Traces() {
  const { run: runParam, episode } = useParams()
  const nav = useNavigate()
  const runs = useApi(() => get('/api/runs'), [])
  const run = runParam || (runs.data && (runs.data.find((r) => r.id === 'shared-v2') || runs.data.find((r) => r.has_episodes))?.id)
  const [filter, setFilter] = useState({ q: '', correct: '', wrote: false, qtype: '' })
  const eps = useApi(() => (run ? get(`/api/runs/${enc(run)}/episodes`, filter) : Promise.resolve([])), [run, JSON.stringify(filter)])

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Trace của agent</h1>
          <div className="sub">Xem lại từng bước agent đi trên đồ thị, critic nói gì ở mỗi bước, và các cạnh agent tự ghi.</div>
        </div>
        <div className="row">
          <span className="muted small">Lượt chạy</span>
          <select value={run || ''} onChange={(e) => nav(`/traces/${e.target.value}`)}>
            {(runs.data || []).filter((r) => r.has_episodes).map((r) => <option key={r.id} value={r.id}>{r.id}</option>)}
          </select>
        </div>
      </div>
      <div className="split">
        <div className="card" style={{ padding: 0 }}>
          <div className="stack" style={{ padding: 10, borderBottom: '1px solid var(--border)' }}>
            <input placeholder="Tìm câu hỏi / câu trả lời…" value={filter.q} onChange={(e) => setFilter({ ...filter, q: e.target.value })} />
            <div className="row small">
              <select value={filter.correct} onChange={(e) => setFilter({ ...filter, correct: e.target.value })}>
                <option value="">Mọi câu trả lời</option><option value="yes">Chứa đáp án</option><option value="no">Không chứa đáp án</option>
              </select>
              <select value={filter.qtype} onChange={(e) => setFilter({ ...filter, qtype: e.target.value })}>
                <option value="">Mọi loại</option><option value="bridge">bridge</option><option value="comparison">comparison</option>
              </select>
              <label className="check"><input type="checkbox" checked={filter.wrote} onChange={(e) => setFilter({ ...filter, wrote: e.target.checked })} />có ghi cạnh</label>
            </div>
            <div className="muted small">{eps.data ? `${eps.data.length} lượt` : ''}</div>
          </div>
          <div className="ep-list">
            {eps.loading && <Loading />}
            <ErrorBox error={eps.error} />
            {(eps.data || []).map((e) => (
              <div key={e.episode_id} className={`ep-item ${episode === e.episode_id ? 'on' : ''}`}
                onClick={() => nav(`/traces/${run}/${enc(e.episode_id)}`)}>
                <div className="q">{e.question}</div>
                <div className="row small muted" style={{ marginTop: 3 }}>
                  {e.correct === true && <Badge kind="ok">đúng</Badge>}
                  {e.correct === false && <Badge kind="bad">sai</Badge>}
                  {e.qtype && <span>{e.qtype}</span>}
                  <span>· {e.follows} bước đi · {e.reads} đoạn đọc</span>
                  {e.writes > 0 && <Badge kind="agent">ghi {e.writes}</Badge>}
                </div>
              </div>
            ))}
          </div>
        </div>
        <div>{episode ? <EpisodeDetail run={run} episodeId={episode} /> : <div className="card"><Empty>Chọn một lượt trả lời ở danh sách bên trái.</Empty></div>}</div>
      </div>
    </div>
  )
}

function EpisodeDetail({ run, episodeId }) {
  const d = useApi(() => get(`/api/runs/${enc(run)}/episodes/${enc(episodeId)}`), [run, episodeId])
  const [tab, setTab] = useState('steps')
  const [focusState, setFocusState] = useState(null)
  const [graph, setGraph] = useState(null)
  useEffect(() => {
    setFocusState(null)
    if (!d.data) return
    post(`/api/graph/${enc(d.data.graph_name)}/subgraph`, { edges: d.data.graph_edges }).then(setGraph).catch(() => setGraph(null))
  }, [d.data])
  const pathEdges = useMemo(() => (d.data ? d.data.episode.path.filter((s) => s.type === 'follow').map((s) => s.edge_id) : []), [d.data])
  if (d.loading) return <Loading what="trace" />
  if (d.error) return <ErrorBox error={d.error} />
  const { episode: ep, states, constructions, question } = d.data
  const st = focusState !== null ? states[focusState] : null
  const focusEdges = st ? st.candidates.map((c) => c.edge_id) : []
  const shownEdges = graph ? graph.edges.filter((e) => !st || focusEdges.includes(e.id) || pathEdges.includes(e.id) || (e.origin || '').startsWith('AGENT')) : []

  return (
    <div className="stack">
      <div className="card">
        <div className="row between">
          <h2 style={{ marginBottom: 4 }}>{ep.question}</h2>
          <span className="muted small mono">{ep.episode_id}</span>
        </div>
        <div className="grid cols-2 small">
          <div><span className="muted">Đáp án chuẩn: </span><b>{question.gold ?? '—'}</b></div>
          <div><span className="muted">Agent trả lời: </span>{ep.answer}</div>
        </div>
        <div className="row small muted" style={{ marginTop: 6 }}>
          <span>{question.qtype}</span>
          <span>· {ep.starts} lần xuất phát ({ep.starts_refused || 0} bị từ chối)</span>
          <span>· {ep.follows} bước đi</span>
          <span>· đọc: {(ep.paragraphs_read || []).join(', ') || 'không'}</span>
          <span>· {(ep.writes || []).length} lần ghi</span>
        </div>
        <div className="small" style={{ marginTop: 6 }}><span className="muted">Đường đi: </span>{pathText(ep.path)}</div>
      </div>

      <div className="card">
        <div className="row between" style={{ marginBottom: 6 }}>
          <h3 style={{ margin: 0 }}>Đồ thị quanh lượt trả lời {st ? `· trạng thái ${st.index}` : ''}</h3>
          {st && <button className="sm" onClick={() => setFocusState(null)}>Hiện tất cả</button>}
        </div>
        {graph ? (
          <GraphView nodes={graph.nodes} edges={shownEdges} highlightEdges={pathEdges} focusEdges={focusEdges} height={380} />
        ) : <Loading what="đồ thị" />}
      </div>

      <div className="card">
        <Tabs value={tab} onChange={setTab} tabs={[['steps', `Từng bước (${states.length})`], ['writes', `Phép ghi (${constructions.length})`], ['log', `Nhật ký công cụ (${ep.events.length})`]]} />
        {tab === 'steps' && (states.length ? states.map((s, i) => (
          <div key={i} className="state">
            <div className="state-head row between">
              <span>Trạng thái <b>{s.index}</b>: đứng ở <b>{s.node}</b>{s.reads.length ? <span className="muted"> · đã đọc {s.reads.join(', ')}</span> : null}</span>
              <span className="row">
                <span className="muted small">bước kế: {s.next || '—'}</span>
                <button className="sm" onClick={() => setFocusState(i)}>Xem trên đồ thị</button>
              </span>
            </div>
            <div className="table-wrap" style={{ border: 0 }}>
              <table>
                <thead><tr><th>Cạnh ứng viên</th><th>Agent chọn</th><th>Quy tắc</th><th>Critic</th><th>Người</th></tr></thead>
                <tbody>
                  {s.candidates.map((c) => (
                    <tr key={c.edge_id} className={c.agent_chose ? 'selected' : ''}>
                      <td>
                        <Triple head={c.from} rel={c.relation_name} tail={c.to} dir={c.direction} />
                        {(c.origin || '').startsWith('AGENT') && <> <Badge kind="agent">agent ghi</Badge></>}
                        {c.item_id && <div><Link className="small" to={`/item/traversal/${c.item_id}`}>{c.item_id}</Link></div>}
                      </td>
                      <td>{c.agent_chose ? '✓' : ''}</td>
                      <td><Badge v={c.rule} />{c.rule_why && <div className="muted small">{c.rule_why}</div>}</td>
                      <td><PredList preds={c.preds} /></td>
                      <td><HumanList human={c.human} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )) : <Empty>Không có trạng thái nào (agent không đi bước nào trên đồ thị).</Empty>)}

        {tab === 'writes' && (constructions.length ? constructions.map((c, i) => (
          <div key={i} className="state">
            <div className="state-head row between">
              <span><Triple head={c.write.head} rel={c.write.relation_name} tail={c.write.tail} /> <Badge kind="agent">{c.phase === 'memory' ? 'bước bộ nhớ' : 'lúc trả lời'}</Badge> <span className="muted small">{c.write.origin}</span></span>
              {c.item_id && <Link className="small" to={`/item/construction/${c.item_id}`}>{c.item_id}</Link>}
            </div>
            <div style={{ padding: '8px 10px' }}>
              {c.evidence.map((v, k) => <Evidence key={k} v={v} />)}
              <div className="row small" style={{ marginTop: 6 }}>
                <span className="muted">Critic:</span><PredList preds={c.preds} />
                <span className="muted">· Người:</span><HumanList human={c.human} />
              </div>
            </div>
          </div>
        )) : <Empty>Lượt này không ghi cạnh nào.</Empty>)}

        {tab === 'log' && <EventLog events={ep.events} />}
      </div>
    </div>
  )
}

export function Evidence({ v, showVi }) {
  if (v.type === 'sentence') {
    return <Quote meta={`câu ${v.sid} · đoạn ${v.title}${v.agent_had_read === false ? ' · agent CHƯA đọc đoạn này' : ''}`} text={v.text} vi={v.vi} showVi={showVi} />
  }
  return (
    <div className="quote">
      <div className="muted small">cạnh có sẵn {v.edge_id} ({v.origin})</div>
      <Triple head={v.head} rel={v.relation_name || v.relation} tail={v.tail} relVi={showVi ? v.relation_vi : null} />
      {(v.sentences || []).map((s, i) => (
        <div key={i} className="small" style={{ marginTop: 3 }}>
          <span className="muted">nguồn ({s.title} #{s.sid}): </span>{s.text}
          {showVi && s.vi && <div className="vi">{s.vi}</div>}
        </div>
      ))}
    </div>
  )
}

function summarize(ev) {
  const r = ev.result
  if (ev.tool === null || ev.tool === undefined) return ev.content ? `trả lời: ${ev.content}` : (ev.nudge ? 'phản hồi rỗng' : '')
  if (typeof r === 'string') return r
  if (Array.isArray(r)) return r.map((x) => x.name || x.edge_id).join(', ')
  if (r && r.current) return `→ ${r.name} (${(r.edges || []).length} cạnh)`
  if (r && r.paragraph) return `đọc "${r.paragraph}" (${r.sentences.length} câu)`
  if (r && r.error) return `lỗi: ${r.error}`
  if (r && r.rejected !== undefined) return `bị cổng chặn: ${r.rejected}`
  if (r && r.status) return `${r.status}: ${r.head} → ${r.tail}`
  return JSON.stringify(r).slice(0, 200)
}

function EventLog({ events }) {
  const [open, setOpen] = useState(null)
  return (
    <div className="timeline">
      {events.map((ev, i) => (
        <div key={i}>
          <div className={`tl-item ${ev.phase === 'memory' ? 'mem' : ''}`} onClick={() => setOpen(open === i ? null : i)} style={{ cursor: 'pointer' }}>
            <span className="k">{i + 1}</span>
            <span className="t">{ev.tool || '(văn bản)'}</span>
            <span><span className="mono muted">{typeof ev.args === 'string' ? ev.args : ''}</span> {summarize(ev)}</span>
          </div>
          {open === i && <pre className="mono small" style={{ whiteSpace: 'pre-wrap', margin: '4px 0 8px 36px' }}>{JSON.stringify(ev.result ?? ev.content, null, 2)}</pre>}
        </div>
      ))}
    </div>
  )
}
