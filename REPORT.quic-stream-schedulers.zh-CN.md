# QUIC 四流调度对比　八种算法与完整性上界

4 个用户在 8 ms 内错峰到达，每人同时提交 4 条 10 kB 流，每人有 15 ms。**严格优先级 SP、FIFO 和 SRPT 的单用户完整帧速率分别为 10.34、10.33 和 10.33 Mbps。** 上一版最强基线 SP 的同轨迹折算上界为 **12.94 Mbps**，相差 **2.60 Mbps（25.1%）**。统一优先级 10 的原生轮询 RR 为 1.50 Mbps。

![八种 QUIC 多流调度算法和上一版完整性上界，4 用户错峰到达、四流同时提交](results/stream-curves/stagger.png)

**图 1　四流同时就绪。** 每条彩线都表示单用户实际完整帧交付速率。黑虚线逐点沿用[上一篇报告](REPORT.quic-radio-completion.zh-CN.md)中实际速率最高的正式基线的折算上界。表中横线分隔正式基线、增强方案和参考值。FIFO 和 SRPT 全程重合，SP 也很接近。图中不人为错开曲线。

[十个场景的速率数据](results/stream-curves/rates.csv) · [逐流完成时间](results/stream-curves/fct.csv) · [配对差值及区间](results/stream-curves/paired.csv) · [新增原始记录](results/stream-curves/additional.csv.gz) · [上一版原始记录](results/completion/ue.csv.gz)

## 1　如何读这些曲线

每个用户有独立的 QUIC BBRv3 连接。每批 40,000 B 由同一用户的四条流 S1–S4 承载，按创建顺序编号，每条流恰好一帧。每个 UE 从自己的第一条流提交起算 K ms，K 从 5 到 60 ms，每隔 5 ms 取一点。空口始终在各非空用户队列间按 IP 包轮转，与传输层在同一用户的流间轮转分开。

- **实际速率**按应用收齐且已收到 FIN 的帧数 A 计算。单用户速率为 80 × A / K Mbps。
- **自身上界**按同一用户该窗口内去重接收的四流总字节 D 计算。折算完整帧数为 floor(D / 10,000)，上界为 80 × floor(D / 10,000) / K Mbps。逐用户逐批取整后等权平均，零帧用户也计入。
- **黑虚线**固定用[原基线优胜表](results/completion/best.csv)，各算法自身的接收字节量会随组包、ACK 和拥塞控制变化。增强算法可能略超黑线。例如主场景 35 ms 时 SWRR 为 9.143 Mbps，参考线为 9.141 Mbps。每条算法的实际值均未超过自己的折算值。
- **相对空间**用参考基线的平均差距除以其实际平均速率。折算只回答已到达字节能装下多少完整帧。实验没有运行在线跨层联合调度器，不能据此承诺实际增益。

### 同样接近 13 Mbps 的折算量，为什么实际相差这么大？

主场景每人 15 ms 时，RR 有 **8.5%** 的用户样本至少收齐一帧，FIFO 为 **96.4%**。轮转使几条等长流同时推进，截止时大量字节仍分散在未收齐的帧中。FIFO 和 SP 优先完成一条流，因此能更早交付完整帧。每人交齐 4 帧后，曲线受 320 / K 的上限约束，40 ms 对应 8 Mbps。

**WRR 和 SWRR 只改变令牌位置。** 同样用 1∶1∶2∶4 权重和 1,220 B 调度块，SWRR 把 S4 连续的四次机会分散到整个周期。主场景下 S4 平均完成时间从 14.21 ms 降到 12.87 ms，15 ms 完整帧速率从 4.95 升至 5.40 Mbps。两者的配对差值为 +0.45 Mbps，95% 区间为 +0.20 至 +0.69 Mbps。放宽到 25 ms 后，差值只有 −0.003 Mbps，区间跨零。

**FIFO 和 SRPT 在这里作出相同选择。** 四流等长，并列时 SRPT 先选流 ID 小的那条。开始发送后，它剩余的字节最少，新到的整帧不会抢占它。10 个场景、12 个时限内，两者的实际速率全部一致。这个负载没有先到的大文件和后到的短控制流，无法验证这种混合业务下谁的短流时延更低。

## 2　每条流分别要等多久

下表对应图 1。FCT 从每条流自己的提交时刻算到服务器应用收齐，单位为 ms。S1–S4 列为各流平均值，最后两列汇总 4,096 条流。P95 是所有正式流完成时间的第 95 百分位，不限于 15 ms 内完成的流。

