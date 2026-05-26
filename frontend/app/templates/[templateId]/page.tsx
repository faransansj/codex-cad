"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export default function TemplateDetailPage({ params }: { params: Promise<{ templateId: string }> }) {
  const [templateId, setTemplateId] = useState("");
  const [template, setTemplate] = useState<any>(null);
  const [values, setValues] = useState<Record<string, any>>({});
  const [preview, setPreview] = useState<any>(null);
  const [autoReview, setAutoReview] = useState(true);
  const [reviewMode, setReviewMode] = useState("rule_based");
  const [autoReadiness, setAutoReadiness] = useState(true);
  const [projectId, setProjectId] = useState("");
  const [status, setStatus] = useState("");
  const [generatedRunId, setGeneratedRunId] = useState("");
  const [editMode, setEditMode] = useState(false);
  const [editText, setEditText] = useState("");

  useEffect(() => {
    params.then(({ templateId }) => setTemplateId(templateId));
  }, [params]);

  useEffect(() => {
    if (templateId) loadTemplate(templateId);
  }, [templateId]);

  async function loadTemplate(id: string) {
    const response = await fetch(`${API_BASE}/api/templates/${id}`);
    if (!response.ok) {
      setStatus("Template not found.");
      return;
    }
    const payload = await response.json();
    setTemplate(payload);
    setValues(payload.default_values ?? {});
    setEditText(JSON.stringify(payload, null, 2));
  }

  function setValue(name: string, value: any) {
    setValues((prev) => ({ ...prev, [name]: value }));
  }

  async function previewTemplate() {
    const response = await fetch(`${API_BASE}/api/templates/${templateId}/preview`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ values }),
    });
    const payload = await response.json().catch(() => ({}));
    setPreview(payload);
    setStatus(response.ok ? "Preview ready." : payload.detail ?? "Preview failed.");
  }

  async function generateRun() {
    const response = await fetch(`${API_BASE}/api/templates/${templateId}/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        values,
        project_id: projectId || null,
        auto_review: autoReview,
        review_mode: reviewMode,
        auto_readiness_check: autoReadiness,
      }),
    });
    const payload = await response.json().catch(() => ({}));
    if (response.ok) {
      setGeneratedRunId(payload.run_id);
      setStatus("Run generated.");
    } else {
      setStatus(payload.detail ?? "Generation failed.");
    }
  }

  async function saveTemplate() {
    try {
      const payload = JSON.parse(editText);
      const response = await fetch(`${API_BASE}/api/templates/${templateId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const result = await response.json().catch(() => ({}));
      setStatus(response.ok ? "Template saved." : result.detail ?? "Save failed.");
      if (response.ok) {
        setTemplate(result);
        setEditText(JSON.stringify(result, null, 2));
        setEditMode(false);
      }
    } catch (err: any) {
      setStatus(err?.message ?? "Invalid JSON.");
    }
  }

  async function deleteTemplate() {
    const response = await fetch(`${API_BASE}/api/templates/${templateId}`, { method: "DELETE" });
    const result = await response.json().catch(() => ({}));
    setStatus(response.ok ? "Template deleted." : result.detail ?? "Delete failed.");
  }

  if (!template) {
    return <main><Link href="/templates">Templates</Link><p>{status || "Loading template..."}</p></main>;
  }

  return (
    <main className="stack">
      <div className="topbar">
        <div>
          <h1>{template.name}</h1>
          <p>{template.description}</p>
        </div>
        <nav className="nav">
          <Link className="button secondary-button" href="/templates">Templates</Link>
          <Link className="button secondary-button" href="/">Dashboard</Link>
          {template.source === "user" && <button type="button" onClick={() => setEditMode((value) => !value)}>Edit</button>}
        </nav>
      </div>

      <section className="panel stack">
        <h2>Template</h2>
        <div className="meta-grid">
          <span>template_id: {template.template_id}</span>
          <span>source: {template.source}</span>
          <span>category: {template.category}</span>
          <span>part_type_hint: {template.part_type_hint}</span>
          <span>spec_builder_mode: {template.spec_builder_mode}</span>
          <span>profile: {template.recommended_profile}</span>
        </div>
        {template.tags?.length > 0 && <div className="tag-row">{template.tags.map((tag: string) => <span className="tag-chip" key={tag}>{tag}</span>)}</div>}
        {template.notes && <p>{template.notes}</p>}
      </section>

      {editMode && (
        <section className="panel stack">
          <h2>Edit User Template JSON</h2>
          <textarea value={editText} onChange={(event) => setEditText(event.target.value)} />
          <div className="nav">
            <button type="button" onClick={saveTemplate}>Save</button>
            <button className="secondary-button" type="button" onClick={deleteTemplate}>Delete</button>
          </div>
        </section>
      )}

      <section className="panel stack">
        <h2>Parameters</h2>
        <div className="grid">
          {(template.parameters ?? []).map((parameter: any) => (
            <label key={parameter.name}>
              {parameter.label ?? parameter.name}
              {parameter.type === "boolean" ? (
                <input type="checkbox" checked={Boolean(values[parameter.name])} onChange={(event) => setValue(parameter.name, event.target.checked)} />
              ) : parameter.type === "select" ? (
                <select value={values[parameter.name] ?? parameter.default ?? ""} onChange={(event) => setValue(parameter.name, event.target.value)}>
                  {(parameter.options ?? []).map((option: string) => <option key={option} value={option}>{option}</option>)}
                </select>
              ) : (
                <input
                  type={parameter.type === "number" || parameter.type === "integer" ? "number" : "text"}
                  value={values[parameter.name] ?? ""}
                  min={parameter.min}
                  max={parameter.max}
                  onChange={(event) => setValue(parameter.name, parameter.type === "number" || parameter.type === "integer" ? Number(event.target.value) : event.target.value)}
                />
              )}
            </label>
          ))}
        </div>
        <div className="review-controls">
          <label>Project ID<input value={projectId} placeholder="optional project_001" onChange={(event) => setProjectId(event.target.value)} /></label>
          <label>Review mode<select value={reviewMode} onChange={(event) => setReviewMode(event.target.value)}>
            <option value="rule_based">rule_based</option>
            <option value="llm">llm</option>
          </select></label>
          <label className="inline-control"><input type="checkbox" checked={autoReview} onChange={(event) => setAutoReview(event.target.checked)} />Auto review</label>
          <label className="inline-control"><input type="checkbox" checked={autoReadiness} onChange={(event) => setAutoReadiness(event.target.checked)} />Auto readiness</label>
        </div>
        <div className="nav">
          <button type="button" onClick={previewTemplate}>Preview Prompt</button>
          <button type="button" onClick={generateRun}>Generate Run</button>
          {generatedRunId && <Link className="button secondary-button" href={`/runs/${generatedRunId}`}>Open {generatedRunId}</Link>}
        </div>
      </section>

      <section className="panel stack">
        <h2>Preview</h2>
        {preview ? (
          <>
            <pre>{preview.prompt}</pre>
            <details><summary>metadata</summary><pre>{JSON.stringify(preview, null, 2)}</pre></details>
          </>
        ) : (
          <pre>{template.prompt_template}</pre>
        )}
      </section>

      {status && <p>{status}</p>}
    </main>
  );
}
