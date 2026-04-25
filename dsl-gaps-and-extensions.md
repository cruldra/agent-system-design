# DSL v0.1 缺口分析：逆向思维

> 正向思维问"这个 DSL 能做什么"——容易自我感觉良好；
> 逆向思维问"**有哪些 agent 场景这个 DSL 根本表达不了**"——才能看清边界与下一步。
>
> 本文把已识别的缺口按严重程度分三档，给出：**场景描述 / 为什么表达不了 / 当前原语笨拙替代 / 可能的扩展方向**。
> 最后给出 v0.2 扩展优先级建议 + DSL 定位的反思。

---

## Tier 1：真·硬缺口（DSL 根本表达不了）

### 1. 循环 / for each / map

**场景**：
- "写 5 个备选标题让人挑"
- "对列表里每个文件跑同一个子流程"（map）
- "反复改稿直到评分 > 0.8"（while-loop）

**为什么表达不了**：DSL 目前只能用 `condition` transition 自回模拟循环。问题：
- 没有显式的迭代变量 / 计数器
- 没有 `for each item in state.items` 的 map 语义
- 循环体与初次进入混在一起，分支容易错
- 循环体写两份（初次 vs 后续）容易不一致

**当前笨拙替代**：在 state 里手维护 `index` 字段 + 一个 code 节点自增 + condition transition 比较——可行但丑。

**可能的扩展**：
```yaml
- id: process_each
  type: loop
  over: state.items
  iter_var: item
  body: single_item_flow          # 引用另一个节点或 sub_agent
  collect_to: state.results
  max_iterations: 100
```

---

### 2. 触发器（事件驱动 / 定时）

**场景**：
- 每天早 8 点自动跑新闻摘要
- Slack 收到 @我就触发
- GitHub 有新 issue 就触发
- 某文件改了就跑

**为什么表达不了**：DSL 假设 agent 由"用户对话 / 会话调用"触发。没有 `triggers` 块——`agent-dsl-v0.1.md` 里已埋了坑："如需支持事件/定时/webhook 触发器，未来扩展独立的 `triggers` 模型。"

**当前替代**：平台层写 Celery beat / webhook handler 手动调 agent——能跑但**每个团队造自己的轮子**，agent 包本身不自描述。

**可能的扩展**：
```yaml
triggers:
  daily_digest:
    kind: cron
    schedule: "0 8 * * *"
    seed_state: { mode: "digest" }

  slack_mention:
    kind: webhook
    path: /triggers/slack
    transform: "python://triggers:slack_to_state"

  queue_sub:
    kind: queue
    source: redis://queue/new_orders
```

让 agent 包**自带触发器声明**，平台统一实现。

---

### 3. 动态工具 / 运行时生成节点

**场景**：
- 用户粘贴一个 OpenAPI schema → agent 自动生成对应 HTTP 工具供后续调用
- 用户上传数据库连接 → agent 生成查询工具
- LLM 输出一段伪代码 → 把它注册为本会话可调的工具

**为什么表达不了**：DSL 是**编译时静态的**——所有 tools / nodes 在 YAML 写死。运行时拿到新的 tool schema 也没地方塞。

**风险**：打破静态可分析性——`reads/writes` 依赖图、impact 分析、翻译器都依赖"tools 集合在编译时可枚举"。

**可能的扩展**：
```yaml
components:
  dynamic_tool_registries:
    openapi_tools:
      kind: openapi
      schema_source: state.uploaded_spec
      namespace: user_api
```
但这是"大口子"，需要谨慎设计边界。可能的折中：**只允许 chat 模式 LLM 节点的工具集动态**，其他节点仍静态。

---

### 4. 多角色 HITL（谁审批 / 多人协作）

**场景**：
- 销售提单 → 经理审批 → 财务放款（两个不同角色各自 human_gate）
- A 填草稿、B 审校、C 终审
- 四人会议协作修改同一份方案

**为什么表达不了**：`human_gate` 没声明"谁有资格点这个按钮"。当前假设"本会话用户"响应所有 human_gate。

**当前替代**：无——这是结构性缺失，运行时层面也没接口。

**可能的扩展**：
```yaml
- id: manager_approval
  type: human_gate
  assignee:
    kind: role
    role: sales_manager
  timeout: 86400s
  on_timeout: escalate_to_director
  allowed_decisions: [approve, reject]
  decision_to: manager_decision
```
同时需要平台层建角色订阅 / 通知 / 超时机制。

---

### 5. 流式 / 管道处理

**场景**：
- 视频边下载边抽字幕（不是下完再处理）
- 实时语音翻译（每句一 token 出）
- LLM 输出流中实时注入工具调用结果

