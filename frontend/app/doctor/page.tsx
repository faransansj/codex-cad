"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

const CAPABILITY_LABELS: Record<string, string> = {
  backend_api: "Backend",
  cad_generation: "CAD generation",
  rendering: "Rendering",
  storage: "Storage",
  llm_provider: "LLM provider",
  frontend_build: "Frontend",
};

export default function DoctorPage() {
  const [report, setReport] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function loadSavedReport() {
    try {
      const response = await fetch(`${API_BASE}/api/doctor/report`);
      if (response.ok) {
        setReport(await response.json());
      }
    } catch {
      setError("Saved doctor report is not available.");
    }
  }

  async function runDoctor() {
    setLoading(true);
    setError("");
    try {
      const response = await fetch(`${API_BASE}/api/doctor`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ save: true, include_frontend: true, include_optional: true }),
      });
      if (!response.ok) {
        throw new Error(await response.text());
      }
      setReport(await response.json());
    } catch (err: any) {
      setError(err?.message ?? "Doctor failed.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadSavedReport();
  }, []);

  const groupedChecks = groupChecks(report?.checks ?? []);

  return (
    <main>
      <div className="topbar">
        <div>
          <h1>Environment Doctor</h1>
          <p>Local readiness checks for CAD generation, rendering, storage, LLM configuration, and frontend setup.</p>
        </div>
        <nav className="nav">
          <Link className="button secondary-button" href="/">Dashboard</Link>
          <Link className="button secondary-button" href="/new">New Model</Link>
          <Link className="button secondary-button" href="/projects">Projects</Link>
          <Link className="button secondary-button" href="/compare">Compare</Link>
          <button onClick={runDoctor} disabled={loading}>{loading ? "Running..." : "Run Doctor"}</button>
        </nav>
      </div>

      {error && <div className="panel status-failed">{error}</div>}

      {!report ? (
        <section className="panel stack">
          <h2>No saved report</h2>
          <p>Run the doctor to create <code>cad_harness/doctor_report.json</code>.</p>
        </section>
      ) : (
        <section className="stack">
          <div className="panel stack compact">
            <div className="section-header">
              <div>
                <h2 className={`doctor-${report.status}`}>{report.status}</h2>
                <p>{report.summary}</p>
              </div>
              <span className="meta-line">{report.generated_at}</span>
            </div>
          </div>

          <div className="grid">
            {Object.entries(report.capabilities ?? {}).map(([key, value]) => (
              <div className="panel stack compact" key={key}>
                <span className="meta-line">{CAPABILITY_LABELS[key] ?? key}</span>
                <strong className={`doctor-${value}`}>{String(value)}</strong>
              </div>
            ))}
          </div>

          <div className="panel stack compact">
            <h2>Environment</h2>
            <div className="detail-grid">
              {Object.entries(report.environment ?? {}).map(([key, value]) => (
                <div key={key}>
                  <span className="meta-line">{key}</span>
                  <code>{String(value)}</code>
                </div>
              ))}
            </div>
          </div>

          {Object.entries(groupedChecks).map(([category, checks]) => (
            <div className="panel stack compact" key={category}>
              <h2>{category}</h2>
              {(checks as any[]).map((check) => (
                <div className="doctor-check" key={check.id}>
                  <div>
                    <strong>{check.label}</strong>
                    <p>{check.message}</p>
                    {check.suggested_fix && <p><strong>Fix:</strong> {check.suggested_fix}</p>}
                    {check.install_hint && <code>{check.install_hint}</code>}
                  </div>
                  <span className={`badge doctor-${check.status}`}>{check.status}</span>
                </div>
              ))}
            </div>
          ))}

          <div className="panel stack compact">
            <h2>Raw JSON</h2>
            <pre>{JSON.stringify(report, null, 2)}</pre>
          </div>
        </section>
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
