<div align="center">

# DistriMend

**在轨分布式计算服务的运行时修复**

[English](README.md) · [快速开始](#快速开始) · [仿真器](#仿真器) · [场景格式与 Python API](docs/scenarios.md)

<p><img src="assets/orbital-services.jpg" width="760" alt="多星分布式计算与间歇性地面接触"></p>

</div>

## 为什么需要 DistriMend？

在轨计算集群可以把一个请求拆到多颗卫星上处理。共享队列、计算节点或状态依赖一旦阻塞，其他卫星上的任务也可能停滞。地面只有在短暂的接触窗口内才能收集故障信息、交付修复指令，星上的任务在窗口关闭后仍可继续推进。

DistriMend 将地面修复规划与星上执行连接起来。本仓库提供确定性的离散时间仿真器，用于研究间歇接触下的分布式服务恢复。可以调整任务部署、负载、故障和链路容量，观察不同修复决策如何影响业务连续性。

## 方法概览

<div align="center">
<p><img src="assets/framework.jpg" width="760" alt="DistriMend 的地面智能体、共享维护接口和星上执行端"></p>
<sub>地面依据任务依赖准备修复，星上执行端可在断联期间继续执行已收到的命令。</sub>
</div>

1. **组织证据。** 围绕受影响的任务和服务依赖，整理地面规划能够获取的观测。
2. **规划与交付。** 地面策略选择结构化修复命令，共享维护接口根据接触窗口的时间和链路容量安排观测与交付。
3. **星上执行。** 执行端依据星上本地状态和版本检查命令，再执行修复。接触结束后，已交付的命令可以继续执行。
4. **复核服务进展。** 后续轮询根据任务阻塞情况缩小取证范围，为地面策略提供下一轮修复所需的组件状态。

[策略接口](distrimend/method.py)可以接入规则策略或大语言模型智能体。入门示例使用本地参考策略，运行只依赖 Python 标准库。

## 快速开始

需要 Python 3.8 或更新版本。

```bash
git clone https://github.com/luopeng69131/DistriMend.git
cd DistriMend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
python -m distrimend run examples/two_services.json --out runs/demo
```

[示例场景](examples/two_services.json)包含两条任务流水线，它们共享另一颗卫星上的队列。队列故障会阻塞两条流水线。[接触序列](examples/contacts.csv)给出下一次地面联络机会。窗口内可以启动修复，接触关闭后星上仍可完成该动作。仿真在 `runs/demo/` 下生成四个文件。

| 输出 | 可以查看什么 |
| --- | --- |
| `summary.json` | 加权服务损失、稳定恢复耗时和最终服务状态 |
| `events.csv` | 故障、接触和修复事件的时间线 |
| `tasks.csv` | 各任务的执行和服务结果 |
| `service_curve.csv` | 按任务到达时刻汇总的加权需求与按时结果 |

用同一输入回放不执行修复的工况，可以直观比较累计服务损失和服务曲线。

```bash
python -m distrimend run examples/two_services.json --policy none --out runs/no-repair
```

本例启用修复后，加权服务损失由 **95.45%** 降至 **13.64%**。修复在第 12 秒启动，于第 18 秒完成，此时地面链路已断开 5 秒。

## 仿真器

场景通过 JSON 描述，接触序列 CSV 的路径相对于场景文件解析。仿真器跟踪各颗卫星上的逻辑计算阶段、资源占用、星间传输，以及地面维护与业务执行之间的相互影响。

| 可配置项 | 可研究的问题 |
| --- | --- |
| 阶段路由、计算槽和各阶段工作量 | 任务部署与资源争用如何影响故障范围 |
| 周期性到达、截止时间和服务权重 | 等待修复时哪些负载遭受服务损失 |
| 接触窗口、共享带宽和证据轮询 | 每次接触能收集多少信息、交付哪些命令 |
| 星间链路带宽和时延 | 有向链路上的传输与争用如何影响任务衔接 |
| 故障时刻和修复开销 | 故障何时发生，星上动作需要多长时间 |
| 稳定观察窗口和服务阈值 | 如何根据持续的业务进展判定恢复 |

汇总中的 `demand_weight` 和 `loss_weight` 分别表示加权需求和加权服务损失，`loss_pct` 表示损失占需求的百分比。`stable_recovery_s` 从最后一个计划故障发生时起计时，未确认稳定恢复时为 `null`。`terminal_service_stable` 记录最终的服务稳定状态。

复制[示例 JSON](examples/two_services.json)及其[接触序列](examples/contacts.csv)即可配置新的场景。[场景格式与 Python API](docs/scenarios.md)说明各项输入以及如何在自己的程序中运行仿真。

## 用于自己的实验

- **测试修复策略。** 实现[地面策略接口](distrimend/method.py)，通过 `run_simulation(scenario, policy=...)` 传入仿真器。
- **比较运行条件。** 调整接触窗口、工作负载或星间带宽，比较不同场景下的服务曲线。
- **分析修复过程。** 对齐服务损失曲线与观测、交付和执行事件，定位恢复过程中最耗时的环节。

欢迎贡献新的仿真功能和场景示例。参见[开源许可证](LICENSE)。
