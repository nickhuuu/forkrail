# Forkrail · Agent 工具回放与发布门禁

[English](README.md) · [下载离线演示](https://github.com/nickhuuu/forkrail/raw/refs/heads/main/docs/demo.html) · [设计边界](docs/design.md) · [OpenTelemetry 接入](docs/otlp.md)

把 Agent 从“最多读四条规则”改成“最多读两条”，成本更低，但能上线吗？

示例中，员工申请报销 580 元。候选策略只读了通用上限 680 元和地区上限 620 元，在第 4 步提前作出决定，漏掉了排名第三、把地区上限降至 520 元的新细则。Forkrail 把两条轨迹并排展示，并在发布前拦截这次变更。

![差旅审核示例：第 4 步开始分叉](docs/review.png)

## 三分钟上手

直接下载 [`docs/demo.html`](docs/demo.html)，在浏览器打开。该文件内嵌 Python 生成的实验结果，不需要登录、联网或模型密钥。

| 入口 | 可以核查的结果 |
| --- | --- |
| 回放审查 → 留出集 → H01 | 点击第 4 步，对比基线读取的补充细则和候选提前应用的限额 |
| 调参集 → 增加重试 → T09 | 录制里只有两次超时。第三次请求无记录，不能猜测成功或把提前中断算成省钱 |
| 策略寻优 → 导出策略锁 | 查看 72 组参数的入选条件、三维非支配点和选中策略的指纹 |

从源码复现时，使用 Python 3.11 或更高版本，在仓库根目录运行：

```sh
python -m forkrail build
python -m forkrail search --out pick.json
python -m forkrail verify pick.json --out result.json --junit gate.xml
```

打开 `dist/index.html`。演示数据上的 `verify` **应返回 1**：触发门禁是预期行为，不是脚本崩溃。返回 0 表示命令成功或通过，2 表示输入或读写出错。

## 结果怎么读

- 调参集：72 组策略中 6 组合格。选中 `k2-r1-s50-latest`，其判定与引用均正确的样本数为 16/16，模拟上下文权重从 21,539 降至 11,878。
- 留出集：基线 8/8，候选 7/8。即使模拟权重从 11,168 降至 5,683，仍然因 H01 关键样本回归而拒绝上线。
- 示例刻意设计了分布变化。上述数值来自合成数据，不能当成线上节省比例或真实模型效果。调参器不在留出集继续搜索，也不会自动放宽门槛。

## 接入工具

```sh
python -m examples.sqlite_replay
python -m examples.otlp_replay
```

第一个示例实际读取两次 SQLite，随后关闭数据库，离线比较库存刚好够用、误判与缺录三种情况。第二个示例使用合成的 OTLP/JSON 文件。

实际接入上游 OpenTelemetry Python SDK 的端到端示例：

```sh
python -m pip install -e '.[otel]'
python -m examples.otel_sdk
```

它把本地 SQLite 工具调用编码成内存中的 OTLP 数据，再禁止重连数据库，验证回放。仅支持顺序、只读且显式带参数、结果或错误类型及 `forkrail.context.tokens` 权重的工具调用 span。缺少这些字段的轨迹不会被悄悄补全。

## 关键取舍

1. **覆盖优先。** 按工具名和规范化参数精确匹配，重复请求按同一参数的出现顺序消费。缺录标记为未知，计算正确率差的保守上下界，不比较残缺成本。
2. **结果独立。** 标签不提供给策略，差旅场景要求结论与引用同时正确。录制的工具耗时逐条相加，再取 P95，不等于在线端到端时延。
3. **防止用验证集调参。** 调参集选择一个候选，留出集只检验这个候选。策略锁用于复现和发现变动，不是数字签名，公开样本也不是盲测。
4. **边界明确。** 只适用于同一快照下相互独立的只读工具。不能回放写操作、生成未观察到的结果或预测换模型后的回答。首处分叉是排查线索，不是因果证明。

用现有静态服务器托管 `dist/index.html`，或运行 `docker compose up --build -d` 后访问 `http://127.0.0.1:8080/`。演示只绑定本机。真实报告会包含请求、标签和工具返回值，请先脱敏并限制访问。

[数据格式与算法](docs/design.md) · [测试与部署](CONTRIBUTING.md) · [上游引用和依赖](THIRD_PARTY.md)
