import hashlib
import json
import os
import re
from typing import Any, Dict

from src.zdos_chain_ext import ZDOSSovereignChain


def parse_simple_zlang_asset(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        lines = [line.strip() for line in f if line.strip() and not line.strip().startswith("#")]

    spec: Dict[str, Any] = {
        "meta": {},
        "verus_currency": {"preallocations": {}},
        "attestation": {},
    }
    section = "meta"
    in_prealloc = False

    for line in lines:
        if line.startswith("ASSET ") and line.endswith("{"):
            spec["asset_symbol"] = line[len("ASSET ") : -1].strip()
            section = "meta"
            continue
        if line == "}":
            if in_prealloc:
                in_prealloc = False
            else:
                section = "meta"
            continue
        if line.endswith("{"):
            sec_name = line[:-1].strip()
            if sec_name.startswith("verus_currency"):
                section = "verus_currency"
            elif sec_name.startswith("attestation"):
                section = "attestation"
            continue
        if line.startswith("preallocations:") and line.endswith("{"):
            in_prealloc = True
            continue

        if ":" not in line:
            continue
        key, raw_val = [part.strip() for part in line.split(":", 1)]
        raw_val = raw_val.rstrip(",")

        if in_prealloc:
            actor = key.strip('"')
            try:
                val: Any = int(raw_val)
            except ValueError:
                val = float(raw_val)
            spec["verus_currency"]["preallocations"][actor] = val
            continue

        if raw_val.startswith('"') and raw_val.endswith('"'):
            parsed_val: Any = raw_val[1:-1]
        elif raw_val.lower() in ("true", "false"):
            parsed_val = raw_val.lower() == "true"
        elif raw_val.startswith("[") and raw_val.endswith("]"):
            items = [x.strip().strip('"') for x in raw_val[1:-1].split(",") if x.strip()]
            parsed_val = items
        elif re.fullmatch(r"-?\d+", raw_val):
            parsed_val = int(raw_val)
        else:
            parsed_val = raw_val

        if section == "meta":
            spec["meta"][key] = parsed_val
        elif section == "verus_currency":
            spec["verus_currency"][key] = parsed_val
        elif section == "attestation":
            spec["attestation"][key] = parsed_val

    canonical = json.dumps(spec, sort_keys=True, separators=(",", ":")).encode("utf-8")
    spec["zlang_spec_sha256"] = hashlib.sha256(canonical).hexdigest()
    return spec


def _evaluate_readiness(
    attestation: Dict[str, Any],
    chain_valid: bool,
    export_path: str,
) -> Dict[str, Any]:
    min_ueq = int(attestation.get("min_ueq_micro", 0))
    min_zlink = int(attestation.get("min_zlink_height", 0))
    req_chain = bool(attestation.get("require_internal_chain_valid", True))
    req_zlink = bool(attestation.get("require_zlink_valid", True))

    exp: Dict[str, Any] = {}
    if os.path.exists(export_path):
        with open(export_path, "r", encoding="utf-8") as f:
            exp = json.load(f)

    actual_ueq = int(exp.get("total_ueq_micro", 0))
    actual_zlink = int(exp.get("head_height", 0))
    has_zlink = bool(exp.get("head_zlink")) and bool(exp.get("batch_digest_blake2b"))

    checks = {
        "internal_chain_ok": (not req_chain) or chain_valid,
        "zlink_proof_ok": (not req_zlink) or has_zlink,
        "min_ueq_met": actual_ueq >= min_ueq,
        "min_zlink_height_met": actual_zlink >= min_zlink,
    }
    return {
        "all_checks_passed": all(checks.values()),
        "checks": checks,
        "observed": {
            "total_ueq_micro": actual_ueq,
            "head_height": actual_zlink,
        },
        "thresholds": {
            "min_ueq_micro": min_ueq,
            "min_zlink_height": min_zlink,
        },
    }


def build_verus_definecurrency_payload(
    zlang_path: str = "zlang/zdos_vrsc_asset.zlang",
    chain_path: str = "data/zdos_internal_chain.json",
    export_path: str = "data/nexus_batch_export.json",
    out_path: str = "data/zdos_vrsc_currency_spec.json",
) -> Dict[str, Any]:
    spec = parse_simple_zlang_asset(zlang_path)
    chain = ZDOSSovereignChain(path=chain_path)
    chain_status = chain.verify()
    chain_valid = bool(chain_status.get("valid", False))

    vc = spec["verus_currency"]
    define_params: Dict[str, Any] = {
        "name": vc.get("name", spec.get("asset_symbol", "ZDOSVRSC")),
        "options": vc.get("options", 32),
        "proofprotocol": vc.get("proofprotocol", 1),
    }
    prealloc_nonzero = {
        k: v for k, v in (vc.get("preallocations") or {}).items() if v and v > 0
    }
    if prealloc_nonzero:
        define_params["preallocations"] = [prealloc_nonzero]

    readiness = _evaluate_readiness(spec["attestation"], chain_valid, export_path)

    bundle = {
        "schema": "zdos.zlang.verus_currency_spec.v1",
        "zlang_spec_sha256": spec["zlang_spec_sha256"],
        "internal_chain_valid": chain_valid,
        "internal_chain_head": chain_status.get("head_hash"),
        "meta": spec["meta"],
        "attestation": spec["attestation"],
        "spec_readiness": readiness,
        "verus_rpc_draft": {
            "jsonrpc": "1.0",
            "id": "zdos-definecurrency",
            "method": "definecurrency",
            "params": [define_params],
        },
        "broadcast_ready": False,
        "note": "Resta broadcast_ready=false finche' PBaaS non e' attivo sul nodo VRSC sincronizzato e non confermi i parametri finali.",
    }

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(bundle, f, indent=2)
    return bundle


if __name__ == "__main__":
    print(json.dumps(build_verus_definecurrency_payload(), indent=2))
