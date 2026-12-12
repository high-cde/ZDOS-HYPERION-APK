import argparse
import hashlib
import json
import os
import time
from typing import Any, Dict, List, Optional

from src.zdos_chain_ext import ZDOSSovereignChain

DEFAULT_CATALOG_ASSETS: List[Dict[str, Any]] = [
    {"symbol": "uEQ", "name": "Micro-Equihash Internal Accounting Unit", "network": "ZDOS-NEXUS-INTERNAL", "kind": "internal_accounting", "tradable": False},
    {"symbol": "ZDOSVRSC", "name": "ZDOS ZLang Proof-Backed Verus Asset", "network": "VRSC-PBAAS-VDXF", "kind": "zlang_currency", "tradable": False},
    {"symbol": "VRSC", "name": "VerusCoin", "network": "Verus", "kind": "native_chain", "tradable": True},
    {"symbol": "xzSOL", "name": "xzSOL Sovereign Anchor", "network": "Solana", "kind": "spl_token2022", "tradable": True},
    {"symbol": "L$D", "name": "Dom-Coin", "network": "Solana", "kind": "spl_token2022", "tradable": True},
    {"symbol": "$DSN", "name": "DSN Ecosystem Asset", "network": "Solana", "kind": "spl_token2022", "tradable": True},
    {"symbol": "$OV", "name": "OV Ecosystem Asset", "network": "Solana", "kind": "spl_token2022", "tradable": True},
    {"symbol": "DGB", "name": "DigiByte", "network": "DigiByte", "kind": "pow_lane", "tradable": True},
    {"symbol": "XMR", "name": "Monero", "network": "Monero", "kind": "pow_lane", "tradable": True},
]


def load_full_asset_catalog(assets_path: str = "config/supported_assets.json") -> Dict[str, Any]:
    by_symbol: Dict[str, Dict[str, Any]] = {}

    for item in DEFAULT_CATALOG_ASSETS:
        sym = str(item["symbol"]).strip()
        by_symbol[sym.upper()] = dict(item)

    if os.path.exists(assets_path):
        try:
            with open(assets_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, json.JSONDecodeError):
            raw = {}

        if isinstance(raw, dict):
            def _ingest_list(entries: Any, default_net: str, default_kind: str) -> None:
                if not isinstance(entries, list):
                    return
                for entry in entries:
                    if isinstance(entry, str):
                        sym = entry.strip()
                        if not sym:
                            continue
                        key = sym.upper()
                        if key not in by_symbol:
                            by_symbol[key] = {
                                "symbol": sym,
                                "name": sym,
                                "network": default_net,
                                "kind": default_kind,
                                "tradable": key not in ("UEQ", "ZDOSVRSC"),
                            }
                    elif isinstance(entry, dict):
                        sym = str(entry.get("symbol") or entry.get("name") or "").strip()
                        if not sym:
                            continue
                        key = sym.upper()
                        merged = {
                            "symbol": sym,
                            "name": entry.get("name") or sym,
                            "network": entry.get("network") or entry.get("chain") or default_net,
                            "kind": entry.get("kind") or entry.get("type") or default_kind,
                            "tradable": entry.get("tradable", key not in ("UEQ", "ZDOSVRSC")),
                        }
                        if key in by_symbol:
                            by_symbol[key].update({k: v for k, v in merged.items() if v is not None})
                        else:
                            by_symbol[key] = merged

            sol = raw.get("solana_spl_token2022", {})
            if isinstance(sol, dict):
                _ingest_list(sol.get("native_ecosystem"), "Solana", "spl_token2022")
                _ingest_list(sol.get("liquidity_and_anchor"), "Solana", "spl_token2022")
                _ingest_list(sol.get("depin_and_infra"), "Solana", "spl_token2022")

            verus = raw.get("verus_pbaas_vdxf", {})
            if isinstance(verus, dict):
                _ingest_list(verus.get("assets"), "Verus", "verus_pbaas_vdxf")

            pow_bridge = raw.get("pow_lanes_bridge", {})
            if isinstance(pow_bridge, dict):
                _ingest_list(pow_bridge.get("active_lanes"), "PoW-Bridge", "pow_lane")

            for extra_key in ("assets", "tokens", "currencies"):
                _ingest_list(raw.get(extra_key), "ZDOS-Ecosystem", "asset")

    assets_list = sorted(by_symbol.values(), key=lambda x: x["symbol"].upper())
    canonical_payload = json.dumps(assets_list, sort_keys=True, separators=(",", ":")).encode("utf-8")
    zdom_sha256 = hashlib.sha256(canonical_payload).hexdigest()

    return {
        "schema": "zdos.zdom.asset_catalog.v1",
        "count": len(assets_list),
        "zdom_sha256": zdom_sha256,
        "assets": assets_list,
    }


