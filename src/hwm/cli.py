"""CLI Engine orchestrating checks, processing, and log management."""

import argparse
import sys
import os
import subprocess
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
        
        gpu_burn_res = None
        if check_type == "monthly":
            print("Running gpu_burn duration stress test...")
            gpu_burn_res = _run_gpu_burn()
            
        data = collect_all(check_type)
        if gpu_burn_res:
            data["gpu_burn"] = gpu_burn_res
            
        if check_type == "monthly":
            data["baseline"] = True
            data["trends"] = _compute_trends(data, prev)
            
        alerts = check_alerts(data, prev, config)
        if gpu_burn_res and gpu_burn_res.get("status") in ("failed", "timeout", "error"):
             alerts.append({"level": "CRITICAL", "component": "GPU_BURN", "metric": "status", "value": gpu_burn_res.get("status"), "threshold": "passed", "note": ""})
             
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
