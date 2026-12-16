"""Recreate the figures from the published tables."""
import sys
from pathlib import Path
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
import pandas as pd

root = Path(__file__).resolve().parents[2]/"results/completion"
if len(sys.argv)>1:
    font_manager.fontManager.addfont(sys.argv[1])
    family = font_manager.FontProperties(fname=sys.argv[1]).get_name()
else:
    family = "Microsoft YaHei"
mpl.rcParams.update({"font.family":family,"font.size":11,"text.color":"#162f49",
    "axes.labelcolor":"#41556c","xtick.color":"#41556c","ytick.color":"#41556c",
    "axes.spines.right":False,"axes.spines.top":False,"axes.edgecolor":"#b3c2ce",
    "axes.unicode_minus":False,"savefig.dpi":165})
blue,green,orange,violet = "#205697","#008471","#d0781e","#7653a6"
base = pd.read_csv(root/"baseline.csv")
best = pd.read_csv(root/"best.csv")
s = pd.read_csv(root/"summary.csv")


def save(fig, name):
    fig.savefig(root/(name+".png"), bbox_inches="tight", pad_inches=.16)
    plt.close(fig)


def axes(title, left, right, end=60):
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.4))
    fig.subplots_adjust(top=.75, bottom=.16, wspace=.2)
    fig.suptitle(title, fontsize=15, fontweight="bold", y=.99)
    for a, label in zip(ax, (left, right)):
        a.set(title=label, xlabel="从本用户首帧提交起算的 K（ms）", xlim=(5,end))
        a.set_xticks(range(5,end+1,5))
        a.grid(axis="y", color="#dfe7ee")
        a.set_axisbelow(True)
    return fig, ax


def legend(fig, ax, n=4):
    handles, labels = ax.get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(.5,.91),
               frameon=False, ncol=n, fontsize=10)


for case, title, ref in [("stagger","4 用户错峰 0–8 ms  ·  共享 40–80 Mbps",15),
                         ("busy_late","8 用户错峰 0–8 ms  ·  较强逐包等待  ·  共享 40–80 Mbps",25)]:
    fig, ax = axes(title, "平均每用户完整帧数（帧）", "单用户完整帧交付速率（Mbps）")
    b = best[best.scenario==case].sort_values("K_ms")
    for a, unit in zip(ax, ("frames_per_ue", "ue_Mbps")):
        a.axvline(ref, color="#8796a6", ls=":", lw=1.3)
        a.fill_between(b.K_ms,b["actual_"+unit],b["bound_"+unit],color=green,alpha=.12)
        for p, name, c, m in [("FIFO","FIFO（均为 9）",blue,"o"),("SP","SP（分级）",violet,"x"),
                              ("RR","RR（均为 10）",orange,"^")]:
            x = base[(base.scenario==case)&(base.policy==p)].sort_values("K_ms")
            a.plot(x.K_ms,x["actual_"+unit],marker=m,ms=5,color=c,label=name,lw=1.8,
                   ls="-." if p=="SP" else "-",mfc="white")
        a.plot(b.K_ms,b["bound_"+unit],ls="--",color=green,label="各 K 最强基线的折算上界",lw=2)
        a.set_ylim(bottom=0)
    ax[0].set(ylim=(0,4.2),yticks=range(5))
    legend(fig,ax[0])
    save(fig,case)

old = pd.read_csv(root.parent/"quic-four-stream-10kb-priority10/priority-comparison.csv")
fig, ax = axes("同一用户的 4 条流  ·  新旧实验对照  ·  上行 10–30 Mbps",
               "FIFO（均为 9）  ·  单用户速率（Mbps）","RR（均为 10）  ·  单用户速率（Mbps）",40)
for a, p, key in zip(ax, ("FIFO","RR"), ("p9","p10")):
    x = base[(base.scenario=="solo")&(base.policy==p)&(base.K_ms<=40)].sort_values("K_ms")
    for col, field, label, c in [("completed","actual","实际",blue),("equivalent","bound","折算上界",green)]:
        a.plot(old.budget_ms,80*old[key+"_"+col]/old.batches/old.budget_ms,ls="--",color=c,
               marker="s",ms=4,mfc="white",label="原实验 · "+label)
        a.plot(x.K_ms,x[field+"_ue_Mbps"],color=c,marker="o",ms=4,label="本次 · "+label)
    a.set_ylim(0,18)
legend(fig,ax[0])
save(fig,"solo")

fig, ax = axes("每用户折算上界与实际交付的差距  ·  按 K 选择最强基线",
               "改变用户数和到达窗口（Mbps / 用户）","改变逐包等待（Mbps / 用户）")
for a, curves in zip(ax, [[("sync","4 人同时"),("stagger","4 人错峰 8 ms"),("wide","4 人错峰 20 ms"),("busy","8 人错峰 8 ms")],
                          [("clean","4 人无等待"),("stagger","4 人普通"),("late","4 人较强"),("busy_late","8 人较强")]]):
    for (case,name),c in zip(curves,[blue,green,orange,violet]):
        x = best[best.scenario==case].sort_values("K_ms")
        a.plot(x.K_ms,x.gap_ue_Mbps,marker="o",ms=3.6,color=c,label=name,lw=1.8)
        a.fill_between(x.K_ms,x.gap_lo_Mbps,x.gap_hi_Mbps,color=c,alpha=.11)
    a.set_ylim(0,7.6)
    a.legend(frameon=False,loc="upper right",fontsize=10)
fig.text(.5,.86,"所有用户均计入平均值，阴影表示按种子重抽样的 95% 区间",ha="center",fontsize=10)
save(fig,"gap")

x = s[(s.scenario=="busy_late")&(s.policy=="FIFO")&(s.K_ms==25)].set_index("air").loc[["RR","PF","Grant1","Oldest"]]
fig, ax = plt.subplots(1,2,figsize=(10.5,3.45),sharey=True)
fig.subplots_adjust(top=.75,wspace=.11)
fig.suptitle("8 用户较强等待  ·  传输层 FIFO  ·  每人 25 ms",fontsize=15,fontweight="bold")
for a, col, label, end, fmt in zip(ax,["actual_ue_Mbps","any_frame_pct"],
        ["单用户完整帧交付速率（Mbps）","至少收齐一帧的用户比例（%）"],[7.5,108],["%.2f","%.1f%%"]):
    bars=a.barh(range(4),x[col],height=.56,color=[blue,green,green,green])
    a.bar_label(bars,fmt=fmt,padding=4,fontsize=10)
    a.set(title=label,xlim=(0,end))
    a.set_yticks(range(4),["固定 RR（基线）","等信道 PF","约 1 ms 轮换","早到用户优先"])
    a.grid(axis="x",color="#dfe7ee")
    a.set_axisbelow(True)
ax[0].invert_yaxis()
save(fig,"coverage")
