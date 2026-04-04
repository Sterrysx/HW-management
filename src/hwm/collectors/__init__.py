"""Collector aggregation logic."""

from hwm.collectors.nvidia import collect_nvidia_data
from hwm.collectors.storage import collect_ssd_data, collect_storage_data
from hwm.collectors.system import collect_cpu_data, collect_ram_data, collect_journal_data, collect_total_boots, collect_system_info
from hwm.core.pipeline import utcnow_iso
import socket

def collect_all(check_type: str) -> dict:
    errors = []
    
    # NVIDIA
    nvidia_res = collect_nvidia_data()
    gpu_data = []
    if nvidia_res["status"] == "ok":
        gpu_data = nvidia_res["data"]
    else:
        errors.append(nvidia_res)

    gpu_count = len(gpu_data)

    # CPU
    cpu_res = collect_cpu_data()
    cpu_data = cpu_res["data"] if cpu_res["status"] == "ok" else {}
    if cpu_res["status"] == "error":
        errors.append(cpu_res)

    # RAM
    ram_res = collect_ram_data()
    ram_data = ram_res["data"] if ram_res["status"] == "ok" else {}
    if ram_res["status"] == "error":
        errors.append(ram_res)

    # System
    system_data = {"gpu_count": gpu_count}
    system_data.update(collect_system_info())
    
    if check_type in ("weekly", "monthly"):
        # Storage
        storage_res = collect_storage_data()
        storage_data = storage_res["data"] if storage_res["status"] == "ok" else {}
        if storage_res["status"] == "error":
            errors.append(storage_res)

        # SSD
        ssd_res = collect_ssd_data()
        ssd_data = ssd_res["data"] if ssd_res["status"] == "ok" else {}
        if ssd_res["status"] == "error":
            errors.append(ssd_res)

        # Journal
        since = "7 days ago" if check_type == "weekly" else "30 days ago"
        journal_res = collect_journal_data(since)
        if journal_res["status"] == "ok":
            system_data.update(journal_res["data"])
        else:
            errors.append(journal_res)

        system_data["total_boots"] = collect_total_boots()

    out = {
        "timestamp": utcnow_iso(),
        "check_type": check_type,
        "hostname": socket.gethostname(),
        "gpu": gpu_data,
        "cpu": cpu_data,
        "ram": ram_data,
        "system": system_data
    }
    
    if check_type in ("weekly", "monthly"):
        out["storage"] = storage_data
        out["ssd"] = ssd_data

    # Append errors if any collector failed
    if errors:
        out["errors"] = errors
        
    return out
