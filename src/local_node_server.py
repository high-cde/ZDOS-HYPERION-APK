#!/usr/bin/env python3
import json, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from src.nexus_core import NexusAutobuildEngine

class NexusRequestHandler(BaseHTTPRequestHandler):
    engine = None
    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.send_header("Access-Control-Allow-Origin", "*"); self.end_headers(); self.wfile.write(body)
    def _send_html(self, code: int, html_text: str) -> None:
        body = html_text.encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path); path = parsed.path; qs = urllib.parse.parse_qs(parsed.query)
        if path in ("/", "/ui", "/bridge"):
            ui_file = Path("ui/bridge_deck.html")
            self._send_html(200, ui_file.read_text(encoding="utf-8")) if ui_file.exists() else self._send_json(404, {"error": "bridge_deck.html not found"})
            return
        if path in ("/znode/launcher/api/u/eq/info", "/api/ueq/info"):
            self._send_json(200, {"build_id": self.engine.cfg["build_id"], "algo": self.engine.cfg["ueq"]["algo"], "active_lanes": self.engine.cfg["active_lanes"], "asic_enabled": self.engine.cfg["asic_enabled"], "block_height": self.engine.block_height, "prev_zlink": self.engine.prev_zlink, "seen_shares_count": len(self.engine.seen_shares), "balances_ueq": self.engine.balances_ueq}); return
        if path == "/api/hf/manifest":
            try:
                with open("data/hf_manifest.json", "r", encoding="utf-8") as f: self._send_json(200, json.load(f))
            except FileNotFoundError: self._send_json(404, {"error": "hf_manifest.json not found"})
            return
        if path == "/api/chain/verify": self._send_json(200, self.engine.verify_chain_log()); return
        if path == "/api/batch/export":
            res = self.engine.export_settlement_batch()
            self._send_json(200 if res.get("status") == "ok" else 409, res); return
        if path == "/api/settle":
            bcast = qs.get("broadcast", ["0"])[0] == "1"
            self._send_json(200, self.engine.execute_live_settlement(broadcast=bcast)); return
        if path == "/api/phantom/challenge": self._send_json(200, self.engine.build_phantom_siws_challenge(address=qs.get("address", [""])[0])); return
        if path == "/api/jupiter/order": self._send_json(200, self.engine.jupiter_live_order(qs.get("inputMint", ["So11111111111111111111111111111111111111112"])[0], qs.get("outputMint", ["EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"])[0], qs.get("amount", ["10000000"])[0], qs.get("taker", [None])[0])); return
        if path == "/api/raydium/pools": self._send_json(200, self.engine.raydium_live_pool_info(qs.get("mintA", ["So11111111111111111111111111111111111111112"])[0], qs.get("mintB", ["EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"])[0])); return
        if path == "/api/verus/probe": self._send_json(200, self.engine.verus_live_probe(qs.get("msg", [None])[0])); return
        if path == "/api/digibyte/probe": self._send_json(200, self.engine.digibyte_live_probe()); return
        self._send_json(200, {"service": "ZDOS-NEXUS-V Local Termux Node"})
    def do_POST(self) -> None:
        if urllib.parse.urlparse(self.path).path == "/api/salvage":
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            data = json.loads(raw.decode("utf-8")) if raw else {}
            res = self.engine.process_share(lane=data.get("lane", "CPU"), sentinel_seed=data.get("sentinel_seed", "TERMUX-HTTP-01"), header_hex=data.get("header_hex", "20000000"), nonce_hex=data.get("nonce_hex", "00000001"), solution_hex=data.get("solution_hex", "aabbccdd"), indices=data.get("indices", [1, 2, 3, 4, 5, 6, 7, 8]), hf_sha256=data.get("hf_sha256", "0" * 64), starlink_reconciled=bool(data.get("starlink_reconciled", True)), sos_priority=bool(data.get("sos_priority", False)))
            self._send_json(200 if res.get("status") == "ok" else 422, res); return
        self._send_json(404, {"error": "Endpoint not found"})
    def log_message(self, format: str, *args) -> None: return

def run_server(config_path: str = "config/autobuild.json") -> None:
    engine = NexusAutobuildEngine(config_path)
    host, port = engine.cfg["local_server"]["host"], int(engine.cfg["local_server"]["port"])
    NexusRequestHandler.engine = engine
    server = ThreadingHTTPServer((host, port), NexusRequestHandler)
    print(f"[NEXUS-V] Local Termux Node listening on http://{host}:{port}")
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__ == "__main__": run_server()
