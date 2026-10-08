"""
Smoke test to verify environment health and baseline arithmetic.
Ensures pytest and core Python mechanics are functional.
"""

import sys
import unittest


class TestEnvironmentSmoke(unittest.TestCase):
    """Basic smoke tests for environment and runtime readiness."""

    def test_python_version(self):
        """Verify Python runtime is at least 3.10."""
        self.assertGreaterEqual(
            sys.version_info.major,
            3,
            "Python major version must be 3"
        )
        self.assertGreaterEqual(
            sys.version_info.minor,
            10,
            "Python minor version must be >= 10"
        )

    def test_risk_reward_math_sanity(self):
        """Sanity check on exact R:R target arithmetic."""
        entry = 0.072350
        sl = 0.060738
        risk = entry - sl
        
        # TP1 must equal entry + (risk * 2.0)
        tp1 = entry + (risk * 2.0)
        self.assertAlmostEqual(tp1, 0.095574, places=5)
        
        # Target must be strictly greater than entry
        self.assertGreater(tp1, entry)


if __name__ == "__main__":
    unittest.main()