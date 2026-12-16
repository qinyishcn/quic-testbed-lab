"""Draw all eight stream schedulers together with the published per-UE reference."""
from pathlib import Path
import sys
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import pandas as pd

root = Path(__file__).resolve().parents[2]/"results"
out = root/"stream-curves"
r = pd.read_csv(out/"rates.csv")
best = pd.read_csv(root/"completion/best.csv")
font = "Microsoft YaHei"
if len(sys.argv)>1:
    font_manager.fontManager.addfont(sys.argv[1])
    font = font_manager.FontProperties(fname=sys.argv[1]).get_name()
ink, muted, grid = "#132f47", "#486176", "#dbe5ec"
mpl.rcParams.update({"font.family":font,"font.size":11,"text.color":ink,"axes.labelcolor":muted,
    "xtick.color":muted,"ytick.color":muted,"axes.spines.right":False,"axes.spines.top":False,
    "axes.edgecolor":"#becdd7","axes.unicode_minus":False,"savefig.dpi":165})
# Display label, colour, marker, line style, width. Distinguish coincident
# series with nested markers, never by moving observations.
style = {
    "FIFO":("FIFO · 优先级 9","#174982","o","-",3.4),
    "RR":("RR · 优先级 10","#cf462c","^","-",2.1),
    "SP":("严格优先级 SP","#7045a3","x",(0,(5,3)),1.9),
    "WRR-Q":("WRR","#ce7900","s","-",1.85),
    "SWRR":("分散式 SWRR","#b12871","D",(0,(4,2)),1.9),
    "WFQ-GPS":("WFQ","#017c90","v","-",1.9),
    "Tree":("依赖树","#677f13","P",(0,(5,2,1,2)),2),
    "SRPT":("SRPT","#199fe1",".",(0,(1,3)),1.6),
    "ref":("完整性上界","#172b38",None,(0,(6,3)),2.3)}
titles = {
    "solo":"1 用户  ·  四流同时提交", "sync":"4 用户同时到达  ·  四流同时提交",
    "stagger":"4 用户错峰 0–8 ms  ·  四流同时提交", "streams":"4 用户错峰 0–8 ms  ·  四流间隔 2 ms",
    "clean":"4 用户错峰 0–8 ms  ·  无额外等待", "busy":"8 用户错峰 0–8 ms  ·  普通等待",
    "slow":"4 用户错峰 0–8 ms  ·  低容量", "wide":"4 用户错峰 0–20 ms  ·  四流同时提交",
    "late":"4 用户错峰 0–8 ms  ·  较强等待", "busy_late":"8 用户错峰 0–8 ms  ·  较强等待"}


def draw(ax,x,y,pol,example=False):
    _,color,marker,ls,lw = style[pol]
    size = {"FIFO":8.8,"SRPT":6.5,"SP":5.5}.get(pol,5.5)
    ax.plot(x,y,color=color,marker=marker,ms=size,lw=lw,ls=ls,
            mfc="none" if pol in ("FIFO","WRR-Q","SWRR") else color,mew=1.35,
            markevery=[1] if example else None,clip_on=False)


for case,title in titles.items():
    k = 25 if case=="busy_late" else 15
    cap = "10–30" if case in ("solo","slow") else "40–80"
    a = r[r.scenario==case]
    b = best[best.scenario==case].sort_values("K_ms")
    ref = b[b.K_ms==k].iloc[0]
    fig = plt.figure(figsize=(12.3,6.1))
    ax = fig.add_axes([.075,.19,.555,.61])
    table = fig.add_axes([.665,.16,.313,.68])
    fig.text(.052,.922,title,fontsize=17,fontweight="bold")
    fig.text(.052,.861,f"每用户 4 × 10 kB     /     上行共享 {cap} Mbps     /     空口按用户轮转     /     每个点 256 批",color=muted)
    ax.axvline(k,color="#8fa4b4",lw=1.25,ls=":")
    ax.set_axisbelow(True)
    ax.grid(axis="y",color=grid)
    for pol in ["FIFO","RR","WRR-Q","SWRR","WFQ-GPS","Tree","SP","SRPT"]:
        x = a[a.policy==pol].sort_values("K_ms")
        draw(ax,x.K_ms,x.actual_ue_Mbps,pol)
    draw(ax,b.K_ms,b.bound_ue_Mbps,"ref")
    ax.set(xlabel="从本用户首帧提交起算的时限 K（ms）",ylabel="单用户完整帧交付速率（Mbps）",
           xlim=(4,61),xticks=range(5,61,5),ylim=(0,b.bound_ue_Mbps.max()*1.11))
    table.set(xlim=(0,1),ylim=(0,1))
    table.axis("off")
    def label(x,y,t,**kw):
        table.text(x,y,t,va="center",**kw)
    label(.01,.936,f"K = {k} ms",fontweight="bold")
    label(.74,.936,"实际",ha="right",fontweight="bold")
    label(.98,.936,"自身上界",ha="right",fontweight="bold")
    for y in [.888,.604,.151]:
        table.axhline(y,color=grid,lw=1)
    for idx,pol in enumerate(style):
        y = .838-idx*.091-(.018 if idx>=3 else 0)-(.019 if idx==8 else 0)
        draw(table,[.012,.075,.138],[y]*3,pol,True)
        label(.17,y,("上界 · "+ref.policy) if pol=="ref" else style[pol][0],fontsize=10.3)
        v = a[(a.policy==pol)&(a.K_ms==k)]
        if pol=="ref":
            label(.74,y,f"{ref.actual_ue_Mbps:.2f}",ha="right",color=muted)
            value=ref.bound_ue_Mbps
        else:
            label(.74,y,f"{v.actual_ue_Mbps.iloc[0]:.2f}",ha="right")
            value=v.bound_ue_Mbps.iloc[0]
        label(.98,y,f"{value:.2f}",ha="right",fontweight="bold" if pol=="ref" else "normal")
    fig.text(.052,.049,"黑虚线取上一版各 K 最强基线的逐用户折算上界。FIFO 与 SRPT 重合，圆环和圆心表示同一数值。右表单位为 Mbps。",fontsize=10.3,color=muted)
    fig.savefig(out/(case+".png"))
    plt.close(fig)
