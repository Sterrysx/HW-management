"""Analyzer for evaluating data against configured thresholds."""

def _alert(level, component, metric, value, threshold, note=""):
    return {
        "level": level,
        "component": component,
        "metric": metric,
        "value": value,
        "threshold": threshold,
        "note": note,
    }

def check_alerts(current_data: dict, prev_data: dict, config) -> list[dict]:
    alerts = []
    t = config.THRESHOLDS

    # 1. Collector Errors
    if "errors" in current_data:
        for err in current_data["errors"]:
            comp = err.get("component", "unknown")
            msg = err.get("message", "Collection failed")
            alerts.append(_alert("CRITICAL", comp, "status", "error", "ok", note=msg))

    # 2. GPU Asymmetry + Throttle Reasons
    for gpu in current_data.get("gpu", []):
        idx = gpu.get("index", 0)
        temp = gpu.get("temp_c")

        if gpu.get("display_attached"):
            warn_t = t.get("gpu0_temp_warn_c")
            crit_t = t.get("gpu0_temp_crit_c")
        else:
            warn_t = t.get("gpu1_temp_warn_c")
            crit_t = t.get("gpu1_temp_crit_c")

        if temp is not None and warn_t and crit_t:
            if temp >= crit_t:
                alerts.append(_alert("CRITICAL", f"GPU{idx}", "temperature_c", temp, crit_t))
            elif temp >= warn_t:
                alerts.append(_alert("WARN", f"GPU{idx}", "temperature_c", temp, warn_t))

        fan = gpu.get("fan_pct")
        if fan is not None and fan >= t["gpu_fan_warn_pct"]:
            alerts.append(_alert("WARN", f"GPU{idx}", "fan_pct", fan, t["gpu_fan_warn_pct"]))

        active = [r for r in gpu.get("throttle_reasons", []) if r in config.HARMFUL_THROTTLE_REASONS]
        if active:
            alerts.append(_alert("WARN", f"GPU{idx}", "throttle_reasons", active, []))

    # 3. CPU & RAM
    cpu = current_data.get("cpu", {})
    if cpu:
        tctl = cpu.get("tctl_c")
        if tctl is not None:
            if tctl >= t["cpu_tctl_crit_c"]:
                alerts.append(_alert("CRITICAL", "CPU", "tctl_c", tctl, t["cpu_tctl_crit_c"]))
            elif tctl >= t["cpu_tctl_warn_c"]:
                alerts.append(_alert("WARN", "CPU", "tctl_c", tctl, t["cpu_tctl_warn_c"]))
                
        vrm = cpu.get("vrm_c")
        if vrm is not None:
            if vrm >= t["vrm_crit_c"]:
                alerts.append(_alert("CRITICAL", "CPU", "vrm_c", vrm, t["vrm_crit_c"]))
            elif vrm >= t["vrm_warn_c"]:
                alerts.append(_alert("WARN", "CPU", "vrm_c", vrm, t["vrm_warn_c"]))
                
        for i, ddr5 in enumerate(cpu.get("ddr5_temps_c") or []):
            if ddr5 >= t["ddr5_crit_c"]:
                alerts.append(_alert("CRITICAL", "CPU", f"ddr5_temp_{i}_c", ddr5, t["ddr5_crit_c"]))
            elif ddr5 >= t["ddr5_warn_c"]:
                alerts.append(_alert("WARN", "CPU", f"ddr5_temp_{i}_c", ddr5, t["ddr5_warn_c"]))

    ram = current_data.get("ram", {})
    swap = ram.get("swap_used_mib", 0)
    if swap >= t["swap_warn_mib"]:
        alerts.append(_alert("WARN", "RAM", "swap_used_mib", swap, t["swap_warn_mib"]))

    # 4. Storage
    storage = current_data.get("storage", {})
    for mount_key in ("root", "home"):
        fs = storage.get(mount_key, {})
        used_pct = fs.get("used_pct")
        inode_pct = fs.get("inode_used_pct")
        mount = fs.get("mount", "/" if mount_key == "root" else "/home")
        
        if used_pct is not None:
            if used_pct >= t["fs_used_crit_pct"]:
                alerts.append(_alert("CRITICAL", f"FS:{mount}", "used_pct", used_pct, t["fs_used_crit_pct"]))
            elif used_pct >= t["fs_used_warn_pct"]:
                alerts.append(_alert("WARN", f"FS:{mount}", "used_pct", used_pct, t["fs_used_warn_pct"]))
                
        if inode_pct is not None:
            if inode_pct >= t["inode_used_crit_pct"]:
                alerts.append(_alert("CRITICAL", f"FS:{mount}", "inode_used_pct", inode_pct, t["inode_used_crit_pct"]))
            elif inode_pct >= t["inode_used_warn_pct"]:
                alerts.append(_alert("WARN", f"FS:{mount}", "inode_used_pct", inode_pct, t["inode_used_warn_pct"]))

    # SSD Context & Thresholds
    ssd = current_data.get("ssd", {})
    if ssd:
        temp = ssd.get("temp_c")
        if temp is not None:
            if temp >= t["ssd_temp_crit_c"]:
                alerts.append(_alert("CRITICAL", "SSD", "temp_c", temp, t["ssd_temp_crit_c"]))
            elif temp >= t["ssd_temp_warn_c"]:
                alerts.append(_alert("WARN", "SSD", "temp_c", temp, t["ssd_temp_warn_c"]))
                
        spare = ssd.get("available_spare_pct")
        if spare is not None and spare < t["ssd_spare_warn_pct"]:
            alerts.append(_alert("WARN", "SSD", "available_spare_pct", spare, t["ssd_spare_warn_pct"]))

        # 5. Critical System Flags
        if ssd.get("media_errors") and ssd["media_errors"] > 0:
            alerts.append(_alert("CRITICAL", "SSD", "media_errors", ssd["media_errors"], 0))
            
        cw = ssd.get("critical_warning")
        if cw and cw != "0x00":
            alerts.append(_alert("CRITICAL", "SSD", "critical_warning", cw, "0x00"))

    sys_data = current_data.get("system", {})
    if sys_data:
        gpu_count = sys_data.get("gpu_count", t["gpu_count_expected"])
        if gpu_count < t["gpu_count_expected"]:
            alerts.append(_alert("CRITICAL", "SYSTEM", "gpu_count", gpu_count, t["gpu_count_expected"]))

        xids = sys_data.get("xid_errors", [])
        crit_xids = [x for x in xids if x in config.CRITICAL_XID_CODES]
        if crit_xids:
            alerts.append(_alert("CRITICAL", "SYSTEM", "xid_errors", crit_xids, sorted(config.CRITICAL_XID_CODES)))

        oom_kills = sys_data.get("oom_kills", [])
        if len(oom_kills) >= t.get("oom_kill_warn_count", 1):
            note = oom_kills[0][:100] if oom_kills else ""
            alerts.append(_alert("WARN", "SYSTEM", "oom_kill_count", len(oom_kills), t.get("oom_kill_warn_count", 1), note=note))

        disk_errors = sys_data.get("disk_errors", [])
        if len(disk_errors) >= t.get("disk_error_crit_count", 1):
            alerts.append(_alert("CRITICAL", "SYSTEM", "disk_error_count", len(disk_errors), t.get("disk_error_crit_count", 1)))

        thermal_events = sys_data.get("thermal_events", [])
        if thermal_events:
            alerts.append(_alert("WARN", "SYSTEM", "thermal_event_count", len(thermal_events), 0))

    # Monthly Trends validation against previous data (optional)
    if prev_data and "ssd" in current_data:
        curr_sd = current_data["ssd"].get("unsafe_shutdowns")
        prev_sd = prev_data.get("ssd", {}).get("unsafe_shutdowns")
        if prev_sd is not None and curr_sd is not None and curr_sd > prev_sd:
            alerts.append(_alert("WARN", "SSD", "unsafe_shutdown_delta", curr_sd - prev_sd, 0))

    return alerts
