"use client";

import Link from "next/link";
import { useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export default function RevisionPanel({ runId }: { runId: string }) {
  const [mode, setMode] = useState("rule_based");
  const [instruction, setInstruction] = useState("Make the wall thicker");
  const [autoReview, setAutoReview] = useState(true);
  const [reviewMode, setReviewMode] = useState("rule_based");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<any>(null);

  async function revise() {
    setBusy(true);
    setError("");
    const response = await fetch(`${API_BASE}/api/runs/${runId}/revise`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mode,
        user_instruction: instruction,
        auto_review: autoReview,
        review_mode: reviewMode,
      }),
    });
    const payload = await response.json();
    setBusy(false);
    if (!response.ok) {
      setError(typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload.detail));
      return;
    }
    setResult(payload);
  }

  return (
    <section className="panel stack">
      <div className="section-header">
        <h2>Revision</h2>
        <button type="button" onClick={revise} disabled={busy}>
          {busy ? "Creating..." : "Create Revised Run"}
        </button>
      </div>
      <div className="review-controls">
        <label>
          Revision mode
          <select value={mode} onChange={(event) => setMode(event.target.value)}>
            <option value="rule_based">Rule-based</option>
            <option value="llm">LLM</option>
          </select>
        </label>
        <label className="inline-control">
          <input type="checkbox" checked={autoReview} onChange={(event) => setAutoReview(event.target.checked)} />
          Auto-review revised run
        </label>
        {autoReview && (
          <label>
            Review mode
            <select value={reviewMode} onChange={(event) => setReviewMode(event.target.value)}>
              <option value="rule_based">Rule-based</option>
              <option value="llm">LLM</option>
            </select>
          </label>
        )}
      </div>
      <label>
        Revision instruction
        <textarea value={instruction} onChange={(event) => setInstruction(event.target.value)} />
      </label>
      {error && <p className="status-failed">{error}</p>}
      {result && (
        <div className="stack">
          <p>
            Created revised run: <Link href={`/runs/${result.new_run_id}`}>{result.new_run_id}</Link>
          </p>
          <pre>{JSON.stringify(result.revision_plan, null, 2)}</pre>
        </div>
      )}
    </section>
  );
}