| 方案 | S1 | S2 | S3 | S4 | 总体均值 | 总体 P95 |
|---|---:|---:|---:|---:|---:|---:|
| FIFO | 7.13 | 12.91 | 17.70 | 20.60 | 14.59 | 24.80 |
| RR | 20.18 | 20.23 | 20.27 | 20.31 | 20.25 | 26.92 |
| SP | 20.63 | 17.70 | 12.94 | 7.08 | 14.59 | 24.80 |
| WRR | 20.60 | 20.59 | 17.89 | 14.21 | 18.32 | 26.00 |
| SWRR | 20.53 | 20.56 | 18.08 | 12.87 | 18.01 | 25.99 |
| WFQ | 20.68 | 20.69 | 17.38 | 12.12 | 17.72 | 25.89 |
| 依赖树 | 7.15 | 20.68 | 19.59 | 17.70 | 16.28 | 25.62 |
| SRPT | 7.13 | 12.91 | 17.70 | 20.60 | 14.59 | 24.80 |

SP 和 FIFO 的平均速率只差 0.016 Mbps，但首先完成的流发生了变化。SP 优先 S4，把它的平均 FCT 从 20.60 ms 降到 7.08 ms，同时 S1 从 7.13 ms 升到 20.63 ms。依赖树保留 S1 的优先权，其余三条流按权重竞争。选择调度器时，如果下游先需要某条流，还应比较这条流的完成时间。

## 3　改变到达和竞争条件

### 同一用户的四条流也错峰

![四用户错峰，每位用户内部四条流再间隔 2 ms](results/stream-curves/streams.png)

**图 2　S1–S4 分别在 0、2、4、6 ms 提交。** 每人仍从 S1 到达时开始共用 15 ms。RR 从 1.50 升至 7.26 Mbps，早到的流有机会在其他流到达前先发送。SP 从 10.34 降至 4.71 Mbps，原因是后续流优先级逐次上升，当前流的后续服务被抢占。WFQ 为 6.53 Mbps，SWRR 为 4.13 Mbps。FIFO 与 SRPT 都达到 10.34 Mbps。

### 8 用户与较强逐包等待

![八个用户共享上行，逐包等待概率 20%，每次等待 8 ms](results/stream-curves/busy_late.png)

**图 3　每人 25 ms。** FIFO 和 SRPT 均为 3.82 Mbps，SP 为 3.81 Mbps，参考上界为 5.58 Mbps。依赖树为 2.88 Mbps，WFQ 为 1.41 Mbps，SWRR 为 1.01 Mbps，WRR 为 0.66 Mbps，RR 为 0.05 Mbps。SWRR 相对 WRR 的配对差值为 +0.35 Mbps，95% 区间为 +0.27 至 +0.43 Mbps。

### 单用户四流与原实验对照

![单用户 10–30 Mbps 原有基线与新增调度方案](results/stream-curves/solo.png)

**图 4　单用户上行容量为 10–30 Mbps。** 统一优先级 10 的 RR 在 15 ms 时为 4.77 Mbps，FIFO 为 12.75 Mbps，两者自身上界均为 14.65 Mbps。这里沿用上一版虚拟时钟的 256 批数据。[更早的真实时钟实验](REPORT.quic-four-stream-deadline.zh-CN.md)采用 192 批，样本和时序不同。

其余六个场景也给出同样的八条调度曲线和参考上界。

| 条件 | 对比图 |
|---|---|
| 4 用户同时到达 | [同步到达](results/stream-curves/sync.png) |
| 4 用户错峰 20 ms | [扩大到达窗口](results/stream-curves/wide.png) |
| 4 用户共享 10–30 Mbps | [低容量](results/stream-curves/slow.png) |
| 4 用户取消额外等待 | [无等待](results/stream-curves/clean.png) |
| 4 用户较强等待 | [增强逐包等待](results/stream-curves/late.png) |
| 8 用户普通等待 | [增加用户数](results/stream-curves/busy.png) |

## 4　算法实现和基线边界

