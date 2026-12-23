"""Unit tests verifying simulation invariants and determinism."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sim import jains_index, run_simulation


class TestCongestionLab(unittest.TestCase):
    def test_jains_index_bounds(self) -> None:
        self.assertAlmostEqual(jains_index([10.0, 10.0, 10.0]), 1.0)
        self.assertAlmostEqual(jains_index([10.0, 0.0]), 0.5)

    def test_deterministic_seed(self) -> None:
        r1 = run_simulation(cc="reno", aqm="droptail", seed=42)
        r2 = run_simulation(cc="reno", aqm="droptail", seed=42)
        self.assertEqual(r1, r2)
        self.assertGreater(r1.link_util, 0.5)

    def test_codel_reduces_queue_delay_vs_droptail(self) -> None:
        dt = run_simulation(cc="reno", aqm="droptail", seed=42)
        cd = run_simulation(cc="reno", aqm="codel", seed=42)
        self.assertLessEqual(cd.avg_queue_ms, dt.avg_queue_ms)


if __name__ == "__main__":
    unittest.main()
