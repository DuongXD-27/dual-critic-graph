import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { enc, get, useApi } from '../api.js'
import GraphView from '../components/GraphView.jsx'
import { Badge, Empty, ErrorBox, Quote, Triple } from '../components/ui.jsx'

export default function GraphExplorer() {
  const [sp, setSp] = useSearchParams()
  const graphs = useApi(() => get('/api/graphs'), [])
  const gname = sp.get('g') || 'shared-v2'
  const [q, setQ] = useState('')
  const [hits, setHits] = useState([])
  const [depth, setDepth] = useState(1)
  const [limit, setLimit] = useState(60)
  const [view, setView] = useState({ nodes: [], edges: [] })
  const [center, setCenter] = useState(sp.get('node') || null)
  const [info, setInfo] = useState(null)
  const [edgeInfo, setEdgeInfo] = useState(null)
  const [error, setError] = useState(null)
  const [labels, setLabels] = useState(true)
  const stats = useApi(() => get(`/api/graph/${enc(gname)}/stats`), [gname])

  const load = async (nid, merge = false) => {
    setError(null)
    try {
      const r = await get(`/api/graph/${enc(gname)}/node/${enc(nid)}`, { depth, limit })
      setInfo(r)
      setEdgeInfo(null)
      setCenter(nid)
      setView((v) => {
        if (!merge) return { nodes: r.nodes, edges: r.edges }
        const n = new Map(v.nodes.map((x) => [x.id, x])); r.nodes.forEach((x) => n.set(x.id, x))
        const e = new Map(v.edges.map((x) => [x.id, x])); r.edges.forEach((x) => e.set(x.id, x))
        return { nodes: [...n.values()], edges: [...e.values()] }
      })
    } catch (e) { setError(e) }
  }

  useEffect(() => { if (center) load(center) /* eslint-disable-next-line */ }, [gname, depth, limit])
  useEffect(() => {
    if (!q.trim()) { setHits([]); return undefined }
    const t = setTimeout(() => get(`/api/graph/${enc(gname)}/search`, { q }).then(setHits).catch(() => setHits([])), 250)
    return () => clearTimeout(t)
  }, [q, gname])

  const openEdge = async (eid) => {
    try { setEdgeInfo(await get(`/api/graph/${enc(gname)}/edge/${enc(eid)}`)) } catch (e) { setError(e) }
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Đồ thị</h1>
          <div className="sub">Tìm một nút, xem vùng lân cận; bấm vào nút để mở rộng, bấm vào cạnh để xem câu văn sinh ra cạnh.</div>
        </div>
        <div className="row">
          <select value={gname} onChange={(e) => setSp({ g: e.target.value, ...(center ? { node: center } : {}) })}>
            {(graphs.data || []).map((g) => <option key={g.name} value={g.name}>{g.title}</option>)}
          </select>
        </div>
      </div>
      {stats.data && (
        <div className="row small muted" style={{ marginBottom: 10 }}>
          <span>{stats.data.nodes.toLocaleString('vi')} nút · {stats.data.edges.toLocaleString('vi')} cạnh</span>
          {Object.entries(stats.data.edges_by_origin).map(([k, v]) => <Badge key={k} kind={k.startsWith('AGENT') ? 'agent' : ''}>{k}: {v}</Badge>)}
        </div>
      )}
      <div className="split wide-left">
        <div className="card">
          <div className="row" style={{ marginBottom: 8 }}>
            <div style={{ position: 'relative', flex: 1, minWidth: 220 }}>
              <input style={{ width: '100%' }} placeholder="Tìm nút theo tên (vd. Derry City)…" value={q} onChange={(e) => setQ(e.target.value)} />
              {hits.length > 0 && (
                <div className="card" style={{ position: 'absolute', zIndex: 5, left: 0, right: 0, top: 36, padding: 4, maxHeight: 300, overflowY: 'auto' }}>
                  {hits.map((h) => (
                    <div key={h.id} className="ep-item" onClick={() => { setHits([]); setQ(''); load(h.id) }}>
                      {h.name} <span className="muted small">· {h.type || '?'} · {h.degree} cạnh {h.is_title ? '· có đoạn văn' : ''}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
            <span className="small muted">độ sâu</span>
            <select value={depth} onChange={(e) => setDepth(+e.target.value)}>{[1, 2, 3].map((d) => <option key={d}>{d}</option>)}</select>
            <span className="small muted">tối đa</span>
            <select value={limit} onChange={(e) => setLimit(+e.target.value)}>{[30, 60, 120, 250].map((d) => <option key={d}>{d}</option>)}</select>
            <label className="check"><input type="checkbox" checked={labels} onChange={(e) => setLabels(e.target.checked)} />tên cạnh</label>
          </div>
          <ErrorBox error={error} />
          {view.nodes.length ? (
            <GraphView nodes={view.nodes} edges={view.edges} centerNode={center} height={560} showEdgeLabels={labels}
              onNodeClick={(id) => load(id, true)} onEdgeClick={openEdge} />
          ) : <Empty>Tìm một nút để bắt đầu.</Empty>}
        </div>
        <div className="stack">
          {edgeInfo && (
            <div className="card">
              <h3>Cạnh {edgeInfo.id}</h3>
              <Triple head={edgeInfo.head_name} rel={edgeInfo.relation_name} tail={edgeInfo.tail_name} />
              <div className="row small" style={{ margin: '6px 0' }}>
                <Badge kind={edgeInfo.origin.startsWith('AGENT') ? 'agent' : ''}>{edgeInfo.origin}</Badge>
                {edgeInfo.created_by && <span className="muted">ghi bởi {edgeInfo.created_by}</span>}
                {edgeInfo.provenance_suspect && <Badge kind="warn">nguồn đáng ngờ</Badge>}
              </div>
              {edgeInfo.sentences.map((s, i) => <Quote key={i} meta={`${s.title} · câu ${s.sid}`} text={s.text} />)}
              {!edgeInfo.sentences.length && <div className="muted small">Cạnh không có câu nguồn (suy ra từ cạnh khác).</div>}
            </div>
          )}
          {info ? (
            <div className="card">
              <h3>{info.node.name}</h3>
              <div className="row small muted" style={{ marginBottom: 8 }}>
                <span className="mono">{info.node.id}</span><span>· {info.node.type || '?'}</span><span>· {info.node.degree} cạnh</span>
                {info.node.origin && info.node.origin !== 'EXTRACTED' && <Badge kind="agent">{info.node.origin}</Badge>}
              </div>
              {info.paragraph ? (
                <>
                  <div className="muted small">Đoạn văn của nút:</div>
                  {info.paragraph.map((s, i) => <div key={i} className="small" style={{ marginBottom: 4 }}><span className="muted">[{i}]</span> {s}</div>)}
                </>
              ) : <div className="muted small">Không phải nút tiêu đề (không có đoạn văn riêng).</div>}
              {info.truncated && <div className="callout warn small" style={{ marginTop: 8 }}>Đã cắt bớt ở {limit} cạnh. Tăng "tối đa" để xem thêm.</div>}
            </div>
          ) : <div className="card muted small">Chưa chọn nút.</div>}
        </div>
      </div>
    </div>
  )
}
