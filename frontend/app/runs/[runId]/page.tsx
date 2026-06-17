import Link from "next/link";
import DesignSpecEditorPanel from "../../../components/DesignSpecEditorPanel";
import DimensionConfirmationPanel from "../../../components/DimensionConfirmationPanel";
import ManufacturingReadinessPanel from "../../../components/ManufacturingReadinessPanel";
import ReadinessResolverPanel from "../../../components/ReadinessResolverPanel";
import ReferenceAnalysisPanel from "../../../components/ReferenceAnalysisPanel";
import ReviewPanel from "../../../components/ReviewPanel";
import RevisionPanel from "../../../components/RevisionPanel";
import SpecSuggestionsPanel from "../../../components/SpecSuggestionsPanel";
import StlViewer from "../../../components/StlViewer";

const PUBLIC_API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";
const SERVER_API_BASE = process.env.INTERNAL_API_BASE ?? PUBLIC_API_BASE;

async function getRun(runId: string) {
  const response = await fetch(`${SERVER_API_BASE}/api/runs/${runId}`, { cache: "no-store" });
  if (!response.ok) return null;
  return response.json();
}

async function getGeneratedCode(runId: string) {
  const response = await fetch(`${SERVER_API_BASE}/api/runs/${runId}/files/model.py`, { cache: "no-store" });
  if (!response.ok) return "";
  return response.text();
}

interface ReferenceEntry {
  id?: string;
  filename?: string;
  stored_path?: string;
  type?: string;
  label?: string;
  view?: string;
  role?: string;
  description?: string;
  confidence?: number;
  source?: string;
}

function storedFilename(ref: ReferenceEntry): string | null {
  const path = ref.stored_path ?? "";
  if (!path) return null;
  const segments = path.split("/");
  return segments[segments.length - 1] || null;
}

