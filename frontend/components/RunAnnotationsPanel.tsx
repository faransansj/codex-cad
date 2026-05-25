"use client";

import { useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

type Annotation = {
  display_name?: string;
  tags?: string[];
  notes?: string;
  favorite?: boolean;
  archived?: boolean;
  candidate_status?: string;
};

export default function RunAnnotationsPanel({
  runId,
  initialAnnotations,
}: {
  runId: string;
  initialAnnotations: Annotation;
}) {
  const [displayName, setDisplayName] = useState(initialAnnotations.display_name ?? "");
  const [tags, setTags] = useState((initialAnnotations.tags ?? []).join(", "));
  const [notes, setNotes] = useState(initialAnnotations.notes ?? "");
  const [favorite, setFavorite] = useState(Boolean(initialAnnotations.favorite));
  const [archived, setArchived] = useState(Boolean(initialAnnotations.archived));
  const [candidateStatus, setCandidateStatus] = useState(initialAnnotations.candidate_status ?? "none");
  const [status, setStatus] = useState("");

  async function save() {
    setStatus("Saving...");
    const response = await fetch(`${API_BASE}/api/runs/${runId}/annotations`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        display_name: displayName,
        tags: tags.split(",").map((tag) => tag.trim()).filter(Boolean),
        notes,
        favorite,
        archived,
        candidate_status: candidateStatus,
      }),
    });
    const payload = await response.json().catch(() => ({}));
    if (response.ok) {
      setDisplayName(payload.display_name ?? "");
      setTags((payload.tags ?? []).join(", "));
      setNotes(payload.notes ?? "");
      setFavorite(Boolean(payload.favorite));
      setArchived(Boolean(payload.archived));
      setCandidateStatus(payload.candidate_status ?? "none");
      setStatus("Saved annotations.");
    } else {
      setStatus(payload.detail ?? "Save failed.");
    }
  }

  return (
    <section className="panel stack">
      <h2>Annotations</h2>
      <div className="grid">
        <label>
          Display name
          <input value={displayName} maxLength={120} onChange={(event) => setDisplayName(event.target.value)} />
        </label>
        <label>
          Tags
          <input value={tags} placeholder="esp32, final, usb-c" onChange={(event) => setTags(event.target.value)} />
        </label>
        <label>
          Candidate status
          <select value={candidateStatus} onChange={(event) => setCandidateStatus(event.target.value)}>
            <option value="none">none</option>
            <option value="candidate">candidate</option>
            <option value="rejected">rejected</option>
            <option value="final">final</option>
          </select>
        </label>
      </div>
      <label>
        Notes
        <textarea value={notes} maxLength={5000} onChange={(event) => setNotes(event.target.value)} />
      </label>
      <div className="nav">
        <label className="inline-control">
          <input type="checkbox" checked={favorite} onChange={(event) => setFavorite(event.target.checked)} />
          Favorite
        </label>
        <label className="inline-control">
          <input type="checkbox" checked={archived} onChange={(event) => setArchived(event.target.checked)} />
          Archived
        </label>
        <button type="button" onClick={save}>Save Annotations</button>
        {status && <span className="meta-line">{status}</span>}
      </div>
    </section>
  );
}
