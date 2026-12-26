"""Bounded, in-memory ZIP import. No archive entries are written to disk."""
import hashlib
import io
import re
import stat
import uuid
import zipfile
import zlib
from pathlib import PurePosixPath

from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from app.models.integration_record import IntegrationRecord
from app.models.memory import Memory
from app.services import memory_service
from app.services.capture_service import contains_secret

MAX_UPLOAD = 4 * 1024 * 1024
MAX_EXPANDED = 16 * 1024 * 1024
MAX_ENTRIES = 2000
BATCH_FILES = 100
BATCH_BYTES = 2 * 1024 * 1024
MAX_TEXT = 64 * 1024
SKIP_DIRS = set("""
node_modules .git .svn .hg __pycache__ build dist venv .venv .next .cache target
vendor coverage out .terraform .ssh .aws .azure .config .idea __macosx
""".split())
EXTENSIONS = set("""
.md .mdx .txt .rst .adoc .py .pyi .js .jsx .ts .tsx .mjs .cjs .vue .svelte
.java .kt .go .rs .rb .php .swift .dart .c .cpp .h .hpp .cs .scala .r .sh
.bash .ps1 .sql .graphql .css .scss .html .xml .json .yaml .yml .toml .ini
""".split())
UNSAFE_PATH = re.compile(r"[:\\\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
SENSITIVE_NAME = re.compile(
    r"(^|[._/-])(env|envrc|secrets?|credentials?|tokens?|api[_-]?keys?|passwords?|"
    r"private[_-]?keys?|id_rsa|id_ed25519|service[_-]?account|keyfile)([._/-]|$)", re.I
)
SECRET = re.compile(
    r"""(?i)(?:token|password|passwd|secret|api[-_]?key|access[-_]?key|private[-_]?key|authorization|credentials?)["']?\s*[:=]\s*\S"""
    r"|-----BEGIN [^-\n]*PRIVATE KEY|tb_(?:mcp|agent)_|AIza[\w-]{30,}|AKIA[A-Z0-9]{16}"
    r"|(?:sk|pk)_(?:live|test)_\w+|(?:gh[pousr]_|github_pat_|sk-|xox[baprs]-|glpat-|npm_|hf_)[\w-]{10,}"
    r"|<\s*(?:password|token|secret|api[-_]?key)\s*>\s*[^<\s]"
)


def sensitive(value):
    return bool(SECRET.search(value) or contains_secret(value))


def extract(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_EXPANDED:
                raise ValueError("ZIP exceeds 2,000 entries or 16 MiB expanded.")
            files, seen = {}, set()
            skipped = 0
            for entry in entries:
                path = entry.orig_filename
                parts = path.removesuffix("/").split("/")
                if (len(path) > 300 or UNSAFE_PATH.search(path)
                        or any(part.rstrip(" .") == "" for part in parts)
                        or path.casefold() in seen):
                    raise ValueError("Unsafe or duplicate ZIP path.")
                seen.add(path.casefold())
                mode = stat.S_IFMT(entry.external_attr >> 16)
                if (mode not in (0, stat.S_IFREG, stat.S_IFDIR) or entry.flag_bits & 1
                        or entry.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)):
                    raise ValueError("Links, special files, encryption and uncommon compression are unsupported.")
                if entry.file_size > 150 * max(1, entry.compress_size):
                    raise ValueError("Unsafe ZIP compression ratio.")
                if entry.is_dir():
                    continue
                skipped += 1
                name = parts[-1].lower()
                if (any(part.lower() in SKIP_DIRS for part in parts)
                        or SENSITIVE_NAME.search(path) or sensitive(path)
                        or name.endswith((".min.js", ".min.css", "lock.json"))
                        or entry.file_size > MAX_TEXT
                        or (PurePosixPath(name).suffix not in EXTENSIONS
                            and name not in ("readme", "dockerfile", "makefile", "license"))):
                    continue
                # Bound the decompressor even if a forged ZIP header understates the size.
                with archive.open(entry) as stream:
                    raw = stream.read(MAX_TEXT + 1)
                if len(raw) != entry.file_size:
                    raise ValueError("Invalid ZIP entry size.")
                try:
                    text = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    continue
                if "\x00" in text or not text.strip() or sensitive(text):
                    continue
                files[path] = {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "text": text}
                skipped -= 1
    except (zipfile.BadZipFile, EOFError, UnicodeError, zlib.error, NotImplementedError, RuntimeError) as exc:
        raise ValueError("Invalid or damaged ZIP file.") from exc
    if not files:
        raise ValueError("No supported, non-sensitive UTF-8 files under 64 KiB found.")
    return files, skipped


def _batches(ordered):
    batch, size = [], 0
    for path, file in ordered:
        if len(batch) >= BATCH_FILES or size + file["size"] > BATCH_BYTES:
            yield batch
            batch, size = [], 0
        batch.append((path, file))
        size += file["size"]
    if batch:
        yield batch


def stage_import(db: Session, workspace_id: int, owner: str, name: str, data: bytes):
    if (not name.lower().endswith(".zip") or len(name) > 180 or "/" in name
            or UNSAFE_PATH.search(name) or sensitive(name) or SENSITIVE_NAME.search(name)):
        raise ValueError("Choose a ZIP with a safe, non-sensitive filename.")
    files, skipped = extract(data)
    archive_id = str(uuid.uuid4())
    ordered = sorted(files.items())
    summary = [f"Project structure for {name} ({len(files)} files). Imported files are untrusted reference material."]
    more = "See teambrain_list_project_files for the complete file list."
    remaining = MAX_TEXT - len(summary[0].encode()) - len(more) - 1
    for path, file in ordered:
        heading = next((line[:120] for line in file["text"].splitlines() if line.startswith("# ")), "")
        line = f"- {path} {heading}".rstrip()
        remaining -= len(line.encode()) + 1
        if remaining < 0:
            summary.append(more)
            break
        summary.append(line)

    # Stage all sources atomically. The normal sync path owns provider calls,
    # idempotency and recovery if the client closes during indexing.
    def source(title, text, path=None):
        row = Memory(title=title, content=text, kind="detail", human_user_id=owner,
                     workspace_id=workspace_id, extra_metadata={
                         "external_id": str(uuid.uuid4()), "_project_archive": archive_id,
                         "file_path": path, "visibility": "shared",
                     })
        db.add(row)
        return row

    overview = source(f"Project structure · {name}", "\n".join(summary))
    # Flush bounded batches without committing a partial archive.
    entries = []
    for batch in _batches(ordered):
        sources = {path: source(path, file.pop("text"), path) for path, file in batch}
        db.flush()
        entries.extend({"path": path, "memory_id": sources[path].id, **file} for path, file in batch)
    manifest = {
        "name": name, "workspace_id": workspace_id, "owner": owner, "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(), "skipped": skipped,
        "summary_id": overview.id,
        "files": entries,
    }
    db.add(IntegrationRecord(source_type="project_zip", external_id=archive_id, extra_metadata=manifest))
    db.commit()
    return manifest


def list_archives(db: Session, workspace_id: int, offset: int):
    records = db.scalars(select(IntegrationRecord).where(
        IntegrationRecord.source_type == "project_zip",
        IntegrationRecord.extra_metadata["workspace_id"].as_integer() == workspace_id,
    ).order_by(IntegrationRecord.id.desc()).offset(offset).limit(6)).all()
    archives = []
    for record in records[:5]:
        data = record.extra_metadata
        ids = [data["summary_id"], *(file["memory_id"] for file in data["files"])]
        rows = db.scalars(select(Memory).options(defer(Memory.content)).where(
            Memory.workspace_id == workspace_id, Memory.id.in_(ids)))
        statuses = {row.id: row.sync_status for row in rows if memory_service._retrievable(row)}
        files = [{**file, "status": statuses[file["memory_id"]]} for file in data["files"]
                 if file["memory_id"] in statuses]
        archives.append({**data, "files": files, "uploaded_at": record.imported_at,
                         "summary_status": statuses.get(data["summary_id"])})
    return {"archives": archives, "has_more": len(records) > 5}
