"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export default function QAPage() {
  const [report, setReport] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [options, setOptions] = useState({
    strict: false,
    skip_cad: false,
    skip_frontend: true,
    keep_test_runs: false,
  });

  async function loadReport() {
    try {
      const response = await fetch(`${API_BASE}/api/qa/report`);
      if (response.ok) setReport(await response.json());
    } catch {
      setError("Saved QA report is not available.");
    }
  }

  async function runQA() {
    setLoading(true);
    setError("");
    try {
      const response = await fetch(`${API_BASE}/api/qa/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(options),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail ?? "QA run failed.");
      setReport(payload);
    } catch (err: any) {
      setError(err?.message ?? "QA run failed.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadReport();
  }, []);

  const groupedChecks = groupChecks(report?.checks ?? []);
  const totals = report?.totals ?? {};

  return (
    <main className="stack">
      <div className="topbar">
        <div>
          <h1>QA Smoke Tests</h1>
          <p>Local verification for environment, backend, API, CAD, project export, annotations, and frontend build.</p>
        </div>
        <nav className="nav">
          <Link className="button secondary-button" href="/">Dashboard</Link>
          <Link className="button secondary-button" href="/doctor">Doctor</Link>
          <button type="button" onClick={runQA} disabled={loading}>{loading ? "Running..." : "Run QA"}</button>
        </nav>
      </div>

      {error && <div className="panel status-failed">{error}</div>}

      <section className="panel stack">
        <h2>Options</h2>
        <div className="checks-grid">
          {Object.entries(options).map(([key, value]) => (
            <label key={key} className="inline-control">
              <input
                type="checkbox"
                checked={value}
                onChange={(event) => setOptions((prev) => ({ ...prev, [key]: event.target.checked }))}
              />
              {key.replace(/_/g, " ")}
            </label>
          ))}
        </div>
      </section>

      {!report ? (
        <section className="panel stack">
          <h2>No saved QA report</h2>
          <p>Run QA to create <code>cad_harness/qa_report.json</code>.</p>
        </section>
      ) : (
        <>
          <section className="panel stack compact">
            <div className="section-header">
              <div>
                <h2 className={`doctor-${report.status}`}>{report.status}</h2>
                <p>{report.summary}</p>
              </div>
              <span className="meta-line">{report.generated_at}</span>
            </div>
          </section>

          <section className="grid">
            {["pass", "warning", "fail", "skipped"].map((key) => (
              <div className="panel stack compact" key={key}>
                <span className="meta-line">{key}</span>
                <strong>{totals[key] ?? 0}</strong>
              </div>
            ))}
          </section>

          {Object.entries(groupedChecks).map(([category, checks]) => (
            <section className="panel stack compact" key={category}>
              <h2>{category}</h2>
              {(checks as any[]).map((check) => (
                <div className="doctor-check" key={check.id}>
                  <div>
                    <strong>{check.label}</strong>
                    <p>{check.message}</p>
                    {check.details?.hint && <code>{check.details.hint}</code>}
                  </div>
                  <span className={`badge doctor-${check.status}`}>{check.status}</span>
                </div>
              ))}
            </section>
          ))}

          <section className="panel stack compact">
            <h2>Artifacts</h2>
            <pre>{JSON.stringify(report.artifacts, null, 2)}</pre>
          </section>
        </>
      )}
    </main>
  );
}

function groupChecks(checks: any[]) {
  return checks.reduce((groups: Record<string, any[]>, check) => {
    const category = check.category ?? "other";
    groups[category] = groups[category] ?? [];
    groups[category].push(check);
    return groups;
  }, {});
}
