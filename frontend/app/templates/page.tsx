"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

const emptyTemplate = {
  name: "",
  description: "",
  category: "electronics_enclosure",
  part_type_hint: "electronics_enclosure",
  spec_builder_mode: "rule_based",
  prompt_template: "Create a {name} enclosure with outer size {outer_x} x {outer_y} x {outer_z} mm.",
  parameters: [
    { name: "name", label: "Name", type: "string", default: "device", required: true },
    { name: "outer_x", label: "Outer X mm", type: "number", default: 80, min: 10, max: 300, required: true },
    { name: "outer_y", label: "Outer Y mm", type: "number", default: 50, min: 10, max: 300, required: true },
    { name: "outer_z", label: "Outer Z mm", type: "number", default: 25, min: 5, max: 150, required: true },
  ],
  default_values: { name: "device", outer_x: 80, outer_y: 50, outer_z: 25 },
  tags: ["custom"],
  notes: "",
  recommended_profile: "Default FDM",
};

export default function TemplatesPage() {
  const [templates, setTemplates] = useState<any[]>([]);
  const [filters, setFilters] = useState({ q: "", category: "", source: "", tag: "" });
  const [showCreate, setShowCreate] = useState(false);
  const [draft, setDraft] = useState({ ...emptyTemplate });
  const [parametersText, setParametersText] = useState(JSON.stringify(emptyTemplate.parameters, null, 2));
  const [defaultsText, setDefaultsText] = useState(JSON.stringify(emptyTemplate.default_values, null, 2));
  const [tagsText, setTagsText] = useState(emptyTemplate.tags.join(", "));
  const [status, setStatus] = useState("");

  async function loadTemplates() {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(filters)) if (value) params.set(key, value);
    const response = await fetch(`${API_BASE}/api/templates?${params.toString()}`);
    if (response.ok) setTemplates(await response.json());
  }

  useEffect(() => {
    loadTemplates();
  }, []);

  async function duplicateTemplate(templateId: string) {
    const response = await fetch(`${API_BASE}/api/templates/${templateId}/duplicate`, { method: "POST" });
    setStatus(response.ok ? "Template duplicated." : (await response.json()).detail ?? "Duplicate failed.");
    loadTemplates();
  }

  async function createTemplate() {
    try {
      const payload = {
        ...draft,
        parameters: JSON.parse(parametersText),
        default_values: JSON.parse(defaultsText),
        tags: tagsText.split(",").map((tag) => tag.trim()).filter(Boolean),
      };
      const response = await fetch(`${API_BASE}/api/templates`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const result = await response.json().catch(() => ({}));
      setStatus(response.ok ? "Template created." : result.detail ?? "Create failed.");
      if (response.ok) {
        setShowCreate(false);
        loadTemplates();
      }
    } catch (err: any) {
      setStatus(err?.message ?? "Invalid JSON.");
    }
  }

  return (
    <main className="stack">
      <div className="topbar">
        <div>
          <h1>Prompt Templates</h1>
          <p>Reusable design request templates for common CAD runs.</p>
        </div>
        <nav className="nav">
          <Link className="button secondary-button" href="/">Dashboard</Link>
          <Link className="button secondary-button" href="/new">New Model</Link>
          <Link className="button secondary-button" href="/projects">Projects</Link>
          <button type="button" onClick={() => setShowCreate((value) => !value)}>New Template</button>
        </nav>
      </div>

      <section className="panel stack">
        <h2>Find Templates</h2>
        <div className="filter-grid">
          <label>Search<input value={filters.q} onChange={(event) => setFilters({ ...filters, q: event.target.value })} /></label>
          <label>Category<input value={filters.category} onChange={(event) => setFilters({ ...filters, category: event.target.value })} /></label>
          <label>Source<select value={filters.source} onChange={(event) => setFilters({ ...filters, source: event.target.value })}>
            <option value="">Any</option>
            <option value="builtin">Built-in</option>
            <option value="user">User</option>
          </select></label>
          <label>Tag<input value={filters.tag} onChange={(event) => setFilters({ ...filters, tag: event.target.value })} /></label>
          <button type="button" onClick={loadTemplates}>Apply Filters</button>
        </div>
      </section>

      {showCreate && (
        <section className="panel stack">
          <h2>Create User Template</h2>
          <div className="grid">
            <label>Name<input value={draft.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })} /></label>
            <label>Category<input value={draft.category} onChange={(event) => setDraft({ ...draft, category: event.target.value })} /></label>
            <label>Part type<select value={draft.part_type_hint} onChange={(event) => setDraft({ ...draft, part_type_hint: event.target.value })}>
              <option value="electronics_enclosure">electronics_enclosure</option>
              <option value="pcb_mounting_plate">pcb_mounting_plate</option>
              <option value="simple_bracket">simple_bracket</option>
            </select></label>
            <label>Spec builder<select value={draft.spec_builder_mode} onChange={(event) => setDraft({ ...draft, spec_builder_mode: event.target.value })}>
              <option value="rule_based">rule_based</option>
              <option value="llm_with_fallback">llm_with_fallback</option>
              <option value="llm">llm</option>
            </select></label>
          </div>
          <label>Description<textarea value={draft.description} onChange={(event) => setDraft({ ...draft, description: event.target.value })} /></label>
          <label>Prompt template<textarea value={draft.prompt_template} onChange={(event) => setDraft({ ...draft, prompt_template: event.target.value })} /></label>
          <label>Parameters JSON<textarea value={parametersText} onChange={(event) => setParametersText(event.target.value)} /></label>
          <label>Default values JSON<textarea value={defaultsText} onChange={(event) => setDefaultsText(event.target.value)} /></label>
          <label>Tags<input value={tagsText} onChange={(event) => setTagsText(event.target.value)} /></label>
          <label>Notes<textarea value={draft.notes} onChange={(event) => setDraft({ ...draft, notes: event.target.value })} /></label>
          <button type="button" onClick={createTemplate}>Create Template</button>
        </section>
      )}

      {status && <p>{status}</p>}

      <section className="grid">
        {templates.map((template) => (
          <div className="panel stack compact" key={template.template_id}>
            <div className="section-header">
              <h2>{template.name}</h2>
              <span className="indicator-pill">{template.source}</span>
            </div>
            <p>{template.description}</p>
            <div className="meta-line">
              <span>{template.category}</span>
              <span>{template.part_type_hint}</span>
              <span>{template.spec_builder_mode}</span>
            </div>
            {template.tags?.length > 0 && (
              <div className="tag-row">{template.tags.map((tag: string) => <span className="tag-chip" key={tag}>{tag}</span>)}</div>
            )}
            <div className="nav">
              <Link className="button" href={`/templates/${template.template_id}`}>Open</Link>
              <button className="secondary-button" type="button" onClick={() => duplicateTemplate(template.template_id)}>Duplicate</button>
            </div>
          </div>
        ))}
      </section>
    </main>
  );
}
