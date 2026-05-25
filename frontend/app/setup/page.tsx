"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

const steps = ["welcome", "doctor", "manufacturing", "preferences", "llm", "sample", "complete"] as const;
type Step = (typeof steps)[number];

const stepLabels: Record<Step, string> = {
  welcome: "Welcome",
  doctor: "Doctor",
  manufacturing: "Manufacturing",
  preferences: "Defaults",
  llm: "LLM",
  sample: "Sample",
  complete: "Complete",
};

const defaultProfile = {
  profile_name: "Default FDM",
  printer_type: "FDM",
  material: "PLA",
  build_volume_mm: [256, 256, 256],
  nozzle_diameter_mm: 0.4,
  min_wall_thickness_mm: 1.2,
  default_clearance_mm: 0.3,
};

const defaultPreferences = {
  default_spec_builder_mode: "rule_based",
  default_review_mode: "rule_based",
  default_auto_review: true,
  default_auto_readiness_check: true,
  default_auto_compare: true,
  default_project_export_include_sources: true,
};

export default function SetupPage() {
  const [setup, setSetup] = useState<any>(null);
  const [doctor, setDoctor] = useState<any>(null);
  const [activeStep, setActiveStep] = useState<Step>("welcome");
  const [profile, setProfile] = useState<any>(defaultProfile);
  const [preferences, setPreferences] = useState<any>(defaultPreferences);
  const [llm, setLlm] = useState<any>({ enabled: false, provider_type: "none", configured: false });
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [sampleResult, setSampleResult] = useState<any>(null);

  useEffect(() => {
    loadStatus();
  }, []);

  async function loadStatus() {
    const response = await fetch(`${API_BASE}/api/setup/status`, { cache: "no-store" });
    const payload = await response.json();
    setSetup(payload);
    setActiveStep(normalizeStep(payload.current_step));
    setProfile({ ...defaultProfile, ...(payload.manufacturing_profile ?? {}) });
    setPreferences({ ...defaultPreferences, ...(payload.preferences ?? {}) });
    setLlm({ enabled: false, provider_type: "none", configured: false, ...(payload.llm ?? {}) });
  }

  async function post(path: string, body?: any) {
    setBusy(path);
    setMessage("");
    try {
      const response = await fetch(`${API_BASE}${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(typeof payload.detail === "string" ? payload.detail : "Request failed.");
      }
      return payload;
    } catch (error: any) {
      setMessage(error?.message ?? "Request failed.");
      return null;
    } finally {
      setBusy("");
    }
  }

  async function startSetup() {
    const payload = await post("/api/setup/update", {
      current_step: "doctor",
      completed_steps: unique([...(setup?.completed_steps ?? []), "welcome"]),
    });
    if (payload) {
      setSetup(payload);
      setActiveStep("doctor");
    }
  }

  async function skipSetup() {
    const payload = await post("/api/setup/update", {
      current_step: "complete",
      skipped_steps: ["doctor", "manufacturing", "preferences", "llm", "sample"],
    });
    if (payload) {
      const completed = await post("/api/setup/complete");
      if (completed) {
        setSetup(completed);
        setActiveStep("complete");
      }
    }
  }

  async function runDoctor() {
    const payload = await post("/api/setup/run-doctor");
    if (payload) {
      setSetup(payload.setup_status);
      setDoctor(payload.doctor_report);
      setActiveStep("doctor");
      setMessage("Doctor complete.");
    }
  }

  async function saveProfile() {
    const payload = await post("/api/setup/save-manufacturing-profile", {
      ...profile,
      build_volume_mm: profile.build_volume_mm.map((item: any) => Number(item)),
      nozzle_diameter_mm: Number(profile.nozzle_diameter_mm),
      min_wall_thickness_mm: Number(profile.min_wall_thickness_mm),
      default_clearance_mm: Number(profile.default_clearance_mm),
    });
    if (payload) {
      setSetup(payload);
      setActiveStep("preferences");
      setMessage("Manufacturing profile saved.");
    }
  }

  async function savePreferences() {
    const payload = await post("/api/setup/save-preferences", preferences);
    if (payload) {
      setSetup(payload);
      setActiveStep("llm");
      setMessage("Defaults saved.");
    }
  }

  async function saveLlm() {
    const payload = await post("/api/setup/update", {
      current_step: "sample",
      completed_steps: unique([...(setup?.completed_steps ?? []), "llm"]),
      llm: {
        enabled: Boolean(llm.enabled),
        provider_type: llm.provider_type === "none" ? null : llm.provider_type,
        configured: Boolean(llm.configured),
      },
    });
    if (payload) {
      setSetup(payload);
      setActiveStep("sample");
      setMessage("LLM metadata saved.");
    }
  }

  async function createSampleRun() {
    const payload = await post("/api/setup/create-sample-run", {
      create_project: true,
      sample_type: "electronics_enclosure",
    });
    if (payload) {
      setSampleResult(payload);
      setSetup(payload.setup_status);
      if (payload.status === "success") setActiveStep("complete");
    }
  }

  async function finishSetup() {
    const payload = await post("/api/setup/complete");
    if (payload) {
      setSetup(payload);
      setActiveStep("complete");
      setMessage("Setup complete.");
    }
  }

  const currentDoctor = doctor ?? { status: setup?.doctor_summary?.last_status, capabilities: setup?.doctor_summary };
  const topIssues = useMemo(() => [...(doctor?.errors ?? []), ...(doctor?.warnings ?? [])].slice(0, 5), [doctor]);

  return (
    <main className="stack">
      <div className="topbar">
        <div>
          <h1>First-run Setup</h1>
          <p>Configure local defaults, check readiness, and create an optional sample run.</p>
        </div>
        <nav className="nav">
          <Link className="button secondary-button" href="/">Dashboard</Link>
          <Link className="button secondary-button" href="/doctor">Doctor</Link>
          <Link className="button secondary-button" href="/new">New Model</Link>
        </nav>
      </div>

      <div className="setup-steps">
        {steps.map((step) => (
          <button
            key={step}
            type="button"
            className={activeStep === step ? "setup-step active" : "setup-step"}
            onClick={() => setActiveStep(step)}
          >
            {stepLabels[step]}
          </button>
        ))}
      </div>

      {message && <div className="panel">{message}</div>}

      {activeStep === "welcome" && (
        <section className="panel stack">
          <h2>Welcome</h2>
          <p>
            Setup is optional. The app keeps working when setup is incomplete, but this wizard records local defaults and checks whether CAD generation, rendering, storage, and optional LLM settings are ready.
          </p>
          <div className="button-row">
            <button type="button" onClick={startSetup} disabled={Boolean(busy)}>Start setup</button>
            <button type="button" className="secondary-button" onClick={skipSetup} disabled={Boolean(busy)}>Skip setup</button>
          </div>
        </section>
      )}

      {activeStep === "doctor" && (
        <section className="panel stack">
          <div className="section-header">
            <div>
              <h2>Environment Doctor</h2>
              <p className="meta-line">Overall status: <span className={`doctor-${currentDoctor?.status ?? "unknown"}`}>{currentDoctor?.status ?? "not run"}</span></p>
            </div>
            <button type="button" onClick={runDoctor} disabled={Boolean(busy)}>{busy ? "Running..." : "Run Doctor"}</button>
          </div>
          <div className="capability-row">
            {["cad_generation", "rendering", "storage", "llm_provider"].map((key) => (
              <span className={`badge doctor-${capabilityStatus(currentDoctor, key)}`} key={key}>
                {key.replace("_", " ")} · {capabilityStatus(currentDoctor, key)}
              </span>
            ))}
          </div>
          {topIssues.length > 0 && <ul className="issue-list">{topIssues.map((issue: string, index: number) => <li key={index}>{issue}</li>)}</ul>}
          {doctor?.checks?.some((check: any) => check.install_hint) && (
            <div className="stack compact">
              <h3>Install hints</h3>
              {doctor.checks.filter((check: any) => check.install_hint).slice(0, 6).map((check: any) => (
                <code key={check.id}>{check.install_hint}</code>
              ))}
            </div>
          )}
          <div className="button-row">
            <button type="button" className="secondary-button" onClick={() => setActiveStep("manufacturing")}>Continue</button>
          </div>
        </section>
      )}

      {activeStep === "manufacturing" && (
        <section className="panel stack">
          <h2>Manufacturing Profile</h2>
          <div className="grid">
            <label>Profile name<input value={profile.profile_name} onChange={(event) => setProfile({ ...profile, profile_name: event.target.value })} /></label>
            <label>Printer type<select value={profile.printer_type} onChange={(event) => setProfile({ ...profile, printer_type: event.target.value })}>
              {["FDM", "SLA", "CNC", "Other"].map((value) => <option key={value} value={value}>{value}</option>)}
            </select></label>
            <label>Material<input value={profile.material} onChange={(event) => setProfile({ ...profile, material: event.target.value })} /></label>
            <label>Nozzle diameter mm<input type="number" step="0.05" value={profile.nozzle_diameter_mm} onChange={(event) => setProfile({ ...profile, nozzle_diameter_mm: event.target.value })} /></label>
            <label>Min wall thickness mm<input type="number" step="0.1" value={profile.min_wall_thickness_mm} onChange={(event) => setProfile({ ...profile, min_wall_thickness_mm: event.target.value })} /></label>
            <label>Default clearance mm<input type="number" step="0.05" value={profile.default_clearance_mm} onChange={(event) => setProfile({ ...profile, default_clearance_mm: event.target.value })} /></label>
          </div>
          <div className="grid">
            {[0, 1, 2].map((index) => (
              <label key={index}>Build volume {["X", "Y", "Z"][index]} mm<input type="number" value={profile.build_volume_mm[index]} onChange={(event) => {
                const next = [...profile.build_volume_mm];
                next[index] = event.target.value;
                setProfile({ ...profile, build_volume_mm: next });
              }} /></label>
            ))}
          </div>
          <button type="button" onClick={saveProfile} disabled={Boolean(busy)}>Save profile</button>
        </section>
      )}

      {activeStep === "preferences" && (
        <section className="panel stack">
          <h2>Defaults</h2>
          <label>Default spec builder mode<select value={preferences.default_spec_builder_mode} onChange={(event) => setPreferences({ ...preferences, default_spec_builder_mode: event.target.value })}>
            <option value="rule_based">rule_based</option>
            <option value="llm">llm</option>
            <option value="llm_with_fallback">llm_with_fallback</option>
          </select></label>
          <label>Default review mode<select value={preferences.default_review_mode} onChange={(event) => setPreferences({ ...preferences, default_review_mode: event.target.value })}>
            <option value="rule_based">rule_based</option>
            <option value="llm">llm</option>
          </select></label>
          <label className="inline-control"><input type="checkbox" checked={preferences.default_auto_review} onChange={(event) => setPreferences({ ...preferences, default_auto_review: event.target.checked })} />Auto review</label>
          <label className="inline-control"><input type="checkbox" checked={preferences.default_auto_readiness_check} onChange={(event) => setPreferences({ ...preferences, default_auto_readiness_check: event.target.checked })} />Auto readiness check</label>
          <label className="inline-control"><input type="checkbox" checked={preferences.default_auto_compare} onChange={(event) => setPreferences({ ...preferences, default_auto_compare: event.target.checked })} />Auto compare</label>
          <button type="button" onClick={savePreferences} disabled={Boolean(busy)}>Save defaults</button>
        </section>
      )}

      {activeStep === "llm" && (
        <section className="panel stack">
          <h2>Optional LLM Setup</h2>
          <p>LLM features are optional. Configure secrets with environment variables; this wizard stores only provider metadata.</p>
          <p className="meta-line">Doctor LLM status: <span className={`doctor-${setup?.doctor_summary?.llm_provider ?? "unknown"}`}>{setup?.doctor_summary?.llm_provider ?? "unknown"}</span></p>
          <label className="inline-control"><input type="checkbox" checked={Boolean(llm.enabled)} onChange={(event) => setLlm({ ...llm, enabled: event.target.checked })} />Enable LLM workflows by default</label>
          <label>Provider type<select value={llm.provider_type ?? "none"} onChange={(event) => setLlm({ ...llm, provider_type: event.target.value })}>
            <option value="none">none</option>
            <option value="openai_compatible">openai_compatible</option>
            <option value="local_command">local_command</option>
          </select></label>
          <label className="inline-control"><input type="checkbox" checked={Boolean(llm.configured)} onChange={(event) => setLlm({ ...llm, configured: event.target.checked })} />Environment variables or local command are configured</label>
          <button type="button" onClick={saveLlm} disabled={Boolean(busy)}>Save LLM metadata</button>
        </section>
      )}

      {activeStep === "sample" && (
        <section className="panel stack">
          <h2>Sample Run</h2>
          <p>Create a local sample ESP32 electronics enclosure run. This is optional and does not modify existing runs or projects.</p>
          <button type="button" onClick={createSampleRun} disabled={Boolean(busy)}>{busy ? "Creating..." : "Create sample electronics enclosure"}</button>
          {sampleResult?.status === "success" && (
            <div className="stack compact">
              <p>Sample run created.</p>
              <Link href={`/runs/${sampleResult.run_id}`}>Open {sampleResult.run_id}</Link>
              {sampleResult.project_id && <Link href={`/projects/${sampleResult.project_id}`}>Open {sampleResult.project_id}</Link>}
            </div>
          )}
          {sampleResult?.status === "failed" && (
            <div className="stack compact status-failed">
              <p>{sampleResult.error}</p>
              {sampleResult.doctor_hint?.message && <p>{sampleResult.doctor_hint.message}</p>}
              {sampleResult.doctor_hint?.install_hint && <code>{sampleResult.doctor_hint.install_hint}</code>}
              <Link href="/doctor">Open Doctor</Link>
            </div>
          )}
          <button type="button" className="secondary-button" onClick={() => setActiveStep("complete")}>Skip sample</button>
        </section>
      )}

      {activeStep === "complete" && (
        <section className="panel stack">
          <h2>Complete</h2>
          <div className="detail-grid">
            <div><span className="meta-line">Doctor</span><strong>{setup?.doctor_summary?.last_status ?? "unknown"}</strong></div>
            <div><span className="meta-line">Manufacturing profile</span><strong>{setup?.manufacturing_profile?.profile_name ?? profile.profile_name}</strong></div>
            <div><span className="meta-line">Spec builder</span><strong>{setup?.preferences?.default_spec_builder_mode ?? preferences.default_spec_builder_mode}</strong></div>
            <div><span className="meta-line">Sample run</span><strong>{setup?.sample_run?.run_id ?? "not created"}</strong></div>
          </div>
          <button type="button" onClick={finishSetup} disabled={Boolean(busy)}>Finish setup</button>
        </section>
      )}
    </main>
  );
}

function normalizeStep(value: string | undefined): Step {
  return steps.includes(value as Step) ? (value as Step) : "welcome";
}

function unique(items: string[]) {
  return Array.from(new Set(items));
}

function capabilityStatus(report: any, key: string) {
  if (report?.capabilities?.[key]) return report.capabilities[key];
  return report?.[key] ?? "unknown";
}
