import React from 'react';
import ReactFlow from 'reactflow';
import 'reactflow/dist/style.css';

const fallbackNodes = [
  { id: 'g', position: { x: 80, y: 20 }, data: { label: 'Goal' }, style: { background: '#0f172a', color: '#fff', border: '1px solid #60a5fa' } },
  { id: 't1', position: { x: 20, y: 120 }, data: { label: 'Task 1' }, style: { background: '#1f2937', color: '#fff', border: '1px solid #ef4444' } },
  { id: 't2', position: { x: 200, y: 120 }, data: { label: 'Task 2' }, style: { background: '#1f2937', color: '#fff', border: '1px solid #ef4444' } }
];

const fallbackEdges = [
  { id: 'e1', source: 'g', target: 't1' },
  { id: 'e2', source: 't1', target: 't2' }
];

function withPositions(nodes) {
  return (nodes || fallbackNodes).map((node, index) => ({
    id: node.id,
    data: { label: node.label || node.data?.label || node.id },
    position: node.position || { x: 40 + index * 180, y: 20 + (index % 2) * 120 },
    style: node.style || { background: '#1f2937', color: '#fff', border: '1px solid #60a5fa' }
  }));
}

function withEdgeIds(edges) {
  return (edges || fallbackEdges).map((edge, index) => ({
    id: edge.id || `e-${index}`,
    source: edge.source,
    target: edge.target
  }));
}

export default function TaskGraph({ nodes, edges }) {
  return (
    <div style={{ height: 300, borderRadius: 12, overflow: 'hidden' }}>
      <ReactFlow nodes={withPositions(nodes)} edges={withEdgeIds(edges)} fitView />
    </div>
  );
}
