import { useEffect, useRef, useState } from "react";
import { CheckCircle, FileArchive, FileText, Upload, X } from "lucide-react";
import { getMemory, listProjectFiles, retryMemorySync, uploadProjectZip } from "../services/api";
import "./project-files.css";

const size = bytes => bytes < 1024 ? `${bytes} B` : `${(bytes / 1024).toFixed(1)} KiB`;

// Keep provider waits in separate, bounded requests. The backend's stale-sync
// worker can pick up any pending records if the browser closes.
async function indexSources(ids, progress) {
  let done = 0, failed = 0;
  async function run() {
    while (ids.length) {
      try {
        const result = await retryMemorySync(ids.shift());
        if (result.sync_status !== "synced") failed++;
      } catch { failed++; }
      progress(++done);
    }
  }
  await Promise.all([run(), run()]);
  return failed;
}

export function UploadZip({ project, onImported, viewFiles }) {
  const [open, setOpen] = useState(false);
  const viewer = project.user_role === "viewer";
  return <>
    <button className="secondary" disabled={viewer} title={viewer ? "Requires project contributor access" : undefined}
      onClick={() => setOpen(true)}><Upload size={16}/> Upload ZIP</button>
    {open && <ImportDialog project={project} close={() => setOpen(false)} onImported={onImported} viewFiles={viewFiles}/>}
  </>;
}

function ImportDialog({ project, close, onImported, viewFiles }) {
  const dialog = useRef(null), picker = useRef(null), upload = useRef(null);
  const [drag, setDrag] = useState(false);
  const [file, setFile] = useState(null);
  const [percent, setPercent] = useState(null);
  const [manifest, setManifest] = useState(null);
  const [done, setDone] = useState(0);
  const [failed, setFailed] = useState(null);
  const [error, setError] = useState("");
  const busy = percent !== null;
  useEffect(() => {
    const node = dialog.current;
    node.showModal();
    return () => { node.close(); upload.current?.abort(); };
  }, []);
  function choose(files) {
    if (busy || !files.length) return;
    const candidate = files[0];
    const message = files.length !== 1 || !/\.zip$/i.test(candidate.name) ? "Choose one ZIP file."
      : !candidate.size || candidate.size > 4194304 ? "Choose a non-empty ZIP up to 4 MiB." : "";
    setError(message);
    setFile(message ? null : candidate);
  }
  async function start() {
    if (!file || busy) return;
    setError("");
    setPercent(0);
    upload.current = new AbortController();
    try {
      const result = await uploadProjectZip(project.workspace_id, file, setPercent, upload.current.signal);
      setManifest(result);
      onImported();
      const ids = [result.summary_id, ...result.files.map(f => f.memory_id)];
      setFailed(await indexSources(ids, setDone));
      onImported();
    } catch (e) {
      setError(e.message);
      setPercent(null);
    }
  }
  return <dialog ref={dialog} className="modal zip-modal" aria-labelledby="zip-heading" onCancel={close}>
    <div className="modal-header">
      <h2 id="zip-heading">Upload ZIP</h2>
      <button className="modal-close" aria-label="Close" onClick={close}><X size={18}/></button>
    </div>
    <p>Import into <strong>{project.name}</strong></p>
    <div className={`zip-drop ${drag ? "drag" : ""}`}
      onDragOver={e => { e.preventDefault(); if (!busy) setDrag(true); }}
      onDragLeave={() => setDrag(false)}
      onDrop={e => { e.preventDefault(); setDrag(false); choose(e.dataTransfer.files); }}>
      <FileArchive size={32}/>
      {file ? <><strong>{file.name}</strong><span>{size(file.size)}</span></> : <strong>Drop a ZIP archive here</strong>}
      {!busy && <>
        <input hidden type="file" ref={picker} accept=".zip,application/zip"
          onChange={e => { choose(e.target.files); e.target.value = ""; }}/>
        <button className="secondary" onClick={() => picker.current.click()}>Browse ZIP file</button>
        <small>4 MiB ZIP · 2,000 entries · 16 MiB expanded · 64 KiB per text file</small>
      </>}
    </div>
    {!busy && <p>Remove secrets before importing. Supported code and documentation will be shared with project members and assigned agents.</p>}
    <div role="status">
      {busy && !manifest && <>
        <progress value={percent} max="100" aria-label="ZIP upload"/>
        {percent < 100 ? `Uploading ${percent}%` : "Validating and extracting files…"}
      </>}
      {manifest && failed === null && <>
        <progress value={done} max={manifest.files.length + 1} aria-label="Geniffy indexing"/>
        Indexing files and project summary in Geniffy · {done} of {manifest.files.length + 1}
        <p>You can close this window while indexing continues.</p>
      </>}
      {failed !== null && <>
        {failed === 0 ? <strong><CheckCircle size={16}/> Indexed in Geniffy</strong> :
          <strong>{failed} sources still need indexing. Retry in Project Files.</strong>}
        <p>{manifest.files.length} files imported · {manifest.skipped} skipped</p>
      </>}
    </div>
    {error && <p role="alert">{error}</p>}
    <div className="modal-actions">
      <button className="secondary" onClick={close}>{manifest || percent === 100 ? "Close" : "Cancel"}</button>
      {manifest ? <button className="primary" onClick={() => { close(); viewFiles(); }}>View Project Files</button>
        : <button className="primary" disabled={!file || busy} onClick={start}>Import</button>}
    </div>
  </dialog>;
}

