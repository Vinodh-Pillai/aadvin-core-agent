import React, { useCallback } from 'react';
import ReactFlow from 'reactflow';
import 'reactflow/dist/style.css';

const placeholderNodes = [
  {
    id: 'waiting',
    position: { x: 80, y: 80 },
    data: { label: 'Awaiting LLM DAG response' },
    style: { background: '#0f172a', color: '#fff', border: '1px solid #60a5fa' }
  }
];

function withPositions(nodes) {
  const source = nodes && nodes.length > 0 ? nodes : placeholderNodes;
  return source.map((node, index) => ({
    id: node.id,
    data: { label: node.label || node.data?.label || node.id },
    position: node.position || { x: 40 + index * 180, y: 20 + (index % 2) * 120 },
    style: node.style || { background: '#1f2937', color: '#fff', border: '1px solid #60a5fa' },
    meta: node.meta
  }));
}

function withEdgeIds(edges) {
  return (edges || []).map((edge, index) => ({
    id: edge.id || `e-${index}`,
    source: edge.source,
    target: edge.target
  }));
}

export default function TaskGraph({ nodes, edges, onNodeClick }) {
  const handleNodeClick = useCallback(
    (_event, node) => {
      onNodeClick?.(node);
    },
    [onNodeClick]
  );

  return (
    <div style={{ height: 300, borderRadius: 12, overflow: 'hidden' }}>
      <ReactFlow nodes={withPositions(nodes)} edges={withEdgeIds(edges)} fitView onNodeClick={handleNodeClick} />
    </div>
  );
}
