import { useMemo, useRef, useState } from 'react'
import { Download, Network, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react'

export interface GraphNode {
  id: string
  label: string
  type: string
  metadata?: Record<string, unknown>
}

export interface GraphEdge {
  id: string
  source: string
  target: string
  relation: string
}

interface KnowledgeGraphViewProps {
  nodes: GraphNode[]
  edges: GraphEdge[]
}

const NODE_COLORS: Record<string, { fill: string; stroke: string; badge: string }> = {
  topic: { fill: '#5B21B6', stroke: '#4C1D95', badge: 'bg-[#5B21B6] text-white' },
  entity: { fill: '#00E5FF', stroke: '#0891B2', badge: 'bg-[#00E5FF] text-[#111827]' },
  claim: { fill: '#FFD600', stroke: '#D97706', badge: 'bg-[#FFD600] text-[#111827]' },
  source: { fill: '#FF2A85', stroke: '#BE185D', badge: 'bg-[#FF2A85] text-white' },
  category: { fill: '#C4B5FD', stroke: '#7C3AED', badge: 'bg-[#C4B5FD] text-[#111827]' },
}

export function KnowledgeGraphView({ nodes, edges }: KnowledgeGraphViewProps) {
  const svgRef = useRef<SVGSVGElement | null>(null)
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(
    nodes[0]?.id ?? null,
  )
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null)
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const dragRef = useRef<{ startX: number; startY: number; origX: number; origY: number } | null>(null)

  const layout = useMemo(() => {
    const width = 760
    const height = 430
    const cx = width / 2
    const cy = height / 2
    const positions = new Map<string, { x: number; y: number }>()

    const topicNodes = nodes.filter((n) => n.type === 'topic')
    const innerNodes = nodes.filter((n) => n.type === 'entity' || n.type === 'category')
    const outerNodes = nodes.filter(
      (n) => n.type !== 'topic' && n.type !== 'entity' && n.type !== 'category',
    )

    topicNodes.forEach((n) => positions.set(n.id, { x: cx, y: cy }))

    innerNodes.forEach((n, idx) => {
      const angle = (2 * Math.PI * idx) / Math.max(1, innerNodes.length)
      positions.set(n.id, {
        x: cx + 115 * Math.cos(angle),
        y: cy + 92 * Math.sin(angle),
      })
    })

    outerNodes.forEach((n, idx) => {
      const angle = (2 * Math.PI * idx) / Math.max(1, outerNodes.length) + 0.3
      positions.set(n.id, {
        x: cx + 235 * Math.cos(angle),
        y: cy + 150 * Math.sin(angle),
      })
    })

    return { width, height, positions }
  }, [nodes])

  const selectedNode = useMemo(
    () => nodes.find((n) => n.id === selectedNodeId) ?? nodes[0] ?? null,
    [nodes, selectedNodeId],
  )

  const hoveredNode = useMemo(
    () => nodes.find((n) => n.id === hoveredNodeId) ?? null,
    [nodes, hoveredNodeId],
  )

  const connectedEdges = useMemo(
    () =>
      selectedNode
        ? edges.filter(
            (e) => e.source === selectedNode.id || e.target === selectedNode.id,
          )
        : [],
    [edges, selectedNode],
  )

  const handleExportSvg = () => {
    if (!svgRef.current) return
    const serializer = new XMLSerializer()
    const svgString = serializer.serializeToString(svgRef.current)
    const blob = new Blob([svgString], { type: 'image/svg+xml;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'synaphex-knowledge-graph.svg'
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
  }

  if (nodes.length === 0) {
    return (
      <div className="rounded-3xl bg-[#F3F0FF]/70 px-6 py-10 text-center shadow-[inset_4px_4px_10px_rgba(91,33,182,0.06)]">
        <Network className="mx-auto mb-2 h-6 w-6 text-[#5B21B6]" />
        <p className="text-xs font-medium text-[#4B5563]">
          No entities or claims available yet to construct a knowledge graph.
        </p>
      </div>
    )
  }

  return (
    <div className="space-y-3">
      {/* Toolbar: Legend + Zoom + Export */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {Object.entries(NODE_COLORS).map(([type, cfg]) => (
            <span
              key={type}
              className="inline-flex items-center gap-1.5 rounded-full bg-[#F8F7FF] px-2.5 py-1 font-mono text-[10px] font-bold uppercase text-[#111827] shadow-xs"
            >
              <span
                className="h-2.5 w-2.5 rounded-full"
                style={{ backgroundColor: cfg.fill }}
              />
              {type}
            </span>
          ))}
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            aria-label="Zoom in knowledge graph"
            onClick={() => setZoom((z) => Math.min(2.2, Number((z + 0.2).toFixed(1))))}
            className="clay-button-secondary !h-8 !w-8 !p-0"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            aria-label="Zoom out knowledge graph"
            onClick={() => setZoom((z) => Math.max(0.6, Number((z - 0.2).toFixed(1))))}
            className="clay-button-secondary !h-8 !w-8 !p-0"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            aria-label="Reset knowledge graph view"
            onClick={() => {
              setZoom(1)
              setPan({ x: 0, y: 0 })
            }}
            className="clay-button-secondary !h-8 !w-8 !p-0"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={handleExportSvg}
            className="clay-button-secondary !py-1.5 !px-3 text-[11px]"
          >
            <Download className="h-3.5 w-3.5" />
            Export SVG
          </button>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-12">
        <div
          className="relative overflow-hidden rounded-3xl bg-[#F8F7FF] p-3 shadow-[inset_4px_4px_10px_rgba(91,33,182,0.06),inset_-4px_-4px_10px_rgba(255,255,255,0.9)] lg:col-span-8"
          onPointerDown={(e) => {
            if ((e.target as HTMLElement).closest('[role="button"]')) return
            dragRef.current = {
              startX: e.clientX,
              startY: e.clientY,
              origX: pan.x,
              origY: pan.y,
            }
          }}
          onPointerMove={(e) => {
            if (!dragRef.current) return
            setPan({
              x: dragRef.current.origX + (e.clientX - dragRef.current.startX),
              y: dragRef.current.origY + (e.clientY - dragRef.current.startY),
            })
          }}
          onPointerUp={() => {
            dragRef.current = null
          }}
          onPointerLeave={() => {
            dragRef.current = null
          }}
        >
          {hoveredNode && (
            <div className="pointer-events-none absolute top-3 left-3 z-10 max-w-xs rounded-2xl bg-white/95 px-3 py-2 text-[11px] shadow-md">
              <span className="font-mono text-[10px] font-bold uppercase text-[#5B21B6]">
                {hoveredNode.type}
              </span>
              <p className="font-bold text-[#111827]">{hoveredNode.label}</p>
            </div>
          )}

          <svg
            ref={svgRef}
            viewBox={`0 0 ${layout.width} ${layout.height}`}
            className="h-auto w-full touch-none select-none"
            role="img"
            aria-label="Interactive Research Knowledge Graph"
          >
            <g
              transform={`translate(${layout.width / 2 + pan.x}, ${layout.height / 2 + pan.y}) scale(${zoom}) translate(${-layout.width / 2}, ${-layout.height / 2})`}
            >
              {edges.map((edge) => {
                const p1 = layout.positions.get(edge.source)
                const p2 = layout.positions.get(edge.target)
                if (!p1 || !p2) return null
                const highlighted =
                  selectedNode &&
                  (edge.source === selectedNode.id || edge.target === selectedNode.id)
                return (
                  <line
                    key={edge.id}
                    x1={p1.x}
                    y1={p1.y}
                    x2={p2.x}
                    y2={p2.y}
                    stroke={highlighted ? '#5B21B6' : '#CBD5E1'}
                    strokeWidth={highlighted ? 2.4 : 1.2}
                    strokeDasharray={edge.relation === 'CONFLICTS_WITH' ? '4 3' : undefined}
                  />
                )
              })}

              {nodes.map((node) => {
                const pos = layout.positions.get(node.id)
                if (!pos) return null
                const colors = NODE_COLORS[node.type] ?? NODE_COLORS.source
                const isSelected = selectedNode?.id === node.id
                const radius = node.type === 'topic' ? 21 : node.type === 'entity' ? 15 : 12

                return (
                  <g
                    key={node.id}
                    transform={`translate(${pos.x}, ${pos.y})`}
                    onClick={() => setSelectedNodeId(node.id)}
                    onMouseEnter={() => setHoveredNodeId(node.id)}
                    onMouseLeave={() => setHoveredNodeId(null)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        setSelectedNodeId(node.id)
                      }
                    }}
                    tabIndex={0}
                    role="button"
                    aria-label={`${node.type} node: ${node.label}`}
                    className="cursor-pointer focus:outline-none"
                  >
                    <circle
                      r={radius}
                      fill={colors.fill}
                      stroke={isSelected ? '#111827' : colors.stroke}
                      strokeWidth={isSelected ? 3.5 : 1.5}
                    />
                    <text
                      y={radius + 14}
                      textAnchor="middle"
                      className="fill-[#111827] text-[10px] font-bold"
                    >
                      {node.label.length > 22
                        ? `${node.label.slice(0, 20)}…`
                        : node.label}
                    </text>
                  </g>
                )
              })}
            </g>
          </svg>
        </div>

        <aside className="rounded-3xl bg-[#F8F7FF] p-5 shadow-[inset_4px_4px_10px_rgba(91,33,182,0.06),inset_-4px_-4px_10px_rgba(255,255,255,0.9)] lg:col-span-4">
          <p className="font-mono text-[10px] font-bold uppercase tracking-wide text-[#5B21B6]">
            Selected Graph Node
          </p>
          {selectedNode ? (
            <div className="mt-2.5 space-y-3">
              <span
                className={`clay-pill !py-0.5 !px-3 font-mono text-[10px] uppercase ${(NODE_COLORS[selectedNode.type] ?? NODE_COLORS.source).badge}`}
              >
                {selectedNode.type}
              </span>
              <h3 className="text-sm font-extrabold text-[#111827]">
                {selectedNode.label}
              </h3>
              {selectedNode.metadata && (
                <div className="space-y-1 rounded-2xl bg-white p-3 text-[11px] text-[#4B5563]">
                  {Object.entries(selectedNode.metadata)
                    .filter(([, v]) => v !== null && v !== undefined && v !== '')
                    .slice(0, 4)
                    .map(([k, v]) => (
                      <p key={k} className="break-words">
                        <strong className="text-[#111827]">{k}:</strong>{' '}
                        {String(v)}
                      </p>
                    ))}
                </div>
              )}
              <div>
                <p className="font-mono text-[10px] font-bold uppercase text-[#4B5563]">
                  Relationships ({connectedEdges.length})
                </p>
                <ul className="mt-1.5 max-h-40 space-y-1 overflow-y-auto text-[11px] text-[#4B5563]">
                  {connectedEdges.slice(0, 8).map((edge) => {
                    const otherId =
                      edge.source === selectedNode.id ? edge.target : edge.source
                    const otherNode = nodes.find((n) => n.id === otherId)
                    return (
                      <li key={edge.id} className="truncate">
                        <span className="font-mono text-[10px] font-bold text-[#5B21B6]">
                          {edge.relation}
                        </span>{' '}
                        → {otherNode?.label || otherId}
                      </li>
                    )
                  })}
                </ul>
              </div>
            </div>
          ) : null}
        </aside>
      </div>
    </div>
  )
}
