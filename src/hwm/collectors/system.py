"""System generic telemetry, RAM, and journal collectors."""

import subprocess
import json
import re
from hwm.config import JOURNAL_NOISE_RE, JOURNAL_OOM_RE, JOURNAL_DISK_ERROR_RE, JOURNAL_THERMAL_RE

def parse_meminfo(raw_text: str) -> dict:
    if not raw_text:
        return {"status": "error", "component": "ram", "error_type": "CollectorError", "message": "Empty meminfo output"}
    
    try:
        meminfo = {}
        for line in raw_text.splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            meminfo[k.strip()] = int(v.split()[0].strip())
            
        total = meminfo.get("MemTotal", 0) // 1024
        avail = meminfo.get("MemAvailable", 0) // 1024
        used = total - avail
        swap_total = meminfo.get("SwapTotal", 0) // 1024
        swap_free = meminfo.get("SwapFree", 0) // 1024
        swap_used = swap_total - swap_free
        
        return {
            "status": "ok",
            "data": {
                "total_mib": total,
                "used_mib": used,
                "available_mib": avail,
                "swap_used_mib": swap_used
            }
        }
    except Exception as e:
        return {"status": "error", "component": "ram", "error_type": "CollectorError", "message": str(e)}

def collect_ram_data() -> dict:
    try:
        with open("/proc/meminfo", "r") as f:
            return parse_meminfo(f.read())
    except Exception as e:
        return {"status": "error", "component": "ram", "error_type": "CollectorError", "message": str(e)}

def parse_sensors(raw_text: str) -> dict:
    if not raw_text.strip():
        return {"status": "error", "component": "cpu", "error_type": "CollectorError", "message": "Empty sensors output"}
        
    cpu_data = {}
    try:
        if raw_text.strip().startswith("{"):
            data = json.loads(raw_text)
            ddr5 = []
            ccd = []
            def walk(obj):
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        kl = k.lower()
                        if isinstance(v, dict):
                            if "tctl" in kl and "temp1_input" in v:
                                cpu_data["tctl_c"] = float(v["temp1_input"])
                            if "vrm" in kl and "temp1_input" in v:
                                cpu_data["vrm_c"] = float(v["temp1_input"])
                            if "spd5118" in kl and "temp1" in v and "temp1_input" in v["temp1"]:
                                ddr5.append(float(v["temp1"]["temp1_input"]))
                            if "tccd" in kl and "temp1_input" in v:
                                ccd.append(float(v["temp1_input"]))
                        walk(v)
            walk(data)
            cpu_data["ddr5_temps_c"] = ddr5
            cpu_data["ccd_temps_c"] = ccd
        else:
            raise ValueError("Not JSON")

        if "tctl_c" not in cpu_data:
            raise ValueError("JSON didn't find specific keys")

    except Exception:
        def grab(pattern):
            m = re.search(pattern, raw_text, re.IGNORECASE)
            return float(m.group(1)) if m else None

        ddr5_temps = [float(x) for x in re.findall(r"spd5118[^\n]*\n[^\n]*\n\s*temp1:\s+\+?([\d.]+)", raw_text)]
        if not ddr5_temps:
            ddr5_temps = [float(x) for x in re.findall(r"temp1:\s+\+?([\d.]+)", raw_text)]

        cpu_data = {
            "tctl_c": grab(r"Tctl:\s+\+?([\d.]+)"),
            "vrm_c": grab(r"VRM:\s+\+?([\d.]+)"),
            "ddr5_temps_c": ddr5_temps,
            "ccd_temps_c": [],
        }

    try:
        with open("/proc/loadavg") as fh:
            la = fh.read().split()
        cpu_data["load_1m"] = float(la[0])
        cpu_data["load_5m"] = float(la[1])
        cpu_data["load_15m"] = float(la[2])
    except:
        pass

    try:
        with open("/proc/cpuinfo") as fh:
            freqs = [float(m.group(1)) for m in re.finditer(r"cpu MHz\s+:\s+([\d.]+)", fh.read())]
        if freqs:
            cpu_data["cpu_freq_max_mhz"] = round(max(freqs), 1)
            cpu_data["cpu_freq_min_mhz"] = round(min(freqs), 1)
    except:
        pass

    return {"status": "ok", "data": cpu_data}

def collect_cpu_data() -> dict:
    try:
        r = subprocess.run(["sensors", "-j"], capture_output=True, text=True, timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            return parse_sensors(r.stdout)
    except:
        pass
    try:
        r = subprocess.run(["sensors"], capture_output=True, text=True, timeout=10)
        return parse_sensors(r.stdout)
    except Exception as e:
        return {"status": "error", "component": "cpu", "error_type": "CollectorError", "message": f"Execution failed: {str(e)}"}

def parse_journal(raw_json: str) -> dict:
     if not raw_json.strip():
         return {"status": "ok", "data": {"kernel_errors": [], "xid_errors": [], "pcie_aer_errors": [], "oom_kills": [], "disk_errors": [], "thermal_events": []}}

     kernel_errors = []
     xid_errors = []
     pcie_aer_errors = []
     oom_kills = []
     disk_errors = []
     thermal_events = []

     for line in raw_json.strip().splitlines():
          try:
               entry = json.loads(line)
               msg = entry.get("MESSAGE", "")
               if isinstance(msg, list):
                   msg = " ".join(str(m) for m in msg)
               elif isinstance(msg, bytes):
                   continue
               msg = str(msg)

               if JOURNAL_NOISE_RE.search(msg):
                    continue

               kernel_errors.append(msg)

               m_xid = re.search(r"Xid\s*[:\s]+(\d+)", msg)
               if m_xid:
                   xid_errors.append(int(m_xid.group(1)))

               if re.search(r"\bAER\b.*error|\baer_error\b", msg, re.IGNORECASE):
                   pcie_aer_errors.append(msg)

               if "Out of memory: Killed process" in msg:
                   oom_kills.append(msg[:200])

               if JOURNAL_DISK_ERROR_RE.search(msg):
                   disk_errors.append(msg[:200])

               if JOURNAL_THERMAL_RE.search(msg):
                   thermal_events.append(msg[:200])

          except:
               continue

     return {
          "status": "ok",
          "data": {
               "kernel_errors": kernel_errors[:10],
               "xid_errors": list(set(xid_errors)),
               "pcie_aer_errors": pcie_aer_errors[:5],
               "oom_kills": oom_kills[:10],
               "disk_errors": disk_errors[:10],
               "thermal_events": thermal_events[:10],
          }
     }

def collect_journal_data(since: str = "1 hour ago") -> dict:
     cmd = ["sudo", "-n", "journalctl", "-p", "4..0", "--since", since, "--output", "json"]
     try:
          r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
          return parse_journal(r.stdout)
     except Exception as e:
          return {"status": "error", "component": "system_journal", "error_type": "CollectorError", "message": str(e)}

def collect_system_info() -> dict:
    info = {}
    try:
        info["uptime_s"] = float(open("/proc/uptime").read().split()[0])
    except:
        pass
    try:
        m = re.search(r"Linux version (\S+)", open("/proc/version").read())
        if m:
            info["kernel_version"] = m.group(1)
    except:
        pass
    return info


def collect_total_boots() -> int:
    try:
        r = subprocess.run(["sudo", "-n", "journalctl", "--list-boots"], capture_output=True, text=True, timeout=10)
        lines = [l for l in r.stdout.splitlines() if l.strip() and not l.startswith("IDX") and not l.startswith(" IDX")]
        return len(lines)
    except:
        return 0
