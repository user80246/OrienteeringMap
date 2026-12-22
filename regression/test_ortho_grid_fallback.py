# -*- coding: utf-8 -*-
"""正射回退链回归：无 tif 时随包身份格按覆盖命中；
全链失败交付门具名 FAIL；覆盖不足 FAIL。"""
import os, sys, tempfile, hashlib, json
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import ortho_identity as oi
import ground_identity as gi

def main():
    with tempfile.TemporaryDirectory() as td:
        R = np.full((100, 120), 60, np.uint8)
        G = np.full((100, 120), 140, np.uint8)
        B = np.full((100, 120), 60, np.uint8)
        p = os.path.join(td, "oi-test.npz")
        np.savez_compressed(p, R=R, G=G, B=B, x0=1000.0,
                            y1=2000.0, src="CoV 2022 正射")
        sha = hashlib.sha256(open(p, "rb").read()).hexdigest()
        json.dump({"grids": [{"file": "oi-test.npz",
                              "sha256": sha}]},
                  open(os.path.join(td, "MANIFEST.json"), "w"))
        old = oi._CACHE_DIR; oi._CACHE_DIR = td
        try:
            obj = oi.OrthoIdentity.__new__(oi.OrthoIdentity)
            obj.log = lambda *a: None
            got = obj._shipped_grid(1010, 1920, 1100, 1990)
            assert got is not None and got[0].shape == (70, 90), got
            assert obj._shipped_grid(0, 0, 10, 10) is None
            # SHA 不符跳过
            json.dump({"grids": [{"file": "oi-test.npz",
                                  "sha256": "0" * 64}]},
                      open(os.path.join(td, "MANIFEST.json"), "w"))
            assert obj._shipped_grid(1010, 1920, 1100, 1990) is None
        finally:
            oi._CACHE_DIR = old
    base = {"unresolved_share": 0.0, "pending_share": 0.0,
            "unidentified_share": 0.0}
    g = gi.delivery_gate(dict(base, ortho_identity={
        "ok": False, "source": None, "known_frac": 0.0,
        "failure": "CoV 瓦片与 Esri 影像均不可用"}))
    assert not g["pass"] and any("ortho identity" in f
                                 for f in g["failures"]), g
    g = gi.delivery_gate(dict(base, ortho_identity={
        "ok": True, "source": "grid", "known_frac": 0.99}))
    assert g["pass"], g
    print("test_ortho_grid_fallback PASS")

if __name__ == "__main__":
    main()
