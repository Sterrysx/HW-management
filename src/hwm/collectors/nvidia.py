"""NVIDIA GPU telemetry collector using structured CSV output."""

import subprocess

_THROTTLE_MAP = [
    (16, "hw_slowdown"),
    (17, "hw_thermal_slowdown"),
    (18, "hw_power_brake_slowdown"),
    (19, "sw_thermal_slowdown"),
]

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
                
            throttle_reasons = [
                reason for part_idx, reason in _THROTTLE_MAP
                if len(parts) > part_idx and parts[part_idx].strip().lower() == "active"
            ]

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
                "throttle_reasons": throttle_reasons,
                "clock_graphics_mhz":      parse_float(parts[20]) if len(parts) > 20 else None,
                "clock_memory_mhz":        parse_float(parts[21]) if len(parts) > 21 else None,
                "clock_graphics_max_mhz":  parse_float(parts[22]) if len(parts) > 22 else None,
                "clock_memory_max_mhz":    parse_float(parts[23]) if len(parts) > 23 else None,
                "pcie_link_width_current": parse_float(parts[24]) if len(parts) > 24 else None,
                "pcie_link_width_max":     parse_float(parts[25]) if len(parts) > 25 else None,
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
        "--query-gpu=timestamp,name,pci.bus_id,driver_version,pstate,pcie.link.gen.max,pcie.link.gen.current,temperature.gpu,utilization.gpu,utilization.memory,memory.total,memory.free,memory.used,fan.speed,power.draw,enforced.power.limit,clocks_throttle_reasons.hw_slowdown,clocks_throttle_reasons.hw_thermal_slowdown,clocks_throttle_reasons.hw_power_brake_slowdown,clocks_throttle_reasons.sw_thermal_slowdown,clocks.current.graphics,clocks.current.memory,clocks.max.graphics,clocks.max.memory,pcie.link.width.current,pcie.link.width.max",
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
