"use client";

import Link from "next/link";
import dynamic from "next/dynamic";
import { KeyboardEvent, useMemo, useRef, useState } from "react";

const StlViewer = dynamic(() => import("../../components/StlViewer"), {
  ssr: false,
  loading: () => <div className="viewer-placeholder">3D viewer를 불러오는 중입니다...</div>,
});

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  run_id?: string | null;
  source_run_id?: string | null;
  comparison?: { summary?: string; path?: string } | null;
  assumptions?: string[];
  uncertainties?: string[];
  warnings?: string[];
  images?: { name: string; url: string }[];
  freeform_code?: string | null;
  selected_route?: string;
  decision_artifacts?: Record<string, unknown> | null;
};

type Run = {
  run_id: string;
  renders?: Record<string, string>;
  files?: Record<string, boolean>;
  parts?: { name: string; stl: string; step: string }[];
  validation_report?: { status?: string };
  review_report?: { status?: string };
  manufacturing_readiness_report?: { readiness_score?: number };
};

type EditableField = {
  path: string;
  label: string;
  type: string;
  current_value: unknown;
  min?: number;
  unit?: string;
};

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

function modelParts(run: Run | null) {
  if (!run) return [];
  if (run.parts?.length) {
    return run.parts.map((part) => ({
      name: part.name,
      url: `${API_BASE}/api/runs/${run.run_id}/files/${part.stl.split("/").pop()}`,
    }));
  }
  return [{ name: "model", url: `${API_BASE}/api/runs/${run.run_id}/files/model.stl` }];
}

