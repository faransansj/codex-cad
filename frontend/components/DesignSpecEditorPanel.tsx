"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

interface DesignSpecEditorPanelProps {
  runId: string;
  projectId?: string | null;
  initialPlan?: any;
}

export default function DesignSpecEditorPanel({ runId, projectId = null, initialPlan = null }: DesignSpecEditorPanelProps) {
  const [schema, setSchema] = useState<any>(null);
  const [values, setValues] = useState<Record<string, any>>({});
  const [dirty, setDirty] = useState<Set<string>>(new Set());
  const [validation, setValidation] = useState<any>(null);
  const [applyResult, setApplyResult] = useState<any>(null);
  const [plan] = useState<any>(initialPlan);
  const [status, setStatus] = useState("");
  const [note, setNote] = useState("");
  const [options, setOptions] = useState({
    auto_review: true,
    auto_readiness_check: true,
    auto_compare: true,
    add_to_project: Boolean(projectId),
  });

  useEffect(() => {
    loadSchema();
  }, [runId]);

  const edits = useMemo(() => Array.from(dirty).map((path) => ({ path, value: values[path] })), [dirty, values]);
  const hasErrors = validation?.status === "invalid" || (validation?.errors ?? []).length > 0;

  async function loadSchema() {
    setStatus("Loading editable parameters...");
    const response = await fetch(`${API_BASE}/api/runs/${runId}/editable-spec-schema`);
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      setStatus(payload.detail ?? "Could not load editable schema.");
      return;
    }
    setSchema(payload);
    const initialValues: Record<string, any> = {};
    for (const field of payload.fields ?? []) initialValues[field.path] = field.current_value;
    setValues(initialValues);
    setDirty(new Set());
    setValidation(null);
    setStatus("");
  }

  async function validate() {
    setStatus("Validating edits...");
    const response = await fetch(`${API_BASE}/api/runs/${runId}/validate-spec-edits`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ edits }),
    });
    const payload = await response.json().catch(() => ({}));
    setValidation(payload);
    setStatus(response.ok ? "Validation complete." : "Validation failed.");
  }

  async function apply() {
    if (!validation || validation.status !== "valid") {
      setStatus("Validate edits before applying.");
      return;
    }
    setStatus("Applying manual edits to a new run...");
    const response = await fetch(`${API_BASE}/api/runs/${runId}/apply-spec-edits`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: projectId,
        edits,
        note,
        review_mode: "rule_based",
        ...options,
      }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      setValidation(payload.detail ?? payload);
      setStatus("Apply failed.");
      return;
    }
    setApplyResult(payload);
    setStatus(`Created ${payload.new_run_id}.`);
  }

  function updateValue(field: any, value: any) {
    setValues((prev) => ({ ...prev, [field.path]: value }));
    setDirty((prev) => new Set(prev).add(field.path));
    setValidation(null);
  }

  function toggleOption(key: keyof typeof options) {
    setOptions((prev) => ({ ...prev, [key]: !prev[key] }));
  }

  return (
    <section id="design-spec-editor" className="panel stack">
      <div className="section-header">
        <h2>Design Spec Editor</h2>
        <button type="button" onClick={loadSchema}>Reload Parameters</button>
      </div>
      {schema ? (
        <>
          <div className="review-summary">
            <span>{schema.part_type ?? "unknown part"}</span>
            <span>{edits.length} edited</span>
          </div>
          {schema.warnings?.map((warning: string) => <p key={warning}>{warning}</p>)}
          <div className="stack compact">
            {(schema.fields ?? []).map((field: any) => (
              <label key={field.path} className="editor-field">
                <span>
                  <strong>{field.label}</strong>
                  <small>{field.path}</small>
                </span>
                <EditorInput field={field} value={values[field.path]} onChange={(value) => updateValue(field, value)} />
                {field.description && <small>{field.description}</small>}
                {field.path === "requirements.cutouts" && (
                  <small>{'Example: [{"type":"usb_c","face":"front","size_mm":[12,6],"offset_mm":[0,8]}]'}</small>
                )}
              </label>
            ))}
          </div>

          <label>
            Note
            <input value={note} onChange={(event) => setNote(event.target.value)} placeholder="Why are these parameters changing?" />
          </label>
          <div className="checks-grid">
            <label className="inline-control"><input type="checkbox" checked={options.auto_review} onChange={() => toggleOption("auto_review")} /> Auto review</label>
            <label className="inline-control"><input type="checkbox" checked={options.auto_readiness_check} onChange={() => toggleOption("auto_readiness_check")} /> Auto readiness</label>
            <label className="inline-control"><input type="checkbox" checked={options.auto_compare} onChange={() => toggleOption("auto_compare")} /> Auto compare</label>
            {projectId && <label className="inline-control"><input type="checkbox" checked={options.add_to_project} onChange={() => toggleOption("add_to_project")} /> Add to project</label>}
          </div>

          <div className="nav">
            <button type="button" onClick={validate} disabled={edits.length === 0}>Validate Edits</button>
            <button type="button" onClick={apply} disabled={!validation || hasErrors}>Apply to New Run</button>
          </div>

          {validation && (
            <div className="stack compact">
              <h3>Validation</h3>
              <div className="review-summary"><span className={`badge readiness-${validation.status === "valid" ? "pass" : "fail"}`}>{validation.status}</span></div>
              {(validation.errors ?? []).map((error: string) => <p key={error} className="status-failed">{error}</p>)}
              {(validation.warnings ?? []).map((warning: string) => <p key={warning}>{warning}</p>)}
              {(validation.diff ?? []).map((item: any) => (
                <div key={item.path} className="issue-row">
                  <div className="issue-head">
                    <strong>{item.path}</strong>
                    <span className={`severity-${item.importance}`}>{item.importance}</span>
                  </div>
                  <div className="meta-line">
                    <span>old: {formatValue(item.old_value)}</span>
                    <span>new: {formatValue(item.new_value)}</span>
                  </div>
                </div>
              ))}
            </div>
          )}

          {applyResult && (
            <div className="issue-row">
              <strong>Manual Edit Created</strong>
              <p>Created <Link href={`/runs/${applyResult.new_run_id}`}>{applyResult.new_run_id}</Link>. {applyResult.post_apply?.recommendation}</p>
              {applyResult.post_apply?.readiness_score !== null && applyResult.post_apply?.readiness_score !== undefined && (
                <p>Readiness: {applyResult.post_apply.readiness_status} · {applyResult.post_apply.readiness_score}</p>
              )}
            </div>
          )}

          {plan && <details><summary>manual_override_plan.json</summary><pre>{JSON.stringify(plan, null, 2)}</pre></details>}
        </>
      ) : (
        <p>No editable schema loaded.</p>
      )}
      {status && <p>{status}</p>}
    </section>
  );
}

