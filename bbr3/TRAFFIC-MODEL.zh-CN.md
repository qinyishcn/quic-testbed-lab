# BBRv3 流量模型接入说明

这个模块是发送端的流量发生器。每次调用返回下一批 **进入网络模型的时间和 bit 数**。宿主仿真器执行发送计划，计算链路服务、排队和反馈到达时间，再把确认或判丢反馈交给发生器。业务到达时间和业务量也由宿主提供。

## 包内文件和编译

| 文件 | 用途 |
|---|---|
| `traffic_model.h` | 事件、配置、返回值、状态结构和函数声明 |
| `traffic_model.c` | 流量生成和简化的 BBRv3 控制器 |
| `traffic_model_example.c` | 发送 320,000 bit 并用固定 20 ms RTT 回送 ACK 的最小闭环 |
| `TRAFFIC-MODEL.zh-CN.md` | 本接入说明 |

在解包目录运行以下命令。示例将发送计划写成 CSV，最后一条核对信息写到标准错误。成功时进程返回 0，且汇总中的 `sent` 与 `acked` 都是 320,000 bit。

```sh
cc -std=c11 -O2 -Wall -Wextra -pedantic traffic_model.c traffic_model_example.c -lm -o traffic_model_example
./traffic_model_example > traffic.csv
```

接入项目时只需要编译 `traffic_model.c` 并包含 `traffic_model.h`。C++ 仿真器可以包含同一个头文件，将 C 源文件按 C11 编译后链接。模块使用调用方分配的状态和 C 数学库。每个独立发送方向和路径分配一个状态，上层如需模拟同一连接上的多流，可在共用发送状态之前完成流调度。

## 函数接口

```c
int bbr3_traffic_step(bbr3_traffic_model *model,
                      const bbr3_traffic_event *event,
                      bbr3_traffic_output *out);
```

调用方为每个实例持有 `model`，按时间顺序调用，并为 `out` 提供独立存储。输出包含 `time_us` 和 `bits`。若 `bits > 0`，这两个值构成一条待执行的网络入口事件。若 `bits == 0`，事件队列清除该实例的待执行发送计划。

| 事件 `type` | `time_us` | `bits` | 其他字段 |
|---|---|---|---|
| `BBR3_TRAFFIC_INIT` | 仿真开始时间 | 0 | `config` 生效。用该事件启动或重置模型 |
| `BBR3_TRAFFIC_APP_DATA` | 新业务可发送的时间 | 新增待发 bit 数 | — |
| `BBR3_TRAFFIC_ACK` | 新确认反馈到达发送端的时间 | 该次新确认的 bit 数 | `rtt_us` 可选。提供样本时应使用相应数据从发送到反馈到达的往返时间。填 0 表示缺少样本 |
| `BBR3_TRAFFIC_LOSS` | 判丢信息到达发送端的时间 | 该次新判丢的 bit 数 | — |
| `BBR3_TRAFFIC_SEND` | 计划的 `out.time_us` | 计划的 `out.bits` | 将同一条计划交回函数确认执行 |

时间字段是从同一个仿真时间原点起计的整数微秒。输入和输出的数据量均为整数 bit，`pacing_bps` 的单位为 bit/s。若平台以业务 bit 记账，`mtu_bits` 也应按同一口径设置。需要计入口径外的链路开销时，平台可在计算链路服务时间时单独处理。

| 初始化配置 | 默认值 | 用途 |
|---|---:|---|
| `step_us` | 100 μs | 生成下一批发送计划时使用的时间粒度。反馈可以在任意微秒到达 |
| `mtu_bits` | 9,600 bit | 计算初始窗口、最小窗口和短时发送额度 |
| `initial_rtt_us` | 250,000 μs | 首个 RTT 样本到来前的初始估计。有路径估计时可以显式传入 |

初始化配置中填 0 的字段会使用默认值。其他事件的 `bits` 必须为正。ACK 或 LOSS 的 bit 数不能超过当前在途量。

| 返回值 | 调用方动作 |
|---|---|
| `BBR3_TRAFFIC_OK`（0） | 使用 `out` 替换旧计划。当前事件是 SEND 时，先把已提交的 `event.bits` 注入网络，再登记 `out` |
| `BBR3_TRAFFIC_STALE_SEND`（-2） | 旧计划已过期。丢弃该 SEND，将 `out` 作为当前计划 |
| `BBR3_TRAFFIC_INVALID`（-1） | 保留已有状态和输出，检查仿真时间、计划顺序和 ACK/LOSS 记账 |

## 宿主的事件循环

1. 每个实例执行一次 INIT。应用数据就绪时发送 APP_DATA。
2. 成功处理事件后，将返回的 `out` 设为该实例唯一的待执行发送计划。需要保留旧事件的事件队列，可以使用队列自己的事件编号丢弃已撤销的条目。
3. 平台按时间处理业务、反馈和发送事件。同一时间戳下，先处理 ACK、LOSS 和 APP_DATA，再执行剩下的有效 SEND。平台必须先处理较早到期的 SEND，再处理更晚的业务或反馈。
4. SEND 到期时，把计划的时间和 bit 数送回函数。返回成功后，将**该 SEND 的 bit 数**注入网络。此刻函数已经将这些 bit 记入在途量。随后把返回的新计划放入队列。
5. 接收端交付后，由平台安排确认回程。到达发送端时以 ACK 提交增量 bit 和可用的 RTT 样本。如果同一次反馈确认多个批次，可以合并新确认量，RTT 取其中一批匹配的发送与反馈时间。
6. 判丢也按增量提交。同一批发送的 bit 在 ACK 和 LOSS 中最多结算一次。平台若要模拟重新传输，可在确认判丢后通过 APP_DATA 重新提交相应 bit，并在宿主侧跟踪业务完成。

对于尚无反馈的窗口阻塞，队列可以一直等到 ACK 或 LOSS。新的应用数据增加待发量，窗口和发包额度仍决定何时可以发送。可读取 `model.cwnd_bits`、`model.inflight_bits`、`model.pacing_bps`、`model.quantum_bits`、`model.min_rtt_us` 和 `model.phase` 记录时序。

## 代码结构和建模粒度

| 函数 | 职责 |
|---|---|
| `bbr3_traffic_step` | 校验事件、更新业务和在途量、接收反馈，返回新的发送计划 |
| `credit_at`、`next_send` | 按目标速率累积发包额度，并以短时发送额度封顶。发送量取待发量、拥塞窗口余量、发包额度三者中的最小值 |
| `sample_delivery`、`update_rtt` | 从一段时间内新确认的 bit 估计交付速率。有 RTT 时，将推算的发送跨度纳入采样分母。维护最小 RTT |
| `finish_round`、`advance_phase` | 从汇总反馈判断带宽增长和丢失，处理启动、排空、带宽探测和最小 RTT 探测 |
| `update_controls` | 从带宽估计、最小 RTT、阶段系数和拥塞约束计算窗口、目标速率和短时发送额度 |

本版本采用以最小 RTT 为尺度的近似反馈轮次，以及固定 2 秒的巡航带宽探测间隔。它适合输出字节流量、观察排队和目标速率的变化。原生 picoquic 的逐包采样、ACK 聚集补偿、ECN、QUIC 恢复定时器和多流封包需要更细粒度的模型。本包的闭环示例验证了接口和收发记账，原生 picoquic 的逐事件轨迹尚未用于校准。 [实验使用的 picoquic BBRv3 源码](https://github.com/private-octopus/picoquic/blob/37bb5d28aaea417649a6d4facc15f54de7d55829/picoquic/bbr.c)
