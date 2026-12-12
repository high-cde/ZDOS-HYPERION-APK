import hashlib
import hmac
import json
import time
from typing import Any, Dict, List, Optional

from src.zdos_internal_chain import ZDOSInternalChain


class ZDOSSovereignChain(ZDOSInternalChain):
    """Estende ZDOSInternalChain con permessi firmati (capability_grant) e checkpoint di stato tra nodi."""

    def __init__(
        self,
        path: str = "data/zdos_internal_chain.json",
        authority_secret: str = "zdos-sovereign-local-authority-v1",
    ) -> None:
        self.authority_secret = authority_secret.encode("utf-8")
        super().__init__(path=path)

    def _sign_capability(self, cap_payload: Dict[str, Any]) -> str:
        canonical = json.dumps(cap_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hmac.new(self.authority_secret, canonical, hashlib.sha256).hexdigest()

    def grant_capability(
        self,
        subject: str,
        capabilities: List[str],
        ttl_seconds: int = 86400,
        issued_by: str = "K.I.R.A.",
        relay_node: str = "Pragone-01",
    ) -> Dict[str, Any]:
        now = int(time.time())
        cap_payload = {
            "subject": subject,
            "capabilities": sorted(set(capabilities)),
            "issued_by": issued_by,
            "issued_at": now,
            "expires_at": now + int(ttl_seconds),
        }
        cap_payload["signature"] = self._sign_capability(cap_payload)
        return self.append_block(
            kind="capability_grant",
            data=cap_payload,
            credit_delta={},
            relay_node=relay_node,
            supervisor=issued_by,
        )

    def verify_capability_signature(self, block: Dict[str, Any]) -> bool:
        if block.get("kind") != "capability_grant":
            return False
        data = dict(block.get("data", {}))
        sig = data.pop("signature", None)
        if not isinstance(sig, str):
            return False
        expected = self._sign_capability(data)
        return hmac.compare_digest(sig, expected)

    def active_capabilities(self, subject: str, at_ts: Optional[int] = None) -> List[str]:
        ts = int(time.time()) if at_ts is None else int(at_ts)
        granted: List[str] = []
        for blk in self.chain:
            if blk.get("kind") != "capability_grant":
                continue
            if not self.verify_capability_signature(blk):
                continue
            d = blk.get("data", {})
            if d.get("subject") != subject:
                continue
            if int(d.get("issued_at", 0)) <= ts <= int(d.get("expires_at", 0)):
                for cap in d.get("capabilities", []):
                    if cap not in granted:
                        granted.append(cap)
        return granted

    @staticmethod
    def compute_state_root(node_id: str, snapshot: Dict[str, Any]) -> str:
        payload = {"node_id": node_id, "snapshot": snapshot}
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def record_checkpoint(
        self,
        node_id: str,
        peers: List[str],
        snapshot: Dict[str, Any],
        relay_node: str = "Pragone-01",
        supervisor: str = "K.I.R.A.",
    ) -> Dict[str, Any]:
        state_root = self.compute_state_root(node_id, snapshot)
        checkpoint_data = {
            "node_id": node_id,
            "peers": sorted(set(peers)),
            "state_root": state_root,
            "snapshot": snapshot,
            "checkpoint_ts": int(time.time()),
        }
        return self.append_block(
            kind="state_checkpoint",
            data=checkpoint_data,
            credit_delta={node_id: 1},
            relay_node=relay_node,
            supervisor=supervisor,
        )

    def latest_checkpoint(self, node_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        for blk in reversed(self.chain):
            if blk.get("kind") != "state_checkpoint":
                continue
            if node_id is None or blk.get("data", {}).get("node_id") == node_id:
                return blk
        return None


if __name__ == "__main__":
    ext = ZDOSSovereignChain()
    cap_blk = ext.grant_capability(
        subject="node:cubit-01",
        capabilities=["state:sync", "proof:relay"],
        ttl_seconds=86400,
    )
    cp_blk = ext.record_checkpoint(
        node_id="Pragone-01",
        peers=["node:cubit-01", "vps:5.189.180.13", "kira:local"],
        snapshot={
            "build_id": "NEXUS-V-AUTOBUILD-07",
            "zlink_height": 35,
            "vrsc_rpc_port": 27486,
            "ccminer_port": 4068,
        },
    )
    print(
        json.dumps(
            {
                "chain_verify": ext.verify(),
                "cap_block_height": cap_blk["height"],
                "cap_sig_valid": ext.verify_capability_signature(cap_blk),
                "cubit_active_caps": ext.active_capabilities("node:cubit-01"),
                "checkpoint_height": cp_blk["height"],
                "checkpoint_state_root": cp_blk["data"]["state_root"],
                "credits": ext.credits,
            },
            indent=2,
        )
    )
