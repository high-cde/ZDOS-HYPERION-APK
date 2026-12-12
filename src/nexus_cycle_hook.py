import json
import os
from typing import Any, Dict

from src.zdos_chain_ext import ZDOSSovereignChain
from src.xmr_telemetry_bridge import fetch_xmr_rpc_info


def _last_batch_digest(chain: ZDOSSovereignChain) -> str | None:
    for blk in reversed(chain.chain):
        if blk.get("kind") == "nexus_batch_attestation":
            return blk.get("data", {}).get("batch_digest_blake2b")
    return None


def sync_once(
    export_path: str = "data/nexus_batch_export.json",
    chain_path: str = "data/zdos_internal_chain.json",
    include_xmr: bool = True,
    checkpoint: bool = False,
) -> Dict[str, Any]:
    chain = ZDOSSovereignChain(path=chain_path)

    if not os.path.exists(export_path):
        return {"status": "missing_export", "path": export_path, "verify": chain.verify()}

    with open(export_path, "r", encoding="utf-8") as f:
        exp = json.load(f)

    digest = exp.get("batch_digest_blake2b")
    prev_digest = _last_batch_digest(chain)

    result: Dict[str, Any] = {
        "build_id": exp.get("build_id"),
        "head_height": exp.get("head_height"),
        "batch_digest_blake2b": digest,
    }

    if digest and digest != prev_digest:
        blk = chain.append_block(
            kind="nexus_batch_attestation",
            data={
                "build_id": exp.get("build_id"),
                "head_height": exp.get("head_height"),
                "head_zlink": exp.get("head_zlink"),
                "batch_digest_blake2b": digest,
                "total_ueq_micro": exp.get("total_ueq_micro"),
            },
            credit_delta={"Pragone-01": 1},
            relay_node=exp.get("relay_node", "Pragone-01"),
            supervisor=exp.get("supervisor", "K.I.R.A."),
        )
        result["attestation"] = {"appended": True, "height": blk["height"], "block_hash": blk["block_hash"]}
    else:
        result["attestation"] = {"appended": False, "reason": "duplicate_digest"}

    if include_xmr:
        result["xmr_telemetry"] = fetch_xmr_rpc_info()

    if checkpoint:
        cp = chain.record_checkpoint(
            node_id=exp.get("relay_node", "Pragone-01"),
            peers=["node:cubit-01", "vps:5.189.180.13", "kira:local"],
            snapshot={
                "build_id": exp.get("build_id"),
                "head_height": exp.get("head_height"),
                "batch_digest_blake2b": digest,
                "total_ueq_micro": exp.get("total_ueq_micro"),
            },
            relay_node=exp.get("relay_node", "Pragone-01"),
            supervisor=exp.get("supervisor", "K.I.R.A."),
        )
        result["checkpoint"] = {"height": cp["height"], "state_root": cp["data"]["state_root"]}

    result["chain_verify"] = chain.verify()
    return result


if __name__ == "__main__":
    print(json.dumps(sync_once(include_xmr=True, checkpoint=False), indent=2))
