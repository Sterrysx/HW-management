"""Processor for generating summaries and snapshot updates from raw logs."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from hwm.config import PROCESSED_DIR, CHECK_TYPES
from hwm.core.pipeline import (
    load_previous,
    load_all_entries,
    timestamp_sort_key,
    utcnow_iso,
    normalize_timestamp,
    parse_timestamp,
    _period_key,
)


def _atomic_json_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
        f.write("\n")
    os.replace(str(tmp), str(path))


def _extract_processed_row(entry: dict) -> dict:
    """Classify and extract all key metrics from a raw log entry."""
    ct = entry.get("check_type", "unknown")
    alerts = entry.get("alerts", [])
    crits = [a for a in alerts if a.get("level") == "CRITICAL"]
    warns = [a for a in alerts if a.get("level") == "WARN"]
    status = "critical" if crits else ("warn" if warns else "clear")

    cpu_raw = entry.get("cpu", {})
    total_mib = cpu_raw.get("total_mib")  # not used but safe
    cpu = {
        "tctl_c":        cpu_raw.get("tctl_c"),
        "vrm_c":         cpu_raw.get("vrm_c"),
        "ccd_temps_c":   cpu_raw.get("ccd_temps_c", []),
        "ddr5_temps_c":  cpu_raw.get("ddr5_temps_c", []),
        "freq_max_mhz":  cpu_raw.get("cpu_freq_max_mhz"),
        "freq_min_mhz":  cpu_raw.get("cpu_freq_min_mhz"),
        "load_1m":       cpu_raw.get("load_1m"),
        "load_5m":       cpu_raw.get("load_5m"),
        "load_15m":      cpu_raw.get("load_15m"),
    }

    gpus = []
    for gpu in entry.get("gpu", []):
        gpus.append({
            "index":                  gpu.get("index"),
            "name":                   gpu.get("name"),
            "temp_c":                 gpu.get("temp_c"),
            "power_w":                gpu.get("power_w"),
            "power_limit_w":          gpu.get("power_limit_w"),
            "fan_pct":                gpu.get("fan_pct"),
            "util_gpu_pct":           gpu.get("util_gpu_pct"),
            "vram_used_mib":          gpu.get("vram_used_mib"),
            "vram_total_mib":         gpu.get("vram_total_mib"),
            "clock_graphics_mhz":     gpu.get("clock_graphics_mhz"),
            "clock_memory_mhz":       gpu.get("clock_memory_mhz"),
            "clock_graphics_max_mhz": gpu.get("clock_graphics_max_mhz"),
            "clock_memory_max_mhz":   gpu.get("clock_memory_max_mhz"),
            "pcie_link_width_current":gpu.get("pcie_link_width_current"),
            "pcie_link_width_max":    gpu.get("pcie_link_width_max"),
            "throttle_reasons":       gpu.get("throttle_reasons", []),
            "psu":                    gpu.get("psu"),
            "display_attached":       gpu.get("display_attached"),
        })

    ram_raw = entry.get("ram", {})
    total = ram_raw.get("total_mib") or 1
    used = ram_raw.get("used_mib") or 0
    ram = {
        "used_mib":     used,
        "total_mib":    ram_raw.get("total_mib"),
        "used_pct":     round(used / total * 100, 1),
        "swap_used_mib":ram_raw.get("swap_used_mib"),
    }

    sys_raw = entry.get("system", {})
    system = {
        "gpu_count":      sys_raw.get("gpu_count"),
        "uptime_s":       sys_raw.get("uptime_s"),
        "kernel_version": sys_raw.get("kernel_version"),
        "total_boots":    sys_raw.get("total_boots"),
    }
    for key in ("xid_errors", "oom_kills", "disk_errors", "thermal_events", "pcie_aer_errors"):
        val = sys_raw.get(key)
        if val:
            system[key] = val

    row = {
        "timestamp":    normalize_timestamp(entry.get("timestamp")) or entry.get("timestamp"),
        "check_type":   ct,
        "hostname":     entry.get("hostname"),
        "status":       status,
        "cpu":          cpu,
        "gpu":          gpus,
        "ram":          ram,
        "system":       system,
        "alerts":       alerts,
        "alert_counts": {"critical": len(crits), "warn": len(warns)},
    }

    if "storage" in entry:
        row["storage"] = entry["storage"]
    if "ssd" in entry:
        row["ssd"] = entry["ssd"]

    for key in ("quick_sanity", "gpu_burn", "cpu_stress", "ram_stress"):
        if key in entry:
            row[key] = entry[key]

    if "trends" in entry:
        row["trends"] = entry["trends"]

    return row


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


def save_processed(check_type, row):
    """Write a processed row to the annual JSON file, idempotent by period."""
    ts = row.get("timestamp") or utcnow_iso()
    period = _period_key(check_type, ts)
    year = (parse_timestamp(ts) or datetime.now(timezone.utc)).strftime("%Y")
    path = PROCESSED_DIR / check_type / f"{year}.json"
    path.parent.mkdir(parents=True, exist_ok=True)

    entries = []
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
            for entry in existing if isinstance(existing, list) else []:
                if _period_key(check_type, entry.get("timestamp", "")) != period:
                    entries.append(entry)
        except (json.JSONDecodeError, ValueError):
            pass

    entries.append(row)
    _atomic_json_write(path, entries)
    return path


def process():
    latest = {ct: load_previous(ct) for ct in CHECK_TYPES}
    latest = {k: v for k, v in latest.items() if v}

    snapshot = None
    if latest:
        newest = max(latest.values(), key=lambda e: timestamp_sort_key(e.get("timestamp")))
        processed = _extract_processed_row(newest)
        snapshot = {
            "generated_at":     utcnow_iso(),
            "source_check":     newest.get("check_type"),
            "source_timestamp": processed["timestamp"],
            **{k: v for k, v in processed.items() if k != "timestamp"},
        }
        _atomic_json_write(PROCESSED_DIR / "latest_snapshot.json", snapshot)

    summary = {
        "generated_at": utcnow_iso(),
        "latest": {ct: _extract_processed_row(latest[ct]) if ct in latest else None for ct in CHECK_TYPES},
        "alerts_7d":  _count_alerts(7),
        "alerts_30d": _count_alerts(30),
    }
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    _atomic_json_write(PROCESSED_DIR / "health_summary.json", summary)

    for ct, entry in latest.items():
        save_processed(ct, _extract_processed_row(entry))

    return snapshot, summary
