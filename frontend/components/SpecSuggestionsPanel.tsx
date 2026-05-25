"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

interface SpecSuggestion {
  id: string;
  target: string;
  operation: string;
  current_value: any;
  suggested_value: any;
  confidence: number;
  requires_user_confirmation: boolean;
  reason: string;
  source?: {
    type?: string;
    reference_id?: string;
    feature?: string;
  };
  status: string;
}

interface SpecSuggestionsReport {
  run_id?: string;
  suggestion_mode?: string;
  status?: string;
  summary?: string;
  suggestions?: SpecSuggestion[];
  warnings?: string[];
  errors?: string[];
}

interface Props {
  runId: string;
  initialSuggestions: SpecSuggestionsReport | null;
  initialApplied: any | null;
}

function defaultSelected(report: SpecSuggestionsReport | null): Set<string> {
  const selected = new Set<string>();
  for (const suggestion of report?.suggestions ?? []) {
    if (
      suggestion.status === "pending" &&
      !suggestion.requires_user_confirmation &&
      Number(suggestion.confidence) >= 0.75
    ) {
      selected.add(suggestion.id);
    }
  }
  return selected;
}

function jsonInline(value: any): string {
  if (value === undefined) return "undefined";
  return typeof value === "string" ? value : JSON.stringify(value);
}

export default function SpecSuggestionsPanel({ runId, initialSuggestions, initialApplied }: Props) {
  const router = useRouter();
  const [mode, setMode] = useState("rule_based");
  const [suggestions, setSuggestions] = useState<SpecSuggestionsReport | null>(initialSuggestions);
  const [applied, setApplied] = useState<any | null>(initialApplied);
  const [selected, setSelected] = useState<Set<string>>(() => defaultSelected(initialSuggestions));
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [newRunId, setNewRunId] = useState("");

  const pendingSuggestions = useMemo(
    () => (suggestions?.suggestions ?? []).filter((suggestion) => suggestion.status === "pending"),
    [suggestions],
  );

  function toggle(id: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function generateSuggestions() {
    setBusy("generate");
    setError("");
    setNewRunId("");
    try {
      const response = await fetch(`${API_BASE}/api/runs/${runId}/suggest-spec-updates`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(typeof payload.detail === "string" ? payload.detail : "Spec suggestion generation failed.");
        return;
      }
      setSuggestions(payload);
      setSelected(defaultSelected(payload));
      router.refresh();
    } finally {
      setBusy("");
    }
  }

  async function applySelected() {
    setBusy("apply");
    setError("");
    setNewRunId("");
    try {
      const response = await fetch(`${API_BASE}/api/runs/${runId}/apply-spec-suggestions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          accepted_suggestion_ids: Array.from(selected),
          auto_review: true,
          review_mode: "rule_based",
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(typeof payload.detail === "string" ? payload.detail : "Applying spec suggestions failed.");
        return;
      }
      setApplied(payload.run?.applied_spec_suggestions ?? payload.application_report);
      setNewRunId(payload.new_run_id);
      router.refresh();
    } finally {
      setBusy("");
    }
  }

  return (
    <section className="panel stack">
      <div className="section-header">
        <h2>Spec Suggestions</h2>
        {suggestions ? <span className="indicator-pill">{suggestions.status}</span> : <span className="indicator-pill">missing</span>}
      </div>

      <div className="review-controls">
        <label>
          Mode
          <select value={mode} onChange={(event) => setMode(event.target.value)}>
            <option value="rule_based">Rule-based</option>
            <option value="llm">LLM placeholder</option>
          </select>
        </label>
        <button type="button" onClick={generateSuggestions} disabled={Boolean(busy)}>
          {busy === "generate" ? "Generating..." : suggestions ? "Regenerate Spec Suggestions" : "Generate Spec Suggestions"}
        </button>
        <button
          type="button"
          className="secondary-button"
          onClick={applySelected}
          disabled={Boolean(busy) || selected.size === 0}
        >
          {busy === "apply" ? "Applying..." : "Apply Selected Suggestions"}
        </button>
      </div>

      {!suggestions && <p>No spec suggestions yet.</p>}
      {error && <p className="status-failed">{error}</p>}
      {newRunId && (
        <p>
          Created suggested-spec run: <Link href={`/runs/${newRunId}`}>{newRunId}</Link>
        </p>
      )}

      {suggestions && (
        <div className="stack">
          <p>{suggestions.summary}</p>
          {suggestions.warnings && suggestions.warnings.length > 0 && (
            <ul>
              {suggestions.warnings.map((warning, index) => (
                <li key={`spec-warning-${index}`} className="severity-low">
                  {warning}
                </li>
              ))}
            </ul>
          )}
          {pendingSuggestions.length > 0 ? (
            <div className="stack compact">
              {pendingSuggestions.map((suggestion) => (
                <div key={suggestion.id} className="issue-row stack compact">
                  <div className="issue-head">
                    <label className="inline-control">
                      <input
                        type="checkbox"
                        checked={selected.has(suggestion.id)}
                        onChange={() => toggle(suggestion.id)}
                      />
                      <strong>{suggestion.id}</strong>
                    </label>
                    {suggestion.requires_user_confirmation && <span className="badge severity-medium">confirm</span>}
                    <span className="badge">{suggestion.operation}</span>
                  </div>
                  <div className="meta-line">
                    <span>{suggestion.target}</span>
                    <span>confidence: {Number(suggestion.confidence).toFixed(2)}</span>
                    {suggestion.source?.reference_id && <span>ref: {suggestion.source.reference_id}</span>}
                    {suggestion.source?.feature && <span>feature: {suggestion.source.feature}</span>}
                  </div>
                  <p>{suggestion.reason}</p>
                  <div className="suggestion-values">
                    <div>
                      <strong>Current</strong>
                      <pre>{jsonInline(suggestion.current_value)}</pre>
                    </div>
                    <div>
                      <strong>Suggested</strong>
                      <pre>{jsonInline(suggestion.suggested_value)}</pre>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p>No pending suggestions.</p>
          )}
          <details>
            <summary>spec_suggestions.json (raw)</summary>
            <pre>{JSON.stringify(suggestions, null, 2)}</pre>
          </details>
        </div>
      )}

      {applied && (
        <details>
          <summary>applied_spec_suggestions.json (raw)</summary>
          <pre>{JSON.stringify(applied, null, 2)}</pre>
        </details>
      )}
    </section>
  );
}
