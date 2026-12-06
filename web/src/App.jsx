import { NavLink, Navigate, Route, Routes } from 'react-router-dom'
import Overview from './pages/Overview.jsx'
import Traces from './pages/Traces.jsx'
import GraphExplorer from './pages/GraphExplorer.jsx'
import Labeling from './pages/Labeling.jsx'
import Evaluation from './pages/Evaluation.jsx'
import Review from './pages/Review.jsx'
import Verify from './pages/Verify.jsx'
import Agent from './pages/Agent.jsx'
import BenchItem from './pages/BenchItem.jsx'

const NAV = [
  ['Nghiên cứu', null],
  ['/', '◎', 'Tổng quan'],
  ['/traces', '↳', 'Trace của agent'],
  ['/graph', '⬡', 'Đồ thị'],
  ['/label', '✎', 'Gán nhãn'],
  ['/eval', '▤', 'Đánh giá critic'],
  ['Dịch vụ', null],
  ['/review', '⚑', 'Duyệt phép ghi'],
  ['/verify', '⚙', 'Thử kiểm chứng'],
  ['/agent', '▶', 'Chạy agent'],
]

export default function App() {
  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          <img src="/favicon.svg" width="26" height="26" alt="" />
          <div>Dual-Critic Graph<small>Kiểm chứng hai giai đoạn</small></div>
        </div>
        <nav className="nav">
          {NAV.map(([to, ico, label]) => (ico === null
            ? <div key={to} className="nav-sep">{to}</div>
            : (
              <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => (isActive ? 'active' : '')}>
                <span className="ico">{ico}</span>{label}
              </NavLink>
            )))}
        </nav>
        <div className="spacer" />
        <div className="nav-sep" style={{ textTransform: 'none', letterSpacing: 0 }}>
          <a href="/docs" target="_blank" rel="noreferrer">Tài liệu API (/docs)</a>
        </div>
      </aside>
      <main className="main">
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/traces" element={<Traces />} />
          <Route path="/traces/:run" element={<Traces />} />
          <Route path="/traces/:run/:episode" element={<Traces />} />
          <Route path="/graph" element={<GraphExplorer />} />
          <Route path="/label" element={<Labeling />} />
          <Route path="/eval" element={<Evaluation />} />
          <Route path="/item/:kind/:id" element={<BenchItem />} />
          <Route path="/review" element={<Review />} />
          <Route path="/verify" element={<Verify />} />
          <Route path="/agent" element={<Agent />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </main>
    </div>
  )
}
