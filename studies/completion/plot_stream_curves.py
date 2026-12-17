"""Draw all eight stream schedulers together with the published per-UE reference."""
from pathlib import Path
import argparse
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("font",nargs="?")
group = ap.add_mutually_exclusive_group()
group.add_argument("--large",action="store_true")
group.add_argument("--random-sizes",action="store_true")
args = ap.parse_args()
large = args.large or args.random_sizes
root = Path(__file__).resolve().parents[2]/"results"
out = root/("stream-random" if args.random_sizes else "stream-large" if large else "stream-curves")
r = pd.read_csv(out/"rates.csv")
best = pd.read_csv(out/"best.csv" if large else root/"completion/best.csv")
font = "Microsoft YaHei"
if args.font:
    font_manager.fontManager.addfont(args.font)
    font = font_manager.FontProperties(fname=args.font).get_name()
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
            markevery=[1] if example else ((1,2) if large else None),clip_on=False)


for case,title in titles.items():
    k = 25 if case=="busy_late" else 15
    cap = "10–30" if case in ("solo","slow") else "40–80"
    if large:
        k = 50
        cap = "40–120" if case in ("solo","slow") else "160–320"
    a = r[r.scenario==case]
    b = best[best.scenario==case].sort_values("K_ms")
    ref = b[b.K_ms==k].iloc[0]
    fig = plt.figure(figsize=(12.3,6.1))
    ax = fig.add_axes([.075,.19,.555,.61])
    table = fig.add_axes([.665,.16,.313,.68])
    fig.text(.052,.922,title,fontsize=17,fontweight="bold")
    size = 125 if args.large else 10
    payload = "每用户随机四流，共 500 kB" if args.random_sizes else f"每用户 4 × {size} kB"
    fig.text(.052,.861,f"{payload}     /     上行共享 {cap} Mbps     /     空口按用户轮转     /     每个点 256 批",color=muted)
    if large:
        ax.axvspan(47.5,52.5,color="#e9f0f6",zorder=-2)
    ax.axvline(k,color="#8fa4b4",lw=1.25,ls=":")
    ax.set_axisbelow(True)
    ax.grid(axis="y",color=grid)
    for pol in ["FIFO","RR","WRR-Q","SWRR","WFQ-GPS","Tree","SP","SRPT"]:
        x = a[a.policy==pol].sort_values("K_ms")
        draw(ax,x.K_ms,x.actual_ue_Mbps,pol)
    draw(ax,b.K_ms,b.bound_ue_Mbps,"ref")
    ax.set(xlabel="从本用户首帧提交起算的时限 K（ms）",ylabel="单用户完整帧交付速率（Mbps）",
           xlim=(4,61),xticks=range(5,61,5),ylim=(0,b.bound_ue_Mbps.max()*1.11))
    if large:
        ax.set(xticks=[5,20,35,50,65,80,95,110,125,140,150],xlim=(3,152))
        ax.get_xticklabels()[3].set_fontweight("bold")
        ax.get_xticklabels()[3].set_color(ink)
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
    note = "浅色带标出 50 ms。黑虚线取本次各 K 最强基线的逐用户折算上界。FIFO 与 SRPT 重合。右表单位为 Mbps。" if args.large else "黑虚线取上一版各 K 最强基线的逐用户折算上界。FIFO 与 SRPT 重合，圆环和圆心表示同一数值。右表单位为 Mbps。"
    if args.random_sizes:
        note = "浅色带标出 50 ms。黑虚线取各 K 最强基线的完整字节上界。右表按各自收到的字节计算上界，单位为 Mbps。"
    fig.text(.052,.049,note,fontsize=10.3,color=muted)
    fig.savefig(out/(case+".png"))
    plt.close(fig)


if args.large:
    cols = [f"stream{j}_50_B" for j in range(4)]
    raw = pd.read_csv(out/"ue.csv.gz",usecols=["scenario","seed","batch","ue","policy",*cols])
    example = raw.query('scenario=="stagger" and seed==86100 and batch==0 and ue==0').set_index("policy")
    focus = pd.read_csv(out/"at-50ms.csv").query('scenario=="stagger"').set_index("policy")
    fig, (left,right) = plt.subplots(1,2,figsize=(12.5,5.6),gridspec_kw={"width_ratios":[1,1.13]})
    fig.subplots_adjust(left=.063,right=.974,bottom=.185,top=.75,wspace=.29)
    fig.text(.046,.916,"50 ms 时，收到的字节分布在哪些流上？",fontsize=17,fontweight="bold")
    fig.text(.046,.847,"4 用户错峰 0–8 ms   /   每用户 4 × 125 kB   /   上行共享 160–320 Mbps",color=muted)
    left.set_title("首批用户 0 的接收进度（kB）",loc="left",fontsize=12,pad=11)
    for j,pol in enumerate(["FIFO","RR","SP"]):
        vals = example.loc[pol,cols].astype(float).to_numpy()/1000
        bars = left.bar([i+(j-1)*.26 for i in range(4)],vals,.24,color=style[pol][1],label=pol)
        left.bar_label(bars,labels=[f"{v:.1f}" if 0<v<125 else f"{v:.0f}" for v in vals],fontsize=8.5,padding=3)
    left.set(xticks=range(4),xticklabels=["S1","S2","S3","S4"],ylim=(0,145),yticks=range(0,126,25))
    left.axhline(125,ls=":",color=muted,zorder=-1)
    left.set_axisbelow(True)
    left.grid(axis="y",color=grid,lw=.7)
    left.legend(loc="upper center",bbox_to_anchor=(.5,-.105),frameon=False,ncol=3)
    right.set_title("全部 1,024 个用户样本的完整帧数分布",loc="left",fontsize=12,pad=11)
    order = ["FIFO","RR","SP","WRR-Q","SWRR","WFQ-GPS","Tree","SRPT"]
    start = pd.Series(0.,index=order)
    for j,color in enumerate(["#cbd6de","#91c8d4","#2b88a0","#245488","#272c57"]):
        share = focus.loc[order,f"users_{j}_frames"]/focus.loc[order,"ue_samples"]*100
        right.barh(range(8),share,left=start,height=.68,label=f"{j} 帧",color=color)
        for i,(v,l) in enumerate(zip(share,start)):
            if v>=10:
                right.text(l+v/2,i,f"{v:.1f}%",ha="center",va="center",color="white" if j>=2 else ink,fontsize=9)
        start += share
    right.set(yticks=range(8),yticklabels=["FIFO","RR","SP","WRR","SWRR","WFQ","依赖树","SRPT"],
              xlim=(0,100),xticks=[],ylim=(7.5,-.5))
    right.spines["bottom"].set_visible(False)
    right.legend(loc="upper center",bbox_to_anchor=(.5,-.105),frameon=False,ncol=5,fontsize=9.8,
                 columnspacing=1.15,handlelength=1.2)
    fig.savefig(out/"progress-50ms.png")
    plt.close(fig)


