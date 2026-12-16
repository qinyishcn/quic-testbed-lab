"""Recompute per-UE rates and FCT from the original and supplemental QUIC runs."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

results = Path(__file__).resolve().parents[2] / "results"
old = results / "completion"
out = results / "stream-curves"
cases = {"solo":1,"sync":4,"stagger":4,"streams":4,"clean":4,
         "busy":8,"slow":4,"wide":4,"late":4,"busy_late":8}
native = ["FIFO","RR","SP"]
retained = native + ["SRPT","WRR","WFQ"]
added = ["WRR-Q","SWRR","WFQ-GPS","Tree","FIFO-Q"]
times = list(range(5,61,5))
samples = 32*8


def analyze():
    extra = pd.read_csv(out/"additional.csv.gz")
    assert set(extra.policy)==set(added) and set(extra.air)=={"RR"}
    prior = pd.read_csv(old/"ue.csv.gz",dtype={k:"category" for k in ("scenario","policy","air")})
    prior = prior[(prior.air=="RR") & prior.policy.isin(retained)]
    raw = pd.concat([prior, extra], ignore_index=True)
    assert len(raw)==sum(cases.values())*samples*(len(retained)+len(added))
    reference = pd.read_csv(old/"summary.csv").query('air=="RR"').set_index(["scenario","policy","K_ms"])
    winners = pd.read_csv(old/"best.csv").set_index(["scenario","K_ms"])
    rates, fcts, comparisons = [], [], []
    boot = np.random.default_rng(20261215).multinomial(32,np.full(32,1/32),4000)/32
    for case, n in cases.items():
        expected = pd.MultiIndex.from_product([range(86100,86132),range(8),range(n)])
        inputs, by_policy = None, {}
        for pol in retained+added:
            x = raw[(raw.scenario==case)&(raw.policy==pol)]
            assert pd.MultiIndex.from_frame(x[["seed","batch","ue"]]).equals(expected)
            off = x.offset_us.to_numpy()
            if inputs is None:
                inputs = off
            assert np.array_equal(off,inputs)
            end = x[[f"done{i}_us" for i in range(4)]].to_numpy()
            relative = end-off[:,None]
            release = np.arange(4)*(2000 if case=="streams" else 0)
            fct = (relative-release)/1000
            assert fct.min()>=0 and end.max()<300000
            own = x[[f"own{k}_B" for k in times]].to_numpy()
            assert np.all(np.diff(own,axis=1)>=0) and own.max()<=40000
            role = "baseline" if pol in native else "control" if pol=="FIFO-Q" else "enhancement"
            key = dict(scenario=case,users=n,air="RR",policy=pol,role=role,ue_samples=len(off))
            for j,name in enumerate(["S1","S2","S3","S4","all"]):
                a = fct[:,j] if j<4 else fct.ravel()
                fcts.append(dict(**key,stream=name,mean_ms=a.mean(),p50_ms=np.median(a),
                                 p95_ms=np.quantile(a,.95),p99_ms=np.quantile(a,.99)))
            for i,k in enumerate(times):
                count = (relative<=k*1000).sum(axis=1)
                bound = own[:,i]//10000
                assert np.all(count<=bound) and np.all(own[:,i]<=10000*(release<=k*1000).sum())
                actual = count*80/k
                gap = (bound-count)*80/k
                by_policy[pol,k] = actual.reshape(32,-1).mean(axis=1)
                row = dict(**key,K_ms=k,actual_ue_Mbps=actual.mean(),bound_ue_Mbps=bound.mean()*80/k,
                           gap_ue_Mbps=gap.mean(),any_frame_pct=100*(count>0).mean(),
                           all_four_pct=100*(count==4).mean(),repolls=int(x.repolls.sum()))
                if pol in retained:
                    r = reference.loc[case,pol,k]
                    for field in ("actual_ue_Mbps","bound_ue_Mbps","gap_ue_Mbps","any_frame_pct","all_four_pct"):
                        assert abs(r[field]-row[field])<5.1e-7
                rates.append(row)
        for k in times:
            win = max(native,key=lambda p:by_policy[p,k].mean().round(10))
            assert win==winners.loc[(case,k),"policy"]
            for p,q in [("SWRR","WRR-Q"),("WFQ-GPS","WRR-Q"),("FIFO-Q","FIFO"),
                        ("SRPT","FIFO"),("Tree","FIFO-Q"),("WRR-Q","WRR")]:
                d = by_policy[p,k]-by_policy[q,k]
                lo,hi = np.quantile(boot@d,[.025,.975])
                comparisons.append(dict(scenario=case,K_ms=k,policy=p,reference=q,
                                         delta_ue_Mbps=d.mean(),lo_Mbps=lo,hi_Mbps=hi))
    df = pd.DataFrame(rates)
    df.to_csv(out/"rates.csv",index=False,float_format="%.6f")
    pd.DataFrame(fcts).to_csv(out/"fct.csv",index=False,float_format="%.6f")
    pd.DataFrame(comparisons).to_csv(out/"paired.csv",index=False,float_format="%.6f")
    audit = dict(new_runs=10*len(added)*32,new_user_batches=len(extra),new_frames=len(extra)*4,
        original_points_checked=len(cases)*len(retained)*len(times),winner_checks=len(winners),
        new_repolls=int(extra.repolls.sum()),points=len(df),
        sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in
                (old/"ue.csv.gz",out/"additional.csv.gz")})
    (out/"checks.json").write_text(json.dumps(audit,indent=2)+"\n",encoding="utf-8")
    print(audit)


if __name__=="__main__":
    analyze()
