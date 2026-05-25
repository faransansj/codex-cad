"use client";

import { useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

interface ManufacturingReadinessPanelProps {
  runId: string;
  projectId?: string | null;
  initialReport?: any;
  title?: string;
}

export default function ManufacturingReadinessPanel({
  runId,
  projectId = null,
  initialReport = null,
  title = "Manufacturing Readiness",
}: ManufacturingReadinessPanelProps) {
  const [report, setReport] = useState<any>(initialReport);
  const [status, setStatus] = useState("");

  async function runCheck() {
    setStatus("Running readiness check...");
    const url = projectId
      ? `${API_BASE}/api/projects/${projectId}/readiness-check`
      : `${API_BASE}/api/runs/${runId}/readiness-check`;
    const body = projectId
      ? { run_id: runId }
      : { project_id: projectId, save: true };
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      setStatus(typeof payload.detail === "string" ? payload.detail : "Readiness check failed.");
      return;
    }
    setReport(payload);
    setStatus("Readiness check complete.");
  }

  const grouped = groupChecks(report?.checks ?? []);

  return (
    <section className="panel stack">
      <div className="section-header">
        <h2>{title}</h2>
        <button type="button" onClick={runCheck}>Run Manufacturing Readiness Check</button>
      </div>
      {report ? (
        <>
          <div className="review-summary">
            <span className={`badge readiness-${report.status}`}>{report.status}</span>
            <span>score: {report.score}</span>
          </div>
          <p>{report.summary}</p>
          {report.blocking_issues?.length > 0 && (
            <div className="issue-row">
              <strong>Blocking Issues</strong>
              {report.blocking_issues.map((item: string, idx: number) => <p key={`${item}-${idx}`}>{item}</p>)}
            </div>
          )}
          {Object.entries(grouped).map(([category, checks]) => (
            <div className="stack compact" key={category}>
              <h3>{category}</h3>
              {(checks as any[]).map((check) => (
                <div className="issue-row" key={check.id}>
                  <div className="issue-head">
                    <span className={`badge readiness-${check.status}`}>{check.status}</span>
                    <strong>{check.label}</strong>
                    <span className={`severity-${check.severity}`}>{check.severity}</span>
                  </div>
                  <p>{check.message}</p>
                  {check.suggested_fix && <p>Fix: {check.suggested_fix}</p>}
                </div>
              ))}
            </div>
          ))}
          {report.warnings?.length > 0 && (
            <details>
              <summary>Warnings</summary>
              <pre>{JSON.stringify(report.warnings, null, 2)}</pre>
            </details>
          )}
          {report.recommendations?.length > 0 && (
            <details>
              <summary>Recommendations</summary>
              <pre>{JSON.stringify(report.recommendations, null, 2)}</pre>
            </details>
          )}
          <details>
            <summary>manufacturing_readiness_report.json</summary>
            <pre>{JSON.stringify(report, null, 2)}</pre>
          </details>
        </>
      ) : (
        <p>No manufacturing readiness report yet.</p>
      )}
      {status && <p>{status}</p>}
    </section>
  );
}

function groupChecks(checks: any[]) {
  return checks.reduce((acc: Record<string, any[]>, check) => {
    const category = check.category ?? "other";
    acc[category] = acc[category] ?? [];
    acc[category].push(check);
    return acc;
  }, {});
}
