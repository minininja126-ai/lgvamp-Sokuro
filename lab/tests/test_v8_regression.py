"""Regression and integrity guardrails for Kinesis LG V8 Duel evolution."""
import inspect
import unittest
from lab.core import load_brain
import test_duel_coherence as tc


class V8RegressionTests(unittest.TestCase):
    def test_unchanged_training_modes_vs_v7(self):
        v7 = load_brain("v7")
        v8 = load_brain("v8")
        for mode in ("coach", "fixed"):
            for seed in (1, 4, 17):
                self.assertEqual(
                    tc.replay(v7, mode, "mix", 4, seed, 400)[0],
                    tc.replay(v8, mode, "mix", 4, seed, 400)[0],
                    (mode, seed),
                )

    def test_aim_profiles_metrics_diagnostic_unchanged_vs_v7(self):
        v7 = load_brain("v7")
        v8 = load_brain("v8")
        self.assertEqual(v7.PROFILES, v8.PROFILES)
        self.assertEqual(v7.LG_STYLES, v8.LG_STYLES)
        for fn in ("_aim", "_sample", "_diagnostic", "_coach_score", "_coach_context", "_coach_compare", "_coach_tick"):
            self.assertEqual(
                inspect.getsource(getattr(v7.Kinesis, fn)),
                inspect.getsource(getattr(v8.Kinesis, fn)),
                fn,
            )
        for fn in ("__init__", "update", "summary"):
            self.assertEqual(
                inspect.getsource(getattr(v7.Metrics, fn)),
                inspect.getsource(getattr(v8.Metrics, fn)),
                "Metrics." + fn,
            )

    def test_style_aliases_and_all_archetypes_valid(self):
        v8 = load_brain("v8")
        b = v8.Kinesis(tc.Flat(), 4, "duel", 7, "bulletin")
        self.assertEqual(b.style, "wide")
        cfg = b.configure(style="raiz")
        self.assertEqual(cfg["active_style"], "tight")
        for sty in (*v8.STYLE_NAMES, "mix"):
            trace, _, bot = tc.replay(v8, "duel", sty, 4, 19, 200)
            self.assertEqual(bot.mode, "duel")
            self.assertTrue(all(len(c) == 7 and c[4] == v8.LG for c, *_ in trace))


if __name__ == "__main__":
    unittest.main()
