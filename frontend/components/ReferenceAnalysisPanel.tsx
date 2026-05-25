"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

interface DetectedFeature {
  feature: string;
  confidence: number;
  evidence?: string;
  status?: string;
}

interface DimensionHint {
  target: string;
  value: number | null;
  unit?: string;
  status?: string;
  reason?: string;
}

interface ReferenceEntry {
  reference_id: string;
  filename?: string;
  type?: string;
  view?: string;
  role?: string;
  status?: string;
  detected_features?: DetectedFeature[];
  dimension_hints?: DimensionHint[];
  warnings?: string[];
}

interface ReferenceAnalysis {
  run_id: string;
  analysis_mode: string;
  summary: string;
  references_analyzed: ReferenceEntry[];
  global_hints?: { suggested_part_type?: string | null; confidence?: number; reason?: string };
  design_spec_updates?: { safe_to_apply?: boolean; updates?: { target: string; reason?: string }[] };
  warnings?: string[];
  errors?: string[];
}

interface ReferenceAnalysisPanelProps {
  runId: string;
  hasReferences: boolean;
  initialAnalysis: ReferenceAnalysis | null;
}

export default function ReferenceAnalysisPanel({ runId, hasReferences, initialAnalysis }: ReferenceAnalysisPanelProps) {
  const router = useRouter();
  const [analysis, setAnalysis] = useState<ReferenceAnalysis | null>(initialAnalysis);
  const [mode, setMode] = useState<"rule_based" | "llm_vision">("rule_based");
  const [applyHints, setApplyHints] = useState(true);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  async function runAnalysis() {
    setBusy(true);
    setStatus("Running reference analysis...");
    try {
      const response = await fetch(`${API_BASE}/api/runs/${runId}/analyze-references`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode, apply_hints: applyHints }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        setStatus(typeof result?.detail === "string" ? result.detail : "Reference analysis failed.");
        return;
      }
      setAnalysis(result as ReferenceAnalysis);
      setStatus("Analysis complete.");
      router.refresh();
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel stack">
      <div className="section-header">
        <h2>Reference Analysis</h2>
        {analysis ? (
          <span className="indicator-pill">{analysis.analysis_mode}</span>
        ) : hasReferences ? (
          <span className="indicator-pill">not run yet</span>
        ) : null}
      </div>

      {hasReferences ? (
        <div className="review-controls">
          <label>
            Mode
            <select value={mode} onChange={(event) => setMode(event.target.value as "rule_based" | "llm_vision")}>
              <option value="rule_based">Rule-based</option>
              <option value="llm_vision">LLM Vision (placeholder)</option>
            </select>
          </label>
          <label className="inline-control">
            <input type="checkbox" checked={applyHints} onChange={(event) => setApplyHints(event.target.checked)} />
            Apply hints to design_spec
          </label>
          <button onClick={runAnalysis} disabled={busy}>
            {analysis ? "Re-run analysis" : "Analyze References"}
          </button>
        </div>
      ) : (
        <p>No references attached to this run. Upload references before running analysis.</p>
      )}

      {status && <span>{status}</span>}

      {analysis ? (
        <div className="stack">
          <p>{analysis.summary}</p>
          {analysis.global_hints && (
            <div className="meta-line">
              <span>suggested_part_type: {analysis.global_hints.suggested_part_type ?? "n/a"}</span>
              <span>confidence: {analysis.global_hints.confidence ?? 0}</span>
              {analysis.global_hints.reason && <span>reason: {analysis.global_hints.reason}</span>}
            </div>
          )}
          {analysis.errors && analysis.errors.length > 0 && (
            <ul>
              {analysis.errors.map((err, idx) => (
                <li key={`err-${idx}`} className="severity-high">
                  {err}
                </li>
              ))}
            </ul>
          )}
          {analysis.warnings && analysis.warnings.length > 0 && (
            <ul>
              {analysis.warnings.map((warn, idx) => (
                <li key={`warn-${idx}`} className="severity-low">
                  {warn}
                </li>
              ))}
            </ul>
          )}

          {analysis.references_analyzed.length > 0 && (
            <div className="stack compact">
              {analysis.references_analyzed.map((entry) => (
                <div key={entry.reference_id} className="issue-row stack compact">
                  <div className="issue-head">
                    <strong>{entry.reference_id}</strong>
                    <span>{entry.filename}</span>
                    <span className="badge">{entry.status}</span>
                  </div>
                  <div className="meta-line">
                    <span>type: {entry.type}</span>
                    <span>view: {entry.view}</span>
                    <span>role: {entry.role}</span>
                  </div>
                  {entry.detected_features && entry.detected_features.length > 0 && (
                    <div className="stack compact">
                      <strong>Detected features</strong>
                      <ul>
                        {entry.detected_features.map((feat, idx) => (
                          <li key={`feat-${entry.reference_id}-${idx}`}>
                            {feat.feature} · confidence {feat.confidence.toFixed(2)}
                            {feat.evidence && ` · ${feat.evidence}`}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {entry.dimension_hints && entry.dimension_hints.length > 0 && (
                    <div className="stack compact">
                      <strong>Dimension hints</strong>
                      <ul>
                        {entry.dimension_hints.map((hint, idx) => (
                          <li key={`dim-${entry.reference_id}-${idx}`}>
                            {hint.target}: {hint.value ?? "(unknown)"} {hint.unit ?? ""} · {hint.status}
                            {hint.reason && ` — ${hint.reason}`}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {entry.warnings && entry.warnings.length > 0 && (
                    <ul>
                      {entry.warnings.map((warn, idx) => (
                        <li key={`refwarn-${entry.reference_id}-${idx}`} className="severity-low">
                          {warn}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </div>
          )}

          <details>
            <summary>reference_analysis.json (raw)</summary>
            <pre>{JSON.stringify(analysis, null, 2)}</pre>
          </details>
        </div>
      ) : hasReferences ? (
        <p>No reference analysis yet.</p>
      ) : null}
    </section>
  );
}
