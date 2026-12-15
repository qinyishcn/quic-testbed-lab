# QUIC 多用户完整帧实验复现

[中文报告](../../REPORT.quic-radio-completion.zh-CN.md) · [结果目录](../../results/completion)

## 直接复算

下载仓库后在根目录执行。需要 Python 3.10+、NumPy、pandas、Matplotlib。作图的可选参数为中文字体文件，默认使用 Microsoft YaHei。分析脚本只读逐用户压缩表，重建所有汇总和检查记录。正式配置固定 32 个种子。

```bash
python -m pip install numpy pandas matplotlib
python studies/completion/analyze.py
python studies/completion/plots.py /path/to/chinese-font.ttf
```

## 从协议栈重跑

Linux 或 WSL，安装 CMake、Git、C 编译器、OpenSSL 开发包和 Python。模拟只使用进程内数据报，无需 root、网卡、命名空间或外部服务。每次重跑会写入同名结果，若要保留下载的数据，请将 run.py 的目标路径换成独立目录。

```bash
set -eu
work="$(mktemp -d)"
p="$work/picoquic"
git clone https://github.com/private-octopus/picoquic.git "$p"
git -C "$p" checkout --detach 37bb5d28aaea417649a6d4facc15f54de7d55829
cmake -S "$p" -B "$p/build" -DCMAKE_BUILD_TYPE=Release -DPICOQUIC_FETCH_PTLS=ON \
  -DPICOQUIC_FETCH_PTLS_TAG=e446233b4100ebcdec60901c05bfb7f4cd369c5d -DWITH_AEGIS=OFF -DWITH_FUSION=OFF
cmake --build "$p/build" --target picoquic-core -j 6
python3 studies/completion/build.py "$p" "$work/instrumented"
python3 studies/completion/run.py "$p" "$work/instrumented/sim" results/completion/ue.csv.gz --jobs 8
python3 studies/completion/analyze.py
```

运行环境为 Ubuntu / WSL2，GCC 15.2、OpenSSL 3.5.5、CMake 4.2、Python 3.14.4，统计环境为 NumPy 2.4.5、pandas 3.0.3。不同工具链下，浮点实现或压缩库可能改变输出文件散列。先比对解压后的行和汇总量。构建脚本从固定版本提取 streams.c 和 frames.c 的临时副本，仅在可发流选择和 STREAM 成功输入处增加两个调用。原检出目录不改动。测试证书取自外部依赖的 certs 目录。可重复的随机设置、空验证器与内存对端仅供这一隔离实验使用。

## 调度和流量生成

- 每个 UE 单独握手，传输层原生 BBRv3，禁用 PMTU 探测。流级接收额度 512 KiB，连接 8 MiB。预热流 0 在 230 ms 提交，独立 20 Mbps 预热。正式批次原点为 1,100 ms + 300 ms × 批次号。每批一个轮换的 UE 从原点开始，其余 UE 独立取整数微秒偏移。流 ID 按 4 递增。服务端收齐后回复 1 B。
- 信道每 5 ms 更新。高斯 AR(1) 系数 0.65，经过正态累积分布函数映射至容量范围，0.65 是变换前系数。服务按包跨容量段积分，最后不足 1 μs 向上取整。逐包等待发生在用户队列之前，允许后发包先入队。随机键含种子、批号、用户号和用户本批数据报序号。服务后转发 50 μs，反向仅 50 μs，无反向排队。保留 QUIC 原生 ACK、恢复、重传、拥塞窗口和 pacing。无主动丢帧或随机丢包配置。
- 正式基线固定空口 RR，仅用 FIFO、RR 和 SP 原生配置。其余 12 个选流规则定义在 sim.c 的 score 中，只排序当前可发的新数据。FC 是按累计字节排序，WFQ 是下一段归一化服务量近似，WRR 与 Batch 使用 1,220 B 作为一个名义单位。ADS 采用剩余时间、等业务优先级和未发比例，α = 0.5，β = 100000，估计使用 pacing rate 和半个平滑 RTT。ADS 和 Adaptive 的业务目标固定为 15 ms。扫描 K 是改变统计截止点，不会用 K 重新调参。SRPT 和 EDF-SRPT 的并列项按流 ID 排序。
- 空口增强 PF 假设瞬时信道相同，优先服务指数衰减历史发送字节最少的 UE，时间常数 20 ms。Grant1 从开始服务起保留约 1 ms，报文可跨边界，队列空时提前切换。Oldest 每次从非空队列中选择本批首帧提交最早的 UE，同时到达按每批固定、跨批轮换的顺序处理。这些逻辑使用相同的上行总容量，无 PRB、CQI、HARQ 或真实授权时序。
- 独立统计每个 UE 的去重接收量和服务器 FIN 完成时间。首个用户起算的共同 K 与按各 UE 自身首帧起算的 K 分列。每批先取整再汇总。种子 86100–86131，随机重抽样种子 20261215。区间只反映所设模型中的跨种子变化。

## 数据字典

| 文件 | 字段或用途 |
|---|---|
| [ue.csv.gz](../../results/completion/ue.csv.gz) | 每行对应场景、空口、传输层、种子、批次、用户。offset_us 是首帧偏移，done0_us 至 done3_us 为相对本批共同原点的完成时刻。cell{K}_B 与 own{K}_B 是两个时间口径的去重字节数。repolls 为重新检查次数 |
| [baseline.csv](../../results/completion/baseline.csv) | 三种正式基线，360 行。每行包含 256 批的统计结果 |
| [best.csv](../../results/completion/best.csv) | 从 baseline.csv 按场景和 K 选出平均实际完成帧数最大者，120 行 |
| [enhancements.csv](../../results/completion/enhancements.csv) | 全部增强配置，含不同空口与各选流策略的组合。单用户只跑空口 RR |
| [summary.csv](../../results/completion/summary.csv) | 全部 6,660 行。role 区分两类。actual、ue_floor、pool 为实际、逐用户折算和全小区折算帧数。within_gap、across_gap 是差距分解。gap_lo 和 gap_hi 为按种子聚类的 95% 区间。gain_pct 分母为实际，unused_pct 分母为全小区折算，零分母留空 |
| [checks.json](../../results/completion/checks.json) | 原始表 SHA-256、规模、批次边界和异常重查诊断 |

users_served 统计至少完成一帧的平均用户数，zero_batches 是零完成的批次数。own_actual、own_ue_floor、own_within_gap 对应按 UE 首帧计时的实际帧数、逐用户折算和差距。gap_no_repoll 排除发生重新检查的整个小区批次，其他指标均保留原始全部批次。
