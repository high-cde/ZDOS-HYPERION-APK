import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict


def fetch_xmr_rpc_info(
    rpc_url: str | None = None,
    timeout: float = 2.5,
) -> Dict[str, Any]:
    url = rpc_url or os.environ.get("XMR_RPC_URL", "http://127.0.0.1:18081/json_rpc")
    payload = json.dumps({"jsonrpc": "2.0", "id": "zdos-xmr", "method": "get_info"}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            parsed = json.loads(raw)
            res = parsed.get("result", {})
            return {
                "reachable": True,
                "endpoint": url,
                "height": res.get("height"),
                "target_height": res.get("target_height"),
                "synchronized": res.get("synchronized"),
                "hash_rate": res.get("hash_rate", 0),
                "wide_hash_rate": res.get("wide_hash_rate"),
            }
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        return {
            "reachable": False,
            "endpoint": url,
            "error": str(exc),
        }


if __name__ == "__main__":
    print(json.dumps(fetch_xmr_rpc_info(), indent=2))
