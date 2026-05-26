"use client";

import { useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export default function QAQuickRunButton({ onComplete }: { onComplete?: (report: any) => void }) {
  const [loading, setLoading] = useState(false);
  const [status, setStatus] = useState("");

  async function runQuickQA() {
    setLoading(true);
    setStatus("");
    try {
      const response = await fetch(`${API_BASE}/api/qa/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ strict: false, skip_cad: false, skip_frontend: true, keep_test_runs: false }),
      });
      const report = await response.json();
      if (!response.ok) throw new Error(report.detail ?? "QA failed.");
      setStatus(`QA ${report.status}`);
      onComplete?.(report);
    } catch (err: any) {
      setStatus(err?.message ?? "QA failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="nav">
      <button type="button" onClick={runQuickQA} disabled={loading}>
        {loading ? "Running..." : "Run Quick QA"}
      </button>
      {status && <span className="meta-line">{status}</span>}
    </div>
  );
}
