import { useCallback, useEffect, useState } from 'react'
import { enc, get, post, useApi, useStored } from '../api.js'
import GraphView from '../components/GraphView.jsx'
import { Bar, Empty, ErrorBox, Loading, Quote, Triple, pathText } from '../components/ui.jsx'
import { Evidence } from './Traces.jsx'

const HELP = {
  traversal: [
    ['ACCEPT', 'Đi theo cạnh này đưa agent tới gần thông tin còn thiếu (quy ước 5g).'],
    ['REJECT', 'Không giúp ích: lạc hướng, đi lại, ngõ cụt, hoặc có cạnh khác nói thẳng điều cần (5h).'],
    ['STOP', 'Mọi điều kiện của câu hỏi đã có bằng chứng trong đường đi hoặc đoạn đã đọc (5d).'],
  ],
  construction: [
    ['SUPPORTED', 'Đọc bằng chứng là thấy đúng sự kiện: đúng đầu, đuôi, quan hệ, chiều.'],
    ['UNSUPPORTED', 'Có thể đúng ngoài đời nhưng bằng chứng không nói đủ (phải suy luận, đoán, hoặc không có bằng chứng).'],
    ['WRONG', 'Trái bằng chứng hoặc bộ ba hỏng: sai quan hệ, sai đầu/đuôi, đảo chiều, đuôi không phải thực thể.'],
  ],
}

export default function Labeling() {
  const [annotator, setAnnotator] = useStored('dcg.annotator', '')
  const [nameDraft, setNameDraft] = useState(annotator)
  const [setId, setSetId] = useStored('dcg.labelSet', '')
  const sets = useApi(() => get('/api/labels/sets', { annotator }), [annotator])

  if (!annotator) {
    return (
      <div className="card" style={{ maxWidth: 520 }}>
        <h1>Gán nhãn</h1>
        <p className="muted">Nhập tên của bạn. Nhãn được lưu theo tên này, để so độ đồng thuận giữa các người gán.</p>
        <div className="row">
          <input placeholder="vd. duong, hoặc tên người gán thứ hai" value={nameDraft} onChange={(e) => setNameDraft(e.target.value)} />
          <button className="primary" disabled={!nameDraft.trim() || nameDraft.trim() === 'excel'} onClick={() => setAnnotator(nameDraft.trim())}>Bắt đầu</button>
        </div>
        <p className="muted small" style={{ marginTop: 10 }}>Tên <code>excel</code> dành cho nhãn đã gán trong file Excel.</p>
      </div>
    )
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Gán nhãn</h1>
          <div className="sub">Chế độ mù: không hiện nhãn quy tắc, dự đoán critic hay nhãn của người khác.</div>
        </div>
        <div className="row small">
          <span className="muted">Người gán:</span><b>{annotator}</b>
          <button className="sm" onClick={() => { setAnnotator(''); setSetId('') }}>Đổi</button>
        </div>
      </div>
      {!setId ? (
        <div className="grid cols-2">
          {sets.loading && <Loading />}
          <ErrorBox error={sets.error} />
          {(sets.data || []).map((s) => (
            <div key={s.id} className="card" style={{ cursor: 'pointer' }} onClick={() => setSetId(s.id)}>
              <h3>{s.title}</h3>
              <div className="row between small muted"><span>{s.kind}</span><span>{s.done}/{s.n}</span></div>
              <Bar value={s.done} max={s.n} />
            </div>
          ))}
          <div className="callout small">
            <b>Gán Construction:</b> có thể gán ở đây thay cho Excel. Nhãn Excel và nhãn web được lưu riêng,
            và trang Đánh giá so cả hai. Nếu đang gán dở trong Excel, nên làm tiếp trong Excel để nhãn chỉ nằm một chỗ.
          </div>
        </div>
      ) : <Task setId={setId} annotator={annotator} onBack={() => { setSetId(''); sets.reload() }} />}
    </div>
  )
}

function Task({ setId, annotator, onBack }) {
  const task = useApi(() => get('/api/labels/task', { set: setId, annotator }), [setId, annotator])
  const [idx, setIdx] = useState(null)
  const [done, setDone] = useState({})
  useEffect(() => {
    if (!task.data) return
    setDone(task.data.done)
    const first = task.data.ids.findIndex((i) => !task.data.done[i])
    setIdx(first === -1 ? 0 : first)
  }, [task.data])
  if (task.loading || idx === null) return <Loading what="bộ nhãn" />
  if (task.error) return <ErrorBox error={task.error} />
  const { ids, kind, title } = task.data
  const nDone = ids.filter((i) => done[i]).length
  const next = (from = idx) => {
    for (let k = 1; k <= ids.length; k += 1) {
      const j = (from + k) % ids.length
      if (!done[ids[j]]) return j
    }
    return Math.min(from + 1, ids.length - 1)
  }
  return (
    <div>
      <div className="card" style={{ marginBottom: 12 }}>
        <div className="row between">
          <div className="row"><button className="sm" onClick={onBack}>← Bộ nhãn</button><b>{title}</b></div>
          <span className="small muted">{nDone}/{ids.length} đã gán · mẫu {idx + 1}/{ids.length}</span>
        </div>
        <div className="progress-dots" style={{ marginTop: 8 }}>
          {ids.map((i, k) => <span key={i} title={`${i}${done[i] ? `: ${done[i]}` : ''}`} className={`${done[i] ? 'done' : ''} ${k === idx ? 'cur' : ''}`} onClick={() => setIdx(k)} />)}
        </div>
      </div>
      <ItemView key={ids[idx]} kind={kind} id={ids[idx]} annotator={annotator}
        onSaved={(lab) => { setDone((d) => { const x = { ...d }; if (lab) x[ids[idx]] = lab; else delete x[ids[idx]]; return x }); if (lab) setIdx(next()) }}
        onPrev={() => setIdx(Math.max(0, idx - 1))} onNext={() => setIdx(Math.min(ids.length - 1, idx + 1))} />
    </div>
  )
}

