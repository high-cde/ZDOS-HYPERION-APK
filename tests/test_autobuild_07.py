#!/usr/bin/env python3
import os, tempfile, unittest
from src.nexus_core import NexusAutobuildEngine
from src.zdom_hybrid import ZDomHybridEngine

class TestNexusAutobuild06(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_cwd = os.getcwd()
        os.chdir(self.tmp.name)
        os.makedirs("config", exist_ok=True)
        os.makedirs("zlang", exist_ok=True)
        with open(os.path.join(self.old_cwd, "config/autobuild.json")) as src, open("config/autobuild.json", "w") as dst:
            dst.write(src.read())
        with open(os.path.join(self.old_cwd, "zlang/nexus_v_policy.zlang")) as src, open("zlang/nexus_v_policy.zlang", "w") as dst:
            dst.write(src.read())
        self.engine = NexusAutobuildEngine("config/autobuild.json", "zlang/nexus_v_policy.zlang")

    def tearDown(self):
        os.chdir(self.old_cwd)
        self.tmp.cleanup()

    def test_full_pipeline_hf_zlang_zlink_zdom_and_settlement(self):
        with open("model_weights.bin", "wb") as f:
            f.write(b"ZDOS-GROK2-WEIGHTS")
        manifest = self.engine.hash_file_sha256("model_weights.bin")
        blocked = self.engine.process_share("ASIC", "PRAGONE-01", "2000", "01", "aa", [1,2,3,4,5,6,7,8], manifest["sha256"], True, False)
        self.assertEqual(blocked["status"], "rejected_lane_blocked_by_zlang")
        res = self.engine.process_share("CPU", "PRAGONE-01", "2000", "01", "aa", [1,2,3,4,5,6,7,8], manifest["sha256"], True, False)
        self.assertEqual(res["status"], "ok")
        self.assertTrue(self.engine.verify_chain_log()["valid"])
        zdom = ZDomHybridEngine("data/zdom_hybrid_state.json")
        b = zdom.seal_hybrid_block("wallet-test", "2000", "01", "a"*64, external_verified=True, zlink_anchor=res["artifact"]["zlink_hash"], hf_sha256=manifest["sha256"])
        self.assertTrue(b["block"]["external_dominant"])
        settle = self.engine.execute_live_settlement(broadcast=False)
        self.assertEqual(settle["status"], "settlement_executed")
        self.assertEqual(settle["verus_result"]["mode"], "dry-run")

if __name__ == "__main__":
    unittest.main()
