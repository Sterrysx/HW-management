"""CLI Engine orchestrating checks, processing, and log management."""

import argparse
import sys
import os
import subprocess
import time
from pathlib import Path
from datetime import datetime, timezone

import hwm.config as config
from hwm.core.exceptions import LockAcquisitionError
from hwm.core.pipeline import acquire_lock, release_lock, load_previous, save_raw, prune_old_logs
from hwm.core.processor import process
from hwm.collectors import collect_all
from hwm.analyzers.alerts import check_alerts

def _run_gpu_burn():
    """Run monthly GPU burn test."""
    enabled = config.GPU_BURN.get("enabled", True)
    if not enabled:
        return {"status": "skipped"}
    
    workdir = Path(config.GPU_BURN.get("workdir", str(Path.home() / "gpu-burn")))
    binary = workdir / config.GPU_BURN.get("binary_name", "gpu_burn")
    if not binary.exists():
        # Fallback search
        alt = Path.home() / "gpu_burn" / "gpu_burn"
        if alt.exists():
            binary = alt
            workdir = alt.parent
        else:
             return {"status": "not_found", "message": "gpu_burn not found"}
        
    duration = int(config.GPU_BURN.get("duration_s", 900))
    # Give a bit of buffer for cleanup
    timeout = duration + config.GPU_BURN.get("timeout_buffer_s", 180)
    
    cmd = [str(binary), str(duration)]
    try:
        r = subprocess.run(cmd, cwd=str(workdir), capture_output=True, text=True, timeout=timeout)
        # Check output for FAIL
        if r.returncode != 0 or "FAIL" in r.stdout.upper() or "FAULTY" in r.stdout.upper():
             return {"status": "failed", "stdout": r.stdout[-500:], "stderr": r.stderr[-500:]}
        return {"status": "passed"}
    except subprocess.TimeoutExpired:
        return {"status": "timeout"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def _run_stressng(cfg_dict: dict, cmd: list) -> dict:
    if not cfg_dict.get("enabled", True):
        return {"status": "skipped"}
    timeout = int(cfg_dict.get("duration_s", 0)) + int(cfg_dict.get("timeout_buffer_s", 60))
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if r.returncode != 0:
            return {"status": "failed", "stdout": r.stdout[-500:], "stderr": r.stderr[-500:]}
        return {"status": "passed"}
    except subprocess.TimeoutExpired:
        return {"status": "timeout"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def _run_cpu_stress():
    nproc = os.cpu_count() or 1
    duration = int(config.CPU_STRESS.get("duration_s", 300))
    cmd = ["stress-ng", "--cpu", str(nproc), "--verify",
           "--timeout", f"{duration}s", "--metrics-brief"]
    return _run_stressng(config.CPU_STRESS, cmd)


def _run_ram_stress():
    duration = int(config.RAM_STRESS.get("duration_s", 300))
    workers = str(config.RAM_STRESS.get("vm_workers", 2))
    vm_bytes = config.RAM_STRESS.get("vm_bytes", "75%")
    cmd = ["stress-ng", "--vm", workers, "--vm-bytes", vm_bytes,
           "--verify", "--timeout", f"{duration}s"]
    return _run_stressng(config.RAM_STRESS, cmd)


def _run_quick_sanity():
    nproc = os.cpu_count() or 1
    duration = int(config.QUICK_SANITY.get("duration_s", 20))
    cmd = ["stress-ng",
           "--cpu", str(nproc), "--verify",
           "--vm", "1", "--vm-bytes", "50%", "--verify",
           "--timeout", f"{duration}s"]
    return _run_stressng(config.QUICK_SANITY, cmd)


def _compute_trends(current, previous):
    if not previous:
        return {"note": "first baseline available"}
    
    trends = {}
    try:
        c_ts = datetime.fromisoformat(current["timestamp"].replace("Z", "+00:00"))
        p_ts = datetime.fromisoformat(previous["timestamp"].replace("Z", "+00:00"))
        days = max((c_ts - p_ts).total_seconds() / 86400.0, 1)
        trends["days_since_last"] = round(days, 1)
    except:
        days = 30
        
    c_ssd = current.get("ssd", {})
    p_ssd = previous.get("ssd", {})
    tbw_c = c_ssd.get("tbw_tb")
    tbw_p = p_ssd.get("tbw_tb")
    if tbw_c is not None and tbw_p is not None:
        delta = tbw_c - tbw_p
        trends["ssd_tbw_delta_tb"] = round(delta, 3)
        trends["ssd_tbw_rate_tb_per_day"] = round(delta / days, 4)
        
    wear_c = c_ssd.get("percentage_used_pct")
    wear_p = p_ssd.get("percentage_used_pct")
    if wear_c is not None and wear_p is not None:
        trends["ssd_wear_delta_pct"] = wear_c - wear_p
        
    c_sys = current.get("system", {})
    p_sys = previous.get("system", {})
    b_c = c_sys.get("total_boots")
    b_p = p_sys.get("total_boots")
    if b_c is not None and b_p is not None:
        trends["boot_count_delta"] = b_c - b_p
        
    return trends

def _notify(current_data):
    alerts = current_data.get("alerts", [])
    crits = [a for a in alerts if a["level"] == "CRITICAL"]
    if not crits:
        return
        
    ts = current_data.get("timestamp")
    lines = [f"{a['component']}/{a['metric']}={a['value']}" for a in crits]
    msg = f"[{ts}] CRITICAL: {'; '.join(lines)}"
    
    try:
        Path("/tmp/hwm_alert.txt").write_text(msg + "\n", encoding="utf-8")
    except:
        pass
        
    if os.environ.get("DISPLAY"):
        try:
            subprocess.run(["notify-send", "-u", "critical", "HWM Critical", msg], timeout=5)
        except:
            pass

def _evaluate_exit_code(alerts):
    if any(a["level"] == "CRITICAL" for a in alerts):
        return 2
    if any(a["level"] == "WARN" for a in alerts):
        return 1
    return 0

def log_print(msg):
    print(msg)

def _print_summary(data):
    from hwm.display import beautify_log
    beautify_log(data)

def check_runner(check_type):
    fd = None
    try:
        fd = acquire_lock(non_blocking=True)
        prev = load_previous(check_type)

        quick_sanity_res = None
        gpu_burn_res = None
        cpu_stress_res = None
        ram_stress_res = None

        if check_type == "weekly":
            print("Running quick sanity check (CPU + RAM verify)...")
            quick_sanity_res = _run_quick_sanity()

        elif check_type == "monthly":
            print("Running gpu_burn duration stress test...")
            gpu_burn_res = _run_gpu_burn()
            cooldown = config.STRESS_COOLDOWN_S
            print(f"Cooling down {cooldown}s before CPU stress...")
            time.sleep(cooldown)
            print("Running CPU stress test...")
            cpu_stress_res = _run_cpu_stress()
            print(f"Cooling down {cooldown}s before RAM stress...")
            time.sleep(cooldown)
            print("Running RAM stress test...")
            ram_stress_res = _run_ram_stress()

        data = collect_all(check_type)

        if quick_sanity_res is not None:
            data["quick_sanity"] = quick_sanity_res
        if gpu_burn_res is not None:
            data["gpu_burn"] = gpu_burn_res
        if cpu_stress_res is not None:
            data["cpu_stress"] = cpu_stress_res
        if ram_stress_res is not None:
            data["ram_stress"] = ram_stress_res

        if check_type == "monthly":
            data["baseline"] = True
            data["trends"] = _compute_trends(data, prev)

        alerts = check_alerts(data, prev, config)

        for key, label in [
            ("quick_sanity", "QUICK_SANITY"),
            ("gpu_burn", "GPU_BURN"),
            ("cpu_stress", "CPU_STRESS"),
            ("ram_stress", "RAM_STRESS"),
        ]:
            res = data.get(key, {})
            if res and res.get("status") in ("failed", "timeout", "error"):
                alerts.append({"level": "CRITICAL", "component": label, "metric": "status",
                                "value": res.get("status"), "threshold": "passed", "note": ""})

        data["alerts"] = alerts
        
        path = save_raw(check_type, data)
        _print_summary(data)
        _notify(data)
        print(f"  Saved → {path}")
        return _evaluate_exit_code(alerts)
        
    except LockAcquisitionError as e:
        print(f"Warning: {str(e)}")
        return 0
    finally:
        if fd:
            release_lock(fd)

def print_json_summary(summary):
    print(f"\n{'━' * 56}\n HEALTH SUMMARY  generated {summary.get('generated_at', '?')}\n{'━' * 56}")
    for ct in config.CHECK_TYPES:
        entry = summary.get("latest", {}).get(ct)
        if not entry:
            print(f"\n  {ct.upper()}: no data")
            continue
        alerts = entry.get("alerts", [])
        nc = sum(1 for a in alerts if a["level"] == "CRITICAL")
        nw = sum(1 for a in alerts if a["level"] == "WARN")
        status = "clear" if not alerts else f"{nc}C/{nw}W"
        print(f"\n  {ct.upper()}: {entry.get('timestamp', '?')} — {status}")
    print(f"\n{'━' * 56}\n")

def main():
    parser = argparse.ArgumentParser(description="HWM (Hardware Health Monitor)")
    parser.add_argument("command", choices=["daily", "weekly", "monthly", "process", "summary", "prune", "beautify"], help="Action to execute")
    parser.add_argument("target", nargs="?", choices=["daily", "weekly", "monthly"], help="Target for beautify command")
    args = parser.parse_args()

    if args.command in ("daily", "weekly", "monthly"):
        sys.exit(check_runner(args.command))
    elif args.command == "process":
        snap, sum_data = process()
        print(f"Processed → {config.PROCESSED_DIR}")
        if snap:
             print(f"  latest_snapshot.json (source: {snap.get('source_check')})")
        print("  health_summary.json")
    elif args.command == "summary":
        summary_path = config.PROCESSED_DIR / "health_summary.json"
        if summary_path.exists():
             import json
             with open(summary_path) as f:
                  print_json_summary(json.load(f))
        else:
             print("No summary.json found. Run 'python -m hwm process'.")
    elif args.command == "prune":
        del_count = prune_old_logs()
        print(f"Pruned {del_count} logs.")
    elif args.command == "beautify":
        if not args.target:
            parser.error("beautify requires a target (daily, weekly, monthly)")
        from hwm.display import beautify_log
        prev = load_previous(args.target)
        if not prev:
            print(f"No log data found for {args.target}")
            sys.exit(1)
        beautify_log(prev)

if __name__ == "__main__":
    main()
