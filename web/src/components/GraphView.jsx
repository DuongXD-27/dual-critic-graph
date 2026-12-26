import { useEffect, useRef } from 'react'
import cytoscape from 'cytoscape'

/* Màu lấy từ biến CSS để khớp chế độ sáng/tối. */
function cssVar(name, fallback) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return v || fallback
}

function short(s, n = 26) {
  if (!s) return ''
  return s.length > n ? `${s.slice(0, n - 1)}…` : s
}

/**
 * nodes: [{id, name, type, is_title, degree}]  edges: [{id, head, tail, relation_name, origin}]
 * highlightEdges: id cạnh tô đậm (đường đi) · focusEdges: id cạnh nổi bật (đang xét)
 * mutedEdges: id cạnh làm mờ · centerNode: nút trung tâm
 */
export default function GraphView({
  nodes = [], edges = [], highlightEdges = [], focusEdges = [], highlightNodes = [], centerNode,
  onNodeClick, onEdgeClick, height = 420, layout = 'cose', showEdgeLabels = true,
}) {
  const ref = useRef(null)
  const cyRef = useRef(null)

  useEffect(() => {
    if (!ref.current) return undefined
    const hl = new Set(highlightEdges)
    const fo = new Set(focusEdges)
    const hn = new Set(highlightNodes)
    const text = cssVar('--text', '#1c2430')
    const muted = cssVar('--muted', '#5d6878')
    const border = cssVar('--border', '#dde2e9')
    const accent = cssVar('--accent-2', '#2f6fb0')
    const agent = cssVar('--agent', '#d9770f')
    const bad = cssVar('--bad', '#b3261e')
    const panel = cssVar('--panel', '#fff')
    const nodeIds = new Set(nodes.map((n) => n.id))
    const els = [
      ...nodes.map((n) => ({
        data: { id: n.id, label: short(n.name), full: n.name, type: n.type || '', title: n.is_title ? 1 : 0, deg: n.degree || 1 },
        classes: [n.id === centerNode ? 'center' : '', hn.has(n.id) ? 'hl' : '', n.is_title ? 'title' : '',
          (n.origin || '').startsWith('AGENT') ? 'agentnode' : ''].join(' '),
      })),
      ...edges.filter((e) => nodeIds.has(e.head) && nodeIds.has(e.tail)).map((e) => ({
        data: { id: e.id, source: e.head, target: e.tail, label: short(e.relation_name || e.relation, 22), origin: e.origin },
        classes: [(e.origin || '').startsWith('AGENT') ? 'agent' : '', hl.has(e.id) ? 'hl' : '', fo.has(e.id) ? 'focus' : ''].join(' '),
      })),
    ]
    const cy = cytoscape({
      container: ref.current,
      elements: els,
      wheelSensitivity: 0.25,
      minZoom: 0.15,
      maxZoom: 1.6,
      style: [
        { selector: 'node', style: {
          'background-color': panel, 'border-color': muted, 'border-width': 1.2, label: 'data(label)',
          color: text, 'font-size': 10, 'text-valign': 'bottom', 'text-margin-y': 3, width: 14, height: 14,
          'text-outline-color': panel, 'text-outline-width': 2 } },
        { selector: 'node.title', style: { 'border-width': 2, 'border-color': accent, width: 18, height: 18 } },
        { selector: 'node.agentnode', style: { 'border-color': agent } },
        { selector: 'node.hl', style: { 'background-color': accent, 'border-color': accent } },
        { selector: 'node.center', style: { 'background-color': accent, 'border-color': accent, width: 24, height: 24, 'font-weight': 700 } },
        { selector: 'edge', style: {
          width: 1.2, 'line-color': border, 'target-arrow-color': border, 'target-arrow-shape': 'triangle',
          'arrow-scale': 0.8, 'curve-style': 'bezier', label: showEdgeLabels ? 'data(label)' : '', 'font-size': 8.5,
          color: muted, 'text-rotation': 'autorotate', 'text-outline-color': panel, 'text-outline-width': 2 } },
        { selector: 'edge.agent', style: { 'line-color': agent, 'target-arrow-color': agent, 'line-style': 'dashed', width: 2 } },
        { selector: 'edge.hl', style: { 'line-color': accent, 'target-arrow-color': accent, width: 3.2, color: text } },
        { selector: 'edge.focus', style: { 'line-color': bad, 'target-arrow-color': bad, width: 3.6, color: text, 'font-weight': 700 } },
        { selector: ':selected', style: { 'overlay-opacity': 0.12 } },
      ],
      layout: { name: nodes.length > 1 ? layout : 'grid', animate: false, padding: 24, nodeRepulsion: 40000, idealEdgeLength: 120,
        nodeOverlap: 24, nodeDimensionsIncludeLabels: true, gravity: 0.2, numIter: 2500, randomize: false, componentSpacing: 80 },
    })
    cy.on('tap', 'node', (ev) => onNodeClick && onNodeClick(ev.target.id()))
    cy.on('tap', 'edge', (ev) => onEdgeClick && onEdgeClick(ev.target.id()))
    cyRef.current = cy
    return () => cy.destroy()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nodes, edges, highlightEdges.join(), focusEdges.join(), highlightNodes.join(), centerNode, layout, showEdgeLabels])

  return (
    <div>
      <div className="graph" ref={ref} style={{ height }} />
      <div className="graph-legend">
        <span><i style={{ background: 'var(--accent-2)' }} />đường đi</span>
        <span><i style={{ background: 'var(--bad)' }} />cạnh đang xét</span>
        <span><i style={{ background: 'var(--agent)' }} />cạnh agent tự ghi</span>
        <span><i style={{ background: 'var(--border)' }} />cạnh trích xuất</span>
        <span className="muted">· nút viền xanh = nút tiêu đề (có đoạn văn)</span>
      </div>
    </div>
  )
}
