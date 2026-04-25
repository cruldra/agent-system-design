# Agent System Design

> 通用智能体系统原语设计：与框架无关的 DSL 规范 + 平台架构

本项目探索**如何用一套统一的原语描述智能体行为**，目标是一份 DSL 声明文件 → 跨框架翻译（Deep Agents / LangGraph / CrewAI 等）。

## 核心文档

| 文档 | 内容 |
|---|---|
| [agent-dsl-v0.1.md](./agent-dsl-v0.1.md) | **DSL 规范**：State + Nodes + Transitions + Components + Middleware 的完整语义与 JSON Schema |
| [dsl-concepts-feynman.md](./dsl-concepts-feynman.md) | **费曼式概念讲解**：用教学风格解释核心原语，含自测题 |
| [dsl-gaps-and-extensions.md](./dsl-gaps-and-extensions.md) | **逆向分析**：v0.1 的 16 个表达缺口分级 + v0.2 路线图 |
| [platform-architecture-v0.1.md](./platform-architecture-v0.1.md) | **平台架构**：FastAPI 后端 + LangGraph 编译 + Deep Agents 运行时 + 前端 SSE 事件流 |

## 五大核心原语

```
State（黑板）     ← 共享状态，所有节点读写同一份
Nodes（工位）     ← 7种执行单元：tool / llm / sub_agent / ui_form / human_gate / condition / code
Transitions      ← 3种decider：static（固定）/ condition（条件）/ human（人工审批）
Components       ← 9类共享资源：models / prompts / tools / skills / memory / mcp_servers / knowledge_bases / subagents / middleware
Middleware       ← 5种hook横切拦截：wrap_model_call / wrap_tool_execution / before_agent / after_agent / state_extension
```

## 关键设计决策

1. **不区分 Agent 与 Workflow** —— 两者本质相同，区别只在控制流决策权（LLM / 静态 / 条件 / 人工）
2. **chat 模式 LLM 节点自含 ReAct 循环** —— `LLM → tool_call → 执行 → 回灌 → LLM`，直到无 tool_call 为止
3. **LLM 驱动的路由在节点内部完成** —— 跨节点不用 LLM 路由，用 `transform` LLM + `ConditionTransition`
4. **文件走虚拟文件系统** —— `state` 只存路径字符串，二进制走 `backends.filesystem`
5. **Agent 作为目录包** —— `agent.yaml` 固定文件名，`prompts/`/`skills/`/`tools/` 等显式声明不自动扫描
6. **fan_out / fan_in 并行语义** —— `mode: static`（编译期固定 N 条）或 `mode: map`（运行期从数组派生）

## DSL 典型拓扑

| 形态 | DSL 表达 |
|---|---|
| 纯工作流（8步流水线） | N 个节点 + N-1 条 `decider: static` |
| 经典 ReAct agent | 1 个 `chat` LLM 节点 + 自环 transition + `__end__` |
| 多智能体协作 | 多个 `chat` LLM 节点；前置 `transform` LLM 产出决策字段 + `ConditionTransition` |
| HITL 审批 | 业务节点 → `human_gate` → `decider: human` 分 approve/reject/edit |
| 质量闭环（AI写+AI判+重写） | LLM → LLM判 → `decider: condition` 回环 |
| 批量并行摘要 | `type: fan_out` `mode: map` + `type: fan_in` 合并 |

## 示例（examples/）

| 示例 | 展示场景 |
|---|---|
| `seedance-text-to-video/` | 字节 Seedance 文生视频（单工具包装） |
| `article-summarizer/` | 文章摘要（完整目录结构） |
| `super-ip-agent/` | 抖音 IP 克隆 8 步流水线 |
| `coding-agent/` | Claude Code 风格编码智能体 |
| `parallel-research/` | fan_out/fan_in 并行调研（map-reduce） |

## 插值命名空间

| 前缀 | 来源 | 用途 | 敏感性 |
|---|---|---|---|
| `state.*` | 运行时共享状态 | 业务数据，可写 | 无 |
| `env.*` | 进程环境变量 | 非敏感配置 | 无 |
| `secrets.*` | vault / 配置注入 | 敏感凭据，自动脱敏 | 高 |
| `config.*` | 启动时注入 | 部署环境差异 | 无 |

## 错误处理三件套

- **瞬时错误（80%）**：`NodeBase.retry` 重试搞定
- **简单兜底（15%）**：`NodeBase.on_error: <node_id>` 重试耗尽后跳转
- **按错误分流（5%）**：`NodeBase.error_to: <state_field>` 写错误对象 + `ConditionTransition` 路由

## 快速开始

### 1. 创建 Agent 目录

```bash
# 标准目录布局
my-agent/
├── agent.yaml              # 主 DSL（manifest，文件名固定）
├── prompts/
│   └── system.md
├── skills/
│   └── my-skill/
│       └── SKILL.md
├── tools/
│   └── my_tool.py
└── knowledge/
    └── docs/
```

### 2. 编写 agent.yaml

```yaml
apiVersion: agent.dsl/v0.1
name: my-agent

state:
  user_input: { type: string }
  result: { type: string }

entry: input_form

nodes:
  - id: input_form
    type: ui_form
    writes: [user_input]
    fields:
      query:
        widget: text
        label: "输入问题"
        writes_to: user_input

  - id: process
    type: llm
    model: my_model
    mode: transform
    input:
      q: "{{ state.user_input }}"
    output_to: result

transitions:
  - { from: input_form, decider: static, to: process }
  - { from: process,    decider: static, to: __end__ }
```

### 3. 编译运行（平台层）

```python
from agent_platform.compiler import compile_bundle
from agent_platform.runtime import AgentPool

bundle = AgentBundle.from_dir("my-agent/")
graph = compile_bundle(bundle)
pool = AgentPool()
pool.set("my-agent:v1", graph)

session = pool.get("my-agent:v1")
async for event in session.run({"user_input": "hello"}):
    print(event)
```

## v0.1 已知缺口（v0.2 改进方向）

**Tier 1 硬缺口：**
- 循环 / for each / map（只能用 condition 自回模拟）
- 触发器（事件驱动 / 定时，缺独立 triggers 模型）
- 多角色 HITL（无"谁有资格审批"声明）
- 流式 / 管道处理（节点间一次性快照）
- 对等 agent 网络（只有树形父子，无"A给B发消息"对等语义）

**Tier 2 语法糖：** 动态组件选择、Budgets 原语、工具 fallback、字段验证断言、分叉与回滚元数据。

## 平台里程碑

- **M1**：加载 → 编译 → 跑通一次会话（tool / llm / condition / ui_form / human_gate / static & condition transition）
- **M2**：KB + middleware + sub_agent + fan_out/fan_in + 并行事件流
- **M3**：前端 Chat 视图，按节点类型切组件，interrupt 交互完整
- **M4**：git 存储 + 文件编辑器 + 保存时编译
- **M5**：创建向导（模板化生成骨架）
- **M6**：多租户权限、发布分享、registry、CLI agentctl

## License

[LICENSE](./LICENSE) — MIT
