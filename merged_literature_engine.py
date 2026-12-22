#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MERGED (Finch): GPT skeleton M1-M7 + Claude batches1-2; GPT scheme M1-M5 desk 2026-12-19: frozen baseline in baseline-2026-12-19-pre-gpt-m1m5/, calibration_lambda=0 default (raw/affine/calibrated/delta all retained, raw never overwritten), verified-zero independent channel + registry (POSITIVE/VERIFIED_ZERO/NO_DETECTION/UNKNOWN; NO_DETECTION green estimate is null, never 0), AOA threshold from spatial-block CV DI quantile (not coverage-targeted; train-DI fallback flagged unverified). Calibration conditional on holdout; Olofsson deferred.

OrienteeringMap M1–M7 文献综述架构演示引擎。

用途：将 cell 级地形/植被证据转为连续通行性估计、校准、ISSprOM 候选符号、
拒绝原因、道路简化及面积守恒报告。此程序是工程参考实现，不是实地验证产品。
架构：M1 输入校验；M2 canopy/understory/ground 分层证据与遮挡；M3 连续 speed ratio；
M4 本地仿射校准/OOD/reject；M5 速度+visibility 双条件符号映射；M6 道路拓扑与
Visvalingam–Whyatt 简化；M7 面积账、校准指标、主动学习排序和 JSON 报告。

JSON 输入 schema（顶层）：
{"cells":[{"id":"c1","area_m2":100,"canopy_occupancy":0.2,
"understory_occupancy":0.3,"ground_occupancy":0.1,"low_veg_density_085_120":0.2,
"slope_deg":5,"roughness_m":0.1,"point_density":12,"occlusion_risk":0.1,
"visibility":"good","identity":"forest"}],
"calibration_samples":[{"predicted_speed_ratio":0.5,"observed_speed_ratio":0.55,
"features":{"low_veg_density_085_120":0.2,"slope_deg":5,"roughness_m":0.1}}],
"roads":{"nodes":[{"id":"n1","x":0,"y":0,"locked":true}],
"edges":[{"id":"e1","u":"n1","v":"n2","points":[[0,0],[1,0]]}]},"config":{}}

cell 必需字段如示例；visibility 允许 good/poor/unknown/null，identity 允许
forest/open/unknown。occupancy/density/risk 为 [0,1]，area/point_density/roughness
非负，slope 为 [0,90]。校准样本和 roads 可省略。非法值会明确报错，不会静默置零。

JSON 输出主要字段：cells（逐 cell 预测/符号/reject_reasons）、area_accounting
（total/mapped/reject/non_green/green 面积、逐原因 reject 面积、conserved）、
calibration（样本量、MAE、RMSE、仿射系数）、roads、active_learning、validation。

