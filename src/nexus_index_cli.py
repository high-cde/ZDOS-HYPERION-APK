#!/usr/bin/env python3
"""
ZDOS-HYPERION • CONSOLE FARM — Index UI CLI
Stile dark neon-cyan/emerald/amber con collegamento diretto a https://swap.x-zdos.it/
e diagnostica/collegamento agli endpoint e file di stato attivi.
"""

import argparse
import base64
import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

ROOT_SITE_URL = "https://x-zdos.it/"
SWAP_URL = "https://swap.x-zdos.it/"
FARM_WEB_URL = "https://x-zdos.it/znode/farm/"

DEFAULT_NEXUS_DIR = "/data/data/com.termux/files/home/zdos_nexus_v_autobuild_07"
DEFAULT_PORTAL_STATE = os.path.join(DEFAULT_NEXUS_DIR, "data/kira_portal_state.json")
DEFAULT_WALLET_FILE = os.path.join(DEFAULT_NEXUS_DIR, "data/zdos_wallet.json")
DEFAULT_CHAIN_FILE = os.path.join(DEFAULT_NEXUS_DIR, "data/zdos_internal_chain.json")
DEFAULT_VERUS_ENV = os.path.join(DEFAULT_NEXUS_DIR, "config/verus_rpc.env")

# ANSI palette ispirata a ZDOS-HYPERION Console Farm
RST = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
CYAN = "\033[96m"
TEAL = "\033[36m"
GREEN = "\033[92m"
AMBER = "\033[93m"
RED = "\033[91m"
MAGENTA = "\033[95m"
BLUE = "\033[94m"
WHITE = "\033[97m"


