"""Unit tests verifying v2.0 invariants, determinism, ECN, BBR, and FQ-CoDel fairness."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sim import jains_index, run_simulation


class TestCongestionLabV2(unittest.TestCase):
    def test_jains_index_bounds(self) -> None:
        self.assertAlmostEqual(jains_index([10.0, 10.0, 10.0]), 1.0)
        self.assertAlmostEqual(jains_index([10.0, 0.0]), 0.5)
        self.assertEqual(jains_index([]), 0.0)

    def test_deterministic_seed(self) -> None:
        r1, _ = run_simulation(cc="cubic", aqm="fq_codel", duration_ms=4000, seed=42)
        r2, _ = run_simulation(cc="cubic", aqm="fq_codel", duration_ms=4000, seed=42)
        self.assertEqual(r1, r2)
        self.assertGreater(r1.link_util, 0.5)

    def test_codel_and_bbr_reduce_delay_vs_droptail(self) -> None:
        dt, _ = run_simulation(cc="reno", aqm="droptail", duration_ms=6000, seed=42)
        cd, _ = run_simulation(cc="reno", aqm="codel", duration_ms=6000, seed=42)
        bbr, _ = run_simulation(cc="bbr", aqm="droptail", duration_ms=6000, seed=42)
        self.assertLess(cd.avg_queue_ms, dt.avg_queue_ms)
        self.assertLess(bbr.avg_queue_ms, dt.avg_queue_ms)

    def test_codel_ecn_marks_instead_of_dropping(self) -> None:
        cd, _ = run_simulation(cc="cubic", aqm="codel", duration_ms=6000, seed=42)
        ecn, _ = run_simulation(cc="cubic", aqm="codel_ecn", duration_ms=6000, seed=42)
        self.assertGreater(ecn.ecn_mark_rate, 0.0)
        self.assertLessEqual(ecn.drop_rate, cd.drop_rate)

    def test_fq_codel_improves_heterogeneous_fairness(self) -> None:
        rtts = (20.0, 60.0, 100.0)
        dt, _ = run_simulation(cc="cubic", aqm="droptail", rtt_ms_list=rtts, duration_ms=8000, seed=42)
        fq, _ = run_simulation(cc="cubic", aqm="fq_codel", rtt_ms_list=rtts, duration_ms=8000, seed=42)
        self.assertGreater(fq.jains_fairness, dt.jains_fairness)

    def test_timeseries_recording(self) -> None:
        _, ts = run_simulation(cc="bbr", aqm="fq_codel", duration_ms=2000, record_series=True, series_interval_ms=200)
        self.assertGreaterEqual(len(ts), 9)
        self.assertIn("queue_ms", ts[0])
        self.assertIn("cwnd_0", ts[0])


if __name__ == "__main__":
    unittest.main()