**为什么表达不了**：节点间数据是"一次性快照"（state 字段），不是"流"。`file_ref` 也是"整个文件"语义。

**部分缓解**：`chat` 模式 LLM 节点**内部**是流式的（能看到 token 逐个出），但**跨节点不是**——两个 tool 节点之间只能传完整结果。

**可能的扩展**：
- 新增 `stream_chunk` state 类型（append-only chunk 列表）
- 新增 `pipe` transition 语义（上游每产生一个 chunk 就触发下游）
- 但这会把 DSL 从"图执行"模型升级到"数据流"模型，复杂度跃升

**决策**：v0.2 先不动，确实需要时单独做 DSL v0.x-stream 分支。

---

### 6. Agent 对等网络

**场景**：
- 5 个 agent 协商拍卖 / 投票
- Multi-agent debate / 辩论赛
- Agent 间消息总线

**为什么表达不了**：`subagents` 是**树形父子**关系——父调子、子返回。没有"A 给 B 发消息、B 异步回"的对等关系。

**当前最近似做法**：把多个"角色"放同一个 `chat` 节点的 messages 里，让一个 LLM 扮演所有角色——很勉强，不是真的多 agent。

**可能的扩展**：
```yaml
components:
  peer_agents:
    buyer:    { source: "peers/buyer" }
    seller:   { source: "peers/seller" }
    auctioneer: { source: "peers/auctioneer" }

nodes:
  - id: auction_round
    type: peer_network
    members: [buyer, seller, auctioneer]
    broker: state_mailbox         # 消息总线
    termination: "state.round > 5 || state.closed"
```
但这本质是 AutoGen / CrewAI 的核心能力——要不要做这块，跟 DSL 定位强相关（见文末反思）。

---

## Tier 2：能表达但很笨拙（该加语法糖）

### 7. 动态组件选择

**场景**：中文用 claude、英文用 gpt-3.5。

**当前做法**：
- 一个 transform LLM 判语言 → condition transition → 两个结构相同的 LLM 节点各用不同 model
- 冗余 2×

**该加的糖**：
```yaml
- id: chat
  type: llm
  model: "{{state.lang == 'zh' ? 'claude' : 'gpt35'}}"   # 运行时选组件
```
需要扩展插值语法支持三元表达式（或独立 `components_ref` 字段 + `select_by` 子句）。

---

### 8. 观测 / 指标 / 成本预算

**场景**：
- "这个 agent 每次最多烧 $1"
- "单次执行最多 10 分钟"
- "最多 30 次工具调用"

**当前做法**：写 `middleware` 拦截器（`wrap_model_call` / `wrap_tool_execution`）——能做，但**每个团队造自己的轮子**，不可对比、不可迁移。

**该加的糖**：
```yaml
budgets:
  token_limit:      100000
  time_limit:       "10m"
  cost_limit_usd:   1.00
  tool_calls_limit: 30
  on_exceeded:      exit_graceful    # 或 kill / warn
```
运行时统一实现、统一上报 metrics。

---

### 9. 工具 fallback

**场景**：搜索引擎 A 挂了用 B。

**当前做法**：node 级 `on_error` 跳备用节点——但**调用点**是节点级而非工具级，多个节点调同一工具就要重复 fallback 声明。

**该加的糖**：
```yaml
tools:
  search:
    kind: http
    ...
    fallback_to: [backup_search_1, backup_search_2]
```
工具级 fallback 自动对所有调用点生效。

---

### 10. 字段验证 / 断言

**场景**：
- "LLM 输出必须是合法 JSON"
- "字段长度 > 100 且 < 1000"
- "必须包含关键字 X"

**当前做法**：code 节点写 Python 检查——散在各处、重复实现、不可审计。

**该加的糖**：state 字段加 `validators`：
```yaml
state:
  summary:
    type: string
    validators:
      - { kind: min_length, value: 100 }
      - { kind: contains, value: "结论" }
      - { kind: custom, ref: "python://validators:check_summary" }
```
或节点加 `postconditions`（断言失败自动触发 retry / on_error）。

---

### 11. 分叉与回滚

**场景**：
- 用户跑到第 5 步说"分个叉，让我看看第 3 步走另一个分支会怎样"
- 平台层时间线可视化 / 回到某点继续

**当前情况**：`checkpointer` 已支持"完整历史"，物理上可以回溯；但 **DSL 没有显式语义**——节点没有 `idempotent` 声明、没有 `side_effects` 声明。

**该加的糖**：节点元数据：
```yaml
- id: send_email
  type: tool
  side_effects: external_nondeterministic   # 不可重放
  
- id: compute_score
  type: code
  idempotent: true                          # 可放心回放
```
运行时据此决定分叉时哪些节点要重跑、哪些直接复用 checkpoint 结果。

