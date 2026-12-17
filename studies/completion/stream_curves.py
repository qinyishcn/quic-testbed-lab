"""Recompute per-UE rates and FCT from the original and supplemental QUIC runs."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

results = Path(__file__).resolve().parents[2] / "results"
old = results / "completion"
cases = {"solo":1,"sync":4,"stagger":4,"streams":4,"clean":4,
         "busy":8,"slow":4,"wide":4,"late":4,"busy_late":8}
native = ["FIFO","RR","SP"]
retained = native + ["SRPT","WRR","WFQ"]
added = ["WRR-Q","SWRR","WFQ-GPS","Tree","FIFO-Q"]
samples = 32*8


def analyze(large=False, random_sizes=False):
    large = large or random_sizes
    out = results / ("stream-random" if random_sizes else "stream-large" if large else "stream-curves")
    times = list(range(5,151 if large else 61,5))
    size = 125000 if large else 10000
    if large:
        raw = pd.read_csv(out/"ue.csv.gz")
        assert set(raw.policy)==set(retained+added) and set(raw.air)=={"RR"}
        if random_sizes:
            length_cols = [f"size{j}_B" for j in range(4)]
            keys = ["seed","batch","ue"]
            sizes = raw[keys+length_cols].drop_duplicates()
            assert not sizes.duplicated(keys).any() and len(sizes)==samples*8
            sizes.to_csv(out/"sizes.csv",index=False)
            masks = ((np.arange(16)[:,None] >> np.arange(4)) & 1)
    else:
        extra = pd.read_csv(out/"additional.csv.gz")
        assert set(extra.policy)==set(added) and set(extra.air)=={"RR"}
        prior = pd.read_csv(old/"ue.csv.gz",dtype={k:"category" for k in ("scenario","policy","air")})
        prior = prior[(prior.air=="RR") & prior.policy.isin(retained)]
        raw = pd.concat([prior, extra], ignore_index=True)
        reference = pd.read_csv(old/"summary.csv").query('air=="RR"').set_index(["scenario","policy","K_ms"])
        winners = pd.read_csv(old/"best.csv").set_index(["scenario","K_ms"])
    assert len(raw)==sum(cases.values())*samples*(len(retained)+len(added))
    rates, fcts, comparisons, best = [], [], [], []
    boot = np.random.default_rng(20261215).multinomial(32,np.full(32,1/32),4000)/32
    for case, n in cases.items():
        expected = pd.MultiIndex.from_product([range(86100,86132),range(8),range(n)])
        inputs, by_policy, rows = None, {}, {}
        period = 450000 if large and case=="slow" else 300000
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
            lengths = x[length_cols].to_numpy() if random_sizes else np.full_like(end,size)
            if random_sizes:
                assert np.all(lengths.sum(axis=1)==500000) and lengths.min()>=25000
                # All 16 subsets, including empty. A future frame cannot count.
                costs = lengths @ masks.T
                ready = (masks*release).max(axis=1)
            fct = (relative-release)/1000
            assert fct.min()>=0 and end.max()<period
            own = x[[f"own{k}_B" for k in times]].to_numpy()
            assert np.all(np.diff(own,axis=1)>=0) and own.max()<=4*size
            cell = x[[f"cell{k}_B" for k in times]].to_numpy()
            assert np.all(cell<=own) and np.array_equal(own[off==0],cell[off==0])
            if large:
                split = x[[f"stream{j}_50_B" for j in range(4)]].to_numpy()
                assert np.all((split>=0)&(split<=lengths))
                assert np.array_equal(split.sum(axis=1),x.own50_B.to_numpy())
                assert np.all(split[relative<=50000]==lengths[relative<=50000])
            role = "baseline" if pol in native else "control" if pol=="FIFO-Q" else "enhancement"
            key = dict(scenario=case,users=n,air="RR",policy=pol,role=role,ue_samples=len(off))
            groups = {f"S{j+1}":fct[:,j] for j in range(4)}
            groups["all"] = fct.ravel()
            if random_sizes:
                ordered = np.take_along_axis(fct,lengths.argsort(axis=1,kind="stable"),axis=1)
                groups.update(shortest=ordered[:,0],longest=ordered[:,-1])
            for name,a in groups.items():
                fcts.append(dict(**key,stream=name,mean_ms=a.mean(),p50_ms=np.median(a),
                                 p95_ms=np.quantile(a,.95),p99_ms=np.quantile(a,.99)))
            for i,k in enumerate(times):
                done = relative<=k*1000
                count = done.sum(axis=1)
                full = (done*lengths).sum(axis=1)
                budget = own[:,i]
                assert np.all(budget<=lengths[:,release<=k*1000].sum(axis=1))
                if random_sizes:
                    valid = (costs<=budget[:,None]) & (ready<=k*1000)
                    upper = np.where(valid,costs,0).max(axis=1)
                    # Maximizing count and maximizing complete bytes are separate objectives.
                    bound = (valid*masks.sum(axis=1)).max(axis=1)
                else:
                    bound = budget//size
                    upper = bound*size
                assert np.all(count<=bound) and np.all((full<=upper)&(upper<=budget))
                actual = full*8/(1000*k)
                gap = (upper-full)*8/(1000*k)
                upper_mean = upper.mean()*8/(1000*k)
                if not random_sizes:
                    upper_mean = bound.mean()*(size*8/1000)/k
                by_policy[pol,k] = actual.reshape(32,-1).mean(axis=1)
                row = dict(**key,K_ms=k,actual_ue_Mbps=actual.mean(),bound_ue_Mbps=upper_mean,
                           gap_ue_Mbps=gap.mean(),any_frame_pct=100*(count>0).mean(),
                           all_four_pct=100*(count==4).mean(),repolls=int(x.repolls.sum()))
                if large:
                    lo,hi = np.quantile(boot@gap.reshape(32,-1).mean(axis=1),[.025,.975])
                    row.update(period_ms=period//1000,frames=int(count.sum()),bound_frames=int(bound.sum()),
                               gap_lo_Mbps=lo,gap_hi_Mbps=hi,
                               gain_pct=100*gap.mean()/actual.mean() if actual.sum() else np.nan)
                    if random_sizes:
                        # Second ceiling: do not replace any actually completed stream.
                        keep = (done.astype(int) @ masks.T)==count[:,None]
                        kept = np.where(valid & keep,costs,0).max(axis=1)
                        assert np.all((full<=kept)&(kept<=upper))
                        row.update(complete_bytes=int(full.sum()),bound_bytes=int(upper.sum()),
                                   keep_bound_Mbps=kept.mean()*8/(1000*k),
                                   frames_per_user=count.mean(),shortest_done_pct=100*(
                                       done[np.arange(len(x)),lengths.argmin(axis=1)]).mean())
                elif pol in retained:
                    r = reference.loc[case,pol,k]
                    for field in ("actual_ue_Mbps","bound_ue_Mbps","gap_ue_Mbps","any_frame_pct","all_four_pct"):
                        assert abs(r[field]-row[field])<5.1e-7
                rates.append(row)
                rows[pol,k]=row
        for k in times:
            win = max(native,key=lambda p:by_policy[p,k].mean().round(10))
            if not large:
                assert win==winners.loc[(case,k),"policy"]
            best.append(rows[win,k])
            pairs = [("SWRR","WRR-Q"),("WFQ-GPS","WRR-Q"),("FIFO-Q","FIFO"),
                     ("SRPT","FIFO"),("Tree","FIFO-Q"),("WRR-Q","WRR")]
            if random_sizes:
                pairs += [("SP","FIFO"),("RR","FIFO"),("SRPT","SP")]
            for p,q in pairs:
                d = by_policy[p,k]-by_policy[q,k]
                lo,hi = np.quantile(boot@d,[.025,.975])
                comparisons.append(dict(scenario=case,K_ms=k,policy=p,reference=q,
                                         delta_ue_Mbps=d.mean(),lo_Mbps=lo,hi_Mbps=hi))
    df = pd.DataFrame(rates)
    df.to_csv(out/"rates.csv",index=False,float_format="%.6f")
    pd.DataFrame(fcts).to_csv(out/"fct.csv",index=False,float_format="%.6f")
    pd.DataFrame(comparisons).to_csv(out/"paired.csv",index=False,float_format="%.6f")
    if large:
        pd.DataFrame(best).to_csv(out/"best.csv",index=False,float_format="%.6f")
        focus = df[df.K_ms==50].copy()
        hist = []
        for (case,pol),x in raw.groupby(["scenario","policy"]):
            end = x[[f"done{i}_us" for i in range(4)]].to_numpy()
            counts = (end<=x.offset_us.to_numpy()[:,None]+50000).sum(axis=1)
            hist.append(dict(scenario=case,policy=pol,mean_received_B=x.own50_B.mean(),
                             payload_Mbps=x.own50_B.mean()*8/50000,
                             **{f"users_{j}_frames":int((counts==j).sum()) for j in range(5)}))
        focus.merge(pd.DataFrame(hist),on=["scenario","policy"],validate="one_to_one").to_csv(
            out/"at-50ms.csv",index=False,float_format="%.6f")
        audit = dict(frame_bytes=size,air_scale=4,period_ms=300,slow_period_ms=450,
            runs=len(cases)*len(retained+added)*32,user_batches=len(raw),frames=len(raw)*4,
            repolls=int(raw.repolls.sum()),points=len(df),best_points=len(best),
            max_done_us_by_case=raw.groupby("scenario")[[f"done{i}_us" for i in range(4)]].max().max(axis=1).to_dict(),
            sha256=hashlib.sha256((out/"ue.csv.gz").read_bytes()).hexdigest())
        if random_sizes:
            vals = sizes[length_cols].to_numpy()
            del audit["frame_bytes"]
            audit.update(total_bytes=500000,unique_inputs=len(sizes),min_bytes=int(vals.min()),
                         max_bytes=int(vals.max()),mean_bytes=vals.mean(),subsets=16)
            prior = pd.read_csv(results/"stream-large/at-50ms.csv")
            cols = ["scenario","policy","actual_ue_Mbps","bound_ue_Mbps","frames","ue_samples"]
            change = focus[cols].merge(prior[cols],on=["scenario","policy"],suffixes=("_random","_fixed"),
                                       validate="one_to_one")
            assert len(change)==len(focus) and (change.ue_samples_fixed==change.ue_samples_random).all()
            change["delta_Mbps"] = change.actual_ue_Mbps_random-change.actual_ue_Mbps_fixed
            change.to_csv(out/"vs-fixed.csv",index=False,float_format="%.6f")
        (out/"checks.json").write_text(json.dumps(audit,indent=2)+"\n",encoding="utf-8")
        print(audit)
        return
    audit = dict(new_runs=10*len(added)*32,new_user_batches=len(extra),new_frames=len(extra)*4,
        original_points_checked=len(cases)*len(retained)*len(times),winner_checks=len(winners),
        new_repolls=int(extra.repolls.sum()),points=len(df),
        sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in
                (old/"ue.csv.gz",out/"additional.csv.gz")})
    (out/"checks.json").write_text(json.dumps(audit,indent=2)+"\n",encoding="utf-8")
    print(audit)


if __name__=="__main__":
    ap = argparse.ArgumentParser()
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--large", action="store_true")
    group.add_argument("--random-sizes", action="store_true")
    args = ap.parse_args()
    analyze(args.large,args.random_sizes)
