"""Pipeline for writing raw logs and managing retention."""

import fcntl
import json
import os
from datetime import datetime, timedelta, timezone

from hwm.config import RAW_DIR, CHECK_TYPES, RETENTION_DAYS
from hwm.core.exceptions import LockAcquisitionError

LOCK_FILE_PATH = RAW_DIR / ".hwm.lock"

def utcnow_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def parse_timestamp(value):
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)

def normalize_timestamp(value):
    dt = parse_timestamp(value)
    return dt.isoformat(timespec="seconds") if dt else None

def timestamp_sort_key(value):
    dt = parse_timestamp(value)
    return dt if dt else datetime.min.replace(tzinfo=timezone.utc)

def acquire_lock(non_blocking=True):
    """Acquire a file lock to prevent concurrent execution."""
    LOCK_FILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd = open(LOCK_FILE_PATH, "w")
    try:
        flags = fcntl.LOCK_EX
        if non_blocking:
            flags |= fcntl.LOCK_NB
        fcntl.flock(fd, flags)
        return fd
    except BlockingIOError:
        fd.close()
        raise LockAcquisitionError("Another HWM check is currently running. Skipping execution.")

def release_lock(fd):
    """Release the active file lock."""
    if fd:
        fcntl.flock(fd, fcntl.LOCK_UN)
        fd.close()

def _period_key(check_type, ts):
    dt = parse_timestamp(ts) or datetime.now(timezone.utc)
    if check_type == "daily":
        return dt.strftime("%Y-%m-%d")
    if check_type == "weekly":
        iso = dt.isocalendar()
        return f"{iso.year}-W{iso.week:02d}"
    return dt.strftime("%Y")

def _write_annual_row(base_dir, check_type, data):
    ts = normalize_timestamp(data.get("timestamp")) or utcnow_iso()
    data = dict(data)
    data["timestamp"] = ts
    period = _period_key(check_type, ts)
    year = (parse_timestamp(ts) or datetime.now(timezone.utc)).strftime("%Y")
    type_dir = base_dir / check_type
    type_dir.mkdir(parents=True, exist_ok=True)
    file_path = type_dir / f"{year}.jsonl"

    entries = []
    if file_path.exists():
        for line in file_path.read_text(encoding="utf-8").strip().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
                if _period_key(check_type, entry.get("timestamp", "")) != period:
                    entries.append(entry)
            except json.JSONDecodeError:
                continue

    entries.append(data)
    with open(file_path, "w", encoding="utf-8") as f:
        for entry in entries:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return file_path

def save_raw(check_type, data):
    return _write_annual_row(RAW_DIR, check_type, data)

def load_all_entries(check_type, since_days=None):
    type_dir = RAW_DIR / check_type
    if not type_dir.exists():
        return []
    cutoff = None
    if since_days is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=since_days)
    out = []
    for f in sorted(type_dir.glob("*.jsonl")):
        for line in f.read_text().strip().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            ts = parse_timestamp(entry.get("timestamp"))
            if cutoff and ts and ts < cutoff:
                continue
            n = normalize_timestamp(entry.get("timestamp"))
            if n:
                entry["timestamp"] = n
            out.append(entry)
    return out

def load_previous(check_type):
    entries = load_all_entries(check_type)
    if not entries:
        return None
    return max(entries, key=lambda e: timestamp_sort_key(e.get("timestamp")))

def prune_old_logs():
    """Delete annual log files where the entire year falls outside the retention window."""
    now = datetime.now(timezone.utc)
    deleted = 0
    for ct, max_days in RETENTION_DAYS.items():
        type_dir = RAW_DIR / ct
        if not type_dir.exists():
            continue
        cutoff = now - timedelta(days=max_days)
        for f in sorted(type_dir.glob("*.jsonl")):
            try:
                year = int(f.stem)
                year_end = datetime(year, 12, 31, tzinfo=timezone.utc)
                if year_end < cutoff:
                    f.unlink()
                    deleted += 1
            except ValueError:
                continue
    return deleted