function FilePreview({ file }) {
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  async function toggle() {
    if (preview) return setPreview(null);
    setLoading(true);
    setError("");
    try {
      const result = await getMemory(file.memory_id);
      if (result.content_source !== "geniffy") throw Error("Geniffy content is unavailable. Try again shortly.");
      setPreview(result.content);
    } catch (e) { setError(e.message); }
    finally { setLoading(false); }
  }
  return <div className="zip-file">
    <button disabled={loading || file.status !== "synced"} aria-expanded={!!preview} onClick={toggle}>
      <FileText size={16}/><span>{file.path}</span>
      <small>{size(file.size)} · {loading ? "Loading…" : file.status === "synced" ? (preview ? "Hide" : "View") : file.status}</small>
    </button>
    {error && <p role="alert">{error}</p>}
    {preview && <pre>{preview}</pre>}
  </div>;
}

export default function ProjectFiles({ project, user }) {
  const [page, setPage] = useState(null);
  const [offset, setOffset] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [retrying, setRetrying] = useState(false);
  const [retryMessage, setRetryMessage] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let stopped = false, timer;
    async function load() {
      try {
        const data = await listProjectFiles(project.workspace_id, offset);
        if (stopped) return;
        setPage(data);
        setError("");
        if (data.archives.some(a => a.summary_status === "pending" || a.files.some(f => f.status === "pending")))
          timer = setTimeout(load, 5000);
      } catch (e) {
        if (!stopped) { setPage(null); setError(e.message); }
      }
    }
    load();
    return () => { stopped = true; clearTimeout(timer); };
  }, [project.workspace_id, offset, refresh]);
  async function retry(ids) {
    setRetrying(true);
    const failed = await indexSources(ids, n => setRetryMessage(`Checked ${n} sources…`));
    setRetryMessage(failed ? "Some files are still waiting for Geniffy. Try again later." : "Indexing complete.");
    setRetrying(false);
    setRefresh(n => n + 1);
  }
  return <section className="zip-files">
    <div className="section-header">
      <h3>Project Files</h3>
      <button className="secondary" onClick={() => setRefresh(n => n + 1)}>Reload files</button>
    </div>
    {retryMessage && <p role="status">{retryMessage}</p>}
    {error ? <p role="alert">{error}</p> : !page ? <p>Loading files…</p> :
      !page.archives.length && <p>No imports yet. Use Upload ZIP in the project header to add code and documentation.</p>}
    {page?.archives.map(archive => {
      const waiting = archive.files.filter(f => f.status !== "synced").map(f => f.memory_id);
      if (archive.summary_status && archive.summary_status !== "synced") waiting.push(archive.summary_id);
      return <article key={archive.summary_id}>
        <strong><FileArchive size={17}/> {archive.name}</strong>
        <p>{new Date(archive.uploaded_at).toLocaleString()} · {size(archive.size)} · {archive.files.length} files · {archive.skipped} skipped</p>
        {!!waiting.length && <p>{waiting.length} sources awaiting indexing.{" "}
          {archive.owner === user?.user_id && <button className="secondary" disabled={retrying} onClick={() => retry(waiting)}>
            {retrying ? "Indexing…" : "Retry indexing"}
          </button>}
        </p>}
        {archive.files.map(file => <FilePreview key={file.memory_id} file={file}/>)}
      </article>;
    })}
    {offset > 0 && <button className="secondary" onClick={() => setOffset(offset - 5)}>Newer imports</button>}
    {page?.has_more && <button className="secondary" onClick={() => setOffset(offset + 5)}>Older imports</button>}
  </section>;
}
