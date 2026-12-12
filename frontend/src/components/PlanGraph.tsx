import { useMemo } from 'react'
import { ReactFlow, Background, Controls, MarkerType, type Edge, type Node } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import type { ActionTask } from '../types/api'
import type { BlockedTask } from '../types/engines'

interface Props {
  tasks: ActionTask[]
  levels: string[][]
  edges: { source: string; target: string }[]
  blockedById: Map<string, BlockedTask>
  activeId: string | null
  onSelect: (id: string | null) => void
}

export default function PlanGraph({ tasks, levels, edges, blockedById, activeId, onSelect }: Props) {
  const nodes: Node[] = useMemo(() => {
    const byId = new Map(tasks.map((task) => [task.id, task]))
    const result: Node[] = []
    levels.forEach((levelIds, levelIndex) => {
      levelIds.forEach((taskId, rowIndex) => {
        const task = byId.get(taskId)
        if (!task) return
        const blocked = blockedById.has(taskId)
        const selected = activeId === taskId
        result.push({
          id: task.id,
          position: { x: levelIndex * 260, y: rowIndex * 128 },
          data: { label: task.title },
          type: 'default',
          style: {
            background: blocked ? '#fff0f2' : '#ffffff',
            border: `1px solid ${selected ? '#6b12cf' : blocked ? '#f1bfcc' : '#ded2ee'}`,
            borderRadius: 10,
            padding: 10,
            fontFamily: "'DM Sans', sans-serif",
            fontSize: 12,
            color: '#1f1d2b',
            width: 220,
            boxShadow: selected ? '0 0 0 3px #eae1f9' : 'none',
          },
        })
      })
    })
    return result
  }, [tasks, levels, blockedById, activeId])

  const edgeList: Edge[] = useMemo(() => edges.map((edge, index) => ({
    id: `e${index}`,
    source: edge.source,
    target: edge.target,
    animated: activeId === edge.source || activeId === edge.target,
    style: { stroke: activeId === edge.source || activeId === edge.target ? '#6b12cf' : '#c7b5e2', strokeWidth: 1.5 },
    markerEnd: { type: MarkerType.ArrowClosed, color: '#c7b5e2' },
  })), [edges, activeId])

  return (
    <div className="plan-graph" role="img" aria-label="Task dependency graph">
      <ReactFlow
        nodes={nodes}
        edges={edgeList}
        fitView
        nodesDraggable={false}
        nodesConnectable={false}
        onNodeClick={(_, node) => onSelect(node.id === activeId ? null : node.id)}
        onPaneClick={() => onSelect(null)}
        proOptions={{ hideAttribution: true }}
      >
        <Background color="#e9e2f1" gap={16} />
        <Controls position="bottom-right" showInteractive={false} />
      </ReactFlow>
    </div>
  )
}