if args.random_sizes:
    # Pair the same arrival window and user across policies.
    sizes = [f"size{i}_B" for i in range(4)]
    received = [f"stream{i}_50_B" for i in range(4)]
    use = ["scenario","seed","batch","ue","policy",*received,*sizes]
    raw = pd.read_csv(out/"ue.csv.gz",usecols=use)
    sample = raw.query('scenario=="stagger" and seed==86100 and batch==0 and ue==1').set_index("policy")
    fig, axes = plt.subplots(1,3,figsize=(12,4.6),sharey=True)
    fig.subplots_adjust(top=.69,bottom=.23,left=.065,right=.975,wspace=.13)
    fig.text(.038,.895,"同一用户的四条流  ·  50 ms 内收到多少数据",fontsize=17,fontweight="bold")
    fig.text(.038,.804,"4 用户错峰   /   种子 86100，第 0 批，用户 1   /   横条全长为该流大小，单位为 kB",color=muted)
    for ax,pol in zip(axes,["FIFO","RR","SRPT"]):
        row = sample.loc[pol]
        target = row[sizes].astype(float).to_numpy()/1000
        actual = row[received].astype(float).to_numpy()/1000
        full = target==actual
        ax.barh(range(4),target,color="#e2eaf0",height=.60)
        ax.barh(range(4),actual,color=["#087b70" if ok else "#d38527" for ok in full],height=.60)
        for j,val in enumerate(actual):
            ax.text(target[j]+5,j,f"{val:.1f} / {target[j]:.1f}",va="center",fontsize=9.5)
        ax.set(xlim=(0,455),ylim=(3.55,-.55),xticks=[],yticks=range(4),yticklabels=["S1","S2","S3","S4"])
        ax.set_title(f"{pol}    {full.sum()} 帧  ·  {target[full].sum():.1f} kB",fontsize=11.8,loc="left",pad=10)
        ax.spines["bottom"].set_visible(False)
    fig.text(.06,.086,"绿色表示收齐，橙色表示部分收到，浅灰色表示尚未收到。各栏标题只统计完整交付的帧。",color=muted,fontsize=10.6)
    fig.savefig(out/"progress-50ms.png")
    plt.close(fig)

    names = ["FIFO","SP","RR","SRPT","Tree","WFQ-GPS","SWRR","WRR-Q"]
    compare = pd.read_csv(out/"vs-fixed.csv").query('scenario=="stagger"').set_index("policy").loc[names]
    fig,ax = plt.subplots(figsize=(10.6,5.6))
    fig.subplots_adjust(top=.77,bottom=.16,left=.145,right=.94)
    fig.text(.05,.91,"总量不变，流长随机后哪些策略受益？",fontsize=17,fontweight="bold")
    fig.text(.05,.837,"4 用户错峰 0–8 ms   /   每人 500 kB   /   50 ms 单用户完整帧交付速率（Mbps）",color=muted)
    for j,(_,row) in enumerate(compare.iterrows()):
        a,b = row.actual_ue_Mbps_fixed,row.actual_ue_Mbps_random
        ax.hlines(j,min(a,b),max(a,b),lw=2.3,color="#b5c3d0")
        for value,color,sign in [(a,"#57708d",-1 if a<b else 1),(b,"#007a68",1 if a<b else -1)]:
            ax.scatter(value,j,s=57,color=color,zorder=3)
            ax.text(value+.83*sign,j,f"{value:.2f}",ha="left" if sign>0 else "right",va="center",color=color,fontsize=10.1)
    ax.set(xlim=(-4.5,46),ylim=(7.6,-.6),xticks=range(0,46,5),yticks=range(8),
           yticklabels=["FIFO","SP","RR","SRPT","依赖树","WFQ","SWRR","WRR"])
    ax.set_axisbelow(True)
    ax.grid(axis="x",color=grid)
    for side in ("left","bottom"):
        ax.spines[side].set_visible(False)
    ax.tick_params(length=0,pad=7)
    fig.text(.35,.035,"●  等长四流",color="#57708d",fontweight="bold")
    fig.text(.55,.035,"●  随机四流",color="#007a68",fontweight="bold")
    fig.savefig(out/"vs-fixed.png")
    plt.close(fig)
