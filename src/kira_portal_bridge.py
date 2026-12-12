import json
import os
import time
from typing import Any, Dict

from src.zdos_wallet import ZDOSWallet
from src.zdos_chain_ext import ZDOSSovereignChain


def build_portal_state(
    base_dir: str = ".",
    out_rel: str = "data/kira_portal_state.json",
) -> Dict[str, Any]:
    wallet_path = os.path.join(base_dir, "data/zdos_wallet.json")
    chain_path = os.path.join(base_dir, "data/zdos_internal_chain.json")
    spec_path = os.path.join(base_dir, "data/zdos_vrsc_currency_spec.json")
    export_path = os.path.join(base_dir, "data/nexus_batch_export.json")
    assets_path = os.path.join(base_dir, "config/supported_assets.json")

    wallet = ZDOSWallet(
        wallet_path=wallet_path,
        chain_path=chain_path,
        export_path=export_path,
        spec_path=spec_path,
    )
    chain = ZDOSSovereignChain(path=chain_path)

    def _read_json(p: str) -> Dict[str, Any]:
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}

    exp = _read_json(export_path)
    spec = _read_json(spec_path)
    assets = _read_json(assets_path)

    state: Dict[str, Any] = {
        "schema": "zdos.kira.portal_bridge.v1",
        "updated_at": int(time.time()),
        "workspace_dir": os.path.abspath(base_dir),
        "paths": {
            "wallet": os.path.abspath(wallet_path),
            "internal_chain": os.path.abspath(chain_path),
            "vrsc_currency_spec": os.path.abspath(spec_path),
            "nexus_batch_export": os.path.abspath(export_path),
            "supported_assets": os.path.abspath(assets_path),
        },
        "wallet_status": wallet.status(),
        "internal_chain": {
            "verify": chain.verify(),
            "credits": chain.credits,
            "blocks_count": len(chain.chain),
            "latest_checkpoint": chain.latest_checkpoint(),
        },
        "nexus_batch": {
            "build_id": exp.get("build_id"),
            "head_height": exp.get("head_height"),
            "batch_digest_blake2b": exp.get("batch_digest_blake2b"),
            "total_ueq_micro": exp.get("total_ueq_micro", 0),
        },
        "zdosvrsc_spec": {
            "zlang_spec_sha256": spec.get("zlang_spec_sha256"),
            "spec_readiness": spec.get("spec_readiness", {}),
            "broadcast_ready": spec.get("broadcast_ready", False),
        },
        "supported_assets_summary": {
            "solana_count": len(assets.get("solana_spl_token2022", {}).get("native_ecosystem", []))
            + len(assets.get("solana_spl_token2022", {}).get("liquidity_and_anchor", []))
            + len(assets.get("solana_spl_token2022", {}).get("depin_and_infra", [])),
            "verus_assets": assets.get("verus_pbaas_vdxf", {}).get("assets", []),
            "pow_lanes": assets.get("pow_lanes_bridge", {}).get("active_lanes", []),
        },
    }

    out_path = os.path.join(base_dir, out_rel)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, out_path)
    return state


if __name__ == "__main__":
    print(json.dumps(build_portal_state("."), indent=2))
