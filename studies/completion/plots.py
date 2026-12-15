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


def setup(a,title,ylabel):
    a.set_title(title,loc="left",fontsize=14,fontweight="bold",pad=12)
    a.set_xlabel("共同截止时间 K（ms）")
    a.set_ylabel(ylabel)
    a.grid(axis="y",color="#dde5ef",lw=.8)
    a.set_axisbelow(True)
    a.set_xticks(np.arange(5,61,5))
    a.set_xlim(4,61)
    a.set_ylim(bottom=0)


def save(f,name):
    f.savefig(root/(name+".png"),bbox_inches="tight",pad_inches=.17,facecolor="white")
    plt.close(f)


for case,k,title in [("stagger",15,"4 用户错峰"),("busy_late",25,"8 用户错峰、较强随机等待")]:
    f,axes=plt.subplots(1,2,figsize=(13,4.7))
    f.subplots_adjust(wspace=.23,top=.83)
    for a,metric,ref,unit,caption in zip(axes,["actual","actual_Mbps"],["pool","pool_Mbps"],
                                      ["平均帧数（帧/批）","完整帧交付速率（Mbps）"],["按时完成的帧数","按时完成的有效速率"]):
        for policy,color,mark in [("RR",orange,"^"),("SP",violet,"s"),("FIFO",blue,"o")]:
            g=base[(base.scenario==case)&(base.policy==policy)]
            a.plot(g.K_ms,g[metric],color=color,ls="--" if policy=="SP" else "-",marker=mark,
                   ms=6 if policy=="SP" else 3.8,lw=1.85,markerfacecolor="white" if policy=="SP" else color,label=policy)
        a.plot(g.K_ms,g[ref],color=green,marker="D",ms=4,lw=2.4,label="联合折算上界（FIFO 轨迹）")
        a.axvline(k,ls=":",color="#7b8d9f",zorder=0)
        a.fill_between(g.K_ms,g[metric],g[ref],color=green,alpha=.09)
        setup(a,title+" · "+caption,unit)
    h,l=axes[0].get_legend_handles_labels()
    f.legend(h[::-1],l[::-1],ncol=4,frameon=False,loc="upper center",bbox_to_anchor=(.5,1.025))
    save(f,case)

labels={"solo":"单用户，10–30 Mbps","clean":"4 用户，无额外等待","wide":"4 用户，错峰 20 ms",
        "sync":"4 用户，同时到达","stagger":"4 用户，错峰 8 ms","streams":"4 用户，流也错峰",
        "slow":"4 用户，10–30 Mbps","late":"4 用户，较强等待","busy":"8 用户，错峰 8 ms","busy_late":"8 用户，较强等待"}
g=best[best.K_ms==15].set_index("scenario").loc[list(labels)]
f,(a,b)=plt.subplots(1,2,figsize=(13,5.2),gridspec_kw={"width_ratios":[1,1.2]})
f.subplots_adjust(wspace=.22,top=.82)
y=np.arange(len(g))
a.barh(y,g.within_gap,color=blue,height=.62,label="用户内分散")
a.barh(y,g.across_gap,left=g.within_gap,color="#65bdb0",height=.62,label="跨用户余量")
a.set_yticks(y,list(labels.values()),fontsize=10)
a.invert_yaxis()
a.set_xlim(0,7.4)
a.set_xlabel("折算上界与最强基线的差距（帧/批）")
for i,v in enumerate(g.gap): a.text(v+.09,i,f"{v:.2f}",va="center",fontsize=10)
a.set_title("15 ms 截止时，缺口来自哪里",loc="left",fontsize=14,fontweight="bold",pad=12)
a.legend(ncol=2,loc="upper left",bbox_to_anchor=(0,1.25),frameon=False)
for case,col in [("stagger",blue),("busy",orange),("busy_late",green)]:
    q=best[best.scenario==case]
    b.plot(q.K_ms,q.gap,marker="o",ms=4,lw=2.1,color=col,label=labels[case])
    b.fill_between(q.K_ms,q.gap_lo,q.gap_hi,color=col,alpha=.12)
setup(b,"各截止时间下的差距","平均差距（帧/批）")
b.legend(loc="upper center",bbox_to_anchor=(.5,1.25),frameon=False,ncol=3,fontsize=9,columnspacing=1)
save(f,"gap")

f,a=plt.subplots(figsize=(9.5,4.4))
data=s.query("scenario=='busy_late' and K_ms==25 and policy=='FIFO'").set_index("air")
for key,label,color in [("RR","固定空口 RR",blue),("PF","等信道 PF 近似",green),
                        ("Oldest","早到优先",violet),("Grant1","1 ms 轮换",orange)]:
    r=data.loc[key]
    a.scatter(r.users_served,r.actual,s=115,c=color,zorder=5)
    offset={"Grant1":(-100,16),"PF":(-45,16),"RR":(10,-25),"Oldest":(10,8)}[key]
    a.annotate(f"{label}   {r.actual:.2f} 帧 / {r.users_served:.2f} 用户",(r.users_served,r.actual),
        xytext=offset,textcoords="offset points",color=color)
a.set(xlim=(3.35,8.1),ylim=(5.5,15.4),xlabel="每批至少收到一帧的用户数（共 8 用户）",ylabel="平均完成帧数（帧/批）")
a.grid(color="#e3e9ef")
a.set_title("固定传输层 FIFO，改变空口服务顺序  ·  8 用户较强等待，K = 25 ms",loc="left",pad=14,fontweight="bold")
save(f,"coverage")
