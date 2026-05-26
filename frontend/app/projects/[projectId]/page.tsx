"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import ManufacturingReadinessPanel from "../../../components/ManufacturingReadinessPanel";
import ReadinessResolverPanel from "../../../components/ReadinessResolverPanel";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export default function ProjectDetailPage({ params }: { params: Promise<{ projectId: string }> }) {
  const [projectId, setProjectId] = useState("");
  const [project, setProject] = useState<any>(null);
  const [lineage, setLineage] = useState<any>(null);
  const [exportsList, setExportsList] = useState<any[]>([]);
  const [addRunIds, setAddRunIds] = useState("");
  const [selectedRunId, setSelectedRunId] = useState("");
  const [selectedReason, setSelectedReason] = useState("");
  const [exportRunId, setExportRunId] = useState("");
  const [status, setStatus] = useState("");
  const [exportOptions, setExportOptions] = useState({
    include_step: true,
    include_stl: true,
    include_renders: true,
    include_reports: true,
    include_references: true,
    include_source_code: true,
  });

  useEffect(() => {
    params.then(({ projectId }) => setProjectId(projectId));
  }, [params]);

  useEffect(() => {
    if (projectId) loadAll(projectId);
  }, [projectId]);

  async function loadAll(id = projectId) {
    const [projectResponse, lineageResponse, exportsResponse] = await Promise.all([
      fetch(`${API_BASE}/api/projects/${id}`),
      fetch(`${API_BASE}/api/projects/${id}/lineage`),
      fetch(`${API_BASE}/api/projects/${id}/exports`),
    ]);
    if (projectResponse.ok) {
      const payload = await projectResponse.json();
      setProject(payload);
      setSelectedRunId(payload.selected_run_id ?? "");
      setExportRunId(payload.selected_run_id ?? payload.run_ids?.[0] ?? "");
    }
    if (lineageResponse.ok) setLineage(await lineageResponse.json());
    if (exportsResponse.ok) setExportsList(await exportsResponse.json());
  }

  async function addRuns() {
    const response = await fetch(`${API_BASE}/api/projects/${projectId}/runs`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ run_ids: addRunIds.split(",").map((item) => item.trim()).filter(Boolean) }),
    });
    setStatus(response.ok ? "Runs added." : (await response.json()).detail ?? "Add runs failed.");
    setAddRunIds("");
    loadAll();
  }

  async function removeRun(runId: string) {
    const response = await fetch(`${API_BASE}/api/projects/${projectId}/runs/${runId}`, { method: "DELETE" });
    setStatus(response.ok ? `Removed ${runId}.` : "Remove run failed.");
    loadAll();
  }

  async function selectRun() {
    const response = await fetch(`${API_BASE}/api/projects/${projectId}/select-run`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ run_id: selectedRunId, reason: selectedReason }),
    });
    setStatus(response.ok ? "Selected run updated." : (await response.json()).detail ?? "Select run failed.");
    loadAll();
  }

  async function updateCandidateStatus(run: any, candidateStatus: string) {
    const response = await fetch(`${API_BASE}/api/runs/${run.run_id}/annotations`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ candidate_status: candidateStatus }),
    });
    setStatus(
      response.ok
        ? candidateStatus === "final"
          ? "Marked final. You can also set this as the selected project run."
          : "Candidate status updated."
        : (await response.json()).detail ?? "Candidate update failed.",
    );
    loadAll();
  }

  async function generateExport() {
    const response = await fetch(`${API_BASE}/api/projects/${projectId}/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ run_id: exportRunId || null, package_name: `${project?.name ?? projectId}_export`, ...exportOptions }),
    });
    const payload = await response.json().catch(() => ({}));
    setStatus(response.ok ? `Created ${payload.export_id}.` : payload.detail ?? "Export failed.");
    loadAll();
  }

  function toggle(key: keyof typeof exportOptions) {
    setExportOptions((prev) => ({ ...prev, [key]: !prev[key] }));
  }

  if (!project) {
    return <main><Link href="/projects">Projects</Link><p>Loading project...</p></main>;
  }

  return (
    <main className="stack">
      <div className="topbar">
        <div>
          <h1>{project.name}</h1>
          <p>{project.description}</p>
        </div>
        <nav className="nav">
          <Link href="/">Dashboard</Link>
          <Link href="/templates">Templates</Link>
          <Link href="/projects">Projects</Link>
          <Link href="/compare">Compare</Link>
          <Link href="/doctor">Doctor</Link>
        </nav>
      </div>

      <section className="panel stack">
        <h2>Metadata</h2>
        <div className="meta-grid">
          <span>project_id: {project.project_id}</span>
          <span>selected_run_id: {project.selected_run_id ?? "none"}</span>
          <span>tags: {(project.tags ?? []).join(", ") || "none"}</span>
        </div>
        {project.selected_reason && <p>{project.selected_reason}</p>}
      </section>

      <section className="panel stack">
        <h2>Runs</h2>
        <div className="nav">
          <input value={addRunIds} placeholder="run_021" onChange={(event) => setAddRunIds(event.target.value)} />
          <button type="button" onClick={addRuns}>Add Runs</button>
        </div>
        <div className="stack compact">
          {(project.runs ?? []).map((run: any) => (
            <div key={run.run_id} className="part-row">
              <div>
                <Link href={`/runs/${run.run_id}`}><strong>{run.display_name || run.run_id}</strong></Link>
                <div className="meta-line">
                  {run.display_name && <span>{run.run_id}</span>}
                  {run.favorite && <span>favorite</span>}
                  {run.archived && <span>archived</span>}
                  {run.template_name && <span>template: {run.template_name}</span>}
                  <span>candidate: {run.candidate_status ?? "none"}</span>
                  <span>{run.creation_mode ?? "unknown"}</span>
                  <span>validation: {run.status}</span>
                  <span>review: {run.review_status}</span>
                  {run.creation_mode === "manual_spec_edit" && <span>manual edit</span>}
                  <Link href={`/runs/${run.run_id}#design-spec-editor`}>Edit Parameters</Link>
                </div>
                {run.tags?.length > 0 && (
                  <div className="tag-row">
                    {run.tags.map((tag: string) => <span className="tag-chip" key={tag}>{tag}</span>)}
                  </div>
                )}
              </div>
              <div className="nav">
                <select
                  value={run.candidate_status ?? "none"}
                  onChange={(event) => updateCandidateStatus(run, event.target.value)}
                  aria-label={`Candidate status for ${run.run_id}`}
                >
                  <option value="none">none</option>
                  <option value="candidate">candidate</option>
                  <option value="rejected">rejected</option>
                  <option value="final">final</option>
                </select>
                <button className="secondary-button" type="button" onClick={() => removeRun(run.run_id)}>Remove</button>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="panel stack">
        <h2>Selected Candidate</h2>
        <div className="meta-line">
          <span>readiness: {project.selected_run_readiness_status ?? "missing"}</span>
          {project.selected_run_readiness_score !== null && project.selected_run_readiness_score !== undefined && (
            <span>score: {project.selected_run_readiness_score}</span>
          )}
          <span>fix suggestions: {project.selected_run_has_readiness_fix_suggestions ? "suggested" : "missing"}</span>
          <span>fixes applied: {project.selected_run_has_applied_readiness_fixes ? "yes" : "no"}</span>
        </div>
        <div className="review-controls">
          <label>Run<select value={selectedRunId} onChange={(event) => setSelectedRunId(event.target.value)}>
            <option value="">Select run</option>
            {(project.run_ids ?? []).map((runId: string) => <option key={runId} value={runId}>{runId}</option>)}
          </select></label>
          <label>Reason<input value={selectedReason} onChange={(event) => setSelectedReason(event.target.value)} /></label>
          <button type="button" onClick={selectRun}>Set Selected Run</button>
        </div>
      </section>

      {project.selected_run_id && (
        <>
          <ManufacturingReadinessPanel
            runId={project.selected_run_id}
            projectId={projectId}
            initialReport={project.latest_readiness_report}
            title="Final Quality Gate"
          />
          <ReadinessResolverPanel runId={project.selected_run_id} projectId={projectId} compact />
          <section className="panel stack">
            <h2>Selected Run Fix Workflow</h2>
            <p>Generate and apply fixes here, or open <Link href={`/runs/${project.selected_run_id}`}>{project.selected_run_id}</Link> for full resolver details.</p>
            <Link className="button secondary-button" href={`/runs/${project.selected_run_id}#design-spec-editor`}>Edit Parameters</Link>
          </section>
        </>
      )}

      <section className="panel stack">
        <h2>Lineage</h2>
        {lineage ? (
          <div className="stack compact">
            {(lineage.nodes ?? []).map((node: any) => (
              <div key={node.run_id} className="issue-row">
                <strong>{node.run_id}</strong>
                <div className="meta-line">
                  <span>mode: {node.creation_mode ?? "unknown"}</span>
                  <span>from: {node.created_from ?? "root"}</span>
                  <span>validation: {node.validation_status}</span>
                  <span>review: {node.review_status}</span>
                  <span>children: {(node.children ?? []).join(", ") || "none"}</span>
                </div>
              </div>
            ))}
            <details><summary>lineage.json</summary><pre>{JSON.stringify(lineage, null, 2)}</pre></details>
          </div>
        ) : <p>No lineage generated.</p>}
      </section>

      <section className="panel stack">
        <h2>Export Package</h2>
        <div className="meta-line">
          <span>selected readiness: {project.selected_run_readiness_status ?? "missing"}</span>
          {project.selected_run_readiness_score !== null && project.selected_run_readiness_score !== undefined && (
            <span>score: {project.selected_run_readiness_score}</span>
          )}
        </div>
        <label>Run<select value={exportRunId} onChange={(event) => setExportRunId(event.target.value)}>
          <option value="">Use selected run</option>
          {(project.run_ids ?? []).map((runId: string) => <option key={runId} value={runId}>{runId}</option>)}
        </select></label>
        <div className="checks-grid">
          {Object.keys(exportOptions).map((key) => (
            <label key={key} className="inline-control">
              <input type="checkbox" checked={(exportOptions as any)[key]} onChange={() => toggle(key as keyof typeof exportOptions)} />
              {key.replace("include_", "include ")}
            </label>
          ))}
        </div>
        <button type="button" onClick={generateExport}>Generate Export</button>
        <div className="stack compact">
          {exportsList.map((item) => (
            <div key={item.export_id} className="part-row">
              <span>{item.export_id} · {item.run_id}</span>
              <a className="button secondary-button" href={`${API_BASE}/api/projects/${projectId}/exports/${item.export_id}/download`}>Download ZIP</a>
            </div>
          ))}
        </div>
      </section>

      {status && <p>{status}</p>}
    </main>
  );
}
