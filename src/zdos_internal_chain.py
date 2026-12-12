import hashlib
import json
import os
import time
from typing import Any, Dict, List


class ZDOSInternalChain:
    """Catena interna ZDOS orientata a prove, stato e contabilità di esecuzione (non speculativa)."""

    def __init__(self, path: str = "data/zdos_internal_chain.json") -> None:
        self.path = path
        self.chain: List[Dict[str, Any]] = []
        self.credits: Dict[str, int] = {}
        self._load_or_init()

    @staticmethod
    def _hash_block(block: Dict[str, Any]) -> str:
        body = {
            "height": block["height"],
            "timestamp": block["timestamp"],
            "prev_hash": block["prev_hash"],
            "kind": block["kind"],
            "relay_node": block["relay_node"],
            "supervisor": block["supervisor"],
            "data": block["data"],
            "credit_delta": block["credit_delta"],
        }
        raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def _load_or_init(self) -> None:
        if os.path.exists(self.path):
            with open(self.path, "r", encoding="utf-8") as f:
                state = json.load(f)
            self.chain = state.get("chain", [])
            self.credits = state.get("credits", {})
            if self.chain:
                return

        genesis = {
            "height": 0,
            "timestamp": int(time.time()),
            "prev_hash": "0" * 64,
            "kind": "genesis",
            "relay_node": "Pragone-01",
            "supervisor": "K.I.R.A.",
            "data": {"model": "sovereign-proof-ledger", "web3_coin_mode": False},
            "credit_delta": {},
        }
        genesis["block_hash"] = self._hash_block(genesis)
        self.chain = [genesis]
        self.credits = {}
        self.save()

    def append_block(
        self,
        kind: str,
        data: Dict[str, Any],
        credit_delta: Dict[str, int] | None = None,
        relay_node: str = "Pragone-01",
        supervisor: str = "K.I.R.A.",
    ) -> Dict[str, Any]:
        prev = self.chain[-1]
        delta = credit_delta or {}
        block = {
            "height": prev["height"] + 1,
            "timestamp": int(time.time()),
            "prev_hash": prev["block_hash"],
            "kind": kind,
            "relay_node": relay_node,
            "supervisor": supervisor,
            "data": data,
            "credit_delta": delta,
        }
        block["block_hash"] = self._hash_block(block)

        for actor, amt in delta.items():
            self.credits[actor] = self.credits.get(actor, 0) + int(amt)

        self.chain.append(block)
        self.save()
        return block

    def verify(self) -> Dict[str, Any]:
        if not self.chain:
            return {"valid": False, "reason": "empty_chain"}
        for idx, blk in enumerate(self.chain):
            expected_hash = self._hash_block(blk)
            if blk.get("block_hash") != expected_hash:
                return {"valid": False, "height": idx, "reason": "hash_mismatch"}
            if idx == 0:
                if blk.get("prev_hash") != "0" * 64 or blk.get("height") != 0:
                    return {"valid": False, "height": 0, "reason": "invalid_genesis"}
            else:
                prev = self.chain[idx - 1]
                if blk.get("prev_hash") != prev.get("block_hash"):
                    return {"valid": False, "height": idx, "reason": "broken_link"}
                if blk.get("height") != prev.get("height") + 1:
                    return {"valid": False, "height": idx, "reason": "invalid_height"}
        return {
            "valid": True,
            "height": self.chain[-1]["height"],
            "head_hash": self.chain[-1]["block_hash"],
            "blocks_count": len(self.chain),
        }

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "chain_id": "zdos-sovereign-internal-v1",
                    "credits": self.credits,
                    "chain": self.chain,
                },
                f,
                indent=2,
            )
        os.replace(tmp, self.path)


if __name__ == "__main__":
    chain = ZDOSInternalChain()
    export_path = "data/nexus_batch_export.json"
    batch_data: Dict[str, Any] = {"source": "manual_init"}
    if os.path.exists(export_path):
        with open(export_path, "r", encoding="utf-8") as f:
            exp = json.load(f)
        batch_data = {
            "build_id": exp.get("build_id"),
            "head_height": exp.get("head_height"),
            "head_zlink": exp.get("head_zlink"),
            "batch_digest_blake2b": exp.get("batch_digest_blake2b"),
            "total_ueq_micro": exp.get("total_ueq_micro"),
        }

    blk = chain.append_block(
        kind="nexus_batch_attestation",
        data=batch_data,
        credit_delta={"Pragone-01": 1},
    )
    print(json.dumps({"appended_height": blk["height"], "block_hash": blk["block_hash"], "verify": chain.verify()}, indent=2))
