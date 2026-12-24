"""overlap面积守恒+CHM字段语义回归(2026-12-23)。"""
import os,sys
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shapely.geometry import box
import ground_identity as gi
def main():
    areas=[("veg_walk",box(0,0,100,100)),("veg_walk",box(50,0,150,100)),
           ("open",box(0,0,200,100)),("veg_pending",box(25,25,75,75))]
    a,c,st=gi.final_exclusive_partition(areas,[],buildings=[box(180,0,200,100)],frame_poly=box(0,0,200,100))
    cons=st["conservation"]; print(cons)
    assert cons["ok"], cons
    assert abs(cons["delta_m2"])<=max(1.0,cons["sliver_budget_m2"]), cons
    assert cons["triple_or_more_overlap_m2"]>0, cons  # open+walk+pending三重
    assert st["same_kind_overlap_m2"]<=1.0
    # CHM字段: candidate为主键, kept为deprecated别名同值
    a2,c2,st2=gi.provisional405_to_pending([("forest",box(0,0,100,100))],[],chm_polys=[box(0,0,100,60)])
    assert st2["chm_candidate_faces"]==1 and st2["chm_kept_faces"]==1, st2
    assert a2[0][0]=="veg_pending"
    print("PASS test_overlap_conservation")
if __name__=="__main__": main()
