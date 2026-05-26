import Link from "next/link";
import QAQuickRunButton from "../components/QAQuickRunButton";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

async function getRuns(query: Record<string, string>) {
  try {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) {
      if (value) params.set(key, value);
    }
    const response = await fetch(`${API_BASE}/api/runs?${params.toString()}`, { cache: "no-store" });
    if (!response.ok) return [];
    return response.json();
  } catch {
    return [];
  }
}

async function getTags() {
  try {
    const response = await fetch(`${API_BASE}/api/runs/tags`, { cache: "no-store" });
    if (!response.ok) return [];
    const payload = await response.json();
    return payload.tags ?? [];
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

async function getSetupStatus() {
  try {
    const response = await fetch(`${API_BASE}/api/setup/status`, { cache: "no-store" });
    if (!response.ok) return null;
    return response.json();
  } catch {
    return null;
  }
}

async function getQAReport() {
  try {
    const response = await fetch(`${API_BASE}/api/qa/report`, { cache: "no-store" });
    if (!response.ok) return null;
    return response.json();
  } catch {
    return null;
  }
}

export default async function HomePage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const rawSearchParams = await searchParams;
  const query = Object.fromEntries(
    Object.entries(rawSearchParams).map(([key, value]) => [key, Array.isArray(value) ? value[0] ?? "" : value ?? ""]),
  );
  const runs = await getRuns(query);
  const tags = await getTags();
  const doctor = await getDoctorReport();
  const setup = await getSetupStatus();
  const qa = await getQAReport();
  const capabilities = doctor?.capabilities ?? {};
  const topIssues = [...(doctor?.errors ?? []), ...(doctor?.warnings ?? [])].slice(0, 4);
  const sortedRuns = [...runs].sort((a: any, b: any) => {
    if (query.sort === "oldest") return String(a.created_at ?? "").localeCompare(String(b.created_at ?? ""));
    if (query.sort === "readiness") {
      return (b.manufacturing_readiness_score ?? -1) - (a.manufacturing_readiness_score ?? -1);
    }
    if (query.sort === "favorites") return Number(Boolean(b.favorite)) - Number(Boolean(a.favorite));
    return String(b.created_at ?? b.run_id).localeCompare(String(a.created_at ?? a.run_id));
  });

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
          <Link className="button secondary-button" href="/templates">Templates</Link>
          <Link className="button secondary-button" href="/projects">Projects</Link>
          <Link className="button secondary-button" href="/compare">Compare</Link>
          <Link className="button secondary-button" href="/doctor">Doctor</Link>
          <Link className="button secondary-button" href="/qa">QA</Link>
          <Link className="button secondary-button" href="/setup">Setup</Link>
        </nav>
      </div>

      <section className="stack">
        <div className="panel stack compact">
          <div className="section-header">
            <div>
              <h2>Setup Wizard</h2>
              <p className="meta-line">
                Status: <span className={setup?.setup_complete ? "doctor-pass" : "doctor-warning"}>
                  {setup?.setup_complete ? "complete" : "incomplete"}
                </span>
              </p>
            </div>
            <Link className="button" href="/setup">{setup?.setup_complete ? "Review Setup" : "Open Setup"}</Link>
          </div>
          {setup?.setup_complete ? (
            <div className="capability-row">
              <span className="badge">{setup.manufacturing_profile?.profile_name ?? "Default FDM"}</span>
              <span className={`badge doctor-${setup.doctor_summary?.cad_generation ?? "unknown"}`}>
                CAD · {setup.doctor_summary?.cad_generation ?? "unknown"}
              </span>
              <span className="badge">spec · {setup.preferences?.default_spec_builder_mode ?? "rule_based"}</span>
            </div>
          ) : (
            <p className="meta-line">Setup is optional. Use it to check readiness, save manufacturing defaults, and create a sample CAD run.</p>
          )}
        </div>

        <div className="panel stack compact">
          <div className="section-header">
            <div>
              <h2>QA Smoke Tests</h2>
              <p className="meta-line">
                Latest status: <span className={`doctor-${qa?.status ?? "unknown"}`}>{qa?.status ?? "not run"}</span>
                {qa?.generated_at ? ` · ${qa.generated_at}` : ""}
              </p>
            </div>
            <Link className="button secondary-button" href="/qa">Open QA</Link>
          </div>
          {qa?.totals && (
            <div className="capability-row">
              {["pass", "warning", "fail", "skipped"].map((key) => (
                <span className={`badge doctor-${key}`} key={key}>{key} · {qa.totals[key] ?? 0}</span>
              ))}
            </div>
          )}
          <QAQuickRunButton />
        </div>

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

        <div className="panel stack">
          <h2>Find Runs</h2>
          <form className="filter-grid">
            <label>
              Search
              <input name="q" defaultValue={query.q ?? ""} placeholder="run, tag, note, prompt" />
            </label>
            <label>
              Tag
              <select name="tag" defaultValue={query.tag ?? ""}>
                <option value="">Any tag</option>
                {tags.map((item: any) => (
                  <option key={item.tag} value={item.tag}>{item.tag} ({item.count})</option>
                ))}
              </select>
            </label>
            <label>
              Validation
              <select name="validation_status" defaultValue={query.validation_status ?? ""}>
                <option value="">Any</option>
                <option value="success">success</option>
                <option value="failed">failed</option>
                <option value="unknown">unknown</option>
              </select>
            </label>
            <label>
              Readiness
              <select name="readiness_status" defaultValue={query.readiness_status ?? ""}>
                <option value="">Any</option>
                <option value="pass">pass</option>
                <option value="warning">warning</option>
                <option value="fail">fail</option>
              </select>
            </label>
            <label>
              Creation mode
              <select name="creation_mode" defaultValue={query.creation_mode ?? ""}>
                <option value="">Any</option>
                <option value="new">new</option>
                <option value="revision">revision</option>
                <option value="spec_suggestion">spec suggestion</option>
                <option value="readiness_fix">readiness fix</option>
                <option value="manual_spec_edit">manual edit</option>
              </select>
            </label>
            <label>
              Candidate
              <select name="candidate_status" defaultValue={query.candidate_status ?? ""}>
                <option value="">Any</option>
                <option value="none">none</option>
                <option value="candidate">candidate</option>
                <option value="rejected">rejected</option>
                <option value="final">final</option>
              </select>
            </label>
            <label>
              Sort
              <select name="sort" defaultValue={query.sort ?? "newest"}>
                <option value="newest">newest</option>
                <option value="oldest">oldest</option>
                <option value="readiness">readiness score high to low</option>
                <option value="favorites">favorites first</option>
              </select>
            </label>
            <label className="inline-control">
              <input type="checkbox" name="favorite" value="true" defaultChecked={query.favorite === "true"} />
              Favorites only
            </label>
            <label className="inline-control">
              <input type="checkbox" name="archived" value="true" defaultChecked={query.archived === "true"} />
              Show archived
            </label>
            <div className="nav">
              <button type="submit">Apply Filters</button>
              <Link className="button secondary-button" href="/">Reset</Link>
            </div>
          </form>
        </div>

        <h2>Recent Runs</h2>
        {sortedRuns.length === 0 ? (
          <div className="panel">No runs yet.</div>
        ) : (
          sortedRuns.map((run: any) => {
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
                      <strong>{run.display_name || run.run_id}</strong>
                    </Link>
                    {run.display_name && <span className="meta-line">{run.run_id}</span>}
                    {run.favorite && <span className="indicator-pill">favorite</span>}
                    {run.archived && <span className="indicator-pill">archived</span>}
                    {run.candidate_status && run.candidate_status !== "none" && (
                      <span className="indicator-pill">{run.candidate_status}</span>
                    )}
                    {run.template_name && <span className="indicator-pill">template · {run.template_name}</span>}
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
                  {run.tags?.length > 0 && (
                    <div className="tag-row">
                      {run.tags.map((tag: string) => <span className="tag-chip" key={tag}>{tag}</span>)}
                    </div>
                  )}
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
