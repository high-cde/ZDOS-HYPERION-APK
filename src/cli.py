#!/usr/bin/env python3
import argparse, json, os, sys
from src.local_node_server import run_server
from src.nexus_core import NexusAutobuildEngine

def main() -> int:
    parser = argparse.ArgumentParser(prog="nexus-v", description="ZDOS-HYPERION // NEXUS-V CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_hf = sub.add_parser("hf-manifest"); p_hf.add_argument("--file", required=True)
    p_share = sub.add_parser("salvage"); p_share.add_argument("--lane", required=True); p_share.add_argument("--seed", default="PRAGONE-01"); p_share.add_argument("--header", required=True); p_share.add_argument("--nonce", required=True); p_share.add_argument("--solution", required=True); p_share.add_argument("--indices", required=True); p_share.add_argument("--starlink", action="store_true"); p_share.add_argument("--sos", action="store_true")
    sub.add_parser("status"); sub.add_parser("verify-chain"); sub.add_parser("export-batch")
    p_settle = sub.add_parser("settle"); p_settle.add_argument("--broadcast", action="store_true")
    p_phantom = sub.add_parser("phantom-challenge"); p_phantom.add_argument("--address", default="")
    p_jup = sub.add_parser("jupiter-order"); p_jup.add_argument("--in-mint", default="So11111111111111111111111111111111111111112"); p_jup.add_argument("--out-mint", default="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"); p_jup.add_argument("--amount", default="10000000")
    p_ray = sub.add_parser("raydium-pools"); p_ray.add_argument("--mint-a", default="So11111111111111111111111111111111111111112"); p_ray.add_argument("--mint-b", default="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v")
    p_verus = sub.add_parser("verus-probe"); p_verus.add_argument("--msg", default="")
    sub.add_parser("digibyte-probe"); sub.add_parser("serve")
    args = parser.parse_args(); engine = NexusAutobuildEngine()
    if args.cmd == "hf-manifest": print(json.dumps(engine.hash_file_sha256(args.file), indent=2)); return 0
    if args.cmd == "salvage":
        hf_sha = json.load(open("data/hf_manifest.json")).get("sha256", "0"*64) if os.path.exists("data/hf_manifest.json") else "0"*64
        idx = [int(x.strip()) for x in args.indices.split(",") if x.strip()]
        res = engine.process_share(args.lane, args.seed, args.header, args.nonce, args.solution, idx, hf_sha, args.starlink, args.sos)
        print(json.dumps(res, indent=2)); return 0 if res.get("status") == "ok" else 1
    if args.cmd == "status": print(json.dumps({"block_height": engine.block_height, "prev_zlink": engine.prev_zlink, "seen_shares_count": len(engine.seen_shares), "balances_ueq": engine.balances_ueq}, indent=2)); return 0
    if args.cmd == "verify-chain": res = engine.verify_chain_log(); print(json.dumps(res, indent=2)); return 0 if res.get("valid") else 1
    if args.cmd == "export-batch": res = engine.export_settlement_batch(); print(json.dumps(res, indent=2)); return 0 if res.get("status") == "ok" else 1
    if args.cmd == "settle": print(json.dumps(engine.execute_live_settlement(broadcast=args.broadcast), indent=2)); return 0
    if args.cmd == "phantom-challenge": print(json.dumps(engine.build_phantom_siws_challenge(address=args.address), indent=2)); return 0
    if args.cmd == "jupiter-order": print(json.dumps(engine.jupiter_live_order(args.in_mint, args.out_mint, args.amount), indent=2)); return 0
    if args.cmd == "raydium-pools": print(json.dumps(engine.raydium_live_pool_info(args.mint_a, args.mint_b), indent=2)); return 0
    if args.cmd == "verus-probe": print(json.dumps(engine.verus_live_probe(args.msg or None), indent=2)); return 0
    if args.cmd == "digibyte-probe": print(json.dumps(engine.digibyte_live_probe(), indent=2)); return 0
    if args.cmd == "serve": run_server(); return 0
    return 1

if __name__ == "__main__": sys.exit(main())