export default async function RunDetailPage({ params }: { params: Promise<{ runId: string }> }) {
  const { runId } = await params;
  const run = await getRun(runId);
  const stlUrl = `${PUBLIC_API_BASE}/api/runs/${runId}/files/model.stl`;
  const stepUrl = `${PUBLIC_API_BASE}/api/runs/${runId}/files/model.step`;
  const modelUrl = `${PUBLIC_API_BASE}/api/runs/${runId}/files/model.py`;

  if (!run) {
    return (
      <main>
        <Link href="/">Dashboard</Link>
        <h1>Run not found</h1>
      </main>
    );
  }

  const generatedCode = run.files?.model_py ? await getGeneratedCode(runId) : "";
  const readinessProjectId = run.project_ids?.[0] ?? null;
  const renderEntries = Object.entries(run.renders ?? {});
  const parts = (run.parts ?? []).map((part: any) => ({
    name: part.name,
    url: `${PUBLIC_API_BASE}/api/runs/${runId}/files/${part.stl.replace("exports/", "")}`,
    color: part.name === "base" ? "#9bb7ff" : part.name === "lid" ? "#a7f3d0" : "#c7d2fe",
    stl: part.stl,
    step: part.step,
  }));
  const viewerParts = parts.length > 0 ? parts : undefined;

  return (
    <main className="stack">
      <div className="topbar">
        <h1>{runId}</h1>
        <nav className="nav">
          <Link href="/">Dashboard</Link>
          <Link href="/new">New Model</Link>
          <Link href="/projects">Projects</Link>
          <Link href="/compare">Compare</Link>
        </nav>
      </div>

      <section className="panel stack">
        <h2>Run Metadata</h2>
        <div className="meta-grid">
          <span>creation_mode: {run.creation_mode ?? "unknown"}</span>
          <span>route: {run.run_metadata?.selected_route ?? run.chat_decision?.selected_route ?? "unknown"}</span>
          <span>
            created_from:{" "}
            {run.created_from ? <Link href={`/runs/${run.created_from}`}>{run.created_from}</Link> : "none"}
          </span>
          <span>
            child_revisions:{" "}
            {run.child_revisions?.length
              ? run.child_revisions.map((child: string) => (
                  <Link key={child} href={`/runs/${child}`}>{child} </Link>
                ))
              : "none"}
          </span>
          {run.created_from && (
            <span>
              comparison: <Link href={`/compare?source=${run.created_from}&target=${runId}`}>compare with parent</Link>
            </span>
          )}
          <span>
            projects:{" "}
            {run.project_ids?.length
              ? run.project_ids.map((projectId: string) => <Link key={projectId} href={`/projects/${projectId}`}>{projectId} </Link>)
              : <Link href={`/projects?run_id=${runId}`}>create project from this run</Link>}
          </span>
        </div>
      </section>

      <section className="panel stack">
        <h2>Viewer</h2>
        {run.files?.stl ? <StlViewer url={stlUrl} parts={viewerParts} /> : <p>No STL was exported for this run.</p>}
        <div className="nav">
          {run.files?.stl && <a className="button" href={stlUrl}>Download STL</a>}
          {run.files?.step && <a className="button" href={stepUrl}>Download STEP</a>}
          {run.files?.model_py && <a className="button" href={modelUrl}>Download model.py</a>}
        </div>
      </section>

      {parts.length > 0 && (
        <section className="panel stack">
          <h2>Parts</h2>
          <div className="part-grid">
            {parts.map((part: any) => (
              <div key={part.name} className="part-row">
                <strong>{part.name}</strong>
                <div className="nav">
                  <a className="button secondary-button" href={`${PUBLIC_API_BASE}/api/runs/${runId}/files/${part.stl.replace("exports/", "")}`}>
                    STL
                  </a>
                  <a className="button secondary-button" href={`${PUBLIC_API_BASE}/api/runs/${runId}/files/${part.step.replace("exports/", "")}`}>
                    STEP
                  </a>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="panel stack">
        <h2>Render Previews</h2>
        {renderEntries.length > 0 ? (
          <div className="render-grid">
            {renderEntries.map(([view]) => (
              <figure key={view} className="render-card">
                <img src={`${PUBLIC_API_BASE}/api/runs/${runId}/renders/${view}.png`} alt={`${view} render`} />
                <figcaption>{view}</figcaption>
              </figure>
            ))}
          </div>
        ) : (
          <p>No static renders are available for this run.</p>
        )}
      </section>

      <section className="panel stack">
        <h2>Prompt</h2>
        <p>{run.prompt}</p>
      </section>

      {run.spec_builder_report && (
        <section className="panel stack">
          <div className="section-header">
            <h2>Spec Builder</h2>
            <span className="indicator-pill">{run.spec_builder_report.mode}</span>
          </div>
          <div className="meta-line">
            <span>provider: {run.spec_builder_report.provider ?? "none"}</span>
            <span>fallback: {run.spec_builder_report.fallback_used ? "yes" : "no"}</span>
            <span>validation: {run.spec_builder_report.validation_status}</span>
          </div>
          {run.spec_builder_report.assumptions?.length > 0 && (
            <details><summary>Assumptions</summary><pre>{JSON.stringify(run.spec_builder_report.assumptions, null, 2)}</pre></details>
          )}
          {run.spec_builder_report.uncertainties?.length > 0 && (
            <details><summary>Uncertainties</summary><pre>{JSON.stringify(run.spec_builder_report.uncertainties, null, 2)}</pre></details>
          )}
          <details><summary>spec_builder_report.json</summary><pre>{JSON.stringify(run.spec_builder_report, null, 2)}</pre></details>
        </section>
      )}

      {run.chat_decision && (
        <section className="panel stack">
          <div className="section-header">
            <h2>Chat Decision</h2>
            {run.chat_decision.selected_route && <span className="indicator-pill">{run.chat_decision.selected_route}</span>}
          </div>
          <details open>
            <summary>chat_decision.json</summary>
            <pre>{JSON.stringify(run.chat_decision, null, 2)}</pre>
          </details>
        </section>
      )}

      <section className="panel stack">
        <div className="section-header">
          <h2>References</h2>
          {run.has_references && <span className="indicator-pill">{run.references?.length ?? 0} attached</span>}
        </div>
        {run.references && run.references.length > 0 ? (
          <>
            <div className="reference-list-grid">
              {run.references.map((ref: ReferenceEntry, idx: number) => {
                const stored = storedFilename(ref);
                const fileUrl = stored ? `${PUBLIC_API_BASE}/api/runs/${runId}/references/${stored}` : null;
                const isImage = ["image", "drawing", "sketch"].includes(ref.type ?? "");
                return (
                  <div className="reference-row" key={`${ref.id ?? idx}-${stored ?? idx}`}>
                    {isImage && fileUrl ? (
                      <a href={fileUrl} target="_blank" rel="noreferrer">
                        <img src={fileUrl} alt={ref.label ?? ref.filename ?? "reference"} />
                      </a>
                    ) : (
                      <div className="placeholder-block">{(ref.type ?? "unknown").toUpperCase()}</div>
                    )}
                    <strong>{ref.label || ref.filename}</strong>
                    <div className="meta-line">
                      <span>type: {ref.type}</span>
                      <span>view: {ref.view}</span>
                      <span>role: {ref.role}</span>
                    </div>
                    {ref.description && <p>{ref.description}</p>}
                    <div className="nav">
                      {fileUrl && (
                        <a className="button secondary-button" href={fileUrl} target="_blank" rel="noreferrer">
                          Open file
                        </a>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
            <details>
              <summary>references.json (raw)</summary>
              <pre>{JSON.stringify({ references: run.references }, null, 2)}</pre>
            </details>
          </>
        ) : (
          <p>No references attached to this run.</p>
        )}
      </section>

      <ReferenceAnalysisPanel
        runId={runId}
        hasReferences={Boolean(run.has_references)}
        initialAnalysis={run.reference_analysis ?? null}
      />

      <DimensionConfirmationPanel
        runId={runId}
        uncertainties={run.dimension_uncertainties ?? []}
        initialConfirmed={run.confirmed_dimensions ?? null}
      />

      <SpecSuggestionsPanel
        runId={runId}
        initialSuggestions={run.spec_suggestions ?? null}
        initialApplied={run.applied_spec_suggestions ?? null}
      />

      <DesignSpecEditorPanel
        runId={runId}
        projectId={readinessProjectId}
        initialPlan={run.manual_override_plan ?? null}
      />

      <ReviewPanel runId={runId} initialReview={run.review_report} />

      <ManufacturingReadinessPanel
        runId={runId}
        projectId={readinessProjectId}
        initialReport={run.manufacturing_readiness_report}
      />

      <ReadinessResolverPanel
        runId={runId}
        projectId={readinessProjectId}
        initialSuggestions={run.readiness_fix_suggestions ?? null}
        initialApplied={run.applied_readiness_fixes ?? null}
      />

      <RevisionPanel runId={runId} />

      {run.latest_comparison_report && (
        <section className="panel stack">
          <div className="section-header">
            <h2>Latest Comparison</h2>
            {run.created_from && <Link href={`/compare?source=${run.created_from}&target=${runId}`}>Open compare page</Link>}
          </div>
          <p>{run.latest_comparison_report.summary}</p>
          <details>
            <summary>latest_comparison_report.json (raw)</summary>
            <pre>{JSON.stringify(run.latest_comparison_report, null, 2)}</pre>
          </details>
        </section>
      )}

      <section className="panel stack">
        <h2>Generated Code</h2>
        {generatedCode ? <pre>{generatedCode}</pre> : <p>No generated model.py is available.</p>}
      </section>

      {run.decomposition && (
        <section className="panel stack">
          <h2>Decomposition JSON</h2>
          <pre>{JSON.stringify(run.decomposition, null, 2)}</pre>
        </section>
      )}

      <section className="panel stack">
        <h2>Design Spec</h2>
        <pre>{JSON.stringify(run.design_spec, null, 2)}</pre>
      </section>

      <section className="panel stack">
        <h2>Validation Report</h2>
        <pre>{JSON.stringify(run.validation_report, null, 2)}</pre>
      </section>

      {run.revision_plan && (
        <section className="panel stack">
          <h2>Revision Plan</h2>
          <pre>{JSON.stringify(run.revision_plan, null, 2)}</pre>
        </section>
      )}

      {run.applied_spec_suggestions && (
        <section className="panel stack">
          <h2>Applied Spec Suggestions</h2>
          <pre>{JSON.stringify(run.applied_spec_suggestions, null, 2)}</pre>
        </section>
      )}
    </main>
  );
}