function ItemView({ kind, id, annotator, onSaved, onPrev, onNext }) {
  const it = useApi(() => get(`/api/labels/item/${kind}/${enc(id)}`, { annotator }), [kind, id, annotator])
  const [showVi, setShowVi] = useStored('dcg.showVi', true)
  const [showAnswer, setShowAnswer] = useState(false)
  const [note, setNote] = useState('')
  const [label, setLabel] = useState(null)
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState(null)
  const [graph, setGraph] = useState(null)
  useEffect(() => {
    if (!it.data) return
    setLabel(it.data.mine?.label || null)
    setNote(it.data.mine?.note || '')
    if (kind === 'traversal') {
      post(`/api/graph/${enc(it.data.graph_name)}/subgraph`, { edges: it.data.graph_edges }).then(setGraph).catch(() => setGraph(null))
    }
  }, [it.data, kind])

  const save = useCallback(async (lab) => {
    setSaving(true); setErr(null)
    try {
      await post('/api/labels', { kind, item_id: id, annotator, label: lab, note })
      setLabel(lab)
      onSaved(lab)
    } catch (e) { setErr(e) } finally { setSaving(false) }
  }, [kind, id, annotator, note, onSaved])

  useEffect(() => {
    const h = (e) => {
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return
      const labs = it.data?.labels || []
      const n = parseInt(e.key, 10)
      if (n >= 1 && n <= labs.length) { e.preventDefault(); save(labs[n - 1]) }
      if (e.key === 'ArrowLeft') onPrev()
      if (e.key === 'ArrowRight') onNext()
    }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [it.data, save, onPrev, onNext])

  if (it.loading) return <Loading what={id} />
  if (it.error) return <ErrorBox error={it.error} />
  const d = it.data
  return (
    <div className="split wide-left">
      <div className="stack">
        <div className="card">
          <div className="row between">
            <span className="mono small muted">{id}{d.qtype ? ` · ${d.qtype}` : ''}{d.phase ? ` · ${d.phase === 'memory' ? 'bước bộ nhớ' : 'lúc trả lời'}` : ''}</span>
            <span className="row">
              <label className="check small"><input type="checkbox" checked={showVi} onChange={(e) => setShowVi(e.target.checked)} />tiếng Việt</label>
              {kind === 'traversal' && <label className="check small"><input type="checkbox" checked={showAnswer} onChange={(e) => setShowAnswer(e.target.checked)} />hiện đáp án</label>}
            </span>
          </div>
          <h2 style={{ marginTop: 6 }}>{d.question}</h2>
          {showVi && d.question_vi && <div className="muted">{d.question_vi}</div>}
          {kind === 'traversal' && showAnswer && <div className="callout small" style={{ marginTop: 8 }}>Đáp án: <b>{d.answer}</b>{showVi && d.answer_vi ? ` · ${d.answer_vi}` : ''} <span className="muted">(quy ước 5f: người gán được dùng đáp án; critic thì không)</span></div>}
        </div>

        {kind === 'traversal' ? <TraversalBody d={d} showVi={showVi} graph={graph} /> : <ConstructionBody d={d} showVi={showVi} />}
      </div>

      <div className="stack" style={{ position: 'sticky', top: 0 }}>
        <div className="card">
          <h3>Nhãn của bạn</h3>
          <div className="stack">
            {d.labels.map((lab, k) => (
              <button key={lab} className={`lab ${label === lab ? `on ${lab}` : ''}`} disabled={saving} onClick={() => save(lab)}>
                <kbd>{k + 1}</kbd> {lab}
              </button>
            ))}
          </div>
          <textarea rows={3} style={{ marginTop: 10, fontFamily: 'inherit' }} placeholder="Ghi chú (lý do, phân vân…)" value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="row" style={{ marginTop: 8 }}>
            <button className="sm" onClick={onPrev}>← Trước</button>
            <button className="sm" onClick={onNext}>Sau →</button>
            <span className="spacer" />
            {label && <button className="sm ghost" onClick={() => save(null)}>Xoá nhãn</button>}
          </div>
          <ErrorBox error={err} />
          <div className="muted small" style={{ marginTop: 8 }}>Phím tắt: <kbd>1</kbd>–<kbd>{d.labels.length}</kbd> gán nhãn và sang mẫu chưa gán, <kbd>←</kbd> <kbd>→</kbd> chuyển mẫu.</div>
        </div>
        <div className="card small">
          <h3>Nhắc nhanh</h3>
          {HELP[kind].map(([k, t]) => <p key={k}><b>{k}</b>: {t}</p>)}
          <p className="muted">Không dùng hiểu biết riêng: đúng ngoài đời nhưng văn bản không nói thì không tính là có bằng chứng.</p>
        </div>
      </div>
    </div>
  )
}

function TraversalBody({ d, showVi, graph }) {
  const a = d.action
  return (
    <>
      <div className="card">
        <div className="small muted">Đường đi tới lúc này</div>
        <div className="small" style={{ marginBottom: 8 }}>{pathText(d.path)}</div>
        <div className="small muted">Agent đang đứng ở <b>{d.node}</b> và xét cạnh:</div>
        <div style={{ fontSize: 16, margin: '4px 0 8px' }}><Triple head={a.from} rel={a.relation_name} tail={a.to} dir={a.direction} relVi={showVi ? a.relation_vi : null} /></div>
        <div className="small muted">Câu văn sinh ra cạnh (agent <b>không</b> thấy câu này, chỉ thấy bộ ba — quy ước 5b):</div>
        {d.evidence.map((s, i) => <Quote key={i} text={s.text} vi={s.vi} showVi={showVi} />)}
      </div>
      <div className="card">
        <h3>Các cạnh agent nhìn thấy ở nút này ({d.siblings.length})</h3>
        {d.siblings.map((s) => (
          <div key={s.item_id} className={`sib ${s.is_current ? 'cur' : ''}`}>
            <span>{s.is_current ? '▶' : ''}</span>
            <span><Triple head={s.from} rel={s.relation_name} tail={s.to} dir={s.direction} relVi={showVi ? s.relation_vi : null} /></span>
          </div>
        ))}
      </div>
      {d.reads.length > 0 && (
        <div className="card">
          <h3>Đoạn văn agent đã đọc</h3>
          {d.reads.map((r) => (
            <div key={r.title} style={{ marginBottom: 8 }}>
              <div className="small muted">{r.title}</div>
              {r.sentences.map((s) => <Quote key={s.sid} meta={`câu ${s.sid}`} text={s.text} vi={s.vi} showVi={showVi} />)}
            </div>
          ))}
        </div>
      )}
      <div className="card">
        <h3>Vị trí trên đồ thị</h3>
        {graph ? <GraphView nodes={graph.nodes} edges={graph.edges} focusEdges={[a.edge_id]}
          highlightEdges={d.path.filter((s) => s.type === 'follow').map((s) => s.edge_id)} height={320} /> : <Loading />}
      </div>
    </>
  )
}

function ConstructionBody({ d, showVi }) {
  const w = d.write
  return (
    <>
      <div className="card">
        <div className="small muted">Agent muốn ghi vào đồ thị ({w.origin === 'AGENT_DERIVED' ? 'suy ra từ các cạnh có sẵn' : 'từ câu văn đã đọc'}):</div>
        <div style={{ fontSize: 17, margin: '6px 0' }}><Triple head={w.head} rel={w.relation_name} tail={w.tail} relVi={showVi ? w.relation_vi : null} /></div>
        <div className="small muted">Đọc là: “{w.relation_name} của <b>{w.head}</b> là <b>{w.tail}</b>”.</div>
      </div>
      <div className="card">
        <h3>Bằng chứng agent nộp kèm</h3>
        {d.evidence.length ? d.evidence.map((v, i) => <Evidence key={i} v={v} showVi={showVi} />) : <Empty>Không có bằng chứng.</Empty>}
      </div>
      <div className="card small">
        <h3>Bốn câu tự hỏi</h3>
        <ol style={{ margin: 0, paddingLeft: 18 }}>
          <li>Đầu có đúng là thực thể câu văn nói tới?</li>
          <li>Đuôi có đúng, và có phải một thực thể (không phải tính từ)?</li>
          <li>Câu văn có nói đúng <b>quan hệ</b> này không?</li>
          <li>Đọc theo chiều “quan hệ của ĐẦU là ĐUÔI” có đúng không?</li>
        </ol>
        {w.origin === 'AGENT_DERIVED' && <p className="callout warn" style={{ marginTop: 8 }}>Cạnh suy ra: <b>sự kiện của</b> các cạnh bằng chứng (chỉ bộ ba; câu nguồn chỉ để kiểm tra cạnh có thật) ghép lại có <b>chứng minh</b> được sự kiện không? Không nối được với nhau → UNSUPPORTED.</p>}
      </div>
    </>
  )
}