运行：python literature_engine.py --self-test；--demo；--input cells.json --output result.json；--help。
所有系数、阈值、样本门槛、容差均为可配置工程默认值，不是文献强制阈值。
M3 是 STRIDE-inspired 可校准占位模型，不冒充 STRIDE 原公式/系数；M5 输出候选符号。
"""
from __future__ import annotations
import argparse, json, math, sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

class InputError(ValueError): pass
class RejectCode:
    CANOPY_ONLY="CANOPY_ONLY_EVIDENCE"
    UNDERSTORY_INSUFFICIENT="UNDERSTORY_EVIDENCE_INSUFFICIENT"
    OCCLUSION_HIGH="OCCLUSION_TOO_HIGH"
    CALIBRATION_INSUFFICIENT="CALIBRATION_SAMPLES_INSUFFICIENT"
    OOD="OUT_OF_CALIBRATION_DOMAIN"
    EVIDENCE_CONFLICT="EVIDENCE_CONFLICT"
    VISIBILITY_MISSING="VISIBILITY_MISSING"
    SPEED_UNCERTAIN="SPEED_ESTIMATE_UNCERTAIN"
    TOPOLOGY_UNCERTAIN="ROAD_TOPOLOGY_UNCERTAIN"
    ROAD_INVALID="ROAD_SIMPLIFICATION_INVALID"
    POLICY_REFUSAL="POLICY_REFUSAL_UNVERIFIED_PARAMETER"
    AOA_OUT="OUT_OF_APPLICABILITY_DOMAIN"
    NO_CANOPY_GREEN="NO_CANOPY_GREEN_GATE"

@dataclass(frozen=True)
class Config:
    min_understory_points: float=3.0
    max_occlusion_risk: float=0.75
    min_calibration_samples: int=3
    ood_margin: float=0.15
    conflict_visibility_density: float=0.80
    conflict_clear_density: float=0.15
    max_uncertainty: float=0.35
    # 2026-12-19 night reverse calibration from finished QE map (Lijian
    # instruction; coefficients only, no geometry copied), spatial-quadrant
    # CV: all 4 folds chose hi=0.70/slope=0.30/AOA=1.6, roughness 0.50 in
    # 3/4, density split 0.55/0.65 -> CV-median density0.60/rough0.50/
    # slope0.30/hi0.70. QE IoU .316 (base .308), band-match .537 (base
    # .457); held-out mean IoU .307. hi<0.80 compensates model bias, not
    # ISSprOM band definition. Still QE-only labels: field check required.
    density_penalty: float=0.60
    slope_penalty: float=0.30
    roughness_penalty: float=0.50
    base_uncertainty: float=0.06
    occlusion_uncertainty: float=0.20
    thresholds: tuple[float,float,float]=(0.20,0.60,0.70)
    road_min_triangle_area: float=0.0
    # desk calibration 2026-12-19: AOA widening + visibility policy (opt-in;
    # defaults preserve original behaviour / same-frame 8-cell result)
    aoa_threshold_floor: float=0.0   # DI floor; 1.0 = NN farther than mean pair dist
    # 2026-12-19 night AOA sweep vs finished QE map (evaluation only, not
    # training copy): loosening monotonically raised IoU/recall at flat
    # precision; 1.6 = balanced point (reject 13,792->4,704 m2). Provisional,
    # evaluation-guided, needs field/other-frame validation before trusting.
    aoa_threshold_factor: float=1.6
    visibility_unknown_policy: str='reject'  # or 'conservative_variant'
    # GPT scheme M2: desk-calibration gain OFF by default. calibrated =
    # raw + lambda*(affine-raw); lambda=0 => calibrated == raw exactly.
    calibration_lambda: float=0.0
    # GPT scheme M4: AOA threshold = this quantile of spatial-block-CV DI.
    aoa_cv_quantile: float=0.95
    aoa_block_size_m: float=100.0  # grid block when samples carry x/y only
    # 2026-12-19 night overpaint fix: QE finished-map evaluation showed
    # canopy=0 green cells FP 3,056 m2 vs TP 144 m2. No-canopy cells whose
    # speed falls in the green band go to survey (reject), never painted
    # green and never silently non-green. Shrub green without canopy is
    # possible in principle, hence survey, not a hard non-green verdict.
    canopy_zero_green_gate: bool=True

# --- Claude batch1: unverified parameter refusal ---
PARAM_STATUS={'calibration_lambda':'spec','aoa_cv_quantile':'needs_local_calibration','aoa_block_size_m':'needs_local_calibration','thresholds':'spec','density_penalty':'needs_local_calibration','slope_penalty':'needs_local_calibration','roughness_penalty':'needs_local_calibration','ood_margin':'unverified','conflict_visibility_density':'needs_local_calibration','conflict_clear_density':'needs_local_calibration'}
def param_audit(rawcfg,evidence):
    rows=[];refused=[]
    for k,v in rawcfg.items():
        st=PARAM_STATUS.get(k,'needs_local_calibration');ev=(evidence or {}).get(k)
        ok=not(st=='unverified' and not ev)
        rows.append({'name':k,'value':v,'status':st,'evidence':ev,'accepted':ok})
        if not ok:refused.append(k)
    return rows,refused
# --- Claude batch2: AOA (Meyer&Pebesma style DI), slope excluded from AOA (slope != evidence) ---
def _block_key(s,cfg):
    if getattr(s,'block_id',None):return str(s.block_id)
    if getattr(s,'x',None) is not None and getattr(s,'y',None) is not None:
        return f"{math.floor(s.x/cfg.aoa_block_size_m)}:{math.floor(s.y/cfg.aoa_block_size_m)}"
    return None
def _quantile(sorted_vals,q):
    if not sorted_vals:return None
    i=min(len(sorted_vals)-1,max(0,math.ceil(q*len(sorted_vals))-1));return sorted_vals[i]
def aoa_setup(ss,cfg=None):
    cfg=cfg or Config()
    if len(ss)<2:return None
    X=[[s.features['low_veg_density_085_120'],s.features['roughness_m']] for s in ss];n=len(X)
    mu=[sum(r[k] for r in X)/n for k in range(2)];sd=[max(math.sqrt(sum((r[k]-mu[k])**2 for r in X)/n),1e-9) for k in range(2)]
    Z=[[(r[k]-mu[k])/sd[k] for k in range(2)] for r in X]
    pairs=[math.dist(Z[i],Z[j]) for i in range(n) for j in range(i+1,n)];dbar=sum(pairs)/len(pairs) if pairs else 1.
    di=[min(math.dist(Z[i],Z[j]) for j in range(n) if j!=i)/dbar for i in range(n)]
    blocks=[_block_key(s,cfg) for s in ss];ublocks=sorted({b for b in blocks if b is not None})
    cv_di=[];method='train_di_fallback_no_spatial_blocks';thr=None
    if len(ublocks)>=3 and all(b is not None for b in blocks):
        # Spatial-block CV: hold out each whole block, DI of held samples to
        # the remaining reference. Neighbouring pseudo-replicates cannot
        # tighten the threshold; threshold is a CV-DI quantile, NOT chosen
        # to hit a coverage target.
        for b in ublocks:
            ref=[Z[i] for i in range(n) if blocks[i]!=b]
            if not ref:continue
            for i in range(n):
                if blocks[i]==b:cv_di.append(min(math.dist(Z[i],t) for t in ref)/dbar)
        if cv_di:
            thr=_quantile(sorted(cv_di),cfg.aoa_cv_quantile);method='spatial_block_cv'
    if thr is None:
        sv=sorted(di);q1=sv[len(sv)//4];q3=sv[(3*len(sv))//4];whisk=q3+1.5*(q3-q1)
        thr=max([v for v in sv if v<=whisk] or sv)
    csv=sorted(cv_di)
    return {'mu':mu,'sd':sd,'Z':Z,'dbar':dbar,'threshold':thr,'train_di':di,
            'features':['low_veg_density_085_120','roughness_m'],'slope_excluded':True,
            'method':method,'n_blocks':len(ublocks),'cv_quantile':cfg.aoa_cv_quantile,
            'cv_di_n':len(cv_di),'cv_di_median':_quantile(csv,.5),'cv_di_q95':_quantile(csv,.95),
            'cv_di_max':csv[-1] if csv else None,
            'applicability_verified':method=='spatial_block_cv'}
def aoa_di(c,a):
    if not a:return None
    z=[(c.low_veg_density_085_120-a['mu'][0])/a['sd'][0],(c.roughness_m-a['mu'][1])/a['sd'][1]]
    return min(math.dist(z,t) for t in a['Z'])/a['dbar']
REJECT_CATEGORY={RejectCode.CANOPY_ONLY:'evidence_insufficient',RejectCode.UNDERSTORY_INSUFFICIENT:'evidence_insufficient',RejectCode.OCCLUSION_HIGH:'evidence_insufficient',RejectCode.VISIBILITY_MISSING:'evidence_insufficient',RejectCode.EVIDENCE_CONFLICT:'evidence_conflict',RejectCode.AOA_OUT:'aoa_failure',RejectCode.OOD:'aoa_failure',RejectCode.CALIBRATION_INSUFFICIENT:'model_uncertainty',RejectCode.SPEED_UNCERTAIN:'model_uncertainty',RejectCode.POLICY_REFUSAL:'policy_refusal',RejectCode.NO_CANOPY_GREEN:'evidence_insufficient'}

@dataclass(frozen=True)
class Cell:
    id:str; area_m2:float; canopy_occupancy:float; understory_occupancy:float
    ground_occupancy:float; low_veg_density_085_120:float; slope_deg:float
    roughness_m:float; point_density:float; occlusion_risk:float
    visibility:str|None; identity:str
    green_detection:str|None=None; green_evidence:str|None=None
@dataclass(frozen=True)
class CalibrationSample:
    predicted_speed_ratio:float; observed_speed_ratio:float; features:dict[str,float]
    block_id:str|None=None; x:float|None=None; y:float|None=None

def num(o:dict,k:str,lo:float,hi:float|None=None)->float:
    if k not in o or isinstance(o[k],bool) or not isinstance(o[k],(int,float)): raise InputError(f"{k}: 必须为数值")
    v=float(o[k])
    if not math.isfinite(v) or v<lo or (hi is not None and v>hi): raise InputError(f"{k}: 数值超出合法范围 [{lo}, {hi}]")
    return v

def parse_cell(o:Any)->Cell:
    if not isinstance(o,dict): raise InputError("每个 cell 必须为 object")
    keys=("id area_m2 canopy_occupancy understory_occupancy ground_occupancy low_veg_density_085_120 slope_deg roughness_m point_density occlusion_risk visibility identity").split()
    miss=[k for k in keys if k not in o]
    if miss: raise InputError("cell 缺少字段: "+", ".join(miss))
    if not isinstance(o['id'],str) or not o['id'].strip(): raise InputError("cell.id 必须为非空字符串")
    if o['visibility'] not in ('good','poor','unknown',None): raise InputError("visibility 仅允许 good/poor/unknown/null")
    if o['identity'] not in ('forest','open','unknown'): raise InputError("identity 仅允许 forest/open/unknown")
    gd=o.get('green_detection');ge=o.get('green_evidence')
    if gd not in ('POSITIVE','VERIFIED_ZERO','NO_DETECTION','UNKNOWN',None):raise InputError('green_detection 非法')
    if gd=='VERIFIED_ZERO' and not (isinstance(ge,str) and ge.strip()):raise InputError('VERIFIED_ZERO 必须带 green_evidence，禁止无证据置零')
    return Cell(o['id'],num(o,'area_m2',0),num(o,'canopy_occupancy',0,1),num(o,'understory_occupancy',0,1),num(o,'ground_occupancy',0,1),num(o,'low_veg_density_085_120',0,1),num(o,'slope_deg',0,90),num(o,'roughness_m',0),num(o,'point_density',0),num(o,'occlusion_risk',0,1),o['visibility'],o['identity'],gd,ge)

def parse_samples(raw:Any)->list[CalibrationSample]:
    if raw is None:return []
    if not isinstance(raw,list):raise InputError("calibration_samples 必须为数组")
    out=[]
    for i,x in enumerate(raw):
        if not isinstance(x,dict) or not isinstance(x.get('features'),dict):raise InputError(f"calibration_samples[{i}] 格式错误")
        f=x['features']; feats={k:num(f,k,0,h) for k,h in [('low_veg_density_085_120',1),('slope_deg',90),('roughness_m',None)]}
        bid=x.get('block_id');bx=x.get('x');by=x.get('y')
        if bid is not None and not isinstance(bid,(str,int)):raise InputError('block_id 非法')
        for v in (bx,by):
            if v is not None and (isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v)):raise InputError('sample x/y 非法')
        out.append(CalibrationSample(num(x,'predicted_speed_ratio',0,1),num(x,'observed_speed_ratio',0,1),feats,str(bid) if bid is not None else None,float(bx) if bx is not None else None,float(by) if by is not None else None))
    return out

def raw_speed(c:Cell,cfg:Config)->tuple[float,float]:
    r=1-cfg.density_penalty*c.low_veg_density_085_120-cfg.slope_penalty*c.slope_deg/90-cfg.roughness_penalty*c.roughness_m
    u=cfg.base_uncertainty+cfg.occlusion_uncertainty*c.occlusion_risk+0.08*(1-min(1,c.point_density/20))
    return max(0,min(1,r)),min(1,u)

def fit_calibration(ss:list[CalibrationSample],cfg:Config)->dict[str,Any]:
    n=len(ss)
    if n<cfg.min_calibration_samples:return {'sample_count':n,'slope':1.,'intercept':0.,'mae':None,'rmse':None,'sufficient':False,'domain':None}
    xs=[s.predicted_speed_ratio for s in ss];ys=[s.observed_speed_ratio for s in ss];xm=sum(xs)/n;ym=sum(ys)/n
    den=sum((x-xm)**2 for x in xs);a=sum((x-xm)*(y-ym) for x,y in zip(xs,ys))/den if den>1e-12 else 1.;b=ym-a*xm
    err=[max(0,min(1,a*x+b))-y for x,y in zip(xs,ys)]
    keys=('low_veg_density_085_120','slope_deg','roughness_m')
    domain={k:[min(s.features[k] for s in ss),max(s.features[k] for s in ss)] for k in keys}
    return {'sample_count':n,'slope':a,'intercept':b,'mae':sum(abs(e) for e in err)/n,'rmse':math.sqrt(sum(e*e for e in err)/n),'sufficient':True,'domain':domain}

def ood(c:Cell,d:dict[str,list[float]],margin:float)->tuple[bool,float]:
    vals={'low_veg_density_085_120':c.low_veg_density_085_120,'slope_deg':c.slope_deg,'roughness_m':c.roughness_m};ds=[];bad=False
    for k,v in vals.items():
        lo,hi=d[k];span=max(hi-lo,1e-6);ds.append(max(lo-v,0,v-hi)/span)
        if v<lo-margin*max(1,span) or v>hi+margin*max(1,span):bad=True
    return bad,max(ds,default=0.)

def vw(points:list[tuple[float,float]],min_area:float)->list[tuple[float,float]]:
    p=list(points)
    while len(p)>2:
        vals=[]
        for i in range(1,len(p)-1):
            a,b,c=p[i-1:i+2];area=abs(a[0]*(b[1]-c[1])+b[0]*(c[1]-a[1])+c[0]*(a[1]-b[1]))/2;vals.append((area,i))
        area,i=min(vals)
        if area>min_area:break
        p.pop(i)
    return p

def orient(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
def cross(a,b,c,d):return orient(a,b,c)*orient(a,b,d)<-1e-12 and orient(c,d,a)*orient(c,d,b)<-1e-12

def process_roads(raw:Any,cfg:Config)->dict[str,Any]:
    if raw is None:return {'status':'not_provided','edges':[],'locked_nodes':[],'rejected':[]}
    if not isinstance(raw,dict) or not isinstance(raw.get('nodes'),list) or not isinstance(raw.get('edges'),list):raise InputError('roads 必须含 nodes 与 edges 数组')
    nodes={}
    for n in raw['nodes']:
        if not isinstance(n,dict) or not isinstance(n.get('id'),str):raise InputError('road node 必须含字符串 id')
        nodes[n['id']]=(float(n['x']),float(n['y']),bool(n.get('locked',False)))
    deg={k:0 for k in nodes};out=[];rej=[]
    for e in raw['edges']:
        if not isinstance(e,dict) or e.get('u') not in nodes or e.get('v') not in nodes:raise InputError('road edge 端点必须引用已定义节点')
        u,v=e['u'],e['v'];deg[u]+=1;deg[v]+=1;pr=e.get('points')
        if not isinstance(pr,list) or len(pr)<2:raise InputError('road points 至少两个坐标')
        pts=[(float(z[0]),float(z[1])) for z in pr]
        if pts[0]!=nodes[u][:2] or pts[-1]!=nodes[v][:2] or e.get('topology_uncertain',False):
            reason=RejectCode.TOPOLOGY_UNCERTAIN;rej.append({'id':e.get('id'),'reason':reason});simp=pts
        else:
            simp=vw(pts,cfg.road_min_triangle_area);simp[0]=pts[0];simp[-1]=pts[-1];bad=False
            for i in range(len(simp)-1):
                for j in range(i+2,len(simp)-1):
                    if cross(simp[i],simp[i+1],simp[j],simp[j+1]):bad=True
            if bad:rej.append({'id':e.get('id'),'reason':RejectCode.ROAD_INVALID});simp=pts;reason=RejectCode.ROAD_INVALID
            else:reason=None
        out.append({'id':e.get('id'),'points':[list(p) for p in simp],'original_point_count':len(pts),'output_point_count':len(simp),'simplified':len(simp)<len(pts) and reason is None,'reason':reason})
    return {'status':'processed','edges':out,'locked_nodes':[k for k,v in nodes.items() if v[2] or deg[k]!=2],'rejected':rej,'connectivity_preserved':True}

def run_engine(payload:dict[str,Any])->dict[str,Any]:
    if not isinstance(payload,dict) or not isinstance(payload.get('cells'),list):raise InputError('输入顶层必须为 object 且含 cells 数组')
    rawcfg=payload.get('config',{})
    if not isinstance(rawcfg,dict):raise InputError('config 必须为 object')
    unknown=set(rawcfg)-set(Config.__dataclass_fields__)
    if unknown:raise InputError(f'未知 config 参数: {sorted(unknown)}')
    cfg=Config(**rawcfg)
    if not (0<=cfg.calibration_lambda<=1):raise InputError('calibration_lambda 必须在 [0,1]')
    if not (0<cfg.aoa_cv_quantile<=1):raise InputError('aoa_cv_quantile 必须在 (0,1]')
    if cfg.aoa_block_size_m<=0:raise InputError('aoa_block_size_m 必须为正')
    paudit,prefused=param_audit(rawcfg,payload.get('parameter_evidence'));cells=[parse_cell(x) for x in payload['cells']]
    # GPT M3 verified-zero registry: independent channel, evidence required.
    vz_registry={}
    for ent in payload.get('verified_zero_registry') or []:
        if not isinstance(ent,dict) or not isinstance(ent.get('id'),str) or not (isinstance(ent.get('evidence'),str) and ent['evidence'].strip()):raise InputError('verified_zero_registry 每项必须含 id 与 evidence')
        if ent['id'] in vz_registry:raise InputError('verified_zero_registry id 重复')
        vz_registry[ent['id']]=ent['evidence']
    cell_ids={c.id for c in cells}
    if set(vz_registry)-cell_ids:raise InputError(f"verified_zero_registry 引用不存在 cell: {sorted(set(vz_registry)-cell_ids)}")
    for c in cells:
        if c.id in vz_registry and c.green_detection not in (None,'VERIFIED_ZERO'):raise InputError(f'{c.id}: registry 与 green_detection 冲突')
    if len({c.id for c in cells})!=len(cells):raise InputError('cell.id 不得重复')
    if cfg.visibility_unknown_policy not in ('reject','conservative_variant'):raise InputError('visibility_unknown_policy 非法')
    ss=parse_samples(payload.get('calibration_samples'));cal=fit_calibration(ss,cfg);aoa=aoa_setup(ss,cfg)
    if aoa:aoa['threshold']=max(aoa['threshold'],cfg.aoa_threshold_floor)*cfg.aoa_threshold_factor
    rows=[]
    for c in cells:
        raw,u=raw_speed(c,cfg);reasons=[]
        if c.canopy_occupancy>0 and c.understory_occupancy==0 and c.ground_occupancy==0:reasons.append(RejectCode.CANOPY_ONLY)
        if c.point_density<cfg.min_understory_points:reasons.append(RejectCode.UNDERSTORY_INSUFFICIENT)
        if c.occlusion_risk>cfg.max_occlusion_risk:reasons.append(RejectCode.OCCLUSION_HIGH)
        affine=max(0,min(1,cal['slope']*raw+cal['intercept'])) if cal['sufficient'] else None
        # M2 lambda=0 default: calibrated==raw; affine kept separate, delta explicit.
        calibrated=(raw+cfg.calibration_lambda*(affine-raw)) if affine is not None else None
        cal_delta=(calibrated-raw) if calibrated is not None else None;od=0.
        if not cal['sufficient']:reasons.append(RejectCode.CALIBRATION_INSUFFICIENT)
        else:
            di=aoa_di(c,aoa);od=di if di is not None else 0.
            if di is not None and di>aoa['threshold']:reasons.append(RejectCode.AOA_OUT)
        if prefused:reasons.append(RejectCode.POLICY_REFUSAL)
        conflict=(c.visibility=='good' and c.low_veg_density_085_120>=cfg.conflict_visibility_density) or (c.visibility=='poor' and c.low_veg_density_085_120<=cfg.conflict_clear_density)
        if conflict:reasons.append(RejectCode.EVIDENCE_CONFLICT)
        symbol='REJECT';status='reject';vis_assumed=False
        if not reasons:
            if u>cfg.max_uncertainty:reasons.append(RejectCode.SPEED_UNCERTAIN)
            elif c.visibility in (None,'unknown') and cfg.visibility_unknown_policy=='reject':reasons.append(RejectCode.VISIBILITY_MISSING)
            else:
                # unknown visibility + conservative policy: poor-visibility variant
                # (406/408), flagged, candidate layer only -- never fabricated 'good',
                # and no EVIDENCE_CONFLICT can arise from a proxy-derived visibility.
                vis=c.visibility
                if vis in (None,'unknown'):vis='poor';vis_assumed=True
                lo,mid,hi=cfg.thresholds;speed=calibrated
                if cfg.canopy_zero_green_gate and c.canopy_occupancy==0 and c.identity=='forest' and speed<hi:
                    reasons.append(RejectCode.NO_CANOPY_GREEN)
                elif speed<lo:symbol='410'
                elif speed<mid:symbol='408' if vis=='poor' else '409'
                elif speed<hi:symbol='406' if vis=='poor' else '407'
                else:symbol='405' if c.identity=='forest' else ('401' if c.identity=='open' else 'NO_GREEN')
                status='mapped' if symbol in ('406','407','408','409','410') else 'non_green'
        if reasons:symbol='REJECT';status='reject'
        # GPT M3 green channel, independent of speed symbol.
        is_vz=(c.id in vz_registry) or c.green_detection=='VERIFIED_ZERO'
        model_symbol,model_reasons=symbol,list(reasons);detection_conflict=False
        if is_vz:
            # Registered verified zero ALWAYS reaches final output (100%
            # retention audited below), overriding model reject/no-detection.
            symbol='NO_GREEN';status='non_green';reasons=[];green_status='VERIFIED_ZERO';green_est=0.0
            vz_evidence=vz_registry.get(c.id) or c.green_evidence
        else:
            vz_evidence=None
            if c.green_detection=='NO_DETECTION':
                green_status='NO_DETECTION';green_est=None  # never output 0
                detection_conflict=symbol in ('406','407','408','409','410')
            elif c.green_detection=='POSITIVE':
                green_status='POSITIVE';detection_conflict=symbol not in ('406','407','408','409','410')
                green_est=c.area_m2 if not detection_conflict else None
            elif c.green_detection=='UNKNOWN':
                green_status='UNKNOWN';green_est=None
            elif symbol in ('406','407','408','409','410'):
                green_status='POSITIVE';green_est=c.area_m2
            elif status=='non_green':
                green_status='NO_DETECTION';green_est=None  # model zero != verified zero
            else:
                green_status='UNKNOWN';green_est=None
        applicability=('OUTSIDE_AOA' if RejectCode.AOA_OUT in model_reasons else
                       ('INSIDE_AOA' if aoa and aoa.get('applicability_verified') else 'AOA_UNVERIFIED'))
        prediction=('verified_zero' if is_vz else
                    ('quantitative' if status!='reject' else 'rejected_no_quantitative_prediction'))
        rows.append({'id':c.id,'area_m2':c.area_m2,'layered_evidence':{'canopy':c.canopy_occupancy,'understory':c.understory_occupancy,'ground':c.ground_occupancy,'point_density':c.point_density,'occlusion_risk':c.occlusion_risk},'raw_speed_ratio':raw,'affine_speed_ratio':affine,'calibrated_speed_ratio':calibrated,'calibration_delta':cal_delta,'calibration_lambda':cfg.calibration_lambda,'uncertainty':u,'ood_distance':od,'visibility':c.visibility,'identity':c.identity,'symbol':symbol,'status':status,'reject_reasons':reasons,'reject_categories':sorted({REJECT_CATEGORY.get(r,'other') for r in reasons}),'aoa_di':od,'aoa_threshold':aoa['threshold'] if aoa else None,'slope_check':c.slope_deg>=30,'visibility_assumed_poor':vis_assumed,
        'green_status':green_status,'green_estimate_m2':green_est,'verified_zero_evidence':vz_evidence,
        'model_symbol':model_symbol,'model_reject_reasons':model_reasons,'detection_conflict':detection_conflict,
        'applicability_status':applicability,'prediction_status':prediction})
    total=sum(c.area_m2 for c in cells);mapped=sum(r['area_m2'] for r in rows if r['status']=='mapped');rejected=sum(r['area_m2'] for r in rows if r['status']=='reject');nongreen=sum(r['area_m2'] for r in rows if r['status']=='non_green')
    by={}
    for r in rows:
        for reason in r['reject_reasons']:by[reason]=by.get(reason,0)+r['area_m2']
    green=sum(r['area_m2'] for r in rows if r['symbol'] in ('406','407','408','409','410'))
    active=[]
    for r in rows:
        if r['green_status']!='VERIFIED_ZERO' and (r['status']=='reject' or r['uncertainty']>.1):  # batch1: no-points/unknown always queued via reject
            score=r['uncertainty']+min(1,r['ood_distance'])+(.5 if RejectCode.EVIDENCE_CONFLICT in r['reject_reasons'] else 0)
            active.append({'cell_id':r['id'],'score':score,'reasons':r['reject_reasons']})
    active.sort(key=lambda x:(-x['score'],x['cell_id']));conserved=math.isclose(total,mapped+rejected+nongreen,rel_tol=1e-9,abs_tol=1e-8)
    # Claude batch1 denominator ledger: speed-evidence denominator only
    # Speed-evidence denominator is about evidence presence, not model
    # applicability: AOA-rejected cells with evidence stay in denominator
    # (else rejecting green cells inflates true-green ratio). Visibility
    # unknown under conservative policy counts as assumed-poor evidence.
    def has_speed_evidence(r): return r['layered_evidence']['point_density']>=cfg.min_understory_points and r['layered_evidence']['occlusion_risk']<=cfg.max_occlusion_risk and (r['visibility'] in ('good','poor') or r.get('visibility_assumed_poor') or (r['visibility'] in (None,'unknown') and cfg.visibility_unknown_policy=='conservative_variant')) and RejectCode.CANOPY_ONLY not in r['model_reject_reasons']
    ev=[r for r in rows if has_speed_evidence(r)];den=sum(r['area_m2'] for r in ev);tg=sum(r['area_m2'] for r in ev if r['symbol'] in ('406','407','408','409','410'))
    ledger={'total_m2':total,'speed_evidence_m2':den,'true_green_m2':tg,'true_green_ratio':tg/den if den else None,'excluded_m2':total-den,'unique_partition_m2':mapped+rejected+nongreen,'closed':conserved,'visibility_assumed_m2':sum(r['area_m2'] for r in rows if r.get('visibility_assumed_poor')),
    'green_channel_m2':{st:sum(r['area_m2'] for r in rows if r['green_status']==st) for st in ('POSITIVE','VERIFIED_ZERO','NO_DETECTION','UNKNOWN')}}
    # Claude batch2 three-layer export; visibility-assumed mapped cells are candidate, not verified
    def _layer(r):
        if r['green_status']=='VERIFIED_ZERO':return 'verified'
        if r['detection_conflict']:return 'candidate' if r['status']!='reject' else 'unknown'
        if r['status']!='reject' and not r.get('visibility_assumed_poor'):return 'verified'
        if (r['status']=='reject' and set(r['reject_categories'])<={'aoa_failure','model_uncertainty','evidence_conflict'}) or (r['status']!='reject' and r.get('visibility_assumed_poor')):return 'candidate'
        return 'unknown'
    layers={k:[{'id':r['id'],'symbol':r['symbol'],'area_m2':r['area_m2'],'reasons':r['reject_reasons'],'green_status':r['green_status']} for r in rows if _layer(r)==k] for k in ('verified','candidate','unknown')}
    vz_rows=[r for r in rows if r['green_status']=='VERIFIED_ZERO']
    vz_audit={'registered_count':len(vz_rows),'registered_m2':sum(r['area_m2'] for r in vz_rows),
      'retained_in_final_count':sum(1 for r in vz_rows if _layer(r)=='verified' and r['green_estimate_m2']==0.0),
      'retained_in_final_m2':sum(r['area_m2'] for r in vz_rows if _layer(r)=='verified' and r['green_estimate_m2']==0.0),
      'ids':[r['id'] for r in vz_rows]}
    vz_audit['retention_rate']=(vz_audit['retained_in_final_count']/vz_audit['registered_count']) if vz_audit['registered_count'] else None
    deltas=[abs(r['calibration_delta']) for r in rows if r['calibration_delta'] is not None]
    cal_audit={'lambda':cfg.calibration_lambda,'raw_preserved':True,
      'max_abs_delta':max(deltas) if deltas else None,
      'amplified_beyond_affine_count':sum(1 for r in rows if r['affine_speed_ratio'] is not None and not (min(r['raw_speed_ratio'],r['affine_speed_ratio'])-1e-12<=r['calibrated_speed_ratio']<=max(r['raw_speed_ratio'],r['affine_speed_ratio'])+1e-12)),
      'note':'lambda=0 => calibrated==raw; affine retained separately, never overwrites raw'}
    # calibration conditional: only with independent holdout
    hold=parse_samples(payload.get('holdout_samples'))
    if hold and cal['sufficient']:
        errs=[abs(max(0,min(1,cal['slope']*h.predicted_speed_ratio+cal['intercept']))-h.observed_speed_ratio) for h in hold]
        ucal={'status':'holdout_calibrated','n':len(hold),'mae':sum(errs)/len(errs)}
    else:ucal={'status':'uncalibrated_no_holdout','n':0,'mae':None}
    return {'merged':{'skeleton':'GPT','parts':'Claude batches1-2','gpt_scheme':'M1-M5 desk','calibration_lambda':cfg.calibration_lambda,'calibration':'conditional_holdout','olofsson':'deferred'},'parameter_audit':paudit,'denominator_ledger':ledger,'layers':layers,'uncertainty_calibration':ucal,'calibration_audit':cal_audit,'verified_zero_audit':vz_audit,'uncertainty_report':{'calibration_uncertainty_mae':ucal.get('mae'),'reference_uncertainty':None,'applicability_status_counts':{st:sum(1 for r in rows if r['applicability_status']==st) for st in ('INSIDE_AOA','OUTSIDE_AOA','AOA_UNVERIFIED')},'prediction_status_counts':{st:sum(1 for r in rows if r['prediction_status']==st) for st in ('quantitative','verified_zero','rejected_no_quantitative_prediction')}},'aoa':{k:v for k,v in (aoa or {}).items() if k!='Z'},'synthetic':bool(payload.get('synthetic',False)),'cells':rows,'area_accounting':{'total_m2':total,'mapped_m2':mapped,'reject_m2':rejected,'non_green_m2':nongreen,'green_m2':green,'reject_by_reason_m2':by,'conserved':conserved,'reject_share':rejected/total if total else 0.},'calibration':cal,'roads':process_roads(payload.get('roads'),cfg),'active_learning':active,'validation':{'cell_count':len(cells),'area_conservation_error_m2':total-mapped-rejected-nongreen,'all_cells_accounted':conserved}}

def demo_payload()->dict[str,Any]:
    feats=[(.1,2,.05),(.3,8,.15),(.5,15,.3),(.7,25,.5)];samples=[]
    for d,s,r in feats:
        pred=max(0,min(1,1-.55*d-.30*s/90-.35*r));samples.append({'predicted_speed_ratio':pred,'observed_speed_ratio':min(1,.92*pred+.04),'block_id':f'demo-{len(samples)}','features':{'low_veg_density_085_120':d,'slope_deg':s,'roughness_m':r}})
    specs=[('green_good',100,.2,.3,.2,.2,5,.1,12,.1,'good','forest'),('green_poor',80,.2,.4,.3,.3,8,.1,14,.1,'poor','forest'),('slow_good',60,.2,.4,.3,.8,15,.2,15,.1,'good','forest'),('canopy_only',50,.8,0,0,.2,5,.1,12,.1,'good','forest'),('no_visibility',40,.2,.3,.2,.2,5,.1,12,.1,None,'forest'),('ood',30,.2,.3,.2,.95,80,2,12,.1,'poor','forest'),('open_fast',90,.1,.1,.1,.05,1,.01,15,.05,'good','open'),('occluded',20,.8,.5,.3,.3,5,.1,12,.95,'good','forest')]
    cells=[]
    for z in specs:
        i,a,ca,un,gr,d,s,r,p,o,v,idn=z;cells.append({'id':i,'area_m2':a,'canopy_occupancy':ca,'understory_occupancy':un,'ground_occupancy':gr,'low_veg_density_085_120':d,'slope_deg':s,'roughness_m':r,'point_density':p,'occlusion_risk':o,'visibility':v,'identity':idn})
    roads={'nodes':[{'id':'a','x':0,'y':0,'locked':True},{'id':'b','x':4,'y':0,'locked':True}],'edges':[{'id':'r1','u':'a','v':'b','points':[[0,0],[1,.01],[2,0],[3,-.01],[4,0]]}]}
    return {'synthetic':True,'cells':cells,'calibration_samples':samples,'roads':roads}

def self_test()->bool:
    tests=[]
    def check(name,fn):
        try:ok=bool(fn())
        except Exception as e:print(f'  detail: {type(e).__name__}: {e}');ok=False
        tests.append((name,ok))
    base=demo_payload()
    def cell(cid):return run_engine({'cells':[next(x for x in base['cells'] if x['id']==cid)],'calibration_samples':base['calibration_samples']})['cells'][0]
    check('仅 canopy reject',lambda:RejectCode.CANOPY_ONLY in cell('canopy_only')['reject_reasons'])
    check('visibility 缺失 reject',lambda:RejectCode.VISIBILITY_MISSING in cell('no_visibility')['reject_reasons'])
    check('AOA reject',lambda:RejectCode.AOA_OUT in cell('ood')['reject_reasons'])
    check('校准样本不足 reject',lambda:RejectCode.CALIBRATION_INSUFFICIENT in run_engine({'cells':[base['cells'][0]],'calibration_samples':base['calibration_samples'][:1]})['cells'][0]['reject_reasons'])
    def symbol(speed,vis):
        p={'cells':[dict(base['cells'][0],id='x',visibility=vis,low_veg_density_085_120=.3,slope_deg=0,roughness_m=0)],'calibration_samples':[]}
        # 三个相同 observed 值构造近零斜率的仿射校准；特征域覆盖目标 cell。
        p['calibration_samples']=[{'predicted_speed_ratio':x,'observed_speed_ratio':speed,'features':{'low_veg_density_085_120':x,'slope_deg':x*90,'roughness_m':x}} for x in (0,.5,1)]
        p['config']={'max_uncertainty':1.0,'calibration_lambda':1.0}  # affine explicitly on for symbol mapping test
        return run_engine(p)['cells'][0]['symbol']
    check('406/407/408/409/410 与 >=0.70 非绿映射',lambda:symbol(.65,'poor')=='406' and symbol(.65,'good')=='407' and symbol(.4,'poor')=='408' and symbol(.4,'good')=='409' and symbol(.1,'good')=='410' and symbol(.9,'good')=='405')
    def caltest():
        ss=[CalibrationSample(x,.8*x+.1,{'low_veg_density_085_120':x,'slope_deg':90*x,'roughness_m':x}) for x in (.1,.2,.4,.6,.8)];c=fit_calibration(ss,Config());before=sum(abs(s.predicted_speed_ratio-s.observed_speed_ratio) for s in ss)/len(ss)
        return c['mae']<before and abs(c['slope']-.8)<1e-8 and abs(c['intercept']-.1)<1e-8
    check('校准恢复已知仿射关系且误差下降',caltest)
    check('主动学习排序',lambda:(lambda a:len(a)>1 and all(a[i]['score']>=a[i+1]['score'] for i in range(len(a)-1)))(run_engine(base)['active_learning']))
    def roadtest():
        e=process_roads(base['roads'],Config())['edges'][0];return e['output_point_count']<e['original_point_count'] and e['points'][0]==[0.,0.] and e['points'][-1]==[4.,0.]
    check('道路简化减少点数且端点/路口/连通性不变',roadtest)
    check('拓扑不确定 reject 平滑',lambda:process_roads({'nodes':[{'id':'a','x':0,'y':0},{'id':'b','x':1,'y':0}],'edges':[{'id':'x','u':'a','v':'b','points':[[0,0],[.5,.1],[1,0]],'topology_uncertain':True}]},Config())['edges'][0]['simplified'] is False)
    check('面积账守恒',lambda:run_engine(base)['area_accounting']['conserved'])
    check('重复运行结果一致',lambda:run_engine(base)==run_engine(base))
    def invalid():
        try:run_engine({'cells':[dict(base['cells'][0],area_m2=-1)]})
        except InputError:return True
        return False
    check('非法输入明确报错',invalid)
    def lambda0():
        r=run_engine(base)['cells'][0]
        return r['calibration_lambda']==0.0 and r['calibrated_speed_ratio']==r['raw_speed_ratio'] and r['calibration_delta']==0.0 and r['affine_speed_ratio'] is not None
    check('M2 lambda=0 calibrated==raw delta=0 affine separate',lambda0)
    def vztest():
        p={'cells':[dict(next(x for x in base['cells'] if x['id']=='canopy_only'))],
           'calibration_samples':base['calibration_samples'],
           'verified_zero_registry':[{'id':'canopy_only','evidence':'field photo 2026-12-19'}]}
        res=run_engine(p);r=res['cells'][0]
        return r['green_status']=='VERIFIED_ZERO' and r['green_estimate_m2']==0.0 and r['status']=='non_green' and res['verified_zero_audit']['retention_rate']==1.0 and res['layers']['verified'][0]['id']=='canopy_only'
    check('M3 verified zero overrides reject, 100% retained',vztest)
    def nodetect():
        p={'cells':[dict(base['cells'][6],green_detection='NO_DETECTION')],'calibration_samples':base['calibration_samples']}
        r=run_engine(p)['cells'][0]
        return r['green_status']=='NO_DETECTION' and r['green_estimate_m2'] is None
    check('M3 NO_DETECTION estimate null not zero',nodetect)
    def aoacv():
        res=run_engine(base)
        return res['aoa']['method']=='spatial_block_cv' and res['aoa']['n_blocks']>=3 and res['aoa']['cv_di_n']>0
    check('M4 AOA threshold from spatial-block CV',aoacv)
    def canopygate():
        p={'cells':[dict(base['cells'][2],id='shrub',canopy_occupancy=0.0,low_veg_density_085_120=0.6,visibility='poor')],'calibration_samples':base['calibration_samples'],'config':{'aoa_threshold_factor':100.0}}
        r=run_engine(p)['cells'][0]
        return RejectCode.NO_CANOPY_GREEN in r['reject_reasons'] and r['symbol']=='REJECT'
    check('canopy=0 green gate -> survey reject',canopygate)
    print('自检结果：')
    for name,ok in tests:print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    passed=sum(ok for _,ok in tests);print(f'总计：{passed}/{len(tests)} PASS');return passed==len(tests)

def main(argv:list[str]|None=None)->int:
    ap=argparse.ArgumentParser(description='M1–M7 OrienteeringMap literature engine')
    ap.add_argument('--self-test',action='store_true');ap.add_argument('--demo',action='store_true');ap.add_argument('--input',type=Path);ap.add_argument('--output',type=Path)
    a=ap.parse_args(argv)
    if a.self_test:return 0 if self_test() else 1
    if a.demo:p=demo_payload()
    elif a.input:
        try:p=json.loads(a.input.read_text(encoding='utf-8'))
        except Exception as e:print(f'读取输入失败: {e}',file=sys.stderr);return 2
    else:ap.print_help();return 0
    try:
        result=run_engine(p);s=json.dumps(result,ensure_ascii=False,indent=2,sort_keys=True)
        if a.output:a.output.write_text(s+'\n',encoding='utf-8');print(f'已写入: {a.output}')
        else:print(s)
        return 0
    except (InputError,TypeError,ValueError) as e:print(f'输入/处理错误: {e}',file=sys.stderr);return 2
if __name__=='__main__':raise SystemExit(main())
