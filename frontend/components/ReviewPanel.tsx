"use client";

import { useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

function SeverityBadge({ severity }: { severity: string }) {
  return <span className={`badge severity-${severity}`}>{severity}</span>;
}

export default function ReviewPanel({ runId, initialReview }: { runId: string; initialReview: any }) {
  const [review, setReview] = useState<any>(initialReview);
  const [mode, setMode] = useState("rule_based");
  const [includeImages, setIncludeImages] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function runReview() {
    setBusy(true);
    setError("");
    const response = await fetch(`${API_BASE}/api/runs/${runId}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode, include_images: includeImages }),
    });
    const result = await response.json();
    setBusy(false);
    if (!response.ok) {
      setError(result.detail ?? "Review failed.");
      return;
    }
    setReview(result);
  }

  return (
    <section className="panel stack">
      <div className="section-header">
        <h2>Review</h2>
        <button type="button" onClick={runReview} disabled={busy}>
          {busy ? "Reviewing..." : "Run Review"}
        </button>
      </div>
      <div className="review-controls">
        <label>
          Review mode
          <select value={mode} onChange={(event) => setMode(event.target.value)}>
            <option value="rule_based">Rule-based</option>
            <option value="llm">LLM</option>
          </select>
        </label>
        <label className="inline-control">
          <input
            type="checkbox"
            checked={includeImages}
            onChange={(event) => setIncludeImages(event.target.checked)}
          />
          Include render images
        </label>
      </div>
      {error && <p className="status-failed">{error}</p>}
      {!review ? (
        <p>No review report yet.</p>
      ) : (
        <div className="stack">
          <div className="review-summary">
            <span className={`badge review-${review.status}`}>{review.status}</span>
            <span>{review.summary}</span>
          </div>

          <div className="stack compact">
            <h3>Issues</h3>
            {review.issues?.length ? (
              review.issues.map((issue: any, index: number) => (
                <div className="issue-row" key={`${issue.type}-${index}`}>
                  <div className="issue-head">
                    <SeverityBadge severity={issue.severity} />
                    <strong>{issue.type}</strong>
                  </div>
                  <p>{issue.description}</p>
                  <p><strong>Suggested fix:</strong> {issue.suggested_fix}</p>
                  {issue.related_file && <p className="meta-line">Related: {issue.related_file}</p>}
                </div>
              ))
            ) : (
              <p>No issues found.</p>
            )}
          </div>

          <div className="stack compact">
            <h3>Checks</h3>
            <div className="checks-grid">
              {Object.entries(review.checks ?? {}).map(([key, value]) => (
                <span key={key} className={value ? "check-pass" : "check-fail"}>
                  {key}: {String(value)}
                </span>
              ))}
            </div>
          </div>

          <pre>{JSON.stringify(review, null, 2)}</pre>
        </div>
      )}
    </section>
  );
}
