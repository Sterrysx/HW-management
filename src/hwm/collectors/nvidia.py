"""NVIDIA GPU telemetry collector using structured CSV output."""

import subprocess

def parse_nvidia_smi(raw_csv_text: str) -> dict:
    if not raw_csv_text or not raw_csv_text.strip():
        return {
            "status": "error", "component": "nvidia", 
            "error_type": "CollectorError", "message": "Empty or no output from nvidia-smi"
        }
    
    gpus = []
    lines = raw_csv_text.strip().splitlines()
    for idx, line in enumerate(lines):
        try:
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 16:
                continue
            
            def parse_float(val):
                return float(val) if val not in ("[N/A]", "N/A", "") else None
                
            gpu = {
                "index": idx,
                "timestamp": parts[0],
                "name": parts[1],
                "pci_bus_id": parts[2],
                "driver_version": parts[3],
                "pstate": parts[4],
                "pcie_link_gen_max": parse_float(parts[5]),
                "pcie_link_gen_current": parse_float(parts[6]),
                "temp_c": parse_float(parts[7]),
                "util_gpu_pct": parse_float(parts[8]),
                "util_mem_pct": parse_float(parts[9]),
                "vram_total_mib": parse_float(parts[10]),
                "vram_free_mib": parse_float(parts[11]),
                "vram_used_mib": parse_float(parts[12]),
                "fan_pct": parse_float(parts[13]),
                "power_w": parse_float(parts[14]),
                "power_limit_w": parse_float(parts[15]),
                "psu": "secondary" if idx == 0 else "main",
                "display_attached": idx == 0,
            }
            gpus.append(gpu)
        except Exception as e:
            return {
                "status": "error", "component": f"nvidia_gpu{idx}", 
                "error_type": "CollectorError", "message": f"Failed to parse row: {str(e)}"
            }
            
    return {"status": "ok", "data": gpus}


def collect_nvidia_data() -> dict:
    cmd = [
        "nvidia-smi",
        "--query-gpu=timestamp,name,pci.bus_id,driver_version,pstate,pcie.link.gen.max,pcie.link.gen.current,temperature.gpu,utilization.gpu,utilization.memory,memory.total,memory.free,memory.used,fan.speed,power.draw,enforced.power.limit",
        "--format=csv,noheader,nounits"
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return {
                "status": "error", "component": "nvidia", 
                "error_type": "CollectorError", "message": f"nvidia-smi failed with code {r.returncode}: {r.stderr.strip()}"
            }
        return parse_nvidia_smi(r.stdout)
    except subprocess.TimeoutExpired:
        return {
            "status": "error", "component": "nvidia", 
            "error_type": "CollectorError", "message": "nvidia-smi timed out"
        }
    except Exception as e:
        return {
            "status": "error", "component": "nvidia", 
            "error_type": "CollectorError", "message": f"Execution failed: {str(e)}"
        }
