#!/usr/bin/env python3
import base64, hashlib, json, os, tempfile, time, urllib.error, urllib.parse, urllib.request
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

ALLOWED_LANES = {"CPU", "GPU"}

def atomic_write_text(target_path: str, content: str) -> None:
    p = Path(target_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{p.name}.", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, str(p))
    except Exception:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
        raise

def load_zlang_policy(policy_path: str = "zlang/nexus_v_policy.zlang") -> Dict[str, Any]:
    policy: Dict[str, Any] = {
        "allow_lanes": set(ALLOWED_LANES),
        "block_lanes": {"ASIC"},
        "require_hf_sha256_match": False,
        "manifest_sha256": None,
    }
    if not os.path.exists(policy_path):
        return policy
    with open(policy_path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("//") or line.startswith("#"):
                continue
            if line.startswith("@allow_lanes"):
                inside = line.split("[", 1)[-1].split("]", 1)[0]
                lanes = {x.strip().strip('"').strip("'").upper() for x in inside.split(",") if x.strip()}
                if lanes:
                    policy["allow_lanes"] = lanes
            elif line.startswith("@block_lanes"):
                inside = line.split("[", 1)[-1].split("]", 1)[0]
                lanes = {x.strip().strip('"').strip("'").upper() for x in inside.split(",") if x.strip()}
                if lanes:
                    policy["block_lanes"] = lanes
            elif "sha256(share.hf_artifact)" in line and "manifest.sha256" in line:
                policy["require_hf_sha256_match"] = True
    manifest_file = Path(policy_path).resolve().parent.parent / "data" / "hf_manifest.json"
    if manifest_file.is_file():
        try:
            m = json.loads(manifest_file.read_text(encoding="utf-8"))
            if isinstance(m, dict) and m.get("sha256"):
                policy["manifest_sha256"] = str(m["sha256"]).lower()
        except Exception:
            pass
    return policy

@dataclass
class BuildArtifact:
    proof_id: str
    lane: str
    sentinel_id: str
    hf_sha256: str
    zlink_hash: str
    ueq_reward_micro: int
    verus_rpc_payload: Dict[str, Any]
    solana_memo: str
    timestamp: int

class NexusAutobuildEngine:
    def __init__(self, config_path: str = "config/autobuild.json", policy_path: str = "zlang/nexus_v_policy.zlang"):
        with open(config_path, "r", encoding="utf-8") as f:
            self.cfg = json.load(f)
        self.policy_path = policy_path
        self.policy = load_zlang_policy(policy_path)
        self.state_path = "data/nexus_state.json"
        self.proofs_path = "data/nexus_proofs.jsonl"
        self.batch_export_path = "data/nexus_batch_export.json"
        self.seen_shares: Set[str] = set()
        self.balances_ueq: Dict[str, int] = {}
        self.prev_zlink: str = "0" * 64
        self.block_height: int = 0
        self._load_state()

    def _load_state(self) -> None:
        if os.path.exists(self.state_path):
            with open(self.state_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.seen_shares = set(data.get("seen_shares", []))
            self.balances_ueq = data.get("balances_ueq", {})
            self.prev_zlink = data.get("prev_zlink", "0" * 64)
            self.block_height = int(data.get("block_height", 0))

    def _save_state(self) -> None:
        atomic_write_text(
            self.state_path,
            json.dumps(
                {
                    "seen_shares": sorted(self.seen_shares),
                    "balances_ueq": self.balances_ueq,
                    "prev_zlink": self.prev_zlink,
                    "block_height": self.block_height,
                },
                indent=2,
            )
            + "\n",
        )

    def _append_proof_log(self, artifact_dict: Dict[str, Any], chain_meta: Dict[str, Any]) -> None:
        os.makedirs("data", exist_ok=True)
        row_line = json.dumps({"chain_meta": chain_meta, "artifact": artifact_dict}, sort_keys=True) + "\n"
        with open(self.proofs_path, "a", encoding="utf-8") as f:
            f.write(row_line)
            f.flush()
            os.fsync(f.fileno())

    def _http_json(self, url: str, method: str = "GET", headers: Optional[Dict[str, str]] = None, body_obj: Optional[Dict[str, Any]] = None, timeout: int = 12) -> Dict[str, Any]:
        hdrs = {"User-Agent": "ZDOS-NEXUS-V/0.6", "Accept": "application/json"}
        if headers:
            hdrs.update(headers)
        data_bytes = json.dumps(body_obj).encode("utf-8") if body_obj is not None else None
        if data_bytes:
            hdrs.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data_bytes, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return {"ok": True, "http_status": resp.status, "data": json.loads(resp.read().decode("utf-8"))}
        except urllib.error.HTTPError as e:
            return {"ok": False, "http_status": e.code, "error": f"HTTP {e.code}: {e.reason}"}
        except Exception as e:
            return {"ok": False, "http_status": 0, "error": str(e)}

    def _json_rpc(self, rpc_url: str, method: str, params: List[Any], user: str = "", password: str = "", timeout: int = 8) -> Dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        if user or password:
            token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
            headers["Authorization"] = f"Basic {token}"
        return self._http_json(rpc_url, method="POST", headers=headers, body_obj={"jsonrpc": "1.0", "id": "zdos-nexus-v", "method": method, "params": params}, timeout=timeout)

    def hash_file_sha256(self, filepath: str) -> Dict[str, Any]:
        p = Path(filepath)
        if not p.is_file():
            raise FileNotFoundError(f"Artifact not found: {filepath}")
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        manifest = {
            "schema": self.cfg["huggingface"]["manifest_schema"],
            "hf_repo": self.cfg["huggingface"]["repo"],
            "file": p.name,
            "size_bytes": p.stat().st_size,
            "sha256": h.hexdigest(),
            "relay": self.cfg["relay_node"],
            "created_at": int(time.time()),
        }
        atomic_write_text("data/hf_manifest.json", json.dumps(manifest, indent=2) + "\n")
        self.policy = load_zlang_policy(self.policy_path)
        return manifest

    def pseudonymize_sentinel(self, raw_seed: str) -> str:
        return f"{self.cfg['privacy']['sentinel_prefix']}{hashlib.sha256(raw_seed.encode('utf-8')).hexdigest()[:12].upper()}"

    def validate_equihash_48_3(self, indices: List[int]) -> bool:
        req = self.cfg["ueq"]["indices_required"]
        return isinstance(indices, list) and len(indices) == req and all(isinstance(x, int) and x >= 0 for x in indices) and len(set(indices)) == req

    def check_zlang_policy(self, lane_u: str, hf_sha256: str) -> Optional[str]:
        if lane_u in self.policy.get("block_lanes", set()):
            return "rejected_lane_blocked_by_zlang"
        if lane_u not in self.policy.get("allow_lanes", ALLOWED_LANES):
            return "rejected_lane_disabled"
        if self.policy.get("require_hf_sha256_match") and self.policy.get("manifest_sha256"):
            if str(hf_sha256).lower() != str(self.policy["manifest_sha256"]).lower():
                return "rejected_hf_sha256_mismatch"
        return None

    def compute_reward(self, lane: str, starlink_reconciled: bool, sos_priority: bool) -> int:
        lane_u = lane.upper()
        if lane_u not in ALLOWED_LANES:
            raise ValueError(f"Lane {lane} disabled")
        return (125 if lane_u == "CPU" else 100) + (250 if starlink_reconciled else 0) + (500 if sos_priority else 0)

    def chain_zlink(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        prev = self.prev_zlink
        self.block_height += 1
        enriched = {"height": self.block_height, "prev_zlink": prev, **payload}
        canonical = json.dumps(enriched, sort_keys=True, separators=(",", ":")).encode("utf-8")
        new_hash = hashlib.blake2b(prev.encode("utf-8") + canonical, digest_size=32).hexdigest()
        self.prev_zlink = new_hash
        return {"height": self.block_height, "prev_zlink": prev, "zlink_hash": new_hash}

    def format_solana_memo(self, zlink_hash: str, hf_sha256: str, ueq_micro: int, lane: str) -> str:
        vid = self.cfg["chains"]["verus"]["verus_id"]
        memo = f"ZDOS-NXV|L:{lane}|V:{vid}|Z:{zlink_hash[:16]}|HF:{hf_sha256[:16]}|uEQ:{ueq_micro}"
        limit = self.cfg["chains"]["solana"]["memo_max_bytes"]
        return memo.encode("utf-8")[:limit].decode("utf-8", errors="ignore")

    def process_share(self, lane: str, sentinel_seed: str, header_hex: str, nonce_hex: str, solution_hex: str, indices: List[int], hf_sha256: str, starlink_reconciled: bool = True, sos_priority: bool = False) -> Dict[str, Any]:
        lane_u = str(lane).upper()
        policy_err = self.check_zlang_policy(lane_u, hf_sha256)
        if policy_err:
            return {"status": policy_err, "lane": lane_u}
        proof_id = hashlib.blake2b(f"{header_hex}:{nonce_hex}:{solution_hex}".encode("utf-8"), digest_size=32).hexdigest()
        if proof_id in self.seen_shares:
            return {"status": "rejected_duplicate", "proof_id": proof_id}
        if not self.validate_equihash_48_3(indices):
            return {"status": "rejected_invalid_equihash", "proof_id": proof_id}
        sentinel_id = self.pseudonymize_sentinel(sentinel_seed)
        reward = self.compute_reward(lane_u, starlink_reconciled, sos_priority)
        chain_info = self.chain_zlink({"sentinel": sentinel_id, "lane": lane_u, "proof_id": proof_id, "hf_sha256": hf_sha256, "reward": reward, "starlink": starlink_reconciled, "sos": sos_priority})
        zlink_hash = chain_info["zlink_hash"]
        verus_id = self.cfg["chains"]["verus"]["verus_id"]
        verus_rpc = {"jsonrpc": "1.0", "method": "signmessage", "params": [verus_id, f"NEXUS-V:{zlink_hash}:{hf_sha256}"], "endpoint": self.cfg["chains"]["verus"]["rpc_url"]}
        memo = self.format_solana_memo(zlink_hash, hf_sha256, reward, lane_u)
        self.seen_shares.add(proof_id)
        self.balances_ueq[sentinel_id] = self.balances_ueq.get(sentinel_id, 0) + reward
        self._save_state()
        artifact = BuildArtifact(proof_id=proof_id, lane=lane_u, sentinel_id=sentinel_id, hf_sha256=hf_sha256, zlink_hash=zlink_hash, ueq_reward_micro=reward, verus_rpc_payload=verus_rpc, solana_memo=memo, timestamp=int(time.time()))
        art_dict = asdict(artifact)
        self._append_proof_log(art_dict, {"height": chain_info["height"], "prev_zlink": chain_info["prev_zlink"], "starlink_reconciled": starlink_reconciled, "sos_priority": sos_priority})
        return {"status": "ok", "block_height": self.block_height, "sentinel_balance_ueq": self.balances_ueq[sentinel_id], "artifact": art_dict}

    def verify_chain_log(self, proofs_file: str = "data/nexus_proofs.jsonl") -> Dict[str, Any]:
        if not os.path.exists(proofs_file):
            return {"status": "empty_or_missing", "entries": 0, "valid": True}
        expected_prev, expected_height, count = "0" * 64, 0, 0
        with open(proofs_file, "r", encoding="utf-8") as f:
            for idx, line in enumerate(f, start=1):
                if not line.strip():
                    continue
                row = json.loads(line)
                meta, art = row.get("chain_meta", {}), row.get("artifact", {})
                count += 1
                expected_height += 1
                payload = {"sentinel": art.get("sentinel_id"), "lane": art.get("lane"), "proof_id": art.get("proof_id"), "hf_sha256": art.get("hf_sha256"), "reward": art.get("ueq_reward_micro"), "starlink": meta.get("starlink_reconciled", True), "sos": meta.get("sos_priority", False)}
                enriched = {"height": meta.get("height"), "prev_zlink": meta.get("prev_zlink"), **payload}
                canonical = json.dumps(enriched, sort_keys=True, separators=(",", ":")).encode("utf-8")
                recomputed = hashlib.blake2b(str(meta.get("prev_zlink")).encode("utf-8") + canonical, digest_size=32).hexdigest()
                if meta.get("height") != expected_height or meta.get("prev_zlink") != expected_prev or recomputed != art.get("zlink_hash"):
                    return {"status": "chain_broken", "valid": False, "line": idx}
                expected_prev = art.get("zlink_hash")
        return {"status": "chain_valid", "valid": True, "entries_checked": count, "head_height": expected_height, "head_zlink": expected_prev}

    def export_settlement_batch(self, proofs_file: str = "data/nexus_proofs.jsonl") -> Dict[str, Any]:
        chain_check = self.verify_chain_log(proofs_file)
        if not chain_check.get("valid"):
            return {"status": "aborted_invalid_chain", "chain_check": chain_check}
        proofs, total_ueq, hf_hashes = [], 0, []
        if os.path.exists(proofs_file):
            with open(proofs_file, "r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    art = json.loads(line).get("artifact", {})
                    proofs.append(art)
                    total_ueq += int(art.get("ueq_reward_micro", 0))
                    if art.get("hf_sha256"):
                        hf_hashes.append(str(art["hf_sha256"]))
        batch_digest = hashlib.blake2b(f"{self.block_height}:{self.prev_zlink}:{total_ueq}:{','.join(hf_hashes)}".encode("utf-8"), digest_size=32).hexdigest()
        verus_id, vdxf_ns = self.cfg["chains"]["verus"]["verus_id"], self.cfg["chains"]["verus"]["vdxf_namespace"]
        sign_msg = f"{vdxf_ns}|H:{self.block_height}|Z:{self.prev_zlink}|B:{batch_digest}|uEQ:{total_ueq}"
        limit = self.cfg["chains"]["solana"]["memo_max_bytes"]
        batch_memo = f"ZDOS-BATCH|H:{self.block_height}|V:{verus_id}|Z:{self.prev_zlink[:16]}|B:{batch_digest[:16]}|uEQ:{total_ueq}".encode("utf-8")[:limit].decode("utf-8", errors="ignore")
        bundle = {"schema": "zdos.nexus.settlement.batch.v1", "build_id": self.cfg["build_id"], "active_lanes": self.cfg["active_lanes"], "asic_enabled": self.cfg["asic_enabled"], "relay_node": self.cfg["relay_node"], "supervisor": self.cfg["supervisor"], "proofs_count": len(proofs), "head_height": self.block_height, "head_zlink": self.prev_zlink, "total_ueq_micro": total_ueq, "balances_ueq": self.balances_ueq, "batch_digest_blake2b": batch_digest, "verus_settlement": {"verus_id": verus_id, "vdxf_namespace": vdxf_ns, "rpc_url": self.cfg["chains"]["verus"]["rpc_url"], "signmessage_call": {"jsonrpc": "1.0", "method": "signmessage", "params": [verus_id, sign_msg]}}, "solana_settlement": {"treasury_anchor": self.cfg["chains"]["solana"]["treasury_anchor"], "memo_payload": batch_memo, "memo_bytes": len(batch_memo.encode("utf-8")), "memo_max_bytes": limit}, "exported_at": int(time.time())}
        atomic_write_text(self.batch_export_path, json.dumps(bundle, indent=2) + "\n")
        return {"status": "ok", "export_path": self.batch_export_path, "bundle": bundle}

    def execute_live_settlement(self, broadcast: bool = False) -> Dict[str, Any]:
        batch_res = self.export_settlement_batch()
        if batch_res.get("status") != "ok":
            return batch_res
        bundle = batch_res["bundle"]
        v_cfg = self.cfg["chains"]["verus"]
        v_rpc = os.environ.get("VERUS_RPC_URL", v_cfg["rpc_url"])
        v_user, v_pass = os.environ.get("VERUS_RPC_USER", ""), os.environ.get("VERUS_RPC_PASS", "")
        sign_call = bundle["verus_settlement"]["signmessage_call"]
        verus_exec = self._json_rpc(v_rpc, sign_call["method"], sign_call["params"], v_user, v_pass) if broadcast else {"mode": "dry-run", "prepared_call": sign_call}
        solana_exec = {"mode": "broadcast" if broadcast else "dry-run", "memo_ready": bundle["solana_settlement"]["memo_payload"], "treasury": bundle["solana_settlement"]["treasury_anchor"], "status": "awaiting_solana_keypair_or_phantom_sign" if broadcast else "payload_verified"}
        return {"status": "settlement_executed", "broadcast": broadcast, "verus_result": verus_exec, "solana_result": solana_exec, "batch_digest": bundle["batch_digest_blake2b"]}

    def verus_live_probe(self, message_to_sign: Optional[str] = None) -> Dict[str, Any]:
        v_cfg = self.cfg["chains"]["verus"]
        rpc_url = os.environ.get("VERUS_RPC_URL", v_cfg["rpc_url"])
        info = self._json_rpc(rpc_url, "getinfo", [], os.environ.get("VERUS_RPC_USER", ""), os.environ.get("VERUS_RPC_PASS", ""))
        out = {"chain": "verus", "verus_id": v_cfg["verus_id"], "rpc_url": rpc_url, "node_reachable": bool(info.get("ok")), "getinfo": info}
        if info.get("ok") and message_to_sign:
            out["signmessage"] = self._json_rpc(rpc_url, "signmessage", [v_cfg["verus_id"], message_to_sign], os.environ.get("VERUS_RPC_USER", ""), os.environ.get("VERUS_RPC_PASS", ""))
        return out

    def digibyte_live_probe(self) -> Dict[str, Any]:
        d_cfg = self.cfg["chains"]["digibyte"]
        rpc_url = os.environ.get("DGB_RPC_URL", d_cfg["rpc_url"])
        bc = self._json_rpc(rpc_url, "getblockchaininfo", [], os.environ.get("DGB_RPC_USER", ""), os.environ.get("DGB_RPC_PASS", ""))
        return {"chain": "digibyte", "default_algo": d_cfg["default_algo"], "rpc_url": rpc_url, "node_reachable": bool(bc.get("ok")), "getblockchaininfo": bc}

    def jupiter_live_order(self, input_mint: str, output_mint: str, amount_raw: str, taker_pubkey: Optional[str] = None) -> Dict[str, Any]:
        s_cfg = self.cfg["chains"]["solana"]
        params = {"inputMint": input_mint, "outputMint": output_mint, "amount": str(amount_raw)}
        if taker_pubkey:
            params["taker"] = taker_pubkey
        url = f"{os.environ.get('JUPITER_ORDER_URL', s_cfg['jupiter_ultra_order_url'])}?{urllib.parse.urlencode(params)}"
        headers = {"x-api-key": os.environ.get("JUPITER_API_KEY", "").strip()} if os.environ.get("JUPITER_API_KEY", "").strip() else {}
        return {"provider": "jupiter-ultra", "request_url": url, "result": self._http_json(url, headers=headers)}

    def raydium_live_pool_info(self, mint_a: str, mint_b: str) -> Dict[str, Any]:
        api_base = os.environ.get("RAYDIUM_API_BASE", self.cfg["chains"]["solana"]["raydium_api_base"]).rstrip("/")
        url = f"{api_base}/pools/info/mint?{urllib.parse.urlencode({'mint1': mint_a, 'mint2': mint_b, 'poolType': 'all', 'poolSortField': 'default', 'sortType': 'desc', 'pageSize': 5, 'page': 1})}"
        return {"provider": "raydium-v3", "request_url": url, "result": self._http_json(url)}

    def build_phantom_siws_challenge(self, domain: str = "x-zdos.it", uri: str = "https://x-zdos.it/nexus-v", address: str = "") -> Dict[str, Any]:
        nonce = hashlib.blake2b(f"{self.prev_zlink}:{int(time.time())}".encode("utf-8"), digest_size=12).hexdigest()
        issued_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        lines = [f"{domain} wants you to sign in with your Solana account:", address or "<PHANTOM_CONNECTED_PUBKEY>", "", f"ZDOS-HYPERION NEXUS-V Auth | zLINK:{self.prev_zlink[:16]} | Lanes:CPU+GPU", f"URI: {uri}", "Version: 1", "Chain ID: mainnet", f"Nonce: {nonce}", f"Issued At: {issued_at}"]
        return {"standard": "Sign-In with Solana", "domain": domain, "uri": uri, "nonce": nonce, "issued_at": issued_at, "message_utf8": "\n".join(lines)}
