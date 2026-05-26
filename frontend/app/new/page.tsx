"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

const samplePrompts = [
  {
    label: "ESP32 enclosure",
    partType: "electronics_enclosure",
    prompt:
      "Create an ESP32-S3 enclosure. Outer size 80 x 50 x 25 mm. Wall thickness 2 mm. Add four M3 mounting holes near the corners. Add a rectangular USB-C cutout on the front side. Add fillets to the outer edges.",
  },
  {
    label: "PCB mounting plate",
    partType: "pcb_mounting_plate",
    prompt:
      "Create a PCB mounting plate. Board size is 60 x 40 mm. Thickness 3 mm. Add M3 holes 5 mm from each corner.",
  },
  {
    label: "L bracket",
    partType: "simple_bracket",
    prompt:
      "Create an L bracket. Base is 50 x 30 x 4 mm. Vertical plate is 50 x 40 x 4 mm. Add M3 holes.",
  },
];

const REFERENCE_TYPES = ["image", "drawing", "pdf", "sketch", "unknown"] as const;
const REFERENCE_VIEWS = [
  "top",
  "front",
  "right",
  "left",
  "bottom",
  "back",
  "isometric",
  "section",
  "unknown",
] as const;
const REFERENCE_ROLES = [
  "visual_reference",
  "geometry_reference",
  "dimension_reference",
  "manufacturing_reference",
  "inspiration",
  "unknown",
] as const;

type ReferenceType = (typeof REFERENCE_TYPES)[number];
type ReferenceView = (typeof REFERENCE_VIEWS)[number];
type ReferenceRole = (typeof REFERENCE_ROLES)[number];

interface ReferenceItem {
  file: File;
  label: string;
  type: ReferenceType;
  view: ReferenceView;
  role: ReferenceRole;
  description: string;
  previewUrl?: string;
}

function defaultType(file: File): ReferenceType {
  const lower = file.name.toLowerCase();
  if (lower.endsWith(".pdf")) return "pdf";
  if (
    lower.endsWith(".png") ||
    lower.endsWith(".jpg") ||
    lower.endsWith(".jpeg") ||
    lower.endsWith(".webp")
  )
    return "image";
  return "unknown";
}

function fileStem(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(0, dot) : name;
}

