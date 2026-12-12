#!/usr/bin/env python3
"""
ZDOS-HYPERION AI Miner Orchestrator
Motore locale di orchestrazione multi-mode mining e registro 24-asset legato a zDOM.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
CONFIG_DIR = ROOT_DIR / "config"

ZDOM_SHA256 = "60502c15c370ab38548b4e81a1674cd8752bebb4ae7532340f292426b1f1d26c"
PORTAL_URL = "https://x-zdos.it/"
SWAP_URL = "https://swap.x-zdos.it/"


@dataclass
class MinerLane:
    lane_id: str
    mode: str          # cpu_pow | gpu_compute | stratum_pool | rpc_node | zdos_lane
    algorithm: str
    binary_or_cmd: str
    target_endpoint: str
    weight: float = 1.0
    enabled: bool = True


class AIMinerBrain:
    """Motore decisionale interno AI basato su telemetria reale del dispositivo."""

    def __init__(self, max_temp_c: float = 78.0, max_load_per_core: float = 0.90):
        self.max_temp_c = max_temp_c
        self.max_load_per_core = max_load_per_core

    def read_temperature_c(self) -> Optional[float]:
        thermal_paths = list(Path("/sys/class/thermal").glob("thermal_zone*/temp"))
        temps: List[float] = []
        for p in thermal_paths[:12]:
            try:
                raw = p.read_text(encoding="utf-8").strip()
                val = float(raw)
                c = val / 1000.0 if val > 200 else val
                if 0.0 < c < 130.0:
                    temps.append(c)
            except Exception:
                continue
        return max(temps) if temps else None

    def read_load_ratio(self) -> float:
        cores = os.cpu_count() or 1
        try:
            load1, _, _ = os.getloadavg()
            return round(load1 / cores, 3)
        except Exception:
            return 0.0

    def decide(self, lanes: List[MinerLane]) -> Dict[str, Any]:
        temp_c = self.read_temperature_c()
        load_ratio = self.read_load_ratio()

        thermal_throttle = temp_c is not None and temp_c >= self.max_temp_c
        load_throttle = load_ratio >= self.max_load_per_core

        ranked: List[Dict[str, Any]] = []
        for lane in lanes:
            if not lane.enabled:
                continue

            cmd_name = lane.binary_or_cmd.split()[0] if lane.binary_or_cmd.strip() else ""
            bin_available = bool(cmd_name) and (
                shutil.which(cmd_name) is not None or Path(cmd_name).exists()
            )

            score = lane.weight * 100.0
            reason = "ready"

            if thermal_throttle and lane.mode in ("cpu_pow", "gpu_compute", "stratum_pool"):
                score *= 0.25
                reason = f"thermal_guard ({temp_c:.1f}C >= {self.max_temp_c}C)"
            elif load_throttle and lane.mode in ("cpu_pow", "gpu_compute"):
                score *= 0.50
                reason = f"cpu_load_guard ({load_ratio:.2f})"
            elif lane.mode == "zdos_lane":
                score *= 1.15
                reason = "native_zdos_priority"
            elif not bin_available and lane.mode not in ("zdos_lane", "rpc_node"):
                score *= 0.35
                reason = f"missing_binary ({cmd_name or 'none'})"

            ranked.append({
                "lane_id": lane.lane_id,
                "mode": lane.mode,
                "algorithm": lane.algorithm,
                "endpoint": lane.target_endpoint,
                "bin_available": bin_available,
                "score": round(score, 2),
                "reason": reason,
            })

        ranked.sort(key=lambda x: x["score"], reverse=True)
        selected = ranked[0] if ranked else None

        return {
            "timestamp": int(time.time()),
            "zdom_sha256": ZDOM_SHA256,
            "telemetry": {
                "temperature_c": temp_c,
                "load_ratio_per_core": load_ratio,
                "thermal_throttle": thermal_throttle,
                "load_throttle": load_throttle,
            },
            "selected_lane": selected,
            "ranking": ranked,
        }


def load_24_assets() -> List[Dict[str, Any]]:
    wallet_map: Dict[str, str] = {}
    wallet_file = DATA_DIR / "zdos_wallet.json"
    if wallet_file.exists():
        try:
            wdata = json.loads(wallet_file.read_text(encoding="utf-8"))
            if isinstance(wdata, dict):
                for k, v in wdata.items():
                    if isinstance(v, str):
                        wallet_map[str(k).upper()] = v
                    elif isinstance(v, dict) and "address" in v:
                        wallet_map[str(k).upper()] = str(v["address"])
        except Exception:
            pass

    assets_raw: List[Any] = []
    cfg_file = CONFIG_DIR / "supported_assets.json"
    if cfg_file.exists():
        try:
            cdata = json.loads(cfg_file.read_text(encoding="utf-8"))
            if isinstance(cdata, list):
                assets_raw = cdata
            elif isinstance(cdata, dict) and isinstance(cdata.get("assets"), list):
                assets_raw = cdata["assets"]
        except Exception:
            pass

    normalized: List[Dict[str, Any]] = []
    for idx in range(24):
        item = assets_raw[idx] if idx < len(assets_raw) else {}
        if isinstance(item, dict):
            symbol = str(item.get("symbol") or item.get("ticker") or f"ZASSET{idx + 1:02d}").upper()
            name = str(item.get("name") or symbol)
            chain = str(item.get("chain") or item.get("network") or "ZDOS/Solana")
            mode = str(item.get("mining_mode") or ("zdos_lane" if idx < 6 else "stratum_pool"))
        else:
            symbol = str(item).upper() if item else f"ZASSET{idx + 1:02d}"
            name = symbol
            chain = "ZDOS/Solana"
            mode = "zdos_lane" if idx < 6 else "stratum_pool"

        slot_hash = hashlib.sha256(f"{ZDOM_SHA256}:{idx}:{symbol}".encode("utf-8")).hexdigest()[:16]
        normalized.append({
            "slot": idx + 1,
            "symbol": symbol,
            "name": name,
            "chain": chain,
            "mining_mode": mode,
            "wallet": wallet_map.get(symbol, ""),
            "slot_digest": slot_hash,
            "portal": PORTAL_URL,
            "swap": SWAP_URL,
        })
    return normalized


def default_lanes() -> List[MinerLane]:
    return [
        MinerLane("zdos-core", "zdos_lane", "zDOM-PoW/Bridge", "", PORTAL_URL, weight=1.3),
        MinerLane("vrsc-cpu", "cpu_pow", "VerusHash-2.2", "ccminer", "127.0.0.1:27486", weight=1.1),
        MinerLane("xmr-cpu", "cpu_pow", "RandomX", "xmrig", "gulf.moneroocean.stream:10128", weight=1.0),
        MinerLane("eq-pool", "stratum_pool", "Equihash", "lolMiner", SWAP_URL, weight=0.95),
        MinerLane("gpu-comp", "gpu_compute", "OpenCL/Compute", "hashcat", SWAP_URL, weight=0.9),
        MinerLane("rpc-guard", "rpc_node", "Node-Telemetry", "", PORTAL_URL, weight=0.85),
    ]


def run_once_command(cmd: str) -> Dict[str, Any]:
    if not cmd.strip():
        return {"executed": False, "error": "empty_command"}
    proc = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=15)
    return {
        "executed": True,
        "returncode": proc.returncode,
        "stdout": proc.stdout.strip()[-1000:],
        "stderr": proc.stderr.strip()[-1000:],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="ZDOS-HYPERION AI Miner Orchestrator")
    parser.add_argument("action", nargs="?", default="plan", choices=["plan", "assets", "run-selected"])
    parser.add_argument("--max-temp", type=float, default=78.0)
    args = parser.parse_args()

    brain = AIMinerBrain(max_temp_c=args.max_temp)
    lanes = default_lanes()
    decision = brain.decide(lanes)

    if args.action == "assets":
        assets = load_24_assets()
        print(json.dumps({
            "zdom_sha256": ZDOM_SHA256,
            "total_assets": len(assets),
            "assets": assets,
        }, indent=2, ensure_ascii=False))
        return

    if args.action == "run-selected":
        sel = decision.get("selected_lane") or {}
        matching = next((l for l in lanes if l.lane_id == sel.get("lane_id")), None)
        exec_res = run_once_command(matching.binary_or_cmd) if matching and matching.binary_or_cmd else {
            "executed": False,
            "reason": "no_external_binary_configured_for_lane",
        }
        decision["execution"] = exec_res

    print(json.dumps(decision, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
