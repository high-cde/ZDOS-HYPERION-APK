#!/usr/bin/env python3
import hashlib, json, time
from typing import Any, Dict, List
from src.nexus_core import atomic_write_text

class ZDomHybridEngine:
    def __init__(self, state_path: str = "data/zdom_hybrid_state.json", verus_weight: float = 0.75, sha256_weight: float = 0.25):
        self.state_path = state_path
        self.verus_weight = verus_weight
        self.sha256_weight = sha256_weight
        self.height = 0
        self.prev_hash = "0" * 64
        self.blocks: List[Dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        try:
            with open(self.state_path, "r", encoding="utf-8") as f:
                st = json.load(f)
            self.height = int(st.get("height", 0))
            self.prev_hash = st.get("prev_hash", "0" * 64)
            self.blocks = st.get("blocks", [])
        except FileNotFoundError:
            pass

    def _save(self) -> None:
        atomic_write_text(
            self.state_path,
            json.dumps(
                {"height": self.height, "prev_hash": self.prev_hash, "blocks": self.blocks[-50:]},
                indent=2,
            )
            + "\n",
        )

    @staticmethod
    def sha256_work_score(header_hex: str, nonce_hex: str) -> float:
        digest = hashlib.sha256(f"{header_hex}:{nonce_hex}".encode("utf-8")).digest()
        leading_zeros = 0
        for b in digest:
            if b == 0:
                leading_zeros += 8
            else:
                leading_zeros += 8 - b.bit_length()
                break
        return float(max(1, leading_zeros))

    @staticmethod
    def verus_external_score(verus_hash_hex: str, external_source: str, verified: bool) -> float:
        if not verified or not verus_hash_hex:
            return 0.0
        h = hashlib.blake2b(f"{external_source}:{verus_hash_hex}".encode("utf-8"), digest_size=16).hexdigest()
        val = int(h[:8], 16) / float(0xFFFFFFFF)
        return round(10.0 + val * 90.0, 4)

    def seal_hybrid_block(
        self,
        miner_wallet: str,
        sha256_header_hex: str,
        sha256_nonce_hex: str,
        verus_hash_hex: str,
        external_source: str = "vrsc-verushash-2.2",
        external_verified: bool = True,
        zlink_anchor: str = "",
        hf_sha256: str = "",
    ) -> Dict[str, Any]:
        sha_score = self.sha256_work_score(sha256_header_hex, sha256_nonce_hex)
        verus_score = self.verus_external_score(verus_hash_hex, external_source, external_verified)
        dominance_ratio = round((self.verus_weight * verus_score) / max(0.0001, self.sha256_weight * sha_score), 4)
        external_dominant = bool(external_verified and (self.verus_weight * verus_score) >= (self.sha256_weight * sha_score))

        self.height += 1
        prev = self.prev_hash
        payload = {
            "height": self.height,
            "prev_hash": prev,
            "miner_wallet": miner_wallet,
            "sha256_header": sha256_header_hex,
            "sha256_nonce": sha256_nonce_hex,
            "verus_hash": verus_hash_hex,
            "external_source": external_source,
            "external_verified": external_verified,
            "external_dominant": external_dominant,
            "dominance_ratio": dominance_ratio,
            "zlink_anchor": zlink_anchor,
            "hf_sha256": hf_sha256,
            "ts": int(time.time()),
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        block_hash = hashlib.sha256(prev.encode("utf-8") + canonical).hexdigest()
        block = {**payload, "block_hash": block_hash, "sha256_score": sha_score, "verus_external_score": verus_score}
        self.prev_hash = block_hash
        self.blocks.append(block)
        self._save()
        return {"status": "ok", "block": block}