---

## Tier 3：越界——不该 DSL 管

### 12. 流式 token 级 hook

"LLM 每输出一句就调工具"这种能力，属于**运行时（LangGraph/Deep Agents 内部机制）**的事。用 middleware `wrap_model_call` 在实现代码里处理，不进 DSL 语法。

### 13. 多模态媒体流（WebRTC / 摄像头）

属于"工具能力"，不是 DSL 结构。工具内部怎么处理流用工具自己的代码；DSL 只看到 `file_ref` 或 `stream_ref`。

### 14. ACID 事务

agent 业务很少需要强一致性事务；真要，让单个 tool 自己内部用数据库事务。DSL 层引入事务语义会污染整个模型。

### 15. A/B 测试 / 多版本并跑

这是**平台层**的事情（`platform-architecture-v0.1.md` 里 agent_version 多版本就是为此准备）。DSL 不该管同时跑哪些版本。

### 16. 通知（邮件 / 短信 / IM）

用 http tool / MCP tool 直接调。把它做成一级原语是过度扩展。

---

## v0.2 扩展优先级建议

| 优先级 | 项目 | Tier | 理由 |
|---|---|---|---|
| **P0** | #1 循环 / for each / map | T1 | 批量处理、多候选场景极常见，自回模拟易错 |
| **P1** | #2 Triggers 块 | T1 | 文档已埋坑，只差实现；让 agent 包自描述触发源 |
| **P1** | #4 多角色 HITL | T1 | 企业工作流必备（审批链、分工协作） |
| **P2** | #8 Budgets 原语 | T2 | 生产运营强需求，middleware 方案散乱 |
| **P2** | #10 字段验证 | T2 | 降低 code 节点噪音、提升可审计性 |
| **P2** | #7 动态组件选择 | T2 | 常见小烦恼，纯语法糖 |
| **P3** | #9 工具 fallback | T2 | 锦上添花 |
| **P3** | #11 分叉与回滚元数据 | T2 | 平台 UX 强相关，但 DSL 层改动小 |
| **P3** | #3 动态工具 | T1 | 强大但破坏静态性，慎加；只允许 chat 模式内部动态 |
| **后置** | #5 流式管道 | T1 | 场景窄、运行时复杂；拉单独 stream 分支 |
| **后置** | #6 对等 agent 网络 | T1 | 超出 orchestration 范畴，偏 multi-agent OS 方向 |

---

## 核心反思：DSL 的定位

列完所有缺口再回头看，有个**更根本的结论**：

### 这个 DSL 目前最擅长的

**有确定输入 / 确定流程 / 单用户 / 单版本 / 可预知步骤的任务型 agent**。

三个已验证样例——seedance（单工具调用）/ super-ip（线性流水线）/ coding-agent（ReAct + HITL + 子 agent）——**基本都是这类**。

### 这个 DSL 最不擅长的

- 多 agent 协作（#6）
- 事件驱动服务（#2）
- 大规模批处理 / map-reduce（#1）
- 实时流式处理（#5）

### 定位明确化

v0.1 应当明确定位为 **"任务型 agent 的声明式编排"**，不是"通用 agent runtime"。

| 这是什么 | 这不是什么 |
|---|---|
| 任务编排 DSL | agent 编程语言 |
| 有限状态图 + HITL + 工具 | 多 agent OS / 消息总线 |
| 人机共同触发的工作流 | 事件驱动服务框架 |
| 面向"可分发的标准 agent" | 面向"定制工程级 agent" |

这个定位清楚了，产品边界、用户预期、路线图会更清晰：

- **不应为了覆盖"所有场景"把 DSL 扩得无所不能**——那样就变成半个脚本语言，丢掉"易分发、易翻译"的核心价值
- **真正超出定位的场景**（比如对等多 agent），承认就是做不了，用户去找 AutoGen / CrewAI / LangGraph 原生代码
- **确实常见但当前做不到的**（P0 / P1），下版本补齐

---

## 参考

- `agent-dsl-v0.1.md`：DSL 规范（本文批判的对象）
- `dsl-concepts-feynman.md`：DSL 概念讲解
- `platform-architecture-v0.1.md`：平台运行时架构
- `examples/`：已验证样例（seedance / super-ip / coding-agent / article-summarizer / parallel-research）

---

## 更新历史

| 日期 | 变更 |
|---|---|
| 2026-04-25 | 初稿：17 个缺口按三档分级 + v0.2 优先级 + 定位反思 |
| 2026-04-25 | v0.1.1 补齐并发 fan-out/fan-in（见 `agent-dsl-v0.1.md` §13 + D11），从本文移除；剩余 16 条重新编号 |
