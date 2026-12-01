# Kotlin/JS #3976：入口 completion 同步抛回恢复方

本地确认的原因是 suspend main 的入口 completion 同步抛出了已终止 main 的异常。主状态机使用 `EmptyCoroutineContext`，没有 dispatcher interceptor，`CancellableContinuationImpl` 直接恢复它。main 状态机把失败交给编译器传入的 `EmptyContinuation`；后者执行 `result.getOrThrow()`，异常沿当前调用栈回到调用 `resumeWithException` 的恢复方。

这解释了为什么不同协程作用域仍不能隔离该异常：发生跨越的是入口 completion 的同步调用返回路径。原例的恢复方 catch 最终捕获的是原来传给 main 的同一个 Error 对象。 [上游报告](https://github.com/Kotlin/kotlinx.coroutines/issues/3976) · [Kotlin 1.9.21 的 EmptyContinuation](https://github.com/JetBrains/kotlin/blob/v1.9.21/libraries/stdlib/js/src/kotlin/coroutines/js/internal/EmptyContinuation.kt) · [JS 入口参数生成](https://github.com/JetBrains/kotlin/blob/v1.9.21/compiler/ir/backend.js/src/org/jetbrains/kotlin/ir/backend/js/transformers/irToJs/IrModuleToJsTransformer.kt#L485-L501)

Kotlin/JS 1.9.21 IR、kotlinx.coroutines 1.7.3、Node 18.20.8，编译器宿主为 OpenJDK 21.0.1。主对照共 27 次执行，每行 3 次；另有 3 次源码构建的应用 workaround 检验。

| 程序与观测 | 原入口 completion | 仅改变入口失败交付的对照 |
| --- | --- | --- |
| 未改动的报告者源码，无观察点 | 3/3 打印 Unexpected exception，退出 0 | 未执行无观察点对照 |
| 同一生成产物，加入显式观察点 | 3/3 同一异常被恢复方捕获，退出 0 | 3/3 恢复方正常返回，同一异常进入宿主未捕获路径，退出 1 |
| 适配回归：main 不处理异常 | 3/3 恢复方捕获，退出 0 | 3/3 恢复方正常返回，宿主报告，退出 1 |
| 适配回归：main 自己处理异常 | 3/3 main 处理，退出 0 | 3/3 main 处理，退出 0 |
| 适配回归：正常恢复 | 3/3 正常完成，退出 0 | 3/3 正常完成，退出 0 |

24 份采集经 CoroPerf 共享分析器处理，共 147 条带身份的诊断观测和 24 条显式 lambda 模板到执行副本的创建来源边。对象身份由 WeakMap 记录；每份轨迹用实际 `CoroutineImpl` 对象区分 main 和恢复方。构造观察点记录原始创建栈，选定编译器的 lambda-copy 观察点把 dispatcher 创建的执行副本接回 main 中创建的模板。这是针对该产物的额外 bridge。普通 JS 异步资源父子关系没有被当作 Kotlin continuation 关系。

核验器逐项检查 delegate 对象、main completion、异常身份、实际活跃实例、来源边和观测归属。故意破坏异常身份、delegate 身份或图中的归属，各 3 次，9 项均被拒绝。`capture_loss` 未由该观察器独立测量；这些完整性检查只覆盖声明的观察点。

## 修复方向

给编译器生成的 suspend main 配置专用的失败 completion，让已经异步恢复的入口失败通过宿主错误报告路径交付，并保留原始异常对象。应避免把这类失败作为 continuation 调用方的同步异常抛出。编译器当前选择 `coroutineEmptyContinuation`；后续源码修改应在这个入口选择点与对应 runtime 实现之间展开，不宜仅按 `kotlinx.coroutines` 的 issue 所在仓库判断归属。

已执行的局部对照只改写选中产物的入口 singleton：失败时用 `setTimeout` 在后续宿主回调中调用原 completion。使用 `uncaughtExceptionMonitor` 记录实际未捕获异常，没有添加吞掉异常的处理器，也没有强制 `process.exit`。该对照证明当前路径对故障的作用；它不是源码重构建的编译器修复。

[应用侧 workaround](application-workaround.patch)保留报告者的协程主体，将 suspend main 改名为 runMain，用普通 main 配置显式 completion，再由 setTimeout 报告失败。[完整 Kotlin 源码](Workaround.kt)经同一编译器和依赖重新构建，在 Node 上运行 3 次均不再进入恢复方 catch，宿主报告异常并退出 1。这是已验证的应用入口绕行，浏览器尚未执行；它没有修改编译器或 kotlinx.coroutines。

源码修复仍需覆盖 Node、浏览器、同步启动失败、异步失败、main 内处理异常、正常返回及用户安装的全局错误处理器，并确定没有 timer 的 JS 宿主的策略。现有 `EmptyContinuation` 是否还有其他调用方也需核对，避免扩大共享 runtime 语义。没有验证当前 Kotlin 编译器运行结果、浏览器、生产开销或定位提速，也没有提交或合并此问题的 PR。

## 复现与核验

`perf-out/open-issue-debug/kotlin-3976/build/controlled-build.json` 保存完整编译命令，`execution.json` 保存每次命令、版本、环境和源文件哈希。原始 fixture 和依赖沿用 `ccfa-workfiles/reviews/open-issues-20261201-continuation/runs/kotlinx.coroutines-3976/`。不要用适配回归替代未改动原例的结果。

```sh
# 已有依赖与编译产物的工作区；runner 拒绝覆盖已有 trials。
python3 research/open-issue-debug/kotlin-3976/run_case.py
python3 research/open-issue-debug/kotlin-3976/verify.py
# 独立构建应用入口 workaround；拒绝覆盖既有观测。
python3 research/open-issue-debug/kotlin-3976/build_workaround.py
```

[观察器](observer.js) · [匹配与插入脚本](instrument.py) · [适配回归](Regression.kt) · [执行器](run_case.py) · [独立核验器](verify.py)
