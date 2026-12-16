import { useMemo, useState } from 'react'
import { Network } from 'lucide-react'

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
  topic: { fill: '#3B5BDB', stroke: '#2B44B3', badge: 'bg-[#3B5BDB]/15 text-[#3B5BDB]' },
  entity: { fill: '#0CA678', stroke: '#087F5B', badge: 'bg-[#0CA678]/15 text-[#0CA678]' },
  claim: { fill: '#F59F00', stroke: '#B45309', badge: 'bg-[#F59F00]/15 text-[#B45309]' },
  source: { fill: '#4C6EF5', stroke: '#364FC7', badge: 'bg-[#4C6EF5]/15 text-[#3B5BDB]' },
  category: { fill: '#7950F2', stroke: '#5F3DC4', badge: 'bg-[#7950F2]/15 text-[#5F3DC4]' },
}

export function KnowledgeGraphView({ nodes, edges }: KnowledgeGraphViewProps) {
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(
    nodes[0]?.id ?? null,
  )

  const layout = useMemo(() => {
    const width = 760
    const height = 420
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
        y: cy + 95 * Math.sin(angle),
      })
    })

    outerNodes.forEach((n, idx) => {
      const angle = (2 * Math.PI * idx) / Math.max(1, outerNodes.length) + 0.3
      positions.set(n.id, {
        x: cx + 250 * Math.cos(angle),
        y: cy + 165 * Math.sin(angle),
      })
    })

    return { width, height, positions }
  }, [nodes])

  const selectedNode = useMemo(
    () => nodes.find((n) => n.id === selectedNodeId) ?? nodes[0] ?? null,
    [nodes, selectedNodeId],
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

  if (nodes.length === 0) {
    return (
      <div className="rounded-2xl border border-dashed border-[#CBD5E1] bg-[#F8FAFC]/80 px-6 py-10 text-center">
        <Network className="mx-auto mb-2 h-6 w-6 text-[#3B5BDB]" />
        <p className="text-xs text-[#4A5568]">
          No entities or claims available yet to construct a knowledge graph.
        </p>
      </div>
    )
  }

  return (
    <div className="grid gap-4 lg:grid-cols-12">
      <div className="overflow-hidden rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC] p-2 lg:col-span-8">
        <svg
          viewBox={`0 0 ${layout.width} ${layout.height}`}
          className="h-auto w-full"
          role="img"
          aria-label="Interactive Research Knowledge Graph"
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
                stroke={highlighted ? '#3B5BDB' : '#CBD5E1'}
                strokeWidth={highlighted ? 2 : 1.1}
                strokeDasharray={edge.relation === 'CONFLICTS_WITH' ? '4 3' : undefined}
              />
            )
          })}

          {nodes.map((node) => {
            const pos = layout.positions.get(node.id)
            if (!pos) return null
            const colors = NODE_COLORS[node.type] ?? NODE_COLORS.source
            const isSelected = selectedNode?.id === node.id
            const radius = node.type === 'topic' ? 20 : node.type === 'entity' ? 14 : 11

            return (
              <g
                key={node.id}
                transform={`translate(${pos.x}, ${pos.y})`}
                onClick={() => setSelectedNodeId(node.id)}
                className="cursor-pointer"
              >
                <circle
                  r={radius}
                  fill={colors.fill}
                  stroke={isSelected ? '#1A202C' : colors.stroke}
                  strokeWidth={isSelected ? 3 : 1.5}
                />
                <text
                  y={radius + 13}
                  textAnchor="middle"
                  className="fill-[#1A202C] text-[10px] font-medium"
                >
                  {node.label.slice(0, 22)}
                </text>
              </g>
            )
          })}
        </svg>
      </div>

      <aside className="rounded-2xl border border-[#E2E8F0] bg-white p-4 lg:col-span-4">
        <p className="font-mono text-[10px] font-semibold uppercase tracking-wide text-[#4A5568]">
          Selected Graph Node
        </p>
        {selectedNode ? (
          <div className="mt-2 space-y-3">
            <span
              className={`inline-block rounded-full px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${(NODE_COLORS[selectedNode.type] ?? NODE_COLORS.source).badge}`}
            >
              {selectedNode.type}
            </span>
            <h3 className="text-sm font-bold text-[#1A202C]">
              {selectedNode.label}
            </h3>
            {selectedNode.metadata && (
              <div className="space-y-1 rounded-xl bg-[#F8FAFC] p-3 text-[11px] text-[#4A5568]">
                {Object.entries(selectedNode.metadata)
                  .filter(([, v]) => v !== null && v !== undefined && v !== '')
                  .slice(0, 4)
                  .map(([k, v]) => (
                    <p key={k} className="break-words">
                      <strong className="text-[#1A202C]">{k}:</strong>{' '}
                      {String(v)}
                    </p>
                  ))}
              </div>
            )}
            <div>
              <p className="font-mono text-[10px] font-semibold uppercase text-[#4A5568]">
                Relationships ({connectedEdges.length})
              </p>
              <ul className="mt-1.5 max-h-40 space-y-1 overflow-y-auto text-[11px] text-[#4A5568]">
                {connectedEdges.slice(0, 8).map((edge) => {
                  const otherId =
                    edge.source === selectedNode.id ? edge.target : edge.source
                  const otherNode = nodes.find((n) => n.id === otherId)
                  return (
                    <li key={edge.id} className="truncate">
                      <span className="font-mono text-[10px] text-[#3B5BDB]">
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
  )
}
