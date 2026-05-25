"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export default function ProjectsPage() {
  return (
    <Suspense fallback={<main><p>Loading projects...</p></main>}>
      <ProjectsClient />
    </Suspense>
  );
}

function ProjectsClient() {
  const searchParams = useSearchParams();
  const [projects, setProjects] = useState<any[]>([]);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [tags, setTags] = useState("");
  const [runIds, setRunIds] = useState(searchParams.get("run_id") ?? "");
  const [status, setStatus] = useState("");

  async function loadProjects() {
    const response = await fetch(`${API_BASE}/api/projects`);
    setProjects(response.ok ? await response.json() : []);
  }

  useEffect(() => {
    loadProjects();
  }, []);

  async function createProject() {
    setStatus("Creating project...");
    const response = await fetch(`${API_BASE}/api/projects`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name,
        description,
        run_ids: runIds.split(",").map((item) => item.trim()).filter(Boolean),
        tags: tags.split(",").map((item) => item.trim()).filter(Boolean),
      }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      setStatus(typeof payload.detail === "string" ? payload.detail : "Project creation failed.");
      return;
    }
    setName("");
    setDescription("");
    setTags("");
    setRunIds("");
    setStatus(`Created ${payload.project_id}`);
    loadProjects();
  }

  return (
    <main className="stack">
      <div className="topbar">
        <h1>Projects</h1>
        <nav className="nav">
          <Link href="/">Dashboard</Link>
          <Link href="/new">New Model</Link>
          <Link href="/compare">Compare</Link>
          <Link href="/doctor">Doctor</Link>
        </nav>
      </div>

      <section className="panel stack">
        <h2>Create Project</h2>
        <div className="grid">
          <label>Name<input value={name} onChange={(event) => setName(event.target.value)} /></label>
          <label>Tags<input value={tags} placeholder="enclosure, esp32" onChange={(event) => setTags(event.target.value)} /></label>
        </div>
        <label>Description<textarea value={description} onChange={(event) => setDescription(event.target.value)} /></label>
        <label>Run IDs<input value={runIds} placeholder="run_017, run_020" onChange={(event) => setRunIds(event.target.value)} /></label>
        <button type="button" onClick={createProject} disabled={!name.trim()}>Create Project</button>
        {status && <p>{status}</p>}
      </section>

      <section className="stack">
        <h2>Project List</h2>
        {projects.length === 0 ? <div className="panel">No projects yet.</div> : projects.map((project) => (
          <div key={project.project_id} className="run-card">
            <div className="thumb"><span>{project.run_count} runs</span></div>
            <div className="stack compact">
              <div className="run-card-header">
                <Link href={`/projects/${project.project_id}`}><strong>{project.name}</strong></Link>
                <span className="indicator-pill">{project.project_id}</span>
                {project.selected_run_id && <span className="indicator-pill">selected · {project.selected_run_id}</span>}
                {project.selected_run_id && (
                  <span className="indicator-pill">
                    readiness · {project.selected_run_readiness_status ?? "missing"}
                    {project.selected_run_readiness_score !== null && project.selected_run_readiness_score !== undefined
                      ? ` · ${project.selected_run_readiness_score}`
                      : ""}
                  </span>
                )}
              </div>
              <p>{project.description}</p>
              <div className="meta-line">
                {(project.tags ?? []).map((tag: string) => <span key={tag}>{tag}</span>)}
              </div>
            </div>
          </div>
        ))}
      </section>
    </main>
  );
}
