# -*- coding: utf-8 -*-
"""literature_engine 单测（合成数据，不依赖真实点云）。"""
import unittest

import numpy as np

import literature_engine as le


def make_ev(shape=(40, 40), veg=0.0, canopy=0.0, gdens=1.0,
            pdens=5.0, identity=None):
    occ = {n: np.zeros(shape) for n in le.BAND_NAMES}
    occ["occ_085_120"][:] = veg
    occ["occ_gt2"][:] = canopy
    return le.Evidence(
        cell_m=1.0, occupancy=occ, ndvd=np.zeros(shape),
        point_density=np.full(shape, pdens),
        ground_density=np.full(shape, gdens),
        occlusion_risk=np.zeros(shape), slope=np.zeros(shape),
        roughness=np.zeros(shape), identity=identity)


class TestSpeedAndSymbol(unittest.TestCase):
    def test_open_forest_405_verified(self):
        r = le.classify(make_ev(veg=0.0))
        self.assertTrue((r["symbol"] == "405").all())
        self.assertTrue((r["layer"] == "verified").all())

    def test_dense_low_veg_410(self):
        r = le.classify(make_ev(veg=0.9))
        self.assertTrue((r["symbol"] == "410").all())

    def test_speed_monotonic_in_veg(self):
        s = [le.speed_ratio(make_ev(veg=v)).mean()
             for v in (0.0, 0.1, 0.3, 0.6)]
        self.assertEqual(s, sorted(s, reverse=True))

    def test_identity_overrides_vegetation(self):
        ident = np.full((40, 40), "lawn", dtype=object)
        r = le.classify(make_ev(veg=0.9, identity=ident))
        self.assertTrue((r["symbol"] == "401").all())
        self.assertTrue((r["layer"] == "verified").all())


class TestThreeLayers(unittest.TestCase):
    def test_occlusion_forces_unknown_u2(self):
        ev = make_ev(veg=0.0, canopy=1.0, gdens=0.0)
        ev.occlusion_risk[:] = 0.9
        r = le.classify(ev)
        self.assertTrue((r["layer"] == "unknown").all())
        self.assertTrue((r["unknown_cause"] == "U2").all())

    def test_no_points_unknown_u1(self):
        r = le.classify(make_ev(pdens=0.0, gdens=0.0))
        self.assertTrue((r["layer"] == "unknown").all())
        self.assertTrue((r["unknown_cause"] == "U1").all())

    def test_weak_evidence_not_verified(self):
        # 档界附近 + 弱证据 -> 不得 verified
        r = le.classify(make_ev(veg=0.08, gdens=0.02, pdens=0.2))
        self.assertFalse((r["layer"] == "verified").any())


class TestLedgerAndTrueGreen(unittest.TestCase):
    def test_true_green_intersection(self):
        sym = np.array([["406", "405"], ["408", "410"]], dtype=object)
        ev_mask = np.array([[True, True], [False, True]])
        frame = np.ones((2, 2), bool)
        out = le.true_green_ratio(sym, ev_mask, frame)
        # TG∩E∩F = (0,0),(1,1) = 2；E∩F = 3
        self.assertEqual(out["true_green_m2"], 2.0)
        self.assertAlmostEqual(out["ratio"], 2 / 3)

    def test_ledger_unexplained_green_loss_incomplete(self):
        led = le.Ledger()
        led.record("S4", {"406": 100.0, "405": 100.0})
        led.record("S6", {"406": 40.0, "405": 160.0})
        status, _ = led.check()
        self.assertEqual(status, "INCOMPLETE")

    def test_ledger_explained_loss_ok(self):
        led = le.Ledger()
        led.record("S4", {"406": 100.0, "405": 100.0})
        led.lose_green("covered_by_paved", 60.0)
        led.record("S6", {"406": 40.0, "405": 160.0})
        self.assertEqual(led.check()[0], "OK")

    def test_green_loss_reason_required(self):
        with self.assertRaises(ValueError):
            le.Ledger().lose_green("", 10.0)

    def test_geometry_error_not_zero(self):
        area, st = le.safe_area(None)
        self.assertIsNone(area)
        self.assertEqual(st, le.GeometryStatus.ERROR)


class TestTopKAndCalibration(unittest.TestCase):
    def test_topk_only_unknown_spaced(self):
        ev = make_ev(shape=(100, 100), pdens=0.0, gdens=0.0)
        r = le.classify(ev)
        pts = le.topk_survey_points(r, ev, k=5, min_spacing_m=30)
        self.assertEqual(len(pts), 5)
        for i, (r1, c1, _, _) in enumerate(pts):
            for r2, c2, _, _ in pts[i + 1:]:
                self.assertGreaterEqual((r1 - r2) ** 2 + (c1 - c2) ** 2,
                                        30 ** 2)

    def test_calibration_perfect(self):
        probs = np.eye(4)[[0, 1, 2, 3]] * 0.97 + 0.01
        probs /= probs.sum(axis=1, keepdims=True)
        m = le.calibration_metrics(probs, np.array([0, 1, 2, 3]))
        self.assertEqual(m["accuracy"], 1.0)
        self.assertLess(m["ece"], 0.1)

    def test_green_pr(self):
        sym = np.array([["406", "405"]], dtype=object)
        truth = np.array([["408", "406"]], dtype=object)
        out = le.green_precision_recall(sym, truth)
        self.assertEqual(out["precision"], 1.0)
        self.assertEqual(out["recall"], 0.5)


class TestPipeline(unittest.TestCase):
    def test_run_summary_conserves_area(self):
        ev = make_ev(shape=(50, 50), veg=0.2)
        _, summary, _ = le.run(ev)
        self.assertEqual(summary["frame_m2"], 2500.0)
        self.assertAlmostEqual(sum(summary["layer_m2"].values()),
                               2500.0)
        self.assertEqual(summary["ledger_status"], "OK")

    def test_evidence_from_points(self):
        rng = np.random.default_rng(0)
        n = 20000
        x = rng.uniform(0, 50, n); y = rng.uniform(0, 50, n)
        h = rng.uniform(0, 1.5, n)
        gnd = h < 0.1
        ev = le.evidence_from_points(x, y, h, gnd, (50, 50))
        self.assertEqual(ev.shape, (50, 50))
        self.assertTrue((ev.ndvd >= -1).all() and (ev.ndvd <= 1).all())
        _, summary, _ = le.run(ev)
        self.assertEqual(summary["ledger_status"], "OK")

    def test_precomputed_adapter(self):
        shape = (30, 30)
        ev = le.evidence_from_precomputed(
            band=np.full(shape, 2.0), tot=np.full(shape, 10.0),
            gnd=np.full(shape, 5.0), mid=np.ones(shape))
        self.assertIn("proxy", ev.source_note)
        _, summary, _ = le.run(ev)
        self.assertIsNotNone(summary["true_green"]["ratio"])


if __name__ == "__main__":
    unittest.main()
