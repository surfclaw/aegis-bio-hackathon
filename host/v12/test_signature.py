import unittest

import run_sentinel


class SignatureTest(unittest.TestCase):
    def test_timeout_section_and_semantic_fields_are_kept(self):
        a = {"timeout": {"timeout": {"status": 7, "bytes_done": 0, "status_latency_cycles": 10}},
             "traffic": [{"status": 0, "request_write_completion_cycle": 5}]}
        sig = run_sentinel.signature(a)
        self.assertEqual(sorted(sig), ["timeout", "traffic"])
        self.assertEqual(sig["timeout"]["timeout"], {"status": 7, "bytes_done": 0})
        b = {"timeout": {"timeout": {"status": 0, "bytes_done": 2, "status_latency_cycles": 10}},
             "traffic": a["traffic"]}
        self.assertNotEqual(sig, run_sentinel.signature(b))

    def test_only_absolute_cycle_fields_are_dropped(self):
        a = {"x": {"status_available_cycle": 1, "status_latency_cycles": 2,
                   "request_write_completion_cycle": 3, "time_budget": 4, "cycle_count": 5}}
        self.assertEqual(run_sentinel.signature(a), {"x": {"time_budget": 4, "cycle_count": 5}})


if __name__ == "__main__":
    unittest.main()
