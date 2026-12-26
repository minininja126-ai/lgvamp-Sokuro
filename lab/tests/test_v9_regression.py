"""Regression and integrity guardrails for Kinesis LG V9 Duel evolution."""
import inspect
import unittest
from lab.core import load_brain
import test_duel_coherence as tc


class V9RegressionTests(unittest.TestCase):
    def test_unchanged_training_modes_vs_v7_and_v8(self):
        v7 = load_brain("v7")
        v8 = load_brain("v8")
        v9 = load_brain("v9")
        for mode in ("coach", "fixed"):
            for seed in (1, 4, 17):
                t7 = tc.replay(v7, mode, "mix", 4, seed, 400)[0]
                t8 = tc.replay(v8, mode, "mix", 4, seed, 400)[0]
                t9 = tc.replay(v9, mode, "mix", 4, seed, 400)[0]
                self.assertEqual(t7, t9, ("v7", mode, seed))
                self.assertEqual(t8, t9, ("v8", mode, seed))

    def test_aim_profiles_metrics_diagnostic_unchanged_vs_v7(self):
        v7 = load_brain("v7")
        v9 = load_brain("v9")
        self.assertEqual(v7.PROFILES, v9.PROFILES)
        self.assertEqual(v7.LG_STYLES, v9.LG_STYLES)
        for fn in ("_aim", "_sample", "_diagnostic", "_coach_score", "_coach_context", "_coach_compare", "_coach_tick"):
            self.assertEqual(
                inspect.getsource(getattr(v7.Kinesis, fn)),
                inspect.getsource(getattr(v9.Kinesis, fn)),
                fn,
            )
        for fn in ("__init__", "update", "summary"):
            self.assertEqual(
                inspect.getsource(getattr(v7.Metrics, fn)),
                inspect.getsource(getattr(v9.Metrics, fn)),
                "Metrics." + fn,
            )

    def test_style_aliases_and_all_archetypes_valid(self):
        v9 = load_brain("v9")
        b = v9.Kinesis(tc.Flat(), 4, "duel", 7, "bulletin")
        self.assertEqual(b.style, "wide")
        cfg = b.configure(style="raiz")
        self.assertEqual(cfg["active_style"], "tight")
        for sty in (*v9.STYLE_NAMES, "mix"):
            trace, _, bot = tc.replay(v9, "duel", sty, 4, 19, 200)
            self.assertEqual(bot.mode, "duel")
            self.assertEqual(bot.tactical_summary()["brain_version"], 9)
            self.assertTrue(all(len(c) == 7 and c[4] == v9.LG for c, *_ in trace))


if __name__ == "__main__":
    unittest.main()
