#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
export PYTHONPATH="$PWD"

if [ -f "config/verus_rpc.env" ]; then
  # shellcheck disable=SC1091
  source "config/verus_rpc.env"
fi

echo "[1/5] Verifica test e catena zLINK..."
python3 -m unittest discover -s tests -p "test_*.py" -q
python3 src/cli.py verify-chain

echo "[2/5] Avvio nodo locale zLINK su 127.0.0.1:8787..."
pkill -f "src/local_node_server.py" 2>/dev/null || true
python3 src/local_node_server.py > data/node_server.log 2>&1 &
NODE_PID=$!
trap 'kill "$NODE_PID" 2>/dev/null || true' EXIT
sleep 1

echo "[3/5] Primo sync bridge ccminer -> zDOM Hybrid + zLINK..."
python3 src/vrsc_zdom_bridge.py --force || true

echo "[4/5] Settlement Verus + Solana..."
if [ -n "${VERUS_RPC_USER:-}" ] && [ "${VERUS_RPC_USER}" != "il_tuo_rpc_user" ]; then
  python3 src/cli.py verus-probe --msg "NEXUS-V-FINAL-HANDSHAKE"
  python3 src/cli.py settle --broadcast
else
  python3 src/cli.py settle
fi

echo "[5/5] Loop continuo bridge ogni 30s (Ctrl+C per fermare)..."
exec python3 src/vrsc_zdom_bridge.py --loop-sec 30
