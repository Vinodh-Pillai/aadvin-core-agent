import React from 'react';
import ReactFlow from 'reactflow';
import 'reactflow/dist/style.css';

const nodes = [
  { id: 'g', position: { x: 80, y: 20 }, data: { label: 'Goal' }, style: { background: '#0f172a', color: '#fff', border: '1px solid #60a5fa' } },
  { id: 't1', position: { x: 20, y: 120 }, data: { label: 'Task 1' }, style: { background: '#1f2937', color: '#fff', border: '1px solid #ef4444' } },
  { id: 't2', position: { x: 200, y: 120 }, data: { label: 'Task 2' }, style: { background: '#1f2937', color: '#fff', border: '1px solid #ef4444' } }
];

const edges = [
  { id: 'e1', source: 'g', target: 't1' },
  { id: 'e2', source: 't1', target: 't2' }
];

export default function TaskGraph() {
  return <div style={{ height: 240, borderRadius: 12, overflow: 'hidden' }}><ReactFlow nodes={nodes} edges={edges} fitView /></div>;
}