def _read_json_safe(path: str) -> Optional[Dict[str, Any]]:
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _load_verus_env() -> Dict[str, str]:
    env = {
        "VERUS_RPC_URL": os.environ.get("VERUS_RPC_URL", "http://127.0.0.1:27486"),
        "VERUS_RPC_USER": os.environ.get("VERUS_RPC_USER", ""),
        "VERUS_RPC_PASS": os.environ.get("VERUS_RPC_PASS", ""),
    }
    if os.path.exists(DEFAULT_VERUS_ENV):
        with open(DEFAULT_VERUS_ENV, "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k in env and not env[k]:
                    env[k] = v
    return env


def probe_verus_rpc(timeout: float = 2.5) -> Dict[str, Any]:
    cfg = _load_verus_env()
    url = cfg["VERUS_RPC_URL"]
    payload = json.dumps({"jsonrpc": "1.0", "id": "cli-index", "method": "getinfo", "params": []}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    if cfg["VERUS_RPC_USER"] or cfg["VERUS_RPC_PASS"]:
        token = base64.b64encode(f"{cfg['VERUS_RPC_USER']}:{cfg['VERUS_RPC_PASS']}".encode("utf-8")).decode("ascii")
        req.add_header("Authorization", f"Basic {token}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        res = body.get("result")
        if isinstance(res, dict):
            blocks = int(res.get("blocks") or 0)
            longest = int(res.get("longestchain") or 0)
            pct = (blocks / longest * 100.0) if longest > 0 else 0.0
            return {
                "reachable": True,
                "url": url,
                "blocks": blocks,
                "longestchain": longest,
                "pct": round(pct, 2),
                "tiptime": res.get("tiptime"),
                "connections": res.get("connections", 0),
            }
        return {"reachable": False, "url": url, "error": str(body.get("error") or "empty_result")}
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return {"reachable": False, "url": url, "error": str(exc)}


def probe_http_endpoint(url: str, timeout: float = 4.0) -> Dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": "ZDOS-Hyperion-CLI/9.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {"reachable": True, "url": url, "status": resp.status}
    except urllib.error.HTTPError as exc:
        return {"reachable": True, "url": url, "status": exc.code, "note": str(exc)}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"reachable": False, "url": url, "error": str(exc)}


def render_index_ui(probe_swap: bool = False, probe_rpc: bool = True) -> str:
    portal_path = os.environ.get("ZDOS_KIRA_PORTAL_STATE", DEFAULT_PORTAL_STATE)
    wallet_path = os.environ.get("ZDOS_WALLET_PATH", DEFAULT_WALLET_FILE)
    chain_path = os.environ.get("ZDOS_CHAIN_PATH", DEFAULT_CHAIN_FILE)

    portal = _read_json_safe(portal_path) or {}
    wallet = _read_json_safe(wallet_path) or {}
    chain = _read_json_safe(chain_path) or {}

    batch = portal.get("nexus_batch", {})
    w_status = portal.get("wallet_status", {})
    zdom_hash = w_status.get("zdom_catalog", {}).get("zdom_sha256") or "60502c15c370ab38548b4e81a1674cd8752bebb4ae7532340f292426b1f1d26c"
    build_id = batch.get("build_id") or "NEXUS-V-AUTOBUILD-07"
    head_h = batch.get("head_height") if batch.get("head_height") is not None else 35
    total_ueq = batch.get("total_ueq_micro") if batch.get("total_ueq_micro") is not None else 13350
    digest = str(batch.get("batch_digest_blake2b") or "d7b4bcb1d9abb088afac93e714d72fc1704d6e671d760ae5b349220a27d664b6")
    short_digest = f"{digest[:10]}...{digest[-6:]}" if len(digest) > 18 else digest

    anchors = wallet.get("anchors") or w_status.get("anchors") or {}
    verus_id = anchors.get("verus_id") or "RALDuFr6u8QzjUvrv1UzNPSXTVTKThaoTg"
    relay_node = anchors.get("relay_node") or "Pragone-01"
    wallet_id = wallet.get("wallet_id") or w_status.get("wallet_id") or "zdos-wallet-pragone-01"
    asset_wallets = wallet.get("asset_wallets") or w_status.get("asset_wallets") or {}

    chain_blocks = chain.get("chain") if isinstance(chain.get("chain"), list) else []
    chain_height = len(chain_blocks) - 1 if chain_blocks else portal.get("internal_chain", {}).get("verify", {}).get("height", 2)

    rpc_info = probe_verus_rpc() if probe_rpc else {"reachable": False, "url": "http://127.0.0.1:27486", "error": "skipped"}
    swap_info = probe_http_endpoint(SWAP_URL) if probe_swap else None

    if rpc_info.get("reachable"):
        vrsc_line = (
            f"  🧱 Blocchi VRSC: {AMBER}{BOLD}{rpc_info['blocks']}/{rpc_info['longestchain']}{RST} "
            f"({GREEN}{rpc_info['pct']}%{RST}) • Peer: {CYAN}{rpc_info['connections']}{RST} • Tip: {WHITE}{rpc_info['tiptime']}{RST}"
        )
    else:
        vrsc_line = f"  🧱 Nodo VRSC RPC: {AMBER}STANDBY / SYNC IN BACKGROUND{RST} ({DIM}{rpc_info.get('url')}{RST})"

    swap_line = f"  🔄 SWAP DEX:      {GREEN}{BOLD}{SWAP_URL}{RST}"
    if swap_info is not None:
        if swap_info.get("reachable"):
            swap_line += f"  {GREEN}[HTTP {swap_info.get('status')} ATTIVO]{RST}"
        else:
            swap_line += f"  {AMBER}[OFFLINE/CHECK: {swap_info.get('error')}]{RST}"

    endpoints: List[str] = [
        f"  🌐 [X-ZDOS]  {CYAN}{BOLD}{ROOT_SITE_URL}{RST}  {DIM}(Portale principale x-zdos.it){RST}",
        f"  🔗 [SWAP]    {CYAN}{SWAP_URL}{RST}  {DIM}(Collegamento diretto Swap / DEX){RST}",
        f"  🌐 [FARM]    {TEAL}{FARM_WEB_URL}{RST}  {DIM}(Console Farm Web){RST}",
        f"  ⚡ [VRSC-RPC] {AMBER}{rpc_info.get('url', 'http://127.0.0.1:27486')}{RST}  {DIM}(getinfo / getcurrency / definecurrency){RST}",
        f"  🤖 [KIRA-JSON] {WHITE}{portal_path}{RST}  {DIM}(Stato bridge sincronizzato){RST}",
        f"  👛 [WALLET]   {GREEN}{wallet_path}{RST}  {DIM}({len(asset_wallets)} wallet moneta){RST}",
        f"  ⛓️ [CHAIN]    {MAGENTA}{chain_path}{RST}  {DIM}(ZDOSSovereignChain H:{chain_height}){RST}",
    ]

    out = [
        f"\n{CYAN}{BOLD}╔════════════════════════════════════════════════════════════════╗{RST}",
        f"{CYAN}{BOLD}║{RST}  {BLUE}{BOLD}Z{RST} {WHITE}{BOLD}ZDOS-HYPERION • CONSOLE FARM{RST}   {TEAL}[zLINK #35]{RST}  {AMBER}[SWAP READY]{RST} {CYAN}{BOLD}║{RST}",
        f"{CYAN}{BOLD}╚════════════════════════════════════════════════════════════════╝{RST}",
        f"{swap_line}",
        f"  🧭 Nodo: {WHITE}{BOLD}{relay_node}{RST} • Wallet: {CYAN}{wallet_id}{RST} • VerusID: {DIM}{verus_id[:16]}...{RST}",
        "",
        f"{TEAL}{BOLD}┌─ LETTORE SALDO & CONTABILITÀ INTERNA (uEQ / ZDOSVRSC) ────────┐{RST}",
        f"  ⚡ Saldo Micro-Equihash: {GREEN}{BOLD}{total_ueq} uEQ{RST}  |  Build: {WHITE}{build_id}{RST} (H:{AMBER}{head_h}{RST})",
        f"  🔐 Merkle / Digest:      {CYAN}{short_digest}{RST}  |  zDOM SHA-256: {DIM}{zdom_hash[:18]}...{RST}",
        f"  🪙 Portafogli Monete:    {GREEN}{BOLD}{len(asset_wallets)} asset attivi{RST}  |  Stato PBaaS on-chain: {AMBER}ATTESA SYNC COMPLETO{RST}",
        f"{vrsc_line}",
        f"{TEAL}{BOLD}└────────────────────────────────────────────────────────────────┘{RST}",
        "",
        f"{AMBER}{BOLD}┌─ ENDPOINT & VOCI COLLEGATE ATTIVE ──────────────────────────────┐{RST}",
        *endpoints,
        f"{AMBER}{BOLD}└────────────────────────────────────────────────────────────────┘{RST}",
        "",
        f"{DIM}  [ SENTINELLE ]   [ ⚡ FARM ]   [ MINERS ]   [ PULSE X ]   [ 🌐 x-zdos.it ]   [ 🔄 SWAP: {SWAP_URL} ]{RST}",
    ]
    return "\n".join(out) + "\n"


def interactive_cli() -> None:
    print(render_index_ui(probe_swap=False, probe_rpc=True))
    print(f"{CYAN}{BOLD}Comandi rapidi:{RST} index | site | swap | endpoints | probe-swap | exit\n")
    while True:
        try:
            raw = input(f"{TEAL}{BOLD}hyperion-cli 🐧 ➤ {RST}").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{CYAN}👋 Uscita da ZDOS-HYPERION Index CLI.{RST}")
            break
        if not raw:
            continue
        if raw in ("q", "quit", "exit"):
            print(f"{CYAN}👋 Uscita da ZDOS-HYPERION Index CLI.{RST}")
            break
        elif raw in ("index", "ui", "farm", "status"):
            print(render_index_ui(probe_swap=False, probe_rpc=True))
        elif raw in ("site", "x-zdos", "zdos", "home"):
            print(f"\n{CYAN}{BOLD}🌐 TASTO / LINK X-ZDOS.IT:{RST} {GREEN}{BOLD}{ROOT_SITE_URL}{RST}\n")
        elif raw in ("swap", "dex"):
            print(f"\n{GREEN}{BOLD}🔄 Collegamento diretto SWAP:{RST} {CYAN}{BOLD}{SWAP_URL}{RST}\n")
        elif raw in ("probe-swap", "check-swap"):
            print(render_index_ui(probe_swap=True, probe_rpc=True))
        elif raw in ("endpoints", "api", "urls"):
            print(f"\n{AMBER}{BOLD}📡 ENDPOINT ATTIVI:{RST}")
            print(f"  • Swap Portal : {SWAP_URL}")
            print(f"  • Farm Web    : {FARM_WEB_URL}")
            print(f"  • Verus RPC   : {_load_verus_env().get('VERUS_RPC_URL')}")
            print(f"  • Portal State: {os.environ.get('ZDOS_KIRA_PORTAL_STATE', DEFAULT_PORTAL_STATE)}")
            print(f"  • Wallet JSON : {os.environ.get('ZDOS_WALLET_PATH', DEFAULT_WALLET_FILE)}\n")
        else:
            print(f"{AMBER}Usa: index | swap | probe-swap | endpoints | exit{RST}")


def main() -> None:
    parser = argparse.ArgumentParser(description="ZDOS-HYPERION Index UI CLI con collegamento diretto a https://swap.x-zdos.it/")
    parser.add_argument("mode", nargs="?", default="index", choices=["index", "site", "swap", "probe-swap", "shell"])
    args = parser.parse_args()

    if args.mode in ("site", "x-zdos", "zdos"):
        print(f"\n{CYAN}{BOLD}🌐 TASTO / LINK X-ZDOS.IT:{RST} {GREEN}{BOLD}{ROOT_SITE_URL}{RST}\n")
    elif args.mode == "swap":
        print(f"\n{GREEN}{BOLD}🔄 Collegamento diretto SWAP:{RST} {CYAN}{BOLD}{SWAP_URL}{RST}\n")
    elif args.mode == "probe-swap":
        print(render_index_ui(probe_swap=True, probe_rpc=True))
    elif args.mode == "shell":
        interactive_cli()
    else:
        print(render_index_ui(probe_swap=False, probe_rpc=True))


# === ZDOS_AI_MINER_BRIDGE ===
import sys as _sys
import subprocess as _subprocess
from pathlib import Path as _Path

if len(_sys.argv) >= 2 and _sys.argv[1] == "miner":
    _miner_script = _Path(__file__).resolve().parent / "zdos_ai_miner.py"
    _proc = _subprocess.run([_sys.executable, str(_miner_script)] + _sys.argv[2:])
    raise SystemExit(_proc.returncode)

if __name__ == "__main__":
    main()
