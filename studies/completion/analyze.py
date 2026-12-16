"""Measure each UE from its own first submission, then average its four-stream results."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2] / "results/completion"
source = ROOT / "ue.csv.gz"
cases = {"solo":1, "sync":4, "stagger":4, "streams":4, "clean":4,
         "busy":8, "slow":4, "wide":4, "late":4, "busy_late":8}
times = list(range(5,61,5))
# Only native standardized/deployed scheduling mechanisms enter the ranking.
# The air queue is fixed. Other air models are sensitivity experiments only.
native = {"FIFO","RR","SP"}
N = 32
batches = 8
rng = np.random.default_rng(20261215)
# All policies use the same resampled seed clusters, including the 8 bursts in each.
weights = rng.multinomial(N, np.full(N,1/N),size=4000) / N


def analyze():
    df = pd.read_csv(source, dtype={key:"category" for key in ("scenario","air","policy")})
    assert set(df.scenario) == set(cases)
    assert len(df.policy.unique()) == 15 and set(df.air)=={"RR","PF","Oldest","Grant1"}
    outputs, per_user, inputs = [], [], {}
    for (case, air, policy), x in df.groupby(["scenario","air","policy"],observed=True,sort=False):
        u = cases[case]
        expected = pd.MultiIndex.from_product([range(86100,86100+N),range(batches),range(u)])
        assert pd.MultiIndex.from_frame(x[["seed","batch","ue"]]).equals(expected)
        arrival = x.offset_us.to_numpy().reshape(-1,u)
        assert (arrival.min(axis=1)==0).all()
        assert np.array_equal(inputs.setdefault(case,arrival),arrival)
        done = x[[f"done{j}_us" for j in range(4)]].to_numpy().reshape(-1,u,4)
        step = 2000 if case=="streams" else 0
        release = arrival[:,:,None]+step*np.arange(4)
        assert np.all(done >= release) and np.all(done<300000)
        repolls = x.repolls.to_numpy().reshape(-1,u).sum(axis=1)
        cell, own = [x[[f"{name}{t}_B" for t in times]].to_numpy().reshape(-1,u,len(times))
                     for name in ("cell","own")]
        assert np.all(np.diff(cell,axis=-1)>=0) and np.all(np.diff(own,axis=-1)>=0)
        assert np.all(own>=cell) and np.all(own<=40000)
        for i,k in enumerate(times):
            budget = k*1000
            count = (done<=budget).sum(axis=2)
            relative = (done<=budget+arrival[:,:,None]).sum(axis=2)
            assert np.all(count*10000<=cell[:,:,i]) and np.all(relative*10000<=own[:,:,i])
            assert np.all(cell[:,:,i]<=(release<=budget).sum(axis=2)*10000)
            assert np.all(own[:,:,i]<=(release<=budget+arrival[:,:,None]).sum(axis=2)*10000)
            # Preserve the batch x UE matrix until AFTER integer division.
            limit = own[:,:,i]//10000
            assert np.all((relative<=limit) & (limit<=4))
            if not arrival.any():
                assert np.array_equal(relative,count) and np.array_equal(own[:,:,i],cell[:,:,i])
            factor = 80.0/k
            gap = (limit-relative)*factor
            # All users sharing a seed are resampled together.
            ci = np.quantile(weights@gap.reshape(N,batches,u).mean(axis=(1,2)),[.025,.975])
            role = "baseline" if policy in native and air=="RR" else "enhancement"
            key = dict(scenario=case,air=air,policy=policy,role=role,K_ms=k,users=u)
            outputs.append(dict(**key,ue_samples=relative.size,
                actual_frames_per_ue=relative.mean(),bound_frames_per_ue=limit.mean(),
                actual_ue_Mbps=factor*relative.mean(),bound_ue_Mbps=factor*limit.mean(),
                gap_ue_Mbps=gap.mean(),gap_lo_Mbps=ci[0],gap_hi_Mbps=ci[1],
                gain_pct=100*(limit-relative).sum()/relative.sum() if relative.sum() else np.nan,
                any_frame_pct=100*(relative>0).mean(),all_four_pct=100*(relative==4).mean(),
                common_actual_ue_Mbps=factor*count.mean(),
                common_bound_ue_Mbps=factor*(cell[:,:,i]//10000).mean(),
                repoll_batches=int((repolls>0).sum()),gap_no_repoll_Mbps=gap[repolls==0].mean()))
            if role=="baseline":
                assert not repolls.any()
                for j in range(u):
                    per_user.append(dict(**key,ue=j,batches=N*batches,
                        actual_ue_Mbps=factor*relative[:,j].mean(),
                        bound_ue_Mbps=factor*limit[:,j].mean(),
                        gap_ue_Mbps=gap[:,j].mean()))
    summary = pd.DataFrame(outputs)
    assert len(summary)==37*15*12
    summary.to_csv(ROOT/"summary.csv",index=False,float_format="%.6f")
    base = summary[summary.role=="baseline"]
    enhanced = summary[summary.role=="enhancement"]
    assert len(base)==10*3*12 and set(base.policy)==native and set(base.air)=={"RR"}
    best = base.loc[base.groupby(["scenario","K_ms"]).actual_ue_Mbps.idxmax()]
    pd.DataFrame(per_user).to_csv(ROOT/"per-user.csv",index=False,float_format="%.6f")
    base.to_csv(ROOT/"baseline.csv",index=False,float_format="%.6f")
    enhanced.to_csv(ROOT/"enhancements.csv",index=False,float_format="%.6f")
    best.to_csv(ROOT/"best.csv",index=False,float_format="%.6f")
    audit = dict(sha256=hashlib.sha256(source.read_bytes()).hexdigest(),rows=len(df),
                 frames=4*len(df),seeds=N,batches_per_seed=batches,simulations=len(summary)//12*N,
                 repolls=int(df.repolls.sum()),max_repolls=int(df.repolls.max()),
                 metric="per UE, K ms from that UE's first stream, floor separately before averaging",
                 max_effect_excluding_repolled_batches_Mbps=float((summary.gap_ue_Mbps-summary.gap_no_repoll_Mbps).abs().max()),
                 max_completion_from_origin_us=int(df.filter(regex="^done").max().max()),
                 checked=["paired offsets","identical seed/batch/UE keys","release before completion",
                          "monotone bytes","no future bytes","per UE: actual <= floor <= 4",
                          "identical windows for simultaneous arrivals","zero baseline repolls",
                          "no inter-batch completion overlap"])
    (ROOT/"checks.json").write_text(json.dumps(audit,indent=2)+"\n",encoding="utf-8")
    print(audit)


if __name__=="__main__":
    analyze()