export default function NewModelPage() {
  const router = useRouter();
  const [prompt, setPrompt] = useState(samplePrompts[0].prompt);
  const [partTypeHint, setPartTypeHint] = useState("auto");
  const [autoReview, setAutoReview] = useState(false);
  const [reviewMode, setReviewMode] = useState("rule_based");
  const [specBuilderMode, setSpecBuilderMode] = useState("rule_based");
  const [preview, setPreview] = useState<any>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [references, setReferences] = useState<ReferenceItem[]>([]);
  const [analyzeReferences, setAnalyzeReferences] = useState(false);
  const [referenceAnalysisMode, setReferenceAnalysisMode] = useState<"rule_based" | "llm_vision">("rule_based");

  useEffect(() => {
    async function loadDefaults() {
      try {
        const response = await fetch(`${API_BASE}/api/setup/status`);
        if (!response.ok) return;
        const setup = await response.json();
        const defaults = setup?.preferences ?? {};
        if (defaults.default_spec_builder_mode) setSpecBuilderMode(defaults.default_spec_builder_mode);
        if (defaults.default_review_mode) setReviewMode(defaults.default_review_mode);
        if (typeof defaults.default_auto_review === "boolean") setAutoReview(defaults.default_auto_review);
      } catch {
        // Defaults are optional; generation still works without setup_status.json.
      }
    }
    loadDefaults();
  }, []);

  function handleFileSelect(event: React.ChangeEvent<HTMLInputElement>) {
    const fileList = event.target.files;
    if (!fileList) return;
    const incoming: ReferenceItem[] = [];
    for (let i = 0; i < fileList.length; i += 1) {
      const file = fileList.item(i);
      if (!file) continue;
      const refType = defaultType(file);
      const previewUrl = refType === "image" ? URL.createObjectURL(file) : undefined;
      incoming.push({
        file,
        label: fileStem(file.name),
        type: refType,
        view: "unknown",
        role: "visual_reference",
        description: "",
        previewUrl,
      });
    }
    setReferences((prev) => [...prev, ...incoming]);
    event.target.value = "";
  }

  function updateReference(index: number, patch: Partial<ReferenceItem>) {
    setReferences((prev) => prev.map((item, idx) => (idx === index ? { ...item, ...patch } : item)));
  }

  function removeReference(index: number) {
    setReferences((prev) => {
      const target = prev[index];
      if (target?.previewUrl) URL.revokeObjectURL(target.previewUrl);
      return prev.filter((_, idx) => idx !== index);
    });
  }

  async function generate() {
    setBusy(true);
    setStatus("Generating CAD run...");

    const partHintValue = partTypeHint === "auto" ? null : partTypeHint;
    let response: Response;
    if (references.length === 0) {
      response = await fetch(`${API_BASE}/api/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt,
          part_type_hint: partHintValue,
          auto_review: autoReview,
          review_mode: reviewMode,
          spec_builder_mode: specBuilderMode,
        }),
      });
    } else {
      const form = new FormData();
      form.append("prompt", prompt);
      if (partHintValue) form.append("part_type_hint", partHintValue);
      form.append("auto_review", String(autoReview));
      form.append("review_mode", reviewMode);
      form.append("spec_builder_mode", specBuilderMode);
      form.append("analyze_references", String(analyzeReferences));
      form.append("reference_analysis_mode", referenceAnalysisMode);
      const metadata = references.map((ref, idx) => ({
        id: `ref_${String(idx + 1).padStart(3, "0")}`,
        label: ref.label,
        type: ref.type,
        view: ref.view,
        role: ref.role,
        description: ref.description,
      }));
      form.append("reference_metadata", JSON.stringify(metadata));
      for (const ref of references) {
        form.append("references", ref.file, ref.file.name);
      }
      response = await fetch(`${API_BASE}/api/generate-with-references`, {
        method: "POST",
        body: form,
      });
    }

    const result = await response.json().catch(() => ({}));
    setBusy(false);
    if (!response.ok) {
      const detail = typeof result?.detail === "string" ? result.detail : "Generation failed.";
      setStatus(detail);
      return;
    }
    router.push(`/runs/${result.run_id}`);
  }

  async function previewSpec() {
    setBusy(true);
    setStatus("Previewing design spec...");
    const response = await fetch(`${API_BASE}/api/spec/preview`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt,
        part_type_hint: partTypeHint === "auto" ? null : partTypeHint,
        spec_builder_mode: specBuilderMode,
      }),
    });
    const payload = await response.json().catch(() => ({}));
    setBusy(false);
    setPreview(payload);
    setStatus(response.ok ? "Preview ready." : payload.detail ?? "Preview failed.");
  }

  return (
    <main className="stack">
      <div className="topbar">
        <h1>New Model</h1>
        <nav className="nav">
          <Link href="/">Dashboard</Link>
          <Link href="/templates">Templates</Link>
          <Link href="/config">Config</Link>
          <Link href="/doctor">Doctor</Link>
        </nav>
      </div>
      <section className="panel stack">
        <label>
          Part type
          <select value={partTypeHint} onChange={(event) => setPartTypeHint(event.target.value)}>
            <option value="auto">Auto detect</option>
            <option value="electronics_enclosure">Electronics enclosure</option>
            <option value="pcb_mounting_plate">PCB mounting plate</option>
            <option value="simple_bracket">Simple bracket</option>
          </select>
        </label>
        <div className="sample-prompts">
          {samplePrompts.map((sample) => (
            <button
              key={sample.partType}
              type="button"
              className="secondary-button"
              onClick={() => {
                setPrompt(sample.prompt);
                setPartTypeHint(sample.partType);
              }}
            >
              {sample.label}
            </button>
          ))}
        </div>
        <label>CAD prompt<textarea value={prompt} onChange={(event) => setPrompt(event.target.value)} /></label>
        <label>
          Spec builder mode
          <select value={specBuilderMode} onChange={(event) => setSpecBuilderMode(event.target.value)}>
            <option value="rule_based">Rule-based</option>
            <option value="llm">LLM</option>
            <option value="llm_with_fallback">LLM with fallback</option>
          </select>
        </label>
        <label className="inline-control">
          <input type="checkbox" checked={autoReview} onChange={(event) => setAutoReview(event.target.checked)} />
          Run review after generation
        </label>
        {autoReview && (
          <label>
            Review mode
            <select value={reviewMode} onChange={(event) => setReviewMode(event.target.value)}>
              <option value="rule_based">Rule-based</option>
              <option value="llm">LLM</option>
            </select>
          </label>
        )}
      </section>

      <section className="panel stack">
        <div className="section-header">
          <h2>Reference Uploads</h2>
          <span className="meta-line">PNG, JPG, JPEG, WEBP, PDF · up to 12 files</span>
        </div>
        <label>
          Add references
          <input
            type="file"
            accept=".png,.jpg,.jpeg,.webp,.pdf,image/png,image/jpeg,image/webp,application/pdf"
            multiple
            onChange={handleFileSelect}
          />
        </label>
        <label className="inline-control">
          <input
            type="checkbox"
            checked={analyzeReferences}
            onChange={(event) => setAnalyzeReferences(event.target.checked)}
          />
          Analyze references after generation
        </label>
        {analyzeReferences && (
          <>
            <label>
              Reference analysis mode
              <select
                value={referenceAnalysisMode}
                onChange={(event) => setReferenceAnalysisMode(event.target.value as "rule_based" | "llm_vision")}
              >
                <option value="rule_based">Rule-based</option>
                <option value="llm_vision">LLM Vision (placeholder)</option>
              </select>
            </label>
            <p className="meta-line">
              Dimension values found in references are not inferred automatically; confirm them later in Run Detail.
            </p>
          </>
        )}
        {references.length === 0 ? (
          <p>No references attached. References are optional and stored alongside the run.</p>
        ) : (
          <div className="reference-grid">
            {references.map((ref, idx) => (
              <div key={`${ref.file.name}-${idx}`} className="reference-card stack compact">
                <div className="reference-head">
                  {ref.previewUrl ? (
                    <img src={ref.previewUrl} alt={ref.label} className="reference-thumb" />
                  ) : (
                    <div className="reference-thumb placeholder">{ref.type.toUpperCase()}</div>
                  )}
                  <div className="stack compact">
                    <strong>{ref.file.name}</strong>
                    <span className="meta-line">{Math.round(ref.file.size / 1024)} KB</span>
                  </div>
                  <button type="button" className="secondary-button" onClick={() => removeReference(idx)}>
                    Remove
                  </button>
                </div>
                <label>
                  Label
                  <input
                    type="text"
                    value={ref.label}
                    onChange={(event) => updateReference(idx, { label: event.target.value })}
                  />
                </label>
                <div className="reference-meta">
                  <label>
                    Type
                    <select
                      value={ref.type}
                      onChange={(event) => updateReference(idx, { type: event.target.value as ReferenceType })}
                    >
                      {REFERENCE_TYPES.map((value) => (
                        <option key={value} value={value}>
                          {value}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    View
                    <select
                      value={ref.view}
                      onChange={(event) => updateReference(idx, { view: event.target.value as ReferenceView })}
                    >
                      {REFERENCE_VIEWS.map((value) => (
                        <option key={value} value={value}>
                          {value}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Role
                    <select
                      value={ref.role}
                      onChange={(event) => updateReference(idx, { role: event.target.value as ReferenceRole })}
                    >
                      {REFERENCE_ROLES.map((value) => (
                        <option key={value} value={value}>
                          {value}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <label>
                  Description
                  <textarea
                    value={ref.description}
                    onChange={(event) => updateReference(idx, { description: event.target.value })}
                  />
                </label>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="panel stack">
        <button type="button" className="secondary-button" onClick={previewSpec} disabled={busy || prompt.trim().length === 0}>
          Preview Design Spec
        </button>
        {preview && (
          <details open>
            <summary>Design spec preview · {preview.status}</summary>
            {preview.errors?.length > 0 && <pre>{JSON.stringify(preview.errors, null, 2)}</pre>}
            {preview.warnings?.length > 0 && <pre>{JSON.stringify(preview.warnings, null, 2)}</pre>}
            {preview.design_spec && <pre>{JSON.stringify(preview.design_spec, null, 2)}</pre>}
          </details>
        )}
        <button onClick={generate} disabled={busy || prompt.trim().length === 0}>
          Generate
        </button>
        {status && <span>{status}</span>}
      </section>
    </main>
  );
}
