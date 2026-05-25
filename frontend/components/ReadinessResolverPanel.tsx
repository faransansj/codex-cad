"use client";

import Link from "next/link";
import { useMemo, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

interface ReadinessResolverPanelProps {
  runId: string;
  projectId?: string | null;
  initialSuggestions?: any;
  initialApplied?: any;
  compact?: boolean;
}

export default function ReadinessResolverPanel({
  runId,
  projectId = null,
  initialSuggestions = null,
  initialApplied = null,
  compact = false,
}: ReadinessResolverPanelProps) {
  const [mode, setMode] = useState("rule_based");
  const [suggestions, setSuggestions] = useState<any>(initialSuggestions);
  const [applied, setApplied] = useState<any>(initialApplied);
  const [selected, setSelected] = useState<Set<string>>(() => new Set(preselected(initialSuggestions)));
  const [status, setStatus] = useState("");

  const fixList = suggestions?.fix_suggestions ?? [];
  const confirmationFixes = fixList.filter((fix: any) => fix.requires_user_confirmation || fix.operation === "confirm_required");
  const safeFixes = fixList.filter((fix: any) => !(fix.requires_user_confirmation || fix.operation === "confirm_required"));
  const selectedIds = useMemo(() => Array.from(selected), [selected]);

  async function generate() {
    setStatus("Generating readiness fix suggestions...");
    const response = await fetch(`${API_BASE}/api/runs/${runId}/resolve-readiness`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: projectId, mode }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      setStatus(typeof payload.detail === "string" ? payload.detail : "Fix suggestion generation failed.");
      return;
    }
    setSuggestions(payload);
    setSelected(new Set(preselected(payload)));
    setStatus("Fix suggestions generated.");
  }

  async function apply() {
    if (selectedIds.length === 0) {
      setStatus("Select at least one fix.");
      return;
    }
    setStatus("Applying selected readiness fixes...");
    const response = await fetch(`${API_BASE}/api/runs/${runId}/apply-readiness-fixes`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: projectId,
        accepted_fix_ids: selectedIds,
        auto_review: true,
        review_mode: "rule_based",
        auto_readiness_check: true,
        auto_compare: true,
      }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      setStatus(typeof payload.detail === "string" ? payload.detail : "Apply readiness fixes failed.");
      return;
    }
    setApplied(payload);
    setStatus(payload.new_run_id ? `Created ${payload.new_run_id}.` : "Actions completed without creating a new run.");
  }

  function toggle(id: string, checked: boolean) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (checked) next.add(id);
      else next.delete(id);
      return next;
    });
  }

  return (
    <section className="panel stack">
      <div className="section-header">
        <h2>Readiness Resolver</h2>
        <div className="nav">
          <label>
            Mode
            <select value={mode} onChange={(event) => setMode(event.target.value)}>
              <option value="rule_based">Rule-based</option>
              <option value="llm">LLM placeholder</option>
            </select>
          </label>
          <button type="button" onClick={generate}>Generate Fix Suggestions</button>
        </div>
      </div>

      {suggestions ? (
        <>
          <div className="review-summary">
            <span className={`badge readiness-${suggestions.source_readiness?.status ?? "missing"}`}>
              readiness: {suggestions.source_readiness?.status ?? "missing"}
            </span>
            <span>score: {suggestions.source_readiness?.score ?? "n/a"}</span>
            <span>fixes: {fixList.length}</span>
          </div>
          <p>{suggestions.summary}</p>

          {confirmationFixes.length > 0 && (
            <div className="stack compact">
              <h3>Requires Confirmation</h3>
              {confirmationFixes.map((fix: any) => <FixRow key={fix.id} fix={fix} checked={selected.has(fix.id)} onToggle={toggle} />)}
            </div>
          )}

          <div className="stack compact">
            <h3>Suggested Fixes</h3>
            {safeFixes.length === 0 ? <p>No automatically applicable fixes found.</p> : safeFixes.map((fix: any) => (
              <FixRow key={fix.id} fix={fix} checked={selected.has(fix.id)} onToggle={toggle} />
            ))}
          </div>

          <button type="button" onClick={apply}>Apply Selected Fixes</button>

          {applied && (
            <div className="issue-row">
              <strong>Apply Result</strong>
              {applied.new_run_id ? (
                <p>Created <Link href={`/runs/${applied.new_run_id}`}>{applied.new_run_id}</Link>. {applied.post_apply?.recommendation}</p>
              ) : (
                <p>{applied.post_apply?.recommendation ?? "No new run created."}</p>
              )}
              {applied.post_apply?.readiness_score !== null && applied.post_apply?.readiness_score !== undefined && (
                <p>New readiness: {applied.post_apply.readiness_status} · {applied.post_apply.readiness_score}</p>
              )}
              {applied.application_report?.action_results?.length > 0 && (
                <details><summary>Action results</summary><pre>{JSON.stringify(applied.application_report.action_results, null, 2)}</pre></details>
              )}
            </div>
          )}

          {!compact && (
            <>
              <details><summary>readiness_fix_suggestions.json</summary><pre>{JSON.stringify(suggestions, null, 2)}</pre></details>
              {applied && <details><summary>applied_readiness_fixes.json</summary><pre>{JSON.stringify(applied, null, 2)}</pre></details>}
            </>
          )}
        </>
      ) : (
        <p>No readiness fix suggestions yet.</p>
      )}
      {status && <p>{status}</p>}
    </section>
  );
}

function FixRow({ fix, checked, onToggle }: { fix: any; checked: boolean; onToggle: (id: string, checked: boolean) => void }) {
  return (
    <div className="issue-row">
      <div className="issue-head">
        <label className="inline-control">
          <input type="checkbox" checked={checked} onChange={(event) => onToggle(fix.id, event.target.checked)} />
          <strong>{fix.id}</strong>
        </label>
        <span>{fix.source_check_id}</span>
        <span>{fix.category}</span>
        <span>{fix.operation}</span>
        <span className={`severity-${fix.severity}`}>{fix.severity}</span>
        <span>{Math.round((fix.confidence ?? 0) * 100)}%</span>
        {fix.requires_user_confirmation && <span className="badge readiness-warning">confirmation</span>}
      </div>
      <div className="meta-line">
        <span>target: {fix.target}</span>
        <span>current: {formatValue(fix.current_value)}</span>
        <span>suggested: {formatValue(fix.suggested_value)}</span>
      </div>
      <p>{fix.reason}</p>
      {fix.expected_effect && <p>Expected: {fix.expected_effect}</p>}
    </div>
  );
}

function preselected(payload: any): string[] {
  return (payload?.fix_suggestions ?? [])
    .filter((fix: any) => fix.category === "design_spec" && !fix.requires_user_confirmation && fix.confidence >= 0.85)
    .map((fix: any) => fix.id);
}

function formatValue(value: any): string {
  if (value === null || value === undefined) return "none";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
