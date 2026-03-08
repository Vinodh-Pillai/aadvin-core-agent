import React from 'react';
import { motion } from 'framer-motion';

export default function HumanReviewModal({ open, onClose }) {
  if (!open) return null;
  return (
    <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)', display: 'grid', placeItems: 'center' }}>
      <motion.div initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }}
        style={{ width: 520, background: '#111827', border: '1px solid #ef4444', borderRadius: 16, padding: 16, color: '#e5e7eb' }}>
        <h2 style={{ marginTop: 0, color: '#f87171' }}>Human Review Required</h2>
        <p>Trigger: max retries / unsafe command / loop detection.</p>
        <ul>
          <li>Goal summary</li>
          <li>DAG snapshot</li>
          <li>Command history</li>
          <li>Recovery attempts</li>
        </ul>
        <div style={{ display: 'flex', gap: 8 }}>
          <button onClick={onClose}>Approve continuation</button>
          <button onClick={onClose}>Reject</button>
          <button onClick={onClose}>Add guidance</button>
        </div>
      </motion.div>
    </div>
  );
}
