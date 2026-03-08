import React from 'react';
import { useState } from 'react';
import TaskGraph from './components/TaskGraph';
import HumanReviewModal from './components/HumanReviewModal';

export default function App() {
  const [open, setOpen] = useState(false);

  return (
    <main style={{ minHeight: '100vh', background: '#020617', color: '#e5e7eb', padding: 20 }}>
      <h1 style={{ color: '#ef4444' }}>AadVin Core Agent Dashboard</h1>
      <p style={{ color: '#60a5fa' }}>Real-time autonomous runtime monitor</p>
      <section style={{ background: '#0b1220', border: '1px solid #1d4ed8', borderRadius: 16, padding: 12, marginBottom: 12 }}>
        <h3>Task DAG</h3>
        <TaskGraph />
      </section>
      <section style={{ display: 'flex', gap: 8 }}>
        <button onClick={() => setOpen(true)}>Simulate Human Review</button>
      </section>
      <HumanReviewModal open={open} onClose={() => setOpen(false)} />
    </main>
  );
}
