import Link from "next/link";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

async function getRuns() {
  try {
    const response = await fetch(`${API_BASE}/api/runs`, { cache: "no-store" });
    if (!response.ok) return [];
    return response.json();
  } catch {
    return [];
  }
}

async function getDoctorReport() {
  try {
    const response = await fetch(`${API_BASE}/api/doctor/report`, { cache: "no-store" });
    if (!response.ok) return null;
    return response.json();
  } catch {
    return null;
  }
}

export default async function HomePage() {
  const runs = await getRuns();
  const doctor = await getDoctorReport();
  const capabilities = doctor?.capabilities ?? {};
  const topIssues = [...(doctor?.errors ?? []), ...(doctor?.warnings ?? [])].slice(0, 4);

  return (
    <main>
      <div className="topbar">
        <div>
          <h1>CAD Web Harness</h1>
          <p>Local build123d generation runs.</p>
        </div>
        <nav className="nav">
          <Link className="button" href="/config">Config</Link>
          <Link className="button" href="/new">New Model</Link>
          <Link className="button secondary-button" href="/projects">Projects</Link>
          <Link className="button secondary-button" href="/compare">Compare</Link>
          <Link className="button secondary-button" href="/doctor">Doctor</Link>
        </nav>
      </div>

      <section className="stack">
        <div className="panel stack compact">
          <div className="section-header">
            <div>
              <h2>Environment Doctor</h2>
              <p className="meta-line">
                Latest status: <span className={`doctor-${doctor?.status ?? "unknown"}`}>{doctor?.status ?? "not run"}</span>
              </p>
            </div>
            <Link className="button" href="/doctor">Run Doctor</Link>
          </div>
          <div className="capability-row">
            {["backend_api", "cad_generation", "rendering", "storage", "llm_provider", "frontend_build"].map((key) => (
              <span className={`badge doctor-${capabilities[key] ?? "unknown"}`} key={key}>
                {key.replace("_", " ")} · {capabilities[key] ?? "unknown"}
              </span>
            ))}
          </div>
          {topIssues.length > 0 && (
            <ul className="issue-list">
              {topIssues.map((issue: string, index: number) => <li key={index}>{issue}</li>)}
            </ul>
          )}
        </div>

        <h2>Recent Runs</h2>
        {runs.length === 0 ? (
          <div className="panel">No runs yet.</div>
        ) : (
          runs.map((run: any) => {
            const renderPath = run.renders?.thumbnail ?? run.renders?.iso;
            const renderUrl = renderPath ? `${API_BASE}/api/runs/${run.run_id}/${renderPath}` : null;
            const referenceThumb = run.first_reference_thumb
              ? `${API_BASE}/api/runs/${run.run_id}/${run.first_reference_thumb}`
              : null;
            const thumbUrl = renderUrl ?? referenceThumb;
            return (
              <div className="run-card" key={run.run_id}>
                <div className="thumb">
                  {thumbUrl ? (
                    <img src={thumbUrl} alt={`${run.run_id} preview`} />
                  ) : (
                    <span>No render</span>
                  )}
                </div>
                <div className="stack compact">
                  <div className="run-card-header">
                    <Link href={`/runs/${run.run_id}`}>
                      <strong>{run.run_id}</strong>
                    </Link>
                    <span className={run.status === "failed" ? "status-failed" : ""}>{run.status}</span>
                    {run.has_references && (
                      <span className="indicator-pill">refs · {run.reference_count}</span>
                    )}
                    {run.has_references && (
                      <span className="indicator-pill">
                        analysis · {run.has_reference_analysis ? "done" : "missing"}
                      </span>
                    )}
                    {run.has_references && (
                      <span className="indicator-pill">
                        dimensions · {run.has_confirmed_dimensions ? "confirmed" : run.has_reference_analysis ? "missing" : "not needed"}
                      </span>
                    )}
                    {run.has_reference_analysis && (
                      <span className="indicator-pill">
                        suggestions · {run.has_spec_suggestions ? "done" : "missing"}
                      </span>
                    )}
                    {run.has_spec_suggestions && (
                      <span className="indicator-pill">
                        applied · {run.has_applied_spec_suggestions ? "yes" : "no"}
                      </span>
                    )}
                    {run.comparison_count > 0 && (
                      <span className="indicator-pill">comparisons · {run.comparison_count}</span>
                    )}
                    {run.project_ids?.length > 0 && (
                      <span className="indicator-pill">projects · {run.project_ids.length}</span>
                    )}
                    <span className="indicator-pill">
                      readiness · {run.manufacturing_readiness_status ?? "missing"}
                      {run.manufacturing_readiness_score !== null && run.manufacturing_readiness_score !== undefined
                        ? ` · ${run.manufacturing_readiness_score}`
                        : ""}
                    </span>
                    <span className="indicator-pill">
                      readiness fixes · {run.has_applied_readiness_fixes ? "applied" : run.has_readiness_fix_suggestions ? "suggested" : "missing"}
                    </span>
                  </div>
                  <div className="meta-line">
                    <span>{run.part_type ?? "unknown part"}</span>
                    <span>{run.selected_template ?? "no template"}</span>
                    <span>review: {run.review_status ?? "not_reviewed"}</span>
                    {run.created_from && (
                      <span>
                        Revision of <Link href={`/runs/${run.created_from}`}>{run.created_from}</Link>
                      </span>
                    )}
                    {run.creation_mode === "manual_spec_edit" && <span>manual edit</span>}
                    <span>manual edit: {run.has_manual_override_plan ? "yes" : "no"}</span>
                  </div>
                  <span className="prompt-line">{run.prompt}</span>
                </div>
              </div>
            );
          })
        )}
      </section>
    </main>
  );
}
