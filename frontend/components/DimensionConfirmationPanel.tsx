"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

interface DimensionUncertainty {
  id?: string;
  target: string;
  label?: string;
  suggested_value?: number | number[] | null;
  unit?: string;
  source_reference?: string | null;
  reason?: string;
}

interface ConfirmedDimensions {
  status?: string;
  dimensions?: any[];
  warnings?: string[];
  errors?: string[];
}

interface RowState {
  target: string;
  label: string;
  valueText: string;
  unit: string;
  source_reference: string;
  reason: string;
}

interface Props {
  runId: string;
  uncertainties: DimensionUncertainty[];
  initialConfirmed: ConfirmedDimensions | null;
}

const ARRAY_TARGETS = new Set([
  "requirements.outer_size_mm",
  "requirements.base_size_mm",
  "requirements.vertical_size_mm",
  "requirements.board_size_mm",
  "requirements.cutouts[0].size_mm",
  "requirements.cutouts[0].offset_mm",
]);

function valueText(value: number | number[] | null | undefined): string {
  if (Array.isArray(value)) return value.join(", ");
  if (typeof value === "number") return String(value);
  return "";
}

function placeholderFor(target: string): string {
  if (target === "requirements.outer_size_mm") return "80, 50, 25";
  if (target === "requirements.corner_radius_mm") return "4";
  if (target === "requirements.cutouts[0].size_mm") return "12, 6";
  if (target === "requirements.base_size_mm" || target === "requirements.vertical_size_mm") return "50, 30, 4";
  return "2";
}

function parseValue(target: string, text: string): number | number[] {
  const trimmed = text.trim();
  if (!trimmed) throw new Error(`${target}: value is required.`);
  if (ARRAY_TARGETS.has(target) || trimmed.includes(",")) {
    const values = trimmed
      .split(",")
      .map((item) => Number(item.trim()))
      .filter((item) => !Number.isNaN(item));
    if (values.length === 0) throw new Error(`${target}: enter comma-separated numeric values.`);
    return values;
  }
  const value = Number(trimmed);
  if (Number.isNaN(value)) throw new Error(`${target}: enter a numeric value.`);
  return value;
}

export default function DimensionConfirmationPanel({ runId, uncertainties, initialConfirmed }: Props) {
  const router = useRouter();
  const initialRows = useMemo<RowState[]>(
    () =>
      uncertainties.map((item) => ({
        target: item.target,
        label: item.label ?? item.target,
        valueText: valueText(item.suggested_value),
        unit: item.unit ?? "mm",
        source_reference: item.source_reference ?? "",
        reason: item.reason ?? "Confirmed from reference.",
      })),
    [uncertainties],
  );
  const [rows, setRows] = useState<RowState[]>(initialRows);
  const [confirmed, setConfirmed] = useState<ConfirmedDimensions | null>(initialConfirmed);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [newRunId, setNewRunId] = useState("");

  function updateRow(index: number, patch: Partial<RowState>) {
    setRows((prev) => prev.map((row, idx) => (idx === index ? { ...row, ...patch } : row)));
  }

  function requestBody() {
    const dimensions = rows.map((row) => ({
      target: row.target,
      label: row.label,
      value: parseValue(row.target, row.valueText),
      unit: row.unit,
      source_reference: row.source_reference || null,
      reason: row.reason,
    }));
    return dimensions;
  }

  async function saveConfirmedDimensions() {
    setBusy("save");
    setError("");
    setNewRunId("");
    try {
      const response = await fetch(`${API_BASE}/api/runs/${runId}/confirm-dimensions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          dimensions: requestBody(),
          apply_to_current_design_spec: true,
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(typeof payload.detail === "string" ? payload.detail : "Dimension confirmation failed.");
        return;
      }
      setConfirmed(payload.confirmed_dimensions);
      router.refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Dimension confirmation failed.");
    } finally {
      setBusy("");
    }
  }

  async function createRunFromConfirmedDimensions() {
    setBusy("create");
    setError("");
    setNewRunId("");
    try {
      const response = await fetch(`${API_BASE}/api/runs/${runId}/create-run-from-confirmed-dimensions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          dimensions: requestBody(),
          auto_review: true,
          review_mode: "rule_based",
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(typeof payload.detail === "string" ? payload.detail : "Failed to create confirmed-dimension run.");
        return;
      }
      setConfirmed(payload.confirmed_dimensions);
      setNewRunId(payload.new_run_id);
      router.refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Failed to create confirmed-dimension run.");
    } finally {
      setBusy("");
    }
  }

  return (
    <section className="panel stack">
      <div className="section-header">
        <h2>Dimension Confirmation</h2>
        {confirmed ? (
          <span className="indicator-pill">confirmed</span>
        ) : (
          <span className="indicator-pill">{uncertainties.length > 0 ? "pending" : "not needed"}</span>
        )}
      </div>

      {uncertainties.length > 0 ? (
        <div className="stack">
          <p>
            Reference analysis found dimensions that need user confirmation before the values are used for
            manufacturing geometry.
          </p>
          <div className="dimension-grid">
            {rows.map((row, index) => (
              <div key={`${row.target}-${index}`} className="issue-row stack compact">
                <strong>{row.label || row.target}</strong>
                <div className="meta-line">
                  <span>{row.target}</span>
                  {row.source_reference && <span>source: {row.source_reference}</span>}
                </div>
                <div className="dimension-row">
                  <label>
                    Value
                    <input
                      type="text"
                      placeholder={placeholderFor(row.target)}
                      value={row.valueText}
                      onChange={(event) => updateRow(index, { valueText: event.target.value })}
                    />
                  </label>
                  <label>
                    Unit
                    <input type="text" value={row.unit} onChange={(event) => updateRow(index, { unit: event.target.value })} />
                  </label>
                </div>
                <label>
                  Reason
                  <input
                    type="text"
                    value={row.reason}
                    onChange={(event) => updateRow(index, { reason: event.target.value })}
                  />
                </label>
              </div>
            ))}
          </div>
          <div className="nav">
            <button type="button" onClick={saveConfirmedDimensions} disabled={Boolean(busy)}>
              {busy === "save" ? "Saving..." : "Save Confirmed Dimensions"}
            </button>
            <button type="button" className="secondary-button" onClick={createRunFromConfirmedDimensions} disabled={Boolean(busy)}>
              {busy === "create" ? "Creating..." : "Create New Run with Confirmed Dimensions"}
            </button>
          </div>
        </div>
      ) : (
        <p>No dimension uncertainties are present for this run.</p>
      )}

      {error && <p className="status-failed">{error}</p>}
      {newRunId && (
        <p>
          Created confirmed-dimension run: <Link href={`/runs/${newRunId}`}>{newRunId}</Link>
        </p>
      )}
      {confirmed && (
        <details>
          <summary>confirmed_dimensions.json (raw)</summary>
          <pre>{JSON.stringify(confirmed, null, 2)}</pre>
        </details>
      )}
    </section>
  );
}
