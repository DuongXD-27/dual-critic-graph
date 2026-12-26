import { Link, useParams } from 'react-router-dom'
import { enc, get, useApi } from '../api.js'
import { Badge, ErrorBox, HumanList, Loading, PredList, Quote, Triple, pathText } from '../components/ui.jsx'
import { Evidence } from './Traces.jsx'

export default function BenchItem() {
  const { kind, id } = useParams()
  const d = useApi(() => get(`/api/bench/${kind}/${enc(id)}`), [kind, id])
  if (d.loading) return <Loading what={id} />
  if (d.error) return <ErrorBox error={d.error} />
  const { item, preds, human } = d.data
  const episodeLink = item.run_id && (item.episode_id || (item.qid && `${item.qid}:main`))
  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Mẫu {id}</h1>
          <div className="sub">{kind === 'traversal' ? 'Tình huống duyệt' : 'Phép ghi'} · lượt chạy {item.run_id}</div>
        </div>
        <div className="row">
          {episodeLink && <Link className="btn" to={`/traces/${item.run_id}/${enc(episodeLink)}`}>Xem trong trace</Link>}
          <Link className="btn" to={`/verify?item=${enc(id)}`}>Gửi thử dịch vụ kiểm chứng</Link>
        </div>
      </div>
      <div className="card">
        <h2>{item.question}</h2>
        {kind === 'traversal' && <div className="small"><span className="muted">Đáp án chuẩn: </span><b>{d.data.answer}</b> · {item.qtype}</div>}
        {kind === 'construction' && <div className="small muted">{item.phase === 'memory' ? 'bước bộ nhớ' : 'lúc trả lời'} · {item.write.origin}</div>}
      </div>
      {kind === 'traversal' ? (
        <>
          <div className="card">
            <div className="small"><span className="muted">Đường đi: </span>{pathText(item.path)}</div>
            <div style={{ fontSize: 16, margin: '8px 0' }}><Triple head={item.action.from} rel={item.action.relation_name} tail={item.action.to} dir={item.action.direction} /></div>
            {(item.action_evidence || []).map((s, i) => <Quote key={i} meta="câu nguồn của cạnh" text={s} />)}
            <div className="row small" style={{ marginTop: 8 }}>
              <span className="muted">Quy tắc:</span><Badge v={item.gold} /><span className="muted">({item.rule_detail?.why})</span>
              <span className="muted">· Critic:</span><PredList preds={preds} />
              <span className="muted">· Người:</span><HumanList human={human} />
            </div>
            <div className="muted small mono" style={{ marginTop: 6 }}>{JSON.stringify(item.rule_detail)}</div>
          </div>
          <div className="card">
            <h3>Các cạnh cùng trạng thái</h3>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Cạnh</th><th>Quy tắc</th></tr></thead>
                <tbody>
                  {d.data.siblings.map((s) => (
                    <tr key={s.item_id} className={s.item_id === id ? 'selected' : ''}>
                      <td><Link to={`/item/traversal/${s.item_id}`}><Triple head={s.from} rel={s.relation_name} tail={s.to} dir={s.direction} /></Link></td>
                      <td><Badge v={s.rule} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      ) : (
        <div className="card">
          <div style={{ fontSize: 16, marginBottom: 8 }}><Triple head={item.write.head} rel={item.write.relation_name} tail={item.write.tail} /></div>
          {item.evidence.map((v, i) => <Evidence key={i} v={v} />)}
          <div className="row small" style={{ marginTop: 8 }}>
            <span className="muted">Critic:</span><PredList preds={preds} />
            <span className="muted">· Người:</span><HumanList human={human} />
          </div>
          {Object.entries(preds).map(([k, v]) => v.reason && <div key={k} className="small muted">{k}: {v.reason_code} — {v.reason}</div>)}
        </div>
      )}
    </div>
  )
}
