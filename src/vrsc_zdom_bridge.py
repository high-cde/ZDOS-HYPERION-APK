#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import socket
import time
import urllib.error
import urllib.request
from typing import Any, Dict

from src.zdom_hybrid import ZDomHybridEngine


def query_ccminer_summary(host: str = "127.0.0.1", port: int = 4068, timeout: float = 3.0) -> Dict[str, Any]:
    raw = ""
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.sendall(b"summary\n")
        chunks = []
        while True:
            data = sock.recv(4096)
            if not data:
                break
            chunks.append(data.decode("utf-8", errors="replace"))
        raw = "".join(chunks).strip()

    parsed: Dict[str, str] = {}
    body = raw.rstrip("\x00|")
    for item in body.split(";"):
        if "=" in item:
            k, v = item.split("=", 1)
            parsed[k.strip().upper()] = v.strip()

    return {
        "raw": raw,
        "khs": float(parsed.get("KHS", "0") or 0.0),
        "accepted": int(float(parsed.get("ACC", "0") or 0)),
        "rejected": int(float(parsed.get("REJ", "0") or 0)),
        "uptime": int(float(parsed.get("UPTIME", "0") or 0)),
    }


def post_zlink_salvage(node_url: str, payload: Dict[str, Any], timeout: float = 5.0) -> Dict[str, Any]:
    req = urllib.request.Request(
        f"{node_url.rstrip('/')}/api/salvage",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {"reachable": True, "http_status": resp.status, "body": json.loads(resp.read().decode("utf-8"))}
    except urllib.error.HTTPError as e:
        return {"reachable": True, "http_status": e.code, "error": e.reason}
    except Exception as e:
        return {"reachable": False, "error": str(e)}


def sync_once(
    cc_host: str = "127.0.0.1",
    cc_port: int = 4068,
    node_url: str = "http://127.0.0.1:8787",
    worker_label: str = "RRDMudaqXJ5oWt4qiECkaXWAfECbYXYePu.zdos-msi",
    force: bool = False,
) -> Dict[str, Any]:
    state_file = "data/vrsc_bridge_state.json"
    last_acc = -1
    if os.path.exists(state_file):
        with open(state_file, "r", encoding="utf-8") as f:
            last_acc = int(json.load(f).get("last_accepted", -1))

    summary = query_ccminer_summary(cc_host, cc_port)
    acc = summary["accepted"]
    if not force and acc <= last_acc:
        return {"status": "no_new_share", "last_accepted": last_acc, "summary": summary}

    hf_sha256 = "0" * 64
    if os.path.exists("data/hf_manifest.json"):
        with open("data/hf_manifest.json", "r", encoding="utf-8") as f:
            hf_sha256 = json.load(f).get("sha256", hf_sha256)

    now_ts = int(time.time())
    verus_hash_hex = hashlib.sha256(f"{worker_label}:{acc}:{summary['khs']}:{now_ts}".encode("utf-8")).hexdigest()
    sha_header_hex = hashlib.sha256(f"zdom-sha256:{acc}:{now_ts}".encode("utf-8")).hexdigest()[:32]
    sha_nonce_hex = f"{(acc + 1) & 0xFFFFFFFF:08x}"

    zdom_engine = ZDomHybridEngine()
    zdom_res = zdom_engine.seal_hybrid_block(
        miner_wallet=worker_label,
        sha256_header_hex=sha_header_hex,
        sha256_nonce_hex=sha_nonce_hex,
        verus_hash_hex=verus_hash_hex,
        external_source=f"ccminer-verushash22@{cc_host}:{cc_port}",
        external_verified=summary["khs"] > 0.0,
        zlink_anchor=zdom_engine.prev_hash,
        hf_sha256=hf_sha256,
    )
    block = zdom_res["block"]

    salvage_payload = {
        "lane": "CPU",
        "sentinel_seed": f"VRSC-MSI-{worker_label}",
        "header_hex": sha_header_hex,
        "nonce_hex": sha_nonce_hex,
        "solution_hex": verus_hash_hex[:32],
        "indices": [2, 5, 8, 11, 14, 17, 20, 23],
        "hf_sha256": hf_sha256,
        "starlink_reconciled": True,
        "sos_priority": False,
    }
    zlink_res = post_zlink_salvage(node_url, salvage_payload)

    os.makedirs("data", exist_ok=True)
    with open(state_file, "w", encoding="utf-8") as f:
        json.dump(
            {
                "last_accepted": acc,
                "last_khs": summary["khs"],
                "last_zdom_height": block["height"],
                "last_zdom_hash": block["block_hash"],
                "updated_at": now_ts,
            },
            f,
            indent=2,
        )

    return {
        "status": "sealed",
        "summary": summary,
        "zdom_block": block,
        "zlink_sync": zlink_res,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Bridge ccminer VerusHash -> zDOM Hybrid + zLINK")
    parser.add_argument("--cc-host", default=os.environ.get("CCMINER_HOST", "127.0.0.1"))
    parser.add_argument("--cc-port", type=int, default=int(os.environ.get("CCMINER_PORT", "4068")))
    parser.add_argument("--node-url", default=os.environ.get("ZDOS_NODE_URL", "http://127.0.0.1:8787"))
    parser.add_argument("--worker", default="RRDMudaqXJ5oWt4qiECkaXWAfECbYXYePu.zdos-msi")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--loop-sec", type=int, default=0)
    args = parser.parse_args()

    if args.loop_sec > 0:
        while True:
            try:
                res = sync_once(args.cc_host, args.cc_port, args.node_url, args.worker, args.force)
                print(json.dumps(res, indent=2), flush=True)
            except Exception as e:
                print(json.dumps({"status": "error", "error": str(e)}), flush=True)
            time.sleep(args.loop_sec)
    else:
        res = sync_once(args.cc_host, args.cc_port, args.node_url, args.worker, args.force)
        print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
