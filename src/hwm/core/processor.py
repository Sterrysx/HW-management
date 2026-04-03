"""Processor for generating summaries and snapshot updates from raw logs."""

import json
import os
from pathlib import Path

from hwm.config import PROCESSED_DIR, CHECK_TYPES
from hwm.core.pipeline import (
    load_previous, 
    _write_single_row, 
    load_all_entries, 
    timestamp_sort_key, 
    utcnow_iso,
    normalize_timestamp,
    _period_key
)

def _atomic_json_write(path, data):
    """Write JSON to *path* atomically via tmp-then-rename."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
        f.write("\n")
    os.replace(str(tmp), str(path))

def _count_alerts(days):
    critical = warn = 0
    for ct in CHECK_TYPES:
        for entry in load_all_entries(ct, since_days=days):
            for a in entry.get("alerts", []):
                if a.get("level") == "CRITICAL":
                    critical += 1
                elif a.get("level") == "WARN":
                    warn += 1
    return {"critical": critical, "warn": warn}

def process():
    latest = {ct: load_previous(ct) for ct in CHECK_TYPES}
    latest = {k: v for k, v in latest.items() if v}
    snapshot = None
    if latest:
        newest = max(latest.values(), key=lambda e: timestamp_sort_key(e.get("timestamp")))
        snapshot = {
            "generated_at": utcnow_iso(),
            "source_check": newest["check_type"],
            "source_timestamp": normalize_timestamp(newest.get("timestamp")) or newest.get("timestamp"),
        }
        for key in ("gpu", "cpu", "ram", "storage", "ssd", "system", "gpu_burn", "alerts", "trends"):
            if key in newest:
                snapshot[key] = newest[key]
        _atomic_json_write(PROCESSED_DIR / "latest_snapshot.json", snapshot)

    summary = {
        "generated_at": utcnow_iso(),
        "latest": {ct: latest.get(ct) for ct in CHECK_TYPES},
        "alerts_7d": _count_alerts(7),
        "alerts_30d": _count_alerts(30),
    }
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    _atomic_json_write(PROCESSED_DIR / "health_summary.json", summary)

    for ct, entry in latest.items():
        row = {
            "timestamp": entry.get("timestamp"),
            "check_type": ct,
            "alert_counts": {
                "critical": sum(1 for a in entry.get("alerts", []) if a.get("level") == "CRITICAL"),
                "warn": sum(1 for a in entry.get("alerts", []) if a.get("level") == "WARN"),
            },
        }
        save_processed(ct, row)

    return snapshot, summary

def save_processed(check_type, data):
    """Internal helper to write the latest processed summaries as standard .json files."""
    ts = normalize_timestamp(data.get("timestamp")) or utcnow_iso()
    key = _period_key(check_type, ts)
    path = PROCESSED_DIR / check_type / f"{key}.json"
    _atomic_json_write(path, data)
    return path
