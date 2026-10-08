"use client";

import Link from "next/link";
import { FormEvent, PointerEvent, ReactNode, useCallback, useEffect, useRef, useState } from "react";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
type Collection = { id: string; name: string; document_count: number };
type DocumentItem = { document_id: string; filename: string; title: string | null; source_type: string; source_uri: string | null; status: string; error_message: string | null; collection_id: string | null; chunk_count: number };
type Source = { source_number: number; document_id: string; document_name: string; page: number | null; section: string | null; text: string; metadata: Record<string, unknown> };
type Message = { role: "user" | "assistant"; content: string; sources?: Source[] };
type Conversation = { id: string; title: string | null; collection_id: string | null };

function inlineMarkdown(text: string, sources: Source[] | undefined, onSource: (source: Source) => void): ReactNode[] {
  return text.split(/(\[SOURCE\s+\d+\]|\*\*.+?\*\*|`[^`]+`|\*[^*]+\*)/g).filter(Boolean).map((part, index) => {
    const citation = part.match(/^\[SOURCE\s+(\d+)\]$/i);
    if (citation) {
      const source = sources?.find(item => item.source_number === Number(citation[1]));
      return source ? <button className="inline-citation" key={index} onClick={() => onSource(source)}>{part}</button> : <span key={index}>{part}</span>;
    }
    if (part.startsWith("**")) return <strong key={index}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`")) return <code key={index}>{part.slice(1, -1)}</code>;
    if (part.startsWith("*")) return <em key={index}>{part.slice(1, -1)}</em>;
    return <span key={index}>{part}</span>;
  });
}

