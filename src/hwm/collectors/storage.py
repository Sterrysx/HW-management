"""Storage and SSD SMART collectors."""

import subprocess
import json
import re

def parse_smartctl(raw_text: str) -> dict:
    if not raw_text or not raw_text.strip():
        return {
            "status": "error", "component": "storage_ssd", 
            "error_type": "CollectorError", "message": "Empty smartctl output"
        }
    
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as e:
        return {
            "status": "error", "component": "storage_ssd", 
            "error_type": "CollectorError", "message": f"Invalid JSON: {str(e)}"
        }

    try:
        health = data.get("smart_status", {}).get("passed", True)
        health_str = "PASSED" if health else "FAILED"
        
        nvme = data.get("nvme_smart_health_information_log", {})
        temp_c = data.get("temperature", {}).get("current")
        
        tbw = None
        duw = nvme.get("data_units_written")
        if duw is not None:
             tbw = (duw * 512000) / 1e12
        else:
             m = re.search(r"\[([\d.,]+)\s*TB\]", raw_text)
             if m:
                 try:
                     tbw = float(m.group(1).replace(",", "."))
                 except ValueError:
                     pass
        
        crit_warn = nvme.get("critical_warning")
        return {
            "status": "ok",
            "data": {
                "health": health_str,
                "temp_c": temp_c,
                "percentage_used_pct": nvme.get("percentage_used"),
                "available_spare_pct": nvme.get("available_spare"),
                "critical_warning": "0x{:02x}".format(crit_warn) if crit_warn is not None else None,
                "unsafe_shutdowns": nvme.get("unsafe_shutdowns"),
                "media_errors": nvme.get("media_errors"),
                "tbw_tb": round(tbw, 3) if tbw is not None else None,
                "power_on_hours": nvme.get("power_on_hours"),
                "power_cycles": nvme.get("power_cycles"),
            }
        }
    except Exception as e:
         return {
             "status": "error", "component": "storage_ssd", 
             "error_type": "CollectorError", "message": str(e)
         }


def collect_ssd_data() -> dict:
    cmd = ["sudo", "-n", "smartctl", "-j", "-a", "/dev/nvme0n1"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if not r.stdout.strip():
             return {
                 "status": "error", "component": "storage_ssd", 
                 "error_type": "CollectorError", "message": f"No output, exit code {r.returncode}"
             }
        return parse_smartctl(r.stdout)
    except Exception as e:
        return {
            "status": "error", "component": "storage_ssd", 
            "error_type": "CollectorError", "message": str(e)
        }


def parse_df(raw_block: str, raw_inode: str, mount: str) -> dict:
    try:
        def extract(lines, col_idx):
            tgt = [x for x in lines if x.endswith(mount)]
            if not tgt:
                 if len(lines) > 1:
                      tgt = [lines[-1]]
                 else:
                      return None, None, None
            parts = tgt[0].split()
            if len(parts) >= 6:
                return float(parts[2]), float(parts[3]), float(parts[4].replace("%", ""))
            return None, None, None
            
        block_lines = [x.strip() for x in raw_block.splitlines() if x.strip()]
        b_used, b_avail, b_used_pct = extract(block_lines, 4)
        
        inode_lines = [x.strip() for x in raw_inode.splitlines() if x.strip()]
        i_used, i_avail, i_used_pct = extract(inode_lines, 4)
        
        return {
             "status": "ok",
             "data": {
                  "mount": mount,
                  "avail_mib": b_avail // 1024 if b_avail is not None else None,
                  "used_pct": b_used_pct,
                  "inode_used_pct": i_used_pct
             }
        }
    except Exception as e:
        return {
            "status": "error", "component": f"storage_{mount}", 
            "error_type": "CollectorError", "message": str(e)
        }


def collect_fs_data(mount: str) -> dict:
    try:
        rb = subprocess.run(["df", "-P", mount], capture_output=True, text=True, timeout=10)
        ri = subprocess.run(["df", "-Pi", mount], capture_output=True, text=True, timeout=10)
        return parse_df(rb.stdout, ri.stdout, mount)
    except Exception as e:
        return {
            "status": "error", "component": f"storage_{mount}", 
            "error_type": "CollectorError", "message": str(e)
        }


def collect_storage_data() -> dict:
    root = collect_fs_data("/")
    home = collect_fs_data("/home")
    
    if root["status"] == "error":
        return root
    if home["status"] == "error":
        return home
        
    return {
         "status": "ok",
         "data": {
              "root": root["data"],
              "home": home["data"]
         }
    }
