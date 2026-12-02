# Cobalt #270：核验已有上游取消修复

Boost.Cobalt 的 `develop` 已包含 [4720832：Composition connects cancellation](https://github.com/boostorg/cobalt/commit/4720832d9e4933199096dada5102cbe97a02102d)，提交日期为 2026-06-20。它在 composition promise 构造后调用 `reset_cancellation_source(handler.get_cancellation_slot())`。这条修复没有出现在所查 issue 讨论中，commit 的关联 PR API 返回空列表。本轮是对已有修复的独立核验，不计为新修复或被接收的 PR。

[报告者程序](Original.cpp)使用 Boost/Cobalt 1.90.0，Cobalt 源码固定为 `10fa59946e1bb8413c32802cc089dafa644ec814`。77 个 Cobalt 头文件逐项匹配经官方 SHA-256 核验的 Boost 1.90.0 归档。当前编译器为 GCC 11.4.0、C++23、O0，与报告者的 GCC 14.2.0 不同。

| 未改动的程序 | 原版，每项三次 | 只回移上游取消改动，每项三次 |
| --- | --- | --- |
| SIGINT | 3/3 在一秒观察窗后仍等待；随后一次 loopback 连接使其完成 | 3/3 返回取消错误并退出 |
| SIGTERM | 3/3 在一秒观察窗后仍等待；随后一次 loopback 连接使其完成 | 3/3 返回取消错误并退出 |
| 正常连接 | 3/3 接受连接并退出 | 3/3 接受连接并退出 |

额外的六次 GDB 采集使用相同二进制，均发送 SIGINT；原版三次需在两秒观察窗后用一个连接清理，修复版三次均无需该清理。所有进程和连接有界，没有负载或资源耗尽测试。

原版的主协程 completion handler 带有效取消 slot。中间 composition 收到了这个 parent slot，但自身的 source、state 和输出 slot 都未连接。因此 co_main 接收信号后发出的 total cancellation 到达 parent slot 时已没有下游 handler，内部 accept 无法被取消。回移改动使 source 接到该 parent slot，内部 accept 的 handler 也接到 composition 的输出 slot；信号随后沿三段链传递，accept 返回取消结果。

六份 CoroPerf 采集各识别两个实际协程寿命及一条 composition → co_main 创建来源边，共接受 366/408 条观测的实例归属。其余 42 条保留为未归属或拒绝，不能当作独立评分的 recall。仅指令创建栈分析未找到创建者，激活区间补足了每份采集中的那一条子协程来源边。co_main 自身的创建者仍未知。

二进制探针和指令展开复用现有 CoroPerf 实现。额外的取消观察点使用匹配 DWARF 中的 promise 成员偏移与实际存活 frame 校验关联，读取 signal、slot、promise 和 handler。main 的自动结束没有经过单独 destroy 入口，因此另加了识别 actor 内调用 `main_promise::operator delete` 的原生退休边界。每次均记录两个创建、两个退休，结束时无存活 frame。这些补充不能表述为通用 stripped、无调试信息或无 CFI 的完整覆盖。

核验器检查两段实际寿命、父子边、handler 与 promise 身份、slot 等式、信号传播、清理时刻和完成结果。故意破坏 slot 身份、frame 身份或图中的父边，各三次，九项均被拒绝。没有测量定位提速或采集开销，也没有验证原报告另外提到的 read/write/timer-race 场景。

```sh
python3 research/open-issue-debug/cobalt-270/build_case.py --variant baseline
python3 research/open-issue-debug/cobalt-270/build_case.py --variant upstream-fix
python3 research/open-issue-debug/cobalt-270/run_reproduction.py --variant baseline
python3 research/open-issue-debug/cobalt-270/run_reproduction.py --variant upstream-fix
python3 research/open-issue-debug/cobalt-270/verify.py
```

构建命令、源文件和二进制哈希、原生输出、原始寄存器／栈快照、额外取消事件、图和核验结果保存在 `perf-out/open-issue-debug/cobalt-270/`。`prepare_capture.py`、`run_capture.py` 与 `analyze_capture.py` 分别配置、执行和分析单次采集；对新采集使用新的输出目录以保留原始观测。

当前 `develop` 的回归测试贡献另见 [PR 说明](PR.md)和 [test-only 补丁](composition-cancellation-tests.patch)。基线为 `028b8605b5ac6e32ad342ac0b9ec0839924f91eb`，本地贡献提交为 `bda02b0babd68995dca4557b386708a2829397f5`。两个新 case 覆盖单层／嵌套 composition，以及 terminal、partial、total 三种取消；清理用 `timer.cancel()` 的剩余等待数判断传播是否到达 timer，并确保断连实现也能退出。测试没有信号、网络、sleep 或耗时阈值。

GCC 11.4.0、C++20、标准 PMR 和官方 Boost 1.90.0 依赖头文件下，完整 basic target 的 133 个 case 全部通过。只撤掉已有取消连接的一行后，新 case 各报三次失败并以 Boost.Test 201 退出；原有三个 composition case 仍通过。构建按上游 CMake 的 basic target 源文件列表执行，测试主文件改用 header-only Boost.Test，其余原有测试和 harness 未改动。该测试贡献未提交、未被接收，也不改变前述 CoroPerf 实验的范围。

```sh
python3 research/open-issue-debug/cobalt-270/run_regression_validation.py \
  --full-suite --out perf-out/open-issue-debug/cobalt-270/current-head-regression-new
```

复跑前需将当前分支基线放在 `perf-out/open-issue-debug/cobalt-270/source/current-develop/` 并应用上述补丁。已完成的 focused 与 full 验证分别保存在 `current-head-regression/`、`current-head-regression-full/`，请使用新的输出目录保留原始证据。GitHub API 本轮返回匿名请求限流，重复 PR 检索未完成；提交前还需重新检查上游。当前没有已认证的 GitHub API 写入连接，PR 状态保留为 prepared。