function MarkdownText({ content, sources, onSource }: { content: string; sources?: Source[]; onSource: (source: Source) => void }) {
  const lines = content.split("\n"); const blocks: ReactNode[] = []; let index = 0;
  while (index < lines.length) {
    if (!lines[index].trim()) { index++; continue; }
    if (lines[index].trim().startsWith("```")) {
      index++; const code: string[] = [];
      while (index < lines.length && !lines[index].trim().startsWith("```")) code.push(lines[index++]);
      index++; blocks.push(<pre className="code-block" key={`code-${index}`}><code>{code.join("\n")}</code></pre>); continue;
    }
    if (lines[index].trim().startsWith("|") && lines[index + 1]?.includes("---")) {
      const rows: string[][] = [];
      while (index < lines.length && lines[index].trim().startsWith("|")) {
        const row = lines[index++].split("|").slice(1, -1).map(cell => cell.trim());
        if (!row.every(cell => /^:?-{2,}:?$/.test(cell))) rows.push(row);
      }
      blocks.push(<div className="markdown-table-wrap" key={`table-${index}`}><table><thead><tr>{(rows[0] ?? []).map((cell, i) => <th key={i}>{inlineMarkdown(cell, sources, onSource)}</th>)}</tr></thead><tbody>{rows.slice(1).map((row, ri) => <tr key={ri}>{row.map((cell, ci) => <td key={ci}>{inlineMarkdown(cell, sources, onSource)}</td>)}</tr>)}</tbody></table></div>); continue;
    }
    const line = lines[index++]; const heading = line.match(/^(#{1,4})\s+(.+)$/);
    if (heading) blocks.push(<h4 className="markdown-heading" key={`heading-${index}`}>{inlineMarkdown(heading[2], sources, onSource)}</h4>);
    else blocks.push(<p className="markdown-paragraph" key={`paragraph-${index}`}>{inlineMarkdown(line, sources, onSource)}</p>);
  }
  return <div className="markdown-content">{blocks}</div>;
}

export default function Home() {
  const [collections, setCollections] = useState<Collection[]>([]);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [collectionId, setCollectionId] = useState("");
  const [conversationId, setConversationId] = useState("");
  const [activeDocument, setActiveDocument] = useState<DocumentItem | null>(null);
  const [documentText, setDocumentText] = useState<{ documentId: string; text: string } | null>(null);
  const [page, setPage] = useState(1);
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const [lastQuestion, setLastQuestion] = useState("");
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [backendReady, setBackendReady] = useState("Checking…");
  const [leftWidth, setLeftWidth] = useState(48);
  const workspaceRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const refresh = useCallback(async () => {
    try {
      const [collectionResponse, documentResponse, conversationResponse] = await Promise.all([
        fetch(`${API}/api/collections`), fetch(`${API}/api/documents`), fetch(`${API}/api/conversations`),
      ]);
      if (!collectionResponse.ok || !documentResponse.ok || !conversationResponse.ok) throw new Error("Research API is unavailable");
      setCollections(await collectionResponse.json());
      setDocuments(await documentResponse.json());
      setConversations(await conversationResponse.json());
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not load your research space"); }
  }, []);

  useEffect(() => {
    let current = true;
    async function loadWorkspace() {
      try {
        const [collectionResponse, documentResponse, conversationResponse] = await Promise.all([
          fetch(`${API}/api/collections`), fetch(`${API}/api/documents`), fetch(`${API}/api/conversations`),
        ]);
        if (!collectionResponse.ok || !documentResponse.ok || !conversationResponse.ok) throw new Error("Research API is unavailable");
        const [collectionData, documentData, conversationData] = await Promise.all([collectionResponse.json(), documentResponse.json(), conversationResponse.json()]);
        if (current) { setCollections(collectionData); setDocuments(documentData); setConversations(conversationData); }
      } catch (cause) { if (current) setError(cause instanceof Error ? cause.message : "Could not load your research space"); }
    }
    void loadWorkspace();
    return () => { current = false; };
  }, []);
  useEffect(() => {
    if (!activeDocument || activeDocument.source_type === "pdf") return;
    let current = true;
    void fetch(`${API}/api/documents/${activeDocument.document_id}/text`).then(response => response.ok ? response.text() : "")
      .then(value => { if (current) setDocumentText({ documentId: activeDocument.document_id, text: value }); }).catch(() => { if (current) setDocumentText({ documentId: activeDocument.document_id, text: "" }); });
    return () => { current = false; };
  }, [activeDocument]);

  async function createCollection() {
    const name = window.prompt("Name this collection");
    if (!name?.trim()) return;
    try {
      const response = await fetch(`${API}/api/collections`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }) });
      if (!response.ok) throw new Error("Collection could not be created");
      const created: Collection = await response.json();
      setCollectionId(created.id); await refresh();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Collection could not be created"); }
  }

  async function renameCollection(collection: Collection) {
    const name = window.prompt("Rename collection", collection.name);
    if (!name?.trim() || name.trim() === collection.name) return;
    try {
      const response = await fetch(`${API}/api/collections/${collection.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }) });
      if (!response.ok) throw new Error("Collection could not be renamed");
      await refresh();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Collection could not be renamed"); }
  }

  async function deleteCollection(collection: Collection) {
    if (!window.confirm(`Delete collection “${collection.name}”? Its documents will remain in All documents.`)) return;
    try {
      const response = await fetch(`${API}/api/collections/${collection.id}`, { method: "DELETE" });
      if (!response.ok) throw new Error("Collection could not be deleted");
      if (collectionId === collection.id) setCollectionId("");
      await refresh();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Collection could not be deleted"); }
  }

  async function reindexDocument(document: DocumentItem) {
    setStatus("Indexing document…"); setError("");
    try {
      const response = await fetch(`${API}/api/documents/${document.document_id}/reindex`, { method: "POST" });
      if (!response.ok) throw new Error("Document could not be reindexed");
      setStatus("Document indexed"); await refresh();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Document could not be reindexed"); setStatus(""); }
  }

  async function openSettings() {
    setSettingsOpen(true); setBackendReady("Checking…");
    try {
      const response = await fetch(`${API}/api/health/ready`);
      const result = await response.json();
      setBackendReady(response.ok ? "All configured services are ready" : `Not ready: ${Object.entries(result.components ?? {}).filter(([, value]) => value !== "ok").map(([name]) => name).join(", ")}`);
    } catch { setBackendReady("Backend is unreachable"); }
  }

  async function uploadDocument(file: File | undefined) {
    if (!file) return;
    setError(""); setStatus("Uploading…");
    const form = new FormData(); form.set("file", file);
    if (collectionId) form.set("collection_id", collectionId);
    try {
      const response = await fetch(`${API}/api/documents/upload`, { method: "POST", body: form });
      if (!response.ok) throw new Error((await response.json()).detail ?? "Upload failed");
      const uploaded = await response.json();
      setStatus(uploaded.status === "READY" ? "Document ready" : "Processing document…");
      await refresh();
      const detail = await fetch(`${API}/api/documents/${uploaded.document_id}`);
      if (detail.ok) setActiveDocument(await detail.json());
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Upload failed"); setStatus(""); }
  }

  async function ingestWebSource() {
    const url = window.prompt("Public web page URL");
    if (!url?.trim()) return;
    setStatus("Fetching web source…"); setError("");
    try {
      const response = await fetch(`${API}/api/documents/web`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, collection_id: collectionId || null }),
      });
      if (!response.ok) throw new Error((await response.json()).detail ?? "Web source could not be added");
      const created = await response.json(); await refresh();
      const detail = await fetch(`${API}/api/documents/${created.document_id}`);
      if (detail.ok) setActiveDocument(await detail.json());
      setStatus("Web source ready");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Web source could not be added"); setStatus(""); }
  }

  async function openConversation(item: Conversation) {
    try {
      const response = await fetch(`${API}/api/conversations/${item.id}`);
      if (!response.ok) throw new Error("Conversation could not be opened");
      const detail = await response.json();
      setConversationId(item.id); setCollectionId(item.collection_id ?? "");
      setMessages(detail.messages.map((message: { role: "user" | "assistant"; content: string; sources?: Source[] }) => ({ role: message.role, content: message.content, sources: message.sources })));
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Conversation could not be opened"); }
  }

  async function sendQuestion(promptValue: string, regenerate = false) {
    const prompt = promptValue.trim(); if (!prompt || busy) return;
    if (regenerate) setMessages(current => current.at(-1)?.role === "assistant" ? current.slice(0, -1) : current);
    else setMessages(current => [...current, { role: "user", content: prompt }]);
    setLastQuestion(prompt); setQuestion(""); setDraft(""); setError(""); setStatus("Searching evidence…"); setBusy(true);
    try {
      const response = await fetch(`${API}/api/qa/stream`, {
        method: "POST", headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
        body: JSON.stringify({ question: prompt, collection_id: collectionId || null, conversation_id: conversationId || null }),
      });
      if (!response.ok || !response.body) throw new Error("Could not start the answer stream");
      const reader = response.body.getReader(); const decoder = new TextDecoder(); let pending = ""; let answer = "";
      while (true) {
        const { value, done } = await reader.read(); if (done) break;
        pending += decoder.decode(value, { stream: true });
        const blocks = pending.split("\n\n"); pending = blocks.pop() ?? "";
        for (const block of blocks) {
          const event = block.match(/^event: (.+)$/m)?.[1] ?? "message";
          const dataLine = block.split("\n").find(line => line.startsWith("data: "));
          if (!dataLine) continue;
          const data = JSON.parse(dataLine.slice(6));
          if (event === "stage") setStatus(({ searching: "Searching evidence…", reranking: "Reranking sources…", generating: "Writing a cited answer…" } as Record<string, string>)[data.stage] ?? data.stage);
          else if (event === "message") { answer += data.text; setDraft(answer); }
          else if (event === "final") {
            setMessages(current => [...current, { role: "assistant", content: data.answer, sources: data.sources }]);
            setConversationId(data.conversation_id); setDraft(""); setStatus(""); await refresh();
          } else if (event === "error") throw new Error(data.detail);
        }
      }
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Answer failed"); setQuestion(prompt); setStatus(""); }
    finally { setBusy(false); setDraft(""); }
  }

  function ask(event: FormEvent<HTMLFormElement>) { event.preventDefault(); void sendQuestion(question); }

  async function removeDocument(item: DocumentItem) {
    if (!window.confirm(`Delete ${item.filename} and its indexed content?`)) return;
    try {
      const response = await fetch(`${API}/api/documents/${item.document_id}`, { method: "DELETE" });
      if (!response.ok) throw new Error("Document could not be deleted");
      if (activeDocument?.document_id === item.document_id) setActiveDocument(null);
      await refresh();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Document could not be deleted"); }
  }

  function resize(event: PointerEvent<HTMLButtonElement>) {
    const rect = workspaceRef.current?.getBoundingClientRect(); if (!rect) return;
    const percent = ((event.clientX - rect.left) / rect.width) * 100;
    setLeftWidth(Math.max(28, Math.min(72, percent)));
  }

  function openSource(source: Source) {
    const document = documents.find(item => item.document_id === source.document_id);
    if (document) setActiveDocument(document);
    if (source.page) setPage(source.page);
  }

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <Link className="brand" href="/"><span className="brand-mark">R</span><span>ResearchGPT</span></Link>
        <button className="new-button" onClick={() => { setConversationId(""); setMessages([]); setDraft(""); setStatus(""); }}>＋ <span>New research</span></button>
        <div className="side-section"><div className="side-heading">COLLECTIONS <button onClick={() => void createCollection()} aria-label="Create collection">＋</button></div>
          <button className={`side-link ${!collectionId ? "selected" : ""}`} onClick={() => setCollectionId("")}>All documents</button>
          {collections.map(collection => <div className="collection-nav-row" key={collection.id}><button className={`side-link ${collectionId === collection.id ? "selected" : ""}`} onClick={() => { setCollectionId(collection.id); setActiveDocument(null); }}>{collection.name}<small>{collection.document_count}</small></button><button className="collection-action" title="Rename collection" onClick={() => void renameCollection(collection)}>✎</button><button className="collection-action" title="Delete collection" onClick={() => void deleteCollection(collection)}>×</button></div>)}
        </div>
        <div className="side-section recent-list"><div className="side-heading">RECENT CONVERSATIONS</div>
          {conversations.map(item => <button className={`side-link conversation-link ${conversationId === item.id ? "selected" : ""}`} key={item.id} onClick={() => void openConversation(item)}>{item.title || "Untitled research"}</button>)}
        </div>
        <div className="sidebar-bottom"><span className="online-dot" /> Evidence-first research</div><button className="settings-trigger" onClick={() => void openSettings()}>⚙ <span>Settings</span></button>
      </aside>

      <section className="main-area">
        <header className="topbar"><div><span className="crumb-muted">Research</span><span className="crumb-slash">/</span><span>{collections.find(item => item.id === collectionId)?.name ?? "Workspace"}</span></div><div className="topbar-actions"><button className="upload-button" onClick={() => void ingestWebSource()}>↗ <span>Add web source</span></button><button className="upload-button" onClick={() => fileRef.current?.click()}>↑ <span>Add papers</span></button></div><input ref={fileRef} hidden multiple type="file" accept=".pdf,.md,.markdown,.txt" onChange={event => { const files = Array.from(event.currentTarget.files ?? []); void files.reduce((promise, file) => promise.then(() => uploadDocument(file)), Promise.resolve()); event.currentTarget.value = ""; }} /></header>
        {error && <div className="alert" role="alert">{error}<button onClick={() => setError("")} aria-label="Dismiss">×</button></div>}
        {status && <div className="status-strip"><span className="pulse" />{status}</div>}
        <div className="workspace" ref={workspaceRef}>
          <section className="document-pane" style={{ width: `${leftWidth}%` }}>
            <div className="pane-heading"><div><span className="pane-kicker">SOURCE LIBRARY</span><h2>{activeDocument?.title ?? "Research sources"}</h2></div><span className="count-pill">{documents.length} papers</span></div>
            {activeDocument ? <div className="viewer-wrap">
              <div className="viewer-toolbar"><button onClick={() => setPage(value => Math.max(1, value - 1))}>←</button><span>Page <input aria-label="PDF page number" value={page} type="number" min={1} onChange={event => setPage(Math.max(1, Number(event.target.value) || 1))} /></span><button onClick={() => setPage(value => value + 1)}>→</button><a href={`${API}/api/documents/${activeDocument.document_id}/file`} target="_blank" rel="noreferrer">Open ↗</a></div>
              {activeDocument.source_type === "pdf" ? <iframe className="pdf-frame" title={`PDF viewer: ${activeDocument.filename}`} src={`${API}/api/documents/${activeDocument.document_id}/file#page=${page}`} /> : <div className="source-preview text-source"><div className="file-glyph">TEXT</div><h3>{activeDocument.filename}</h3>{activeDocument.source_uri && <a href={activeDocument.source_uri} target="_blank" rel="noreferrer">Open original source ↗</a>}<pre>{documentText?.documentId === activeDocument.document_id ? documentText.text || "Source text is unavailable." : "Loading extracted source text…"}</pre></div>}
              <button className="text-button close-viewer" onClick={() => setActiveDocument(null)}>Back to library</button>
            </div> : <div className="library-content">
              <div className="upload-drop" onClick={() => fileRef.current?.click()} onDragOver={event => event.preventDefault()} onDrop={event => { event.preventDefault(); const files = Array.from(event.dataTransfer.files); void files.reduce((promise, file) => promise.then(() => uploadDocument(file)), Promise.resolve()); }}><div className="upload-glyph">↥</div><strong>Bring your papers into focus</strong><span>Drop PDFs, Markdown, or text files here</span><button>Choose files</button></div>
              <div className="library-title">IN THIS WORKSPACE <button onClick={() => void createCollection()}>＋ Collection</button></div>
              {documents.filter(item => !collectionId || item.collection_id === collectionId).map(item => <article className="document-row" key={item.document_id}><button className="file-icon" onClick={() => setActiveDocument(item)}>{item.source_type === "pdf" ? "PDF" : "DOC"}</button><button className="document-info" onClick={() => setActiveDocument(item)}><strong>{item.title || item.filename}</strong><span>{item.filename} · {item.chunk_count} passages</span></button>{item.status === "FAILED" ? <button className="doc-status failed" onClick={() => void reindexDocument(item)}>Retry</button> : <span className={`doc-status ${item.status.toLowerCase()}`}>{item.status}</span>}<button className="icon-button delete-doc" title="Delete document" onClick={() => void removeDocument(item)}>×</button></article>)}
              {!documents.length && <div className="empty-library"><span>01</span><p>Your first source will appear here with its processing status and indexed passages.</p></div>}
            </div>}
          </section>
          <button className="splitter" aria-label="Resize source and chat panels" onPointerDown={event => { event.currentTarget.setPointerCapture(event.pointerId); resize(event); }} onPointerMove={event => { if (event.buttons === 1) resize(event); }} onKeyDown={event => { if (event.key === "ArrowLeft") setLeftWidth(value => Math.max(28, value - 2)); if (event.key === "ArrowRight") setLeftWidth(value => Math.min(72, value + 2)); }} />
          <section className="chat-pane" style={{ width: `${100 - leftWidth}%` }}>
            <div className="chat-heading"><div><span className="pane-kicker">RESEARCH ASSISTANT</span><h2>Ask across your sources</h2></div><select value={collectionId} onChange={event => setCollectionId(event.target.value)} aria-label="Choose source collection"><option value="">All documents</option>{collections.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}</select></div>
            <div className="chat-scroll">
              {!messages.length && !draft && <div className="chat-empty"><div className="spark-mark">✳</div><h3>Start with a question</h3><p>Answers are grounded in your indexed sources. Every claim points back to its evidence.</p><div className="suggestion-list"><button onClick={() => setQuestion("Summarize the main findings in my sources.")}>Summarize the main findings <span>↗</span></button><button onClick={() => setQuestion("Compare the methods used across these papers.")}>Compare the methods <span>↗</span></button><button onClick={() => setQuestion("What limitations do the authors report?")}>Find reported limitations <span>↗</span></button></div></div>}
              {messages.map((message, index) => <article className={`message ${message.role}`} key={`${index}-${message.role}`}><div className="message-label">{message.role === "user" ? "YOU" : "RESEARCHGPT"}</div><div className="message-body"><MarkdownText content={message.content} sources={message.sources} onSource={openSource} /></div>{message.sources?.length ? <div className="source-list"><span className="sources-title">EVIDENCE</span>{message.sources.map(source => <button className="source-card" key={`${source.document_id}-${source.source_number}`} onClick={() => openSource(source)}><span className="source-number">[{source.source_number}]</span><span><strong>{source.document_name}</strong><small>{source.page ? `Page ${source.page}` : source.section || "Source passage"}{source.section ? ` · ${source.section}` : ""}</small><em>{source.text}</em></span><span className="source-arrow">↗</span></button>)}</div> : null}{message.role === "assistant" && index === messages.length - 1 && <div className="message-actions"><button onClick={() => void navigator.clipboard.writeText(message.content)}>Copy answer</button><button disabled={busy || !lastQuestion} onClick={() => void sendQuestion(lastQuestion, true)}>Regenerate</button></div>}</article>)}
              {draft && <article className="message assistant"><div className="message-label">RESEARCHGPT · VERIFIED LIVE</div><div className="message-body"><MarkdownText content={draft} onSource={openSource} /><span className="stream-cursor" /></div></article>}
            </div>
            <form className="composer" onSubmit={ask}><textarea value={question} onChange={event => setQuestion(event.target.value)} placeholder="Ask a question about your research…" rows={2} onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }} /><div className="composer-bottom"><span>Answers cite retrieved passages</span><button disabled={busy || !question.trim()} aria-label="Send question">{busy ? <span className="spinner" /> : "↑"}</button></div></form>
            <div className="chat-footnote">ResearchGPT can make mistakes. Check each cited passage.</div>
          </section>
        </div>
      </section>
      {settingsOpen && <div className="modal-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) setSettingsOpen(false); }}><section className="settings-modal" role="dialog" aria-modal="true" aria-labelledby="settings-title"><div className="modal-title"><div><span className="pane-kicker">WORKSPACE CONFIGURATION</span><h2 id="settings-title">Settings</h2></div><button onClick={() => setSettingsOpen(false)} aria-label="Close settings">×</button></div><div className="settings-row"><span>API endpoint</span><code>{API}</code></div><div className="settings-row"><span>Service readiness</span><strong>{backendReady}</strong></div><p>Credentials stay on the backend. To change models, storage, or service settings, update the server environment.</p></section></div>}
    </main>
  );
}
