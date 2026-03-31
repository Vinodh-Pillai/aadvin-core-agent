import React, { useCallback, useMemo } from 'react';
import ReactFlow, { Background, Controls, MiniMap, Position, Handle } from 'reactflow';
import 'reactflow/dist/style.css';

function statusTone(status) {
  if (status === 'completed' || status === 'success') return '#22c55e';
  if (status === 'in_progress' || status === 'running') return '#60a5fa';
  if (status === 'blocked' || status === 'failed' || status === 'fail') return '#f87171';
  if (status === 'retrying') return '#fbbf24';
  return '#94a3b8';
}

function RichNode({ data }) {
  const tone = statusTone(data.status);
  return (
    <div className="dag-node" style={{ borderColor: tone }}>
      <Handle type="target" position={Position.Top} style={{ background: tone }} />
      <div className="dag-node-header">
        <strong>{data.title || data.label}</strong>
        <span className="dag-chip">{data.status || 'pending'}</span>
      </div>
      <p className="dag-sub">{data.nodeType || 'node'} • {data.agent || 'runtime'}</p>
      {data.planSummary ? <p className="dag-line">{data.planSummary}</p> : null}
      {data.activitySummary ? <p className="dag-line">{data.activitySummary}</p> : null}
      {data.latestAction ? <p className="dag-line"><span>Latest:</span> {data.latestAction}</p> : null}
      {data.changeReason ? <p className="dag-line"><span>Changed:</span> {data.changeReason}</p> : null}
      <Handle type="source" position={Position.Bottom} style={{ background: tone }} />
    </div>
  );
}

function layoutNodes(nodes, edges) {
  const source = nodes && nodes.length > 0 ? [...nodes].sort((a, b) => String(a.id).localeCompare(String(b.id))) : [];
  const incomingCount = new Map();
  const adjacency = new Map();

  source.forEach((node) => {
    incomingCount.set(node.id, 0);
    adjacency.set(node.id, []);
  });

  (edges || []).forEach((edge) => {
    if (incomingCount.has(edge.target)) incomingCount.set(edge.target, (incomingCount.get(edge.target) || 0) + 1);
    if (adjacency.has(edge.source)) adjacency.get(edge.source).push(edge.target);
  });

  const queue = source
    .filter((node) => (incomingCount.get(node.id) || 0) === 0)
    .map((node) => node.id)
    .sort((a, b) => String(a).localeCompare(String(b)));
  const levels = new Map();
  queue.forEach((id) => levels.set(id, 0));

  while (queue.length > 0) {
    const current = queue.shift();
    const level = levels.get(current) || 0;
    (adjacency.get(current) || []).sort((a, b) => String(a).localeCompare(String(b))).forEach((target) => {
      incomingCount.set(target, (incomingCount.get(target) || 0) - 1);
      levels.set(target, Math.max(levels.get(target) || 0, level + 1));
      if ((incomingCount.get(target) || 0) === 0) queue.push(target);
    });
  }

  const laneOffsets = new Map();
  return source.map((node) => {
    const level = levels.get(node.id) || 0;
    const lane = laneOffsets.get(level) || 0;
    laneOffsets.set(level, lane + 1);
    return {
      id: node.id,
      type: 'rich',
      data: { label: node.label || node.data?.label || node.id, ...node.data },
      position: node.position || { x: 40 + lane * 220, y: 16 + level * 110 },
      style: node.style || { width: 320, maxWidth: 320 },
      sourcePosition: Position.Bottom,
      targetPosition: Position.Top,
      meta: node.meta
    };
  });
}

function withEdgeIds(edges) {
  return (edges || []).map((edge, index) => ({
    id: edge.id || `e-${edge.source}-${edge.target}-${index}`,
    source: edge.source,
    target: edge.target,
    animated: edge.animated ?? true,
    style: { stroke: edge.color || '#60a5fa', strokeWidth: 1.6 },
    type: 'smoothstep'
  }));
}

export default function TaskGraph({ nodes, edges, onNodeClick }) {
  const handleNodeClick = useCallback(
    (_event, node) => {
      onNodeClick?.(node);
    },
    [onNodeClick]
  );

  const renderedNodes = useMemo(() => layoutNodes(nodes, edges), [nodes, edges]);
  const renderedEdges = useMemo(() => withEdgeIds(edges), [edges]);
  const nodeTypes = useMemo(() => ({ rich: RichNode }), []);

  return (
    <div style={{ height: 500, borderRadius: 12, overflow: 'hidden', border: '1px solid rgba(96, 165, 250, 0.3)' }}>
      <ReactFlow
        nodes={renderedNodes}
        edges={renderedEdges}
        nodeTypes={nodeTypes}
        fitView
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable
        onNodeClick={handleNodeClick}
        minZoom={0.2}
        maxZoom={1.8}
        proOptions={{ hideAttribution: true }}
      >
        <MiniMap pannable zoomable nodeColor={(n) => statusTone(n.data?.status)} />
        <Controls showInteractive={false} />
        <Background gap={16} color="#1e3a8a" />
      </ReactFlow>
    </div>
  );
}
