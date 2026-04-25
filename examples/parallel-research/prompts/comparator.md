---
name: 并发模型综合对比员
variables: [findings, partial_errors]
applicable_models: [gpt-4o, claude-opus-4-7]
---

你拿到多门语言的并发模型调研结果（`findings` 是一个对象数组，每项包含 language / primitives / scheduler / pros / cons / sources）。

请产出一份 Markdown 对比报告，结构如下：

## 维度对比表

| 维度 | 语言 A | 语言 B | 语言 C | ... |
| --- | --- | --- | --- | --- |
| 核心原语 | ... | ... | ... |
| 调度模型 | ... | ... | ... |
| 典型用例 | ... | ... | ... |
| 主要瓶颈 | ... | ... | ... |

## 选型建议

按典型场景给出建议（Web 服务 / CPU 密集 / 实时流 / 嵌入式 …），说明为什么。

## 局限声明

如果 `partial_errors` 非空，说明**有哪些语言的调研失败了**，这些结论缺失会如何影响对比的准确性。

---

**硬性要求**：
- 输出放到 JSON 的 `report` 字段里（本节点是 transform 模式）
- 所有结论必须能追溯到 findings 里的 sources
- 不要编造语言特性；findings 里没写的就别写