export default function ChatPage() {
  const [sessionId] = useState(() => `session_${Date.now()}`);
  const [message, setMessage] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [activeRun, setActiveRun] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [schema, setSchema] = useState<EditableField[]>([]);
  const [editValues, setEditValues] = useState<Record<string, string>>({});
  const [dirtyFields, setDirtyFields] = useState<Set<string>>(new Set());
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const parts = useMemo(() => modelParts(activeRun), [activeRun]);
  const versions = useMemo(
    () => messages.filter((item) => item.run_id).map((item) => item.run_id as string),
    [messages],
  );
  const activeRunMessage = useMemo(
    () => messages.findLast((item) => item.run_id === activeRun?.run_id),
    [activeRun?.run_id, messages],
  );
  const activeRunFailed = activeRun?.validation_report?.status === "failed";

  async function loadRun(runId: string) {
    const response = await fetch(`${API_BASE}/api/runs/${runId}`);
    const run = await response.json();
    if (!response.ok) throw new Error(run.detail ?? "Run load failed.");
    setActiveRun(run);
    const schemaResponse = await fetch(`${API_BASE}/api/runs/${runId}/editable-spec-schema`);
    const schemaPayload = await schemaResponse.json();
    const fields = schemaPayload.fields ?? [];
    setSchema(fields);
    setEditValues(
      Object.fromEntries(
        fields.map((field: EditableField) => [
          field.path,
          Array.isArray(field.current_value)
            ? field.current_value.join(", ")
            : String(field.current_value ?? ""),
        ]),
      ),
    );
    setDirtyFields(new Set());
  }

  async function sendMessage() {
    if (!message.trim() || busy) return;
    setBusy(true);
    setStatus("CAD 응답을 생성하고 있습니다...");
    const localImages = files.map((file) => ({ name: file.name, url: URL.createObjectURL(file) }));
    setMessages((items) => [
      ...items,
      { id: `local_${Date.now()}`, role: "user", content: message, images: localImages },
    ]);
    try {
      const images = await Promise.all(
        files.map(async (file) => ({
          filename: file.name,
          content_type: file.type || "application/octet-stream",
          content_base64: await fileToBase64(file),
        })),
      );
      const response = await fetch(`${API_BASE}/api/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          message,
          images,
          active_run_id: activeRun?.run_id ?? null,
        }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail ?? "Chat request failed.");
      setMessages((items) => [...items, payload.message]);
      if (payload.run) {
        setActiveRun(payload.run);
        await loadRun(payload.run.run_id);
      }
      setMessage("");
      setFiles([]);
      setStatus("");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Chat request failed.");
    } finally {
      setBusy(false);
    }
  }

  function onComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void sendMessage();
    }
  }

  function parseEditValue(field: EditableField) {
    const raw = editValues[field.path] ?? "";
    if (field.type === "boolean") return raw === "true";
    if (field.type === "number") return Number(raw);
    if (field.type === "number_array") return raw.split(",").map((item) => Number(item.trim()));
    if (field.type === "array") return JSON.parse(raw);
    return raw;
  }

  async function applyQuickEdits() {
    if (!activeRun) return;
    setBusy(true);
    setStatus("Quick edit을 적용하고 있습니다...");
    try {
      const edits = schema
        .filter((field) => dirtyFields.has(field.path))
        .map((field) => ({ path: field.path, value: parseEditValue(field) }))
        .filter((edit) => {
          const current = schema.find((field) => field.path === edit.path)?.current_value;
          return JSON.stringify(edit.value) !== JSON.stringify(current);
        });
      if (!edits.length) throw new Error("변경된 값이 없습니다.");
      const response = await fetch(`${API_BASE}/api/runs/${activeRun.run_id}/apply-spec-edits`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          edits,
          note: "Applied from chat quick-edit sidebar.",
          auto_review: false,
          auto_readiness_check: false,
          auto_compare: true,
        }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail?.errors?.join("; ") ?? payload.detail ?? "Edit failed.");
      const assistant: ChatMessage = {
        id: `quick_${Date.now()}`,
        role: "assistant",
        content: `Quick edit으로 새 버전을 생성했습니다: ${payload.new_run_id}`,
        run_id: payload.new_run_id,
        source_run_id: payload.source_run_id,
      };
      setMessages((items) => [...items, assistant]);
      await loadRun(payload.new_run_id);
      setStatus("");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Edit failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="chat-page">
      <header className="topbar">
        <div>
          <h1>CAD Chat</h1>
          <div className="meta-line">Session {sessionId}</div>
        </div>
        <div className="version-status">
          <select
            aria-label="Version"
            value={activeRun?.run_id ?? ""}
            disabled={!versions.length}
            onChange={(event) => void loadRun(event.target.value)}
          >
            <option value="">Version</option>
            {versions.map((runId, index) => (
              <option key={`${runId}-${index}`} value={runId}>{index ? "↳ " : ""}{runId}</option>
            ))}
          </select>
          <span className="status-chip">valid {activeRun?.validation_report?.status === "success" ? "✓" : "–"}</span>
          <span className="status-chip">review {activeRun?.review_report?.status ?? "–"}</span>
          <span className="status-chip">ready {activeRun?.manufacturing_readiness_report?.readiness_score ?? "–"}</span>
        </div>
        <nav className="nav">
          <Link href="/">Dashboard</Link>
          <Link href="/new">Classic generator</Link>
        </nav>
      </header>
      <div className="chat-layout">
        <section className="preview-column">
          <div className="panel viewer-panel">
            <div className="section-header">
              <h2>3D Preview</h2>
              {activeRun && <span className="badge">{activeRun.run_id}</span>}
            </div>
            {busy && <div className="viewer-generating">CAD 생성 중입니다. 보통 약 30초가 걸립니다.</div>}
            {activeRunFailed ? (
              <div className="viewer-error">
                <strong>생성에 실패했습니다.</strong>
                <p>검증 리포트를 확인하거나 freeform 코드를 수정해 다시 시도하세요.</p>
                {activeRunMessage?.freeform_code && (
                  <details>
                    <summary>코드 보기</summary>
                    <pre>{activeRunMessage.freeform_code}</pre>
                  </details>
                )}
              </div>
            ) : activeRun ? (
              <StlViewer parts={parts} />
            ) : (
              <div className="viewer-placeholder">이미지와 설명을 입력해 시작하세요.</div>
            )}
            {activeRun && (
              <div className="viewer-downloads">
                <a className="button" href={`${API_BASE}/api/runs/${activeRun.run_id}/files/model.stl`}>⬇ STL</a>
                <a className="button secondary-button" href={`${API_BASE}/api/runs/${activeRun.run_id}/files/model.step`}>⬇ STEP</a>
              </div>
            )}
          </div>
          {activeRun && (
            <details className="panel quick-edit">
              <summary>Quick edit</summary>
              <div className="quick-edit-fields">
                {schema.map((field) => (
                  <label key={field.path}>
                    {field.label} {field.unit ? `(${field.unit})` : ""}
                    {field.type === "boolean" ? (
                      <select
                        value={editValues[field.path]}
                        onChange={(event) => {
                          setEditValues((values) => ({ ...values, [field.path]: event.target.value }));
                          setDirtyFields((items) => new Set(items).add(field.path));
                        }}
                      >
                        <option value="true">Enabled</option>
                        <option value="false">Disabled</option>
                      </select>
                    ) : (
                      <input
                        type="text"
                        value={editValues[field.path] ?? ""}
                        onChange={(event) => {
                          setEditValues((values) => ({ ...values, [field.path]: event.target.value }));
                          setDirtyFields((items) => new Set(items).add(field.path));
                        }}
                      />
                    )}
                  </label>
                ))}
              </div>
              <button disabled={busy} onClick={applyQuickEdits}>적용하여 새 버전 생성</button>
            </details>
          )}
        </section>
        <section className="panel chat-column">
          <div className="reference-tray">
            <strong>References</strong>
            <div>
              {files.map((file) => (
                <img key={`${file.name}-${file.lastModified}`} src={URL.createObjectURL(file)} alt={file.name} title={`${file.name} · current turn`} />
              ))}
              <label className="reference-add">
                + 추가
                <input
                  hidden
                  type="file"
                  accept=".png,.jpg,.jpeg,.webp"
                  multiple
                  onChange={(event) => setFiles(Array.from(event.target.files ?? []))}
                />
              </label>
            </div>
          </div>
          <div className="chat-messages">
            {!messages.length && <p className="empty-state">이미지와 치수를 입력해 새 CAD 설계를 시작하세요.</p>}
            {messages.map((item) => (
              <article key={item.id} className={`chat-bubble ${item.role}`}>
                <strong>{item.role === "user" ? "You" : "CAD assistant"}</strong>
                <p>{item.content}</p>
                {item.images?.map((image) => (
                  <img className="chat-upload-thumb" key={image.url} src={image.url} alt={image.name} />
                ))}
                {item.run_id && (
                  <div className="chat-run-card">
                    <div>
                      <strong>{item.run_id}</strong>
                      {item.source_run_id && <span className="meta-line">parent {item.source_run_id}</span>}
                      {item.selected_route && <span className="meta-line">route {item.selected_route}</span>}
                    </div>
                    <div className="sample-prompts">
                      <button className="secondary-button" onClick={() => loadRun(item.run_id!)}>이 버전 보기</button>
                      <a className="button secondary-button" href={`${API_BASE}/api/runs/${item.run_id}/files/model.stl`}>STL</a>
                      <a className="button secondary-button" href={`${API_BASE}/api/runs/${item.run_id}/files/model.step`}>STEP</a>
                    </div>
                    {item.comparison?.summary && <small>{item.comparison.summary}</small>}
                    {item.source_run_id && (
                      <Link href={`/compare?source=${item.source_run_id}&target=${item.run_id}`}>
                        diff: parent ↗
                      </Link>
                    )}
                    <img src={`${API_BASE}/api/runs/${item.run_id}/renders/iso.png`} alt={`${item.run_id} render`} />
                  </div>
                )}
                {item.selected_route && !item.run_id && <p className="meta-line">route: {item.selected_route}</p>}
                {!!(item.assumptions?.length || item.uncertainties?.length) && (
                  <div className="assumption-callout">
                    <strong>⚠ 확인 필요</strong>
                    {item.assumptions?.map((value) => <div key={value}>가정: {value}</div>)}
                    {item.uncertainties?.map((value) => <div key={value}>불확실: {value}</div>)}
                    {item.run_id && item.uncertainties?.length ? (
                      <Link href={`/runs/${item.run_id}#dimension-confirmation`}>치수 확정</Link>
                    ) : null}
                  </div>
                )}
                {item.decision_artifacts && (
                  <details className="code-expander">
                    <summary>decision artifact</summary>
                    <pre>{JSON.stringify(item.decision_artifacts, null, 2)}</pre>
                  </details>
                )}
                {item.freeform_code && item.warnings?.length ? (
                  <details className="code-expander">
                    <summary>코드 보기</summary>
                    <pre>{item.freeform_code}</pre>
                  </details>
                ) : null}
              </article>
            ))}
          </div>
          <div className="chat-composer">
            <textarea
              ref={composerRef}
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              onKeyDown={onComposerKeyDown}
              placeholder="예: ESP32 케이스를 80x50x25mm로 만들어줘"
            />
            <button disabled={busy || !message.trim()} onClick={sendMessage}>전송</button>
            {status && <div className="status-failed">{status}</div>}
          </div>
        </section>
      </div>
    </main>
  );
}
