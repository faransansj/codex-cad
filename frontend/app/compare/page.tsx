"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";
const RENDER_FILES: Record<string, string> = {
  iso: "iso.png",
  top: "top.png",
  front: "front.png",
  right: "right.png",
  exploded_iso: "exploded_iso.png",
};

export default function ComparePage() {
  return (
    <Suspense fallback={<main className="stack"><p>Loading comparison tools...</p></main>}>
      <CompareClient />
    </Suspense>
  );
}

function CompareClient() {
  const searchParams = useSearchParams();
  const [runs, setRuns] = useState<any[]>([]);
  const [sourceRunId, setSourceRunId] = useState(searchParams.get("source") ?? "");
  const [targetRunId, setTargetRunId] = useState(searchParams.get("target") ?? "");
  const [report, setReport] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetch(`${API_BASE}/api/runs`)
      .then((response) => response.json())
      .then((payload) => {
        setRuns(Array.isArray(payload) ? payload : []);
        if (!sourceRunId && payload?.[1]?.run_id) setSourceRunId(payload[1].run_id);
        if (!targetRunId && payload?.[0]?.run_id) setTargetRunId(payload[0].run_id);
      })
      .catch(() => setRuns([]));
  }, []);

  async function compare() {
    if (!sourceRunId || !targetRunId) {
      setError("Select both source and target runs.");
      return;
    }
    setBusy(true);
    setError("");
    const response = await fetch(`${API_BASE}/api/runs/compare`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source_run_id: sourceRunId, target_run_id: targetRunId, save_to_target: true }),
    });
    const payload = await response.json().catch(() => ({}));
    setBusy(false);
    if (!response.ok) {
      setError(typeof payload.detail === "string" ? payload.detail : "Comparison failed.");
      return;
    }
    setReport(payload);
  }

  return (
    <main className="stack">
      <div className="topbar">
        <h1>Compare Runs</h1>
        <nav className="nav">
          <Link href="/">Dashboard</Link>
          <Link href="/new">New Model</Link>
          <Link href="/doctor">Doctor</Link>
        </nav>
      </div>

      <section className="panel stack">
        <div className="review-controls">
          <label>
            Source run
            <select value={sourceRunId} onChange={(event) => setSourceRunId(event.target.value)}>
              <option value="">Select source</option>
              {runs.map((run) => (
                <option key={run.run_id} value={run.run_id}>
                  {run.run_id} · {run.part_type ?? "unknown"}
                </option>
              ))}
            </select>
          </label>
          <label>
            Target run
            <select value={targetRunId} onChange={(event) => setTargetRunId(event.target.value)}>
              <option value="">Select target</option>
              {runs.map((run) => (
                <option key={run.run_id} value={run.run_id}>
                  {run.run_id} · {run.part_type ?? "unknown"}
                </option>
              ))}
            </select>
          </label>
          <button type="button" onClick={compare} disabled={busy}>
            {busy ? "Comparing..." : "Compare"}
          </button>
        </div>
        {error && <p className="status-failed">{error}</p>}
      </section>

      {report && (
        <>
          <section className="panel stack">
            <h2>Summary</h2>
            <p>{report.summary}</p>
            <div className="meta-line">
              <span>status: {report.status}</span>
              <span>source: {report.source_run_id}</span>
              <span>target: {report.target_run_id}</span>
            </div>
          </section>

          <section className="panel stack">
            <h2>Relationship</h2>
            <pre>{JSON.stringify(report.relationship, null, 2)}</pre>
          </section>

          <section className="panel stack">
            <h2>Design Changes</h2>
            {report.design_changes?.length ? (
              <div className="comparison-table">
                {report.design_changes.map((change: any, index: number) => (
                  <div key={`${change.path}-${index}`} className="issue-row stack compact">
                    <div className="issue-head">
                      <strong>{change.path}</strong>
                      <span className="badge">{change.change_type}</span>
                      <span className={`badge severity-${change.importance}`}>{change.importance}</span>
                    </div>
                    <div className="suggestion-values">
                      <div>
                        <strong>Old</strong>
                        <pre>{JSON.stringify(change.old_value, null, 2)}</pre>
                      </div>
                      <div>
                        <strong>New</strong>
                        <pre>{JSON.stringify(change.new_value, null, 2)}</pre>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p>No design changes detected.</p>
            )}
          </section>

          <section className="panel stack">
            <h2>Geometry Changes</h2>
            <pre>{JSON.stringify(report.geometry_changes, null, 2)}</pre>
          </section>

          <section className="panel stack">
            <h2>Validation Changes</h2>
            <pre>{JSON.stringify(report.validation_changes, null, 2)}</pre>
          </section>

          <section className="panel stack">
            <h2>Review Changes</h2>
            <pre>{JSON.stringify(report.review_changes, null, 2)}</pre>
          </section>

          <section className="panel stack">
            <h2>Applied Changes</h2>
            <pre>{JSON.stringify(report.applied_changes, null, 2)}</pre>
          </section>

          <section className="panel stack">
            <h2>Render Comparison</h2>
            <div className="render-compare-grid">
              {Object.entries(RENDER_FILES).map(([view, filename]) => {
                const hasSource = report.render_comparison?.source_renders?.[view];
                const hasTarget = report.render_comparison?.target_renders?.[view];
                if (!hasSource && !hasTarget) return null;
                return (
                  <div key={view} className="render-compare-row">
                    <strong>{view}</strong>
                    <div className="render-pair">
                      <figure className="render-card">
                        {hasSource ? (
                          <img src={`${API_BASE}/api/runs/${report.source_run_id}/renders/${filename}`} alt={`${view} source`} />
                        ) : (
                          <div className="placeholder-block">Missing</div>
                        )}
                        <figcaption>{report.source_run_id}</figcaption>
                      </figure>
                      <figure className="render-card">
                        {hasTarget ? (
                          <img src={`${API_BASE}/api/runs/${report.target_run_id}/renders/${filename}`} alt={`${view} target`} />
                        ) : (
                          <div className="placeholder-block">Missing</div>
                        )}
                        <figcaption>{report.target_run_id}</figcaption>
                      </figure>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          <section className="panel stack">
            <h2>Raw Report</h2>
            <pre>{JSON.stringify(report, null, 2)}</pre>
          </section>
        </>
      )}
    </main>
  );
}
