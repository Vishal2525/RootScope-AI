import json
from datetime import datetime, timezone
import os
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys
from threading import BoundedSemaphore
from time import time
from uuid import UUID, uuid5

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile
from sqlalchemy import select, func, update
from sqlalchemy.orm import Session

from database import get_db
from db_models import EvidenceFile as File, User
from day6_api import scoped, read, ingest
from extract_upload import mask

router = APIRouter(prefix="/incidents/{incident_id}/files")
worker = BoundedSemaphore(1)
MB = 1024**2


def files(scope):
    return select(File).where(File.organization_id == scope.organization_id,
                              File.incident_id == scope.incident_id, File.status != "deleted")


def find(db, user, incident, key):
    row = db.scalar(files(scoped(db, user, incident)).where(File.id == key))
    if not row:
        raise HTTPException(404, "File unavailable")
    return row


def view(row):
    return dict(id=row.id, name=row.name, size=row.size, status=row.status,
                records=len(row.records))


def process(engine, org, key):
    with worker, Session(engine) as db:
        row = db.scalar(select(File).where(File.id == key, File.organization_id == org,
                                           File.status == "processing"))
        if not row:
            return
        name, raw = row.name, row.original
        db.rollback()
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "TESSDATA_PREFIX", "LANG"}}
        env["OPENBLAS_NUM_THREADS"] = "1"
        try:
            result = subprocess.run(
                [sys.executable, "-I", str(Path(__file__).with_name("extract_upload.py")), name],
                input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env=env, timeout=40, check=True)
            records = json.loads(result.stdout)
        except (subprocess.SubprocessError, ValueError, OSError):
            records = []
        db.execute(update(File).where(File.id == key, File.organization_id == org,
                                      File.status == "processing").values(
            status="ready" if records else "failed", records=records))
        db.commit()


@router.post("", status_code=202)
def upload(incident_id: str, files: list[UploadFile], tasks: BackgroundTasks,
           user=Depends(ingest), db=Depends(get_db)):
    scope = scoped(db, user, incident_id)
    if len(files) > 10 or sum(f.size or 0 for f in files) > 50 * MB:
        raise HTTPException(413, "Batch limit exceeded")
    db.execute(update(User).where(User.id == user.principal).values(role=User.role))
    now = int(time())
    count = db.scalar(select(func.count()).select_from(File).where(
        File.uploader == user.principal, File.uploaded >= now - now % 86400))
    storage = db.scalar(select(func.sum(File.size)).where(File.uploader == user.principal)) or 0
    result = []
    for part in files:
        name = part.filename or ""
        if not re.fullmatch(r"[\w][\w .()-]{0,149}\.(log|txt|jsonl?|csv|xml|ya?ml|pdf|xlsx|docx|gz|zip|png|jpe?g)",
                            name, re.I) or ".." in name:
            raise HTTPException(422, "Unsupported or unsafe filename")
        limit = int(os.getenv("MAX_FILE_MB", "20")) * MB
        raw = part.file.read(limit + 1)
        if not raw or len(raw) > limit:
            raise HTTPException(413, "Empty or oversized file")
        digest = sha256(raw).hexdigest()
        existing = db.scalar(select(File).where(File.organization_id == scope.organization_id,
            File.incident_id == scope.incident_id, File.digest == digest))
        if existing:
            result.append({**view(existing), "duplicate": True})
            continue
        count += 1
        storage += len(raw)
        if count > int(os.getenv("DAILY_UPLOADS", "20")) or storage > int(os.getenv("STORAGE_MB", "100")) * MB:
            raise HTTPException(429, "Upload quota exhausted")
        row = File(organization_id=scope.organization_id, incident_id=scope.incident_id,
                   uploader=user.principal, name=name, original=raw, uploaded=now, status="processing",
                   size=len(raw), records=[], digest=digest)
        db.add(row)
        db.flush()
        tasks.add_task(process, db.get_bind(), row.organization_id, row.id)
        result.append(view(row))
    db.commit()
    return result


@router.get("")
def listing(incident_id: str, user=Depends(read), db=Depends(get_db)):
    return [view(row) for row in db.scalars(files(scoped(db, user, incident_id)))]


@router.get("/{key}")
@router.get("/{key}/status")
def status(incident_id: str, key: UUID, user=Depends(read), db=Depends(get_db)):
    return view(find(db, user, incident_id, key))


@router.get("/{key}/preview")
def preview(incident_id: str, key: UUID, user=Depends(read), db=Depends(get_db)):
    return find(db, user, incident_id, key).records


@router.post("/{key}/retry")
def retry(incident_id: str, key: UUID, tasks: BackgroundTasks, user=Depends(ingest), db=Depends(get_db)):
    row = find(db, user, incident_id, key)
    claimed = db.execute(update(File).where(File.id == row.id, File.status == "failed")
                         .values(status="processing"))
    if not claimed.rowcount:
        raise HTTPException(409, "Only failed uploads can be retried")
    tasks.add_task(process, db.get_bind(), row.organization_id, key)
    db.commit()
    return view(row)


@router.delete("/{key}")
def remove(incident_id: str, key: UUID, user=Depends(ingest), db=Depends(get_db)):
    row = find(db, user, incident_id, key)
    if row.uploader != user.principal and user.role != "admin":
        raise HTTPException(403, "Only the uploader or administrator can delete")
    db.execute(update(File).where(File.id == row.id).values(
        original=b"", records=[], name="deleted", status="deleted", size=0, digest=None))
    db.commit()
    return {"deleted": True}


def event_fields(name, text):
    fields = dict(level="DOCUMENT", timestamp=None, trace_id=None, service=mask(name))
    if not name.lower().endswith((".log", ".txt", ".json", ".jsonl", ".csv", ".gz", ".zip")):
        return fields
    try:
        obj = json.loads(text) if text.startswith("{") else {}
    except ValueError:
        obj = {}
    if not isinstance(obj, dict):
        obj = {}
    level = str(obj.get("level") or obj.get("severity") or "").upper()
    if not level:
        match = re.search(r"(?<![a-zA-Z])(ERROR|WARN(?:ING)?|INFO|CRITICAL|FATAL)\b", text[:100])
        level = match[1] if match else ""
    if level in {"ERROR", "CRITICAL", "FATAL", "WARN", "WARNING", "INFO"}:
        fields["level"] = {"CRITICAL": "ERROR", "FATAL": "ERROR", "WARNING": "WARN"}.get(level, level)
    stamp = obj.get("timestamp") or text.split(maxsplit=1)[0]
    try:
        parsed = datetime.fromisoformat(str(stamp))
        if parsed.tzinfo:
            fields["timestamp"] = parsed.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        pass
    if obj.get("trace_id"):
        fields["trace_id"] = mask(str(obj["trace_id"]))[:255]
    if obj.get("service_name"):
        fields["service"] = mask(str(obj["service_name"]))[:100]
    return fields


def file_logs(db, scope):
    result = []
    for row in db.scalars(files(scope).where(File.status == "ready")):
        for i, (location, text) in enumerate(row.records):
            result.append(dict(id=str(uuid5(row.id, str(i))), incident_id=str(scope.incident_id),
                organization_id=str(scope.organization_id), **event_fields(row.name, text),
                message=f"[{mask(row.name)}, {location}] {text}"))
    return result