沿用[原报告的基线依据](REPORT.quic-radio-completion.zh-CN.md)。只有原生 FIFO、RR 和 SP 进入正式排名，其他五种作为增强方案。[RFC 9000 §2.3](https://www.rfc-editor.org/rfc/rfc9000.html#section-2.3) 将流优先级选择交给实现和应用。下述优先级数值和奇偶行为来自[固定版本的 picoquic](https://github.com/private-octopus/picoquic/blob/37bb5d28aaea417649a6d4facc15f54de7d55829/picoquic/streams.c#L641-L663)。本实验不更改控制帧、重传、流控或 pacing 规则。

| 图中名称 | 数据标识 | 本实验的选流规则 |
|---|---|---|
| FIFO | `FIFO` | 四流均为 9，优先可发送的最小流 ID。这里创建顺序与提交顺序一致 |
| RR | `RR` | 四流均为 10，优先上次发送时间最早的流，并列按流 ID。picoquic 可以在一个包内装入多个流，不强制每次恰好一个包 |
| SP | `SP` | S1 至 S4 分别为 15、13、11、9，数值越小越优先 |
| WRR | `WRR-Q` | 每轮按 1、1、2、4 个逻辑块连续服务。四流均就绪时首轮为 1 2 3 3 4 4 4 4 |
| SWRR | `SWRR` | Scattered WRR。按同样的令牌总量分散安排，首轮为 1 4 3 4 2 4 3 4。每条流根据已发送的块数计算下个位置，仅在可发流之间选择 |
| WFQ | `WFQ-GPS` | 以本连接已经发送的新数据字节为服务时钟，按流加入时的 GPS 虚拟时间加上累计块尾字节数除以权重，选虚拟完成时间最小的块。末块按实际长度计，已开始的块优先发完 |
| 依赖树 | `Tree` | 固定 S1 为父节点，有新数据可发时优先。S2、S3、S4 为同级子节点，按 1∶2∶4 的 WRR 分配。父流交给协议栈发送完即可服务子流，无需等待接收端确认 |
| SRPT | `SRPT` | 使用应用已知的帧长减去已发送偏移，优先剩余未发字节最少的流，并列取最小流 ID。不预测未来空口速率或未确认数据的恢复时间 |

SWRR 采用[相关研究综述所述的分散服务思路](https://net.in.tum.de/fileadmin/TUM/NET/NET-2026-05-1.pdf#page=99)。本实验自行选择令牌位置、权重和单路径条件，未复现 HBES 多路径调度器。依赖树取自 [RFC 7540 §5.3](https://www.rfc-editor.org/rfc/rfc7540.html#section-5.3) 的父子依赖思路，[RFC 9113 §5.3.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.3.2) 已弃用旧 HTTP/2 优先级信令。这里仅在发送端使用静态树。

### 为什么 WRR 和 WFQ 与上一篇增强方案表不同？

上篇的 WRR 按已发偏移估算轮次，WFQ 用下一次名义发送量估算顺序。本次为可比地控制令牌和块边界，WRR、SWRR、WFQ、依赖树都将 10,000 B 一次性排入 8 个 1,220 B 块和 1 个 240 B 尾块。QUIC 可把一个块拆到不同报文，也可把多个 STREAM 帧装入一个报文。块边界会影响组包，旧实现仍保留在数据表。

| 图 1，15 ms | 上一版 Mbps | 新实现 Mbps | 变化 Mbps |
|---|---:|---:|---:|
| FIFO 与仅改变分块的 FIFO-Q | 10.328 | 10.203 | −0.125 |
| WRR 与 WRR-Q | 5.323 | 4.948 | −0.375 |
| WFQ 近似与 WFQ-GPS | 6.729 | 5.969 | −0.760 |

分块对 FIFO 的影响在 4 用户较强等待、15 ms 时达到 −0.766 Mbps。比较分散令牌的收益时使用相同分块的 WRR-Q。新旧 WFQ 同时改变了分块和虚拟时间规则，不能将差值全部归因于其中一项。

## 5　复现与检查

上行容量每 5 ms 更新。除图中标明的 10–30 Mbps 外，多用户共享 40–80 Mbps。常规场景逐包以 10% 概率等 5 ms，较强等待以 20% 概率等 8 ms，等待结束后重新抽签。错峰场景每批一名用户从 0 ms 开始，其余用户在指定窗口独立均匀到达。每个配置复用 32 个种子，每种子 8 批。每个配对差值以种子为单位整组重抽样 4,000 次，保留同种子下全部用户和批次。95% 区间仅反映模拟输入变化，未作多重比较校正。

- 新增 5 个配置、1,600 次协议栈运行、57,600 条用户批次记录和 230,400 个业务帧。独立重新编译、重跑后，解压数据逐字节一致。另重跑原来的 6 种配置，69,120 条用户记录全部与原始表一致。
- 核对原有 720 个统计点、120 个参考基线选择和所有新点的逐用户上限。新增 WFQ-GPS 和 Tree 在 8 用户较强等待场景各触发一次[原实验的重新检查机制](studies/completion/README.md)。去掉对应整批后，任一时限实际速率变化小于 0.012 Mbps。
- 使用独立跟踪构建检查单用户首批写入 STREAM 的逻辑块次序。WRR 和 SWRR 首轮与表中顺序一致，WFQ 全部 36 个块与按虚拟完成标签独立排序的结果一致。

下载仓库后，从根目录执行以下命令即可从两份压缩表生成结果和全部曲线。需要 NumPy、pandas 和 Matplotlib。默认使用 Microsoft YaHei，其他平台可向第二条命令传入中文字体文件路径。

```bash
python studies/completion/stream_curves.py
python studies/completion/plot_stream_curves.py
```

从协议栈重跑时，先按[原实验构建步骤](studies/completion/README.md)完成固定版本依赖和 build.py 编译，在相同终端运行以下命令。保留原有 ue.csv.gz 即可，新增配置单独写入 additional.csv.gz。

```bash
python3 studies/completion/run.py "$p" "$work/instrumented/sim" results/stream-curves/additional.csv.gz --stream-study --jobs 8
```

[调度器实现](studies/completion/sim.c) · [运行入口](studies/completion/run.py) · [统计代码](studies/completion/stream_curves.py) · [制图代码](studies/completion/plot_stream_curves.py) · [检查记录与原始数据散列](results/stream-curves/checks.json)