class ZDOSWallet:
    """Wallet sovrano ZDOS: contabilità interna uEQ, ZDOSVRSC e portafogli multi-asset listati."""

    def __init__(
        self,
        wallet_path: str = "data/zdos_wallet.json",
        chain_path: str = "data/zdos_internal_chain.json",
        export_path: str = "data/nexus_batch_export.json",
        spec_path: str = "data/zdos_vrsc_currency_spec.json",
        assets_path: str = "config/supported_assets.json",
    ) -> None:
        self.wallet_path = wallet_path
        self.chain_path = chain_path
        self.export_path = export_path
        self.spec_path = spec_path
        self.assets_path = assets_path
        self.state = self._load_or_init()

    def _default_state(self) -> Dict[str, Any]:
        return {
            "schema": "zdos.sovereign.wallet.v2",
            "wallet_id": "zdos-wallet-pragone-01",
            "created_at": int(time.time()),
            "anchors": {
                "relay_node": "Pragone-01",
                "supervisor": "K.I.R.A.",
                "verus_id": "RALDuFr6u8QzjUvrv1UzNPSXTVTKThaoTg",
                "verus_rpc_url": "http://127.0.0.1:27486",
                "solana_anchor": "xzSOL",
            },
            "zdosvrsc_local_balances": {
                "RALDuFr6u8QzjUvrv1UzNPSXTVTKThaoTg": 0,
                "Pragone-01": 0,
            },
            "asset_wallets": {},
            "transfers": [],
        }

    def _load_or_init(self) -> Dict[str, Any]:
        if os.path.exists(self.wallet_path):
            with open(self.wallet_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            data.setdefault("asset_wallets", {})
            data.setdefault("zdosvrsc_local_balances", {"RALDuFr6u8QzjUvrv1UzNPSXTVTKThaoTg": 0, "Pragone-01": 0})
            data.setdefault("transfers", [])
            return data
        st = self._default_state()
        self.save(st)
        return st

    def save(self, state: Optional[Dict[str, Any]] = None) -> None:
        target = state if state is not None else self.state
        os.makedirs(os.path.dirname(self.wallet_path) or ".", exist_ok=True)
        tmp = self.wallet_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(target, f, indent=2)
        os.replace(tmp, self.wallet_path)
        self.state = target

    def create_wallet_for_asset(
        self,
        symbol: str,
        label: Optional[str] = None,
        initial_balance: float = 0.0,
        allow_unlisted: bool = False,
    ) -> Dict[str, Any]:
        catalog = load_full_asset_catalog(self.assets_path)
        by_upper = {a["symbol"].upper(): a for a in catalog["assets"]}
        req_upper = symbol.strip().upper()
        if not req_upper:
            raise ValueError("Il simbolo della moneta/token non può essere vuoto.")

        if req_upper not in by_upper and not allow_unlisted:
            available = ", ".join(a["symbol"] for a in catalog["assets"])
            raise ValueError(f"Asset '{symbol}' non presente nella lista ({available}). Usa --allow-unlisted per forzarlo.")

        asset_meta = by_upper.get(
            req_upper,
            {
                "symbol": symbol.strip(),
                "name": symbol.strip(),
                "network": "Custom",
                "kind": "custom_asset",
                "tradable": True,
            },
        )
        canonical_sym = asset_meta["symbol"]
        owner_label = label or f"{canonical_sym.lower()}-pragone-01"

        seed_material = json.dumps(
            {
                "wallet_id": self.state.get("wallet_id", "zdos-wallet-pragone-01"),
                "zdom_sha256": catalog["zdom_sha256"],
                "symbol": canonical_sym,
                "label": owner_label,
                "created_at": int(time.time()),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        digest_hex = hashlib.sha256(seed_material).hexdigest()
        address = f"zdos_{canonical_sym.lower().replace('$', 's')}_{digest_hex[:20]}"

        entry = {
            "symbol": canonical_sym,
            "name": asset_meta.get("name", canonical_sym),
            "network": asset_meta.get("network", "ZDOS"),
            "kind": asset_meta.get("kind", "asset"),
            "label": owner_label,
            "address": address,
            "balance": initial_balance,
            "zdom_sha256": catalog["zdom_sha256"],
            "created_at": int(time.time()),
        }

        wallets_by_sym = self.state.setdefault("asset_wallets", {}).setdefault(canonical_sym, [])
        wallets_by_sym.append(entry)
        self.save()
        return entry

    def create_wallets_for_all_listed(self, prefix_label: str = "pragone-01") -> List[Dict[str, Any]]:
        catalog = load_full_asset_catalog(self.assets_path)
        existing = self.state.setdefault("asset_wallets", {})
        created_or_present: List[Dict[str, Any]] = []

        for asset in catalog["assets"]:
            sym = asset["symbol"]
            if existing.get(sym):
                created_or_present.append(existing[sym][-1])
            else:
                created_or_present.append(
                    self.create_wallet_for_asset(
                        symbol=sym,
                        label=f"{sym.lower()}-{prefix_label}",
                        initial_balance=0.0,
                    )
                )
        return created_or_present

    def status(self) -> Dict[str, Any]:
        chain = ZDOSSovereignChain(path=self.chain_path)
        chain_verify = chain.verify()
        catalog = load_full_asset_catalog(self.assets_path)

        exp: Dict[str, Any] = {}
        if os.path.exists(self.export_path):
            with open(self.export_path, "r", encoding="utf-8") as f:
                exp = json.load(f)

        spec: Dict[str, Any] = {}
        if os.path.exists(self.spec_path):
            with open(self.spec_path, "r", encoding="utf-8") as f:
                spec = json.load(f)

        return {
            "wallet_id": self.state.get("wallet_id"),
            "anchors": self.state.get("anchors"),
            "zdom_catalog": {
                "zdom_sha256": catalog["zdom_sha256"],
                "assets_count": catalog["count"],
                "assets": catalog["assets"],
            },
            "internal_accounting": {
                "chain_valid": chain_verify.get("valid", False),
                "chain_height": chain_verify.get("height"),
                "chain_credits": chain.credits,
                "nexus_batch_height": exp.get("head_height"),
                "nexus_batch_digest": exp.get("batch_digest_blake2b"),
                "total_ueq_micro": exp.get("total_ueq_micro", 0),
                "sentinel_balances_ueq": exp.get("balances_ueq", {}),
            },
            "zdosvrsc_spec": {
                "present": bool(spec),
                "zlang_spec_sha256": spec.get("zlang_spec_sha256"),
                "spec_readiness": spec.get("spec_readiness", {}),
                "broadcast_ready": spec.get("broadcast_ready", False),
            },
            "zdosvrsc_local_balances": self.state.get("zdosvrsc_local_balances", {}),
            "asset_wallets": self.state.get("asset_wallets", {}),
            "transfers_count": len(self.state.get("transfers", [])),
        }

    def local_transfer(self, sender: str, recipient: str, amount: int, note: str = "") -> Dict[str, Any]:
        if amount <= 0:
            raise ValueError("L'importo deve essere maggiore di zero.")
        balances = self.state.setdefault("zdosvrsc_local_balances", {})
        cur_sender = int(balances.get(sender, 0))
        if cur_sender < amount:
            raise ValueError(f"Saldo locale ZDOSVRSC insufficiente per {sender}: {cur_sender} < {amount}")

        spec_hash = None
        if os.path.exists(self.spec_path):
            with open(self.spec_path, "r", encoding="utf-8") as f:
                spec_hash = json.load(f).get("zlang_spec_sha256")

        balances[sender] = cur_sender - amount
        balances[recipient] = int(balances.get(recipient, 0)) + amount

        ts = int(time.time())
        tx_raw = json.dumps(
            {
                "sender": sender,
                "recipient": recipient,
                "amount": amount,
                "ts": ts,
                "spec_sha256": spec_hash,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        tx_id = hashlib.sha256(tx_raw).hexdigest()[:24]

        tx = {
            "tx_id": tx_id,
            "mode": "local_zlang_ledger_only",
            "asset": "ZDOSVRSC",
            "zlang_spec_sha256": spec_hash,
            "from": sender,
            "to": recipient,
            "amount": amount,
            "note": note,
            "timestamp": ts,
        }
        self.state.setdefault("transfers", []).append(tx)
        self.save()
        return tx

    def prepare_verus_send_draft(self, to_address: str, amount: float) -> Dict[str, Any]:
        return {
            "allowed_to_broadcast": False,
            "reason": "PBaaS / ZDOSVRSC non ancora attivo sul nodo VRSC sincronizzato o broadcast_ready=false.",
            "draft_rpc": {
                "jsonrpc": "1.0",
                "id": "zdos-wallet-send-draft",
                "method": "sendtoaddress",
                "params": [to_address, amount],
            },
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Gestione wallet ZDOS, lista asset zDOM SHA-256 e creazione wallet per moneta.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Mostra saldi interni, lista asset, zdom_sha256 e wallet creati.")
    sub.add_parser("list-assets", help="Stampa tutti i token/currency/asset listati e lo zDOM SHA-256.")

    p_cw = sub.add_parser("create-wallet", help="Crea un indirizzo/profilo wallet per una moneta o token della lista.")
    p_cw.add_argument("--symbol", required=True, help="Simbolo della moneta/token (es. ZDOSVRSC, VRSC, xzSOL, L$D, uEQ)")
    p_cw.add_argument("--label", default=None, help="Etichetta opzionale del wallet")
    p_cw.add_argument("--balance", type=float, default=0.0, help="Saldo iniziale locale/contabile")
    p_cw.add_argument("--allow-unlisted", action="store_true", help="Permette anche simboli non ancora nella lista")

    p_all = sub.add_parser("create-all-wallets", help="Crea/verifica un wallet per tutte le monete listate.")
    p_all.add_argument("--prefix-label", default="pragone-01", help="Suffisso etichetta")

    p_tx = sub.add_parser("local-send", help="Esegue un movimento contabile locale di ZDOSVRSC (senza broadcast).")
    p_tx.add_argument("--from", dest="sender", required=True)
    p_tx.add_argument("--to", dest="recipient", required=True)
    p_tx.add_argument("--amount", type=int, required=True)
    p_tx.add_argument("--note", default="")

    p_dr = sub.add_parser("draft-send", help="Prepara una bozza RPC bloccata finche' la rete non e' pronta.")
    p_dr.add_argument("--to", dest="to_address", required=True)
    p_dr.add_argument("--amount", type=float, required=True)

    args = parser.parse_args()
    w = ZDOSWallet()

    if args.cmd == "status":
        print(json.dumps(w.status(), indent=2))
    elif args.cmd == "list-assets":
        print(json.dumps(load_full_asset_catalog(w.assets_path), indent=2))
    elif args.cmd == "create-wallet":
        entry = w.create_wallet_for_asset(
            symbol=args.symbol,
            label=args.label,
            initial_balance=args.balance,
            allow_unlisted=args.allow_unlisted,
        )
        print(json.dumps({"created_wallet": entry, "asset_wallets": w.state.get("asset_wallets", {})}, indent=2))
    elif args.cmd == "create-all-wallets":
        entries = w.create_wallets_for_all_listed(prefix_label=args.prefix_label)
        print(json.dumps({"wallets_count": len(entries), "asset_wallets": w.state.get("asset_wallets", {})}, indent=2))
    elif args.cmd == "local-send":
        tx = w.local_transfer(args.sender, args.recipient, args.amount, args.note)
        print(json.dumps({"tx": tx, "balances": w.state["zdosvrsc_local_balances"]}, indent=2))
    elif args.cmd == "draft-send":
        print(json.dumps(w.prepare_verus_send_draft(args.to_address, args.amount), indent=2))


if __name__ == "__main__":
    main()
