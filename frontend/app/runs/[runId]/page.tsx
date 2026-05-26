import Link from "next/link";
import DesignSpecEditorPanel from "../../../components/DesignSpecEditorPanel";
import DimensionConfirmationPanel from "../../../components/DimensionConfirmationPanel";
import ManufacturingReadinessPanel from "../../../components/ManufacturingReadinessPanel";
import ReadinessResolverPanel from "../../../components/ReadinessResolverPanel";
import ReferenceAnalysisPanel from "../../../components/ReferenceAnalysisPanel";
import ReviewPanel from "../../../components/ReviewPanel";
import RunAnnotationsPanel from "../../../components/RunAnnotationsPanel";
import RevisionPanel from "../../../components/RevisionPanel";
import SpecSuggestionsPanel from "../../../components/SpecSuggestionsPanel";
import StlViewer from "../../../components/StlViewerClient";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

async function getRun(runId: string) {
  const response = await fetch(`${API_BASE}/api/runs/${runId}`, { cache: "no-store" });
  if (!response.ok) return null;
  return response.json();
}

async function getGeneratedCode(runId: string) {
  const response = await fetch(`${API_BASE}/api/runs/${runId}/files/model.py`, { cache: "no-store" });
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

type ViewerPart = {
  id: string;
  label: string;
  stlUrl: string;
  stepUrl?: string;
  kind: "full" | "part";
  color?: string;
};

function fileUrl(runId: string, filename: string) {
  return `${API_BASE}/api/runs/${runId}/files/${filename}`;
}

function exportFilename(path?: string | null) {
  if (!path) return null;
  const segments = path.split("/");
  return segments[segments.length - 1] || null;
}

function hasExport(run: any, filename: string) {
  const availableFiles = run.available_files ?? {};
  if (typeof availableFiles[filename] === "boolean") return availableFiles[filename];
  const key = filename.replace(".", "_");
  return Boolean(run.files?.[key]);
}

function buildViewerParts(run: any, runId: string): ViewerPart[] {
  const rawParts: any[] = Array.isArray(run.parts) ? run.parts : [];
  const fromReport: ViewerPart[] = rawParts
    .map((part): ViewerPart | null => {
      const id = part.name;
      const stl = exportFilename(part.stl);
      if (!id || !stl || !hasExport(run, stl)) return null;
      const step = exportFilename(part.step);
      return {
        id,
        label: id === "full_model" ? "Full Model" : id === "base" ? "Base" : id === "lid" ? "Lid" : id,
        stlUrl: fileUrl(runId, stl),
        stepUrl: step && hasExport(run, step) ? fileUrl(runId, step) : undefined,
        kind: id === "full_model" ? "full" : "part",
        color: id === "base" ? "#9bb7ff" : id === "lid" ? "#a7f3d0" : "#c7d2fe",
      };
    })
    .filter((part: ViewerPart | null): part is ViewerPart => Boolean(part));

  const byId = new Map<string, ViewerPart>(fromReport.map((part) => [part.id, part]));
  for (const id of ["full_model", "base", "lid"]) {
    const stl = `${id}.stl`;
    if (!byId.has(id) && hasExport(run, stl)) {
      byId.set(id, {
        id,
        label: id === "full_model" ? "Full Model" : id === "base" ? "Base" : "Lid",
        stlUrl: fileUrl(runId, stl),
        stepUrl: hasExport(run, `${id}.step`) ? fileUrl(runId, `${id}.step`) : undefined,
        kind: id === "full_model" ? "full" : "part",
        color: id === "base" ? "#9bb7ff" : id === "lid" ? "#a7f3d0" : "#c7d2fe",
      });
    }
  }

  if (byId.size === 0 && hasExport(run, "model.stl")) {
    byId.set("model", {
      id: "model",
      label: "Full Model",
      stlUrl: fileUrl(runId, "model.stl"),
      stepUrl: hasExport(run, "model.step") ? fileUrl(runId, "model.step") : undefined,
      kind: "full",
      color: "#c7d2fe",
    });
  }

  const order = ["full_model", "model", "base", "lid"];
  return [...byId.values()].sort((a, b) => {
    const aIndex = order.indexOf(a.id);
    const bIndex = order.indexOf(b.id);
    return (aIndex === -1 ? order.length : aIndex) - (bIndex === -1 ? order.length : bIndex);
  });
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
  const modelUrl = fileUrl(runId, "model.py");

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
  const viewerParts = buildViewerParts(run, runId);

  return (
    <main className="stack">
      <div className="topbar">
        <h1>{runId}</h1>
        <nav className="nav">
          <Link href="/">Dashboard</Link>
          <Link href="/new">New Model</Link>
          <Link href="/templates">Templates</Link>
          <Link href="/projects">Projects</Link>
          <Link href="/compare">Compare</Link>
          <Link href="/doctor">Doctor</Link>
        </nav>
      </div>

      <section className="panel stack">
        <h2>Run Metadata</h2>
        <div className="meta-grid">
          <span>creation_mode: {run.creation_mode ?? "unknown"}</span>
          <span>template: {run.template_name ?? "none"}</span>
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

      <RunAnnotationsPanel runId={runId} initialAnnotations={run.annotations ?? {}} />

      {run.template_usage && (
        <section className="panel stack">
          <h2>Prompt Template</h2>
          <div className="meta-grid">
            <span>template_id: {run.template_usage.template_id}</span>
            <span>template_name: {run.template_usage.template_name}</span>
            <span>source: {run.template_usage.source}</span>
          </div>
          <details><summary>template_usage.json</summary><pre>{JSON.stringify(run.template_usage, null, 2)}</pre></details>
        </section>
      )}

      <section className="panel stack">
        <h2>Viewer</h2>
        {viewerParts.length > 0 ? <StlViewer parts={viewerParts} /> : <p>No STL file is available for this run.</p>}
        <div className="nav">
          {run.files?.model_py && <a className="button" href={modelUrl}>Download model.py</a>}
        </div>
      </section>

      {viewerParts.length > 0 && (
        <section className="panel stack">
          <h2>Available CAD Files</h2>
          <div className="part-grid">
            {viewerParts.map((part) => (
              <div key={part.id} className="part-row">
                <strong>{part.label}</strong>
                <div className="nav">
                  <a className="button secondary-button" href={part.stlUrl}>
                    STL
                  </a>
                  {part.stepUrl && (
                    <a className="button secondary-button" href={part.stepUrl}>
                      STEP
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <section id="render-previews" className="panel stack">
        <h2>Render Previews</h2>
        {renderEntries.length > 0 ? (
          <div className="render-grid">
            {renderEntries.map(([view]) => (
              <figure key={view} className="render-card">
                <img src={`${API_BASE}/api/runs/${runId}/renders/${view}.png`} alt={`${view} render`} />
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
                const fileUrl = stored ? `${API_BASE}/api/runs/${runId}/references/${stored}` : null;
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