function EditorInput({ field, value, onChange }: { field: any; value: any; onChange: (value: any) => void }) {
  if (field.type === "boolean") {
    return <input type="checkbox" checked={Boolean(value)} onChange={(event) => onChange(event.target.checked)} />;
  }
  if (field.type === "number") {
    return <input type="number" step="0.1" value={value ?? ""} onChange={(event) => onChange(Number(event.target.value))} />;
  }
  if (field.type === "number_array") {
    const text = Array.isArray(value) ? value.join(", ") : "";
    return <input value={text} onChange={(event) => onChange(parseNumberArray(event.target.value))} />;
  }
  if (field.type === "array" || field.type === "object") {
    return (
      <textarea
        rows={6}
        value={JSON.stringify(value ?? (field.type === "array" ? [] : {}), null, 2)}
        onChange={(event) => onChange(parseJsonOrString(event.target.value))}
      />
    );
  }
  return <input value={value ?? ""} onChange={(event) => onChange(event.target.value)} />;
}

function parseNumberArray(value: string): number[] {
  return value.split(",").map((item) => Number(item.trim())).filter((item) => Number.isFinite(item));
}

function parseJsonOrString(value: string): any {
  try {
    return JSON.parse(value);
  } catch {
    return value;
  }
}

function formatValue(value: any): string {
  if (value === null || value === undefined) return "none";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
