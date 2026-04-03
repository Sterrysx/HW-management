"""Terminal beautifier logic for formatting raw log entries."""

def _print_header(title):
    print(f"\n{'━' * 60}\n {title}\n{'━' * 60}")

def beautify_log(data: dict):
    if not data:
        print("No data provided to beautify.")
        return

    ts = data.get("timestamp", "Unknown time")
    ctype = data.get("check_type", "unknown").upper()
    _print_header(f"{ctype} HEALTH REPORT - {ts}")

    # --- ALERTS ---
    alerts = data.get("alerts", [])
    if alerts:
        crits = [a for a in alerts if a.get("level") == "CRITICAL"]
        warns = [a for a in alerts if a.get("level") == "WARN"]
        if crits:
            print(f" [CRITICAL] {len(crits)} trigger(s):")
            for a in crits:
                print(f"  ❌ {a['component']} | {a['metric']} = {a['value']} (limit: {a['threshold']}) {a.get('note', '')}")
        if warns:
            print(f" [WARNINGS] {len(warns)} trigger(s):")
            for a in warns:
                print(f"  ⚠️ {a['component']} | {a['metric']} = {a['value']} (limit: {a['threshold']}) {a.get('note', '')}")
        print()
    else:
        print(" ✅ System Health: ALL CLEAR\n")

    # --- CORE TELEMETRY ---
    print(" --- Core Telemetry ---")
    
    cpu = data.get("cpu", {})
    if cpu:
        tctl = cpu.get('tctl_c', 'N/A')
        print(f" [CPU] Tctl: {tctl}°C | Loads: {cpu.get('load_1m')}, {cpu.get('load_5m')}, {cpu.get('load_15m')}")
        ddr5 = cpu.get("ddr5_temps_c", [])
        if ddr5:
            print(f"       DDR5 Temps: {', '.join(f'{t}°C' for t in ddr5)}")

    for gpu in data.get("gpu", []):
        idx = gpu.get("index", "?")
        name = gpu.get("name", "Unknown GPU")
        print(f" [GPU{idx}] {name}")
        print(f"        Temp: {gpu.get('temp_c')}°C | Power: {gpu.get('power_w')}W / {gpu.get('power_limit_w')}W | Fan: {gpu.get('fan_pct')}%")
        print(f"        VRAM Used: {gpu.get('vram_used_mib')} MiB / {gpu.get('vram_total_mib')} MiB | Util: {gpu.get('util_gpu_pct')}%")

    ram = data.get("ram", {})
    if ram:
        tot = ram.get('total_mib', 1)
        u = ram.get('used_mib', 0)
        print(f" [RAM] Used: {u} MiB / {tot} MiB ({round(u/tot*100, 1)}%) | Swap: {ram.get('swap_used_mib')} MiB")

    # --- STORAGE & SYSTEM (Weekly/Monthly) ---
    is_extended = data.get("check_type") in ("weekly", "monthly")
    if is_extended:
        print("\n --- Storage & SSD ---")
        storage = data.get("storage", {})
        for name, fs in storage.items():
            print(f" [FS:{fs.get('mount')}] Used: {fs.get('used_pct')}% | Inodes: {fs.get('inode_used_pct')}%")
            
        ssd = data.get("ssd", {})
        if ssd:
            print(f" [SSD] Health: {ssd.get('health')} | Temp: {ssd.get('temp_c')}°C")
            print(f"       Wear: {ssd.get('percentage_used_pct')}% | TBW: {ssd.get('tbw_tb')} TB")
            print(f"       Media Errors: {ssd.get('media_errors')} | Unsafe Shutdowns: {ssd.get('unsafe_shutdowns')}")

        sys_info = data.get("system", {})
        if sys_info.get("xid_errors"):
            print(f" [SYSTEM] Kernel Xid Errors: {sys_info['xid_errors']}")
        if sys_info.get("pcie_aer_errors"):
             print(f" [SYSTEM] PCIe AER Logs Found ({len(sys_info['pcie_aer_errors'])})")

    # --- TRENDS & BASELINES (Monthly) ---
    if data.get("check_type") == "monthly":
        print("\n --- Monthly Baselines & Trends ---")
        gb = data.get("gpu_burn", {})
        print(f" [BURN] Status: {gb.get('status', 'N/A')}")
        
        trends = data.get("trends", {})
        if trends and "note" not in trends:
            print(f" [TRENDS] Days Since Last: {trends.get('days_since_last')}")
            print(f"          Boot Delta: {trends.get('boot_count_delta', 0)} | SSD TBW Delta: {trends.get('ssd_tbw_delta_tb', 0)} TB")

    # --- MODEL METRICS ---
    model_metrics = data.get("model_metrics", {})
    if model_metrics:
        print("\n --- Model Test Results ---")
        for key, mdata in model_metrics.items():
            if not isinstance(mdata, dict):
                print(f" [{key.upper()}] {mdata}")
                continue
            
            # Dynamically format any nested keys
            attrs = [f"{k}: {v}" for k, v in mdata.items()]
            attr_str = " | ".join(attrs) if attrs else "No metrics provided"
            print(f" [{key.upper()}] | {attr_str}")
    else:
        # Placeholder format indicating readiness for ML model stats
        print("\n --- Model Test Results ---")
        print(" [INFO] No model_metrics data injected in this run.")
        print(" (Format required: 'model_metrics': {'model_1': {'latency_ms': ..., 'status': ...}})")

    print(f"\n{'━' * 60}\n")
