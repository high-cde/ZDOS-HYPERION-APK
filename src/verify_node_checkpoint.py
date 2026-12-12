import argparse
import json
import os
from typing import Any, Dict, Optional

from src.zdos_chain_ext import ZDOSSovereignChain


def build_local_snapshot_from_workspace(
    export_path: str = "data/nexus_batch_export.json",
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    snap: Dict[str, Any] = {}
    if os.path.exists(export_path):
        with open(export_path, "r", encoding="utf-8") as f:
            exp = json.load(f)
        snap = {
            "build_id": exp.get("build_id"),
            "head_height": exp.get("head_height"),
            "batch_digest_blake2b": exp.get("batch_digest_blake2b"),
            "total_ueq_micro": exp.get("total_ueq_micro"),
        }
    if extra:
        snap.update(extra)
    return snap


def diff_snapshots(expected: Dict[str, Any], actual: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    all_keys = sorted(set(expected.keys()) | set(actual.keys()))
    diffs: Dict[str, Dict[str, Any]] = {}
    for k in all_keys:
        if expected.get(k) != actual.get(k):
            diffs[k] = {
                "checkpoint": expected.get(k),
                "local": actual.get(k),
            }
    return diffs


def verify_against_latest_checkpoint(
    chain_path: str = "data/zdos_internal_chain.json",
    node_id: Optional[str] = None,
    local_snapshot: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    chain = ZDOSSovereignChain(path=chain_path)
    chain_check = chain.verify()
    if not chain_check.get("valid"):
        return {
            "matched": False,
            "reason": "invalid_internal_chain",
            "chain_verify": chain_check,
        }

    cp = chain.latest_checkpoint(node_id=node_id)
    if not cp:
        return {
            "matched": False,
            "reason": "no_checkpoint_found",
            "node_id_filter": node_id,
            "chain_verify": chain_check,
        }

    cp_data = cp.get("data", {})
    cp_node_id = cp_data.get("node_id", "Pragone-01")
    expected_root = cp_data.get("state_root")
    expected_snapshot = cp_data.get("snapshot", {})

    actual_snapshot = (
        local_snapshot
        if local_snapshot is not None
        else build_local_snapshot_from_workspace()
    )
    computed_root = chain.compute_state_root(cp_node_id, actual_snapshot)
    matched = (computed_root == expected_root) and (expected_snapshot == actual_snapshot)

    return {
        "matched": matched,
        "checkpoint_height": cp.get("height"),
        "checkpoint_node_id": cp_node_id,
        "peers": cp_data.get("peers", []),
        "expected_state_root": expected_root,
        "computed_state_root": computed_root,
        "diffs": {} if matched else diff_snapshots(expected_snapshot, actual_snapshot),
        "chain_verify": chain_check,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verifica se lo stato locale di un nodo corrisponde all'ultimo state_checkpoint."
    )
    parser.add_argument(
        "--chain",
        default="data/zdos_internal_chain.json",
        help="Percorso del file zdos_internal_chain.json",
    )
    parser.add_argument(
        "--node-id",
        default=None,
        help="Filtra l'ultimo checkpoint per uno specifico node_id (opzionale)",
    )
    parser.add_argument(
        "--snapshot-file",
        default=None,
        help="File JSON contenente lo snapshot locale del secondo nodo (opzionale)",
    )
    args = parser.parse_args()

    snap_override: Optional[Dict[str, Any]] = None
    if args.snapshot_file:
        with open(args.snapshot_file, "r", encoding="utf-8") as f:
            snap_override = json.load(f)

    report = verify_against_latest_checkpoint(
        chain_path=args.chain,
        node_id=args.node_id,
        local_snapshot=snap_override,
    )
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report.get("matched") else 1)


if __name__ == "__main__":
    main()
