# stdexec #1909：当前源码调度重建

本目录验证当前源码下的一条具体机制，不宣称复现报告者的历史构建。2026-12-02 读取 [issue 与全部五条评论](https://github.com/NVIDIA/stdexec/issues/1909)，状态仍 open，公开材料没有原 `MainThreadScheduler`、编译器或 stdexec/Asio 版本。原始故障的根因仍待核对。

固定 stdexec `d82c1708ccd531a1053f263f78d1d56df4e30587`、Boost.Asio 1.90.0、Clang 19.1.7、C++20、O0、Linux x86-64。采用上游未修改的 `test/test_common/schedulers.hpp` 中 `impulse_scheduler` 代替缺失的 scheduler，`std::thread` 代替 `MyThread`。使用报告后续讨论中的 `counting_scope`，实际启动并等待 `scope.join()`；显式 root receiver 保留整个 operation state，待外层任务完成才销毁 scope。

重建保留十秒 timer，取消前用完成初始调度的边界替代五秒 sleep。启动只推进一次主调度器；取消后等待 I/O 线程退出，再观察 join 一秒，随后排空主队列并 join 所有线程。每个进程都会清理。四种写法各执行三次，共十二次；另对 starts_on 与 reschedule 两种写法各采集三次，形成六份最终 CoroPerf 记录。另有一份未筛选原生 header 候选的诊断采集，未计入最终实例归属汇总。

| 写法 | 清理主队列前 scope join | 同时的主队列 / 外层任务 |
| --- | --- | --- |
| task 内 reschedule 到 inline，再 associate | 3/3 完成 | 均有一个待执行任务；外层未完成 |
| starts_on(inline, associate(...)) | 3/3 仍等待 | 均有一个待执行任务；外层未完成 |
| spawn_future 的显式 inline 环境 | 3/3 完成 | 均有一个待执行任务；外层未完成 |
| starts_on 写法前显式 reschedule task 到 inline | 3/3 完成 | 均有一个待执行任务；外层未完成 |

当前 `__mk_sch_env` 对 inline completion 保留环境中的 start scheduler（`__schedulers.hpp`），task 从 parent 继承该 scheduler（`task.hpp`），并将异步等待结果通过 `continues_on` 带回它。因此 starts_on 分支的取消结果从 I/O 线程入队后，timer 协程仍等主队列恢复。关联操作继续存活，scope association 数量为 1。第一个清理任务恢复该 timer 实例，第二个恢复 associated task 并释放 association，第三个完成外层任务。使用 task reschedule 的对照中，timer 与 association 已在 I/O 线程完成，剩下的主队列任务恢复的是返回原 scheduler 的 cleanup helper。两个分支在观察点都有一个 pending job，不能只凭队列长度判断原因。

六份最终采集保留 21 个编译器协程寿命、15 条创建来源边，435 条观测均获实例归属，其中 297 条由指令数据流识别，其余使用激活区间。未独立评分每个 call-site 样本的正确率，435/435 不是 precision 或 recall。source checkpoint 的 frame 地址仅用于结果核验，不输入创建链恢复。frame、job 或父边被故意破坏的十八项对照全部被拒绝。

原始双指针模式还匹配四种原生 header：三个 stdexec continuation 以及一个 `std::function` callable。本轮通过匹配 ELF 的 `.resume` / `.destroy` 克隆符号选出四种编译器 frame，将上述四项保存在 `selection.excluded_native_headers`，不计入编译器协程寿命。队列、dispatch lambda 的 captured-this、scope counter 和 association 释放使用额外的 DWARF/GDB 观察点。该实验使用 debug ELF，不能表述为通用 stripped binary 识别。展开器本身不读取 CFI。

CoroPerf 原先拒绝 Clang 的 `and 7` 掩码分派。对 `scripts/binary_unwind.py` 的修复让它保留由 mask 证明的无符号索引范围，处理 spill、copy 和安全符号扩展，并在 call 后放弃可被改写的局部范围证明。它继续要求只读、步长匹配且目标有效的跳转表；比较 loaded offset 不能冒充比较 index。十五类原生分派对照中五类可展开、十类拒绝，21 个相关单测通过。原版在同一 ELF 的八个候选 actor 中有一个 CFG 失败，修复后八个均可分析。应用二进制未重建；完整补丁见 `coroperf-masked-dispatch.patch`。

当前重建支持的关停方案是继续推进主调度器，直到 scope 和外层任务均完成。若对象寿命和线程要求允许，可显式 reschedule task，或对 spawn_future 提供 inline 环境；这能使 scope 先结束，外层任务仍需收尾。没有据此修改 stdexec 的调度契约，没有新提交或被接收的上游 PR。历史版本的首个阻塞点未必与此相同。

```sh
# 在 perf-out/open-issue-debug/stdexec-1909/source/upstream 放置上述固定版本。
# .tools/open-issue-debug/boost_1_90_0 为官方归档中的 headers；LLVM 使用既有本地缓存。
python3 research/open-issue-debug/stdexec-1909/build_case.py
python3 research/open-issue-debug/stdexec-1909/run_reconstruction.py
python3 research/open-issue-debug/stdexec-1909/prepare_capture.py --form starts-on --out NEW_CAPTURE_DIRECTORY
python3 research/open-issue-debug/stdexec-1909/run_capture.py --out NEW_CAPTURE_DIRECTORY
python3 research/open-issue-debug/stdexec-1909/analyze_capture.py --out NEW_CAPTURE_DIRECTORY
python3 research/open-issue-debug/stdexec-1909/verify.py
```

`run_reconstruction.py` 拒绝覆盖已有运行目录，复跑矩阵请使用独立 checkout；单次采集可传新的 `--out` 目录。`verification.json`、`masked-dispatch-verification.json` 及每次采集的配置、寄存器／栈快照、资源事件和图保存在 `perf-out/open-issue-debug/stdexec-1909/`。报告者提供的原 scheduler 和原构建仍是下一步需要的输入。
