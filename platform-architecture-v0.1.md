# Agent 平台架构 v0.1

承接 `agent-dsl-v0.1.md`（DSL 即语言规范）。本文描述**平台**本身：用户如何创建 agent、agent 如何被存储、编译、执行、以及前端如何消费运行时事件。

## 定位

- **DSL 定义"写什么"**：agent 的声明式目录包
- **平台定义"怎么跑"**：创建 → 保存 → 编译 → 加载 → 会话执行 → 前端展示 的完整生命周期

两份文档正交。任何翻译器（Deep Agents / CrewAI / Autogen / Claude Agent SDK）都能接入本平台，只要它能消费 DSL 产物。本期选 **Deep Agents** 作为首选后端（`deepagents==0.5.2` 已在依赖中）。

## 核心决策（D-Platform）

| 议题 | 选择 | 理由 |
|---|---|---|
| **DP1. 创建 UX** | 混合档：向导生成骨架 + 文件编辑器微调 | 生成物始终是目录包，新手进得来、老手不受限，不分裂生态 |
| **DP2. 存储** | git 为单一事实源（平台内置 gitea，允许绑外部 GitHub/GitLab） | 天然解决版本、diff、回滚、外部分享；CLI `agentctl` 拉/推都用标准 git |
| **DP3. Worker 拓扑** | 共享 worker pool：进程内字典 `{agent_version_id: GraphInstance}` + LRU 驱逐 | 会话隔离已走 `thread_id`；独立进程/容器是过度设计，等多租户流量再演进 |
| **DP4. 编译时机** | 保存时同步编译，失败即阻止保存 | 错误当场反馈给编辑者，不做独立 CI 流水线 |

这 4 个决策一起构成了**"agent 是目录包，在 git 里版本化，保存时编译一次，常驻进程复用，会话走 thread_id 隔离"**这条主线。

## 架构总览

```
┌─ 前端 ────────────────────────────────────────────────────────┐
│  admin/  创建向导 ─► 目录编辑器(Monaco+文件树) ─► 保存按钮     │
│  client/ 会话列表 ─► Chat 视图（按当前节点类型切渲染组件）     │
└─────┬────────────────────────────────────────────────────┬────┘
      │                                                    │ SSE / WS
      │ REST (CRUD agent / session / 文件树)                │
      ▼                                                    │
┌─ 后端 (FastAPI) ──────────────────────────────────────────┐│
│                                                           ││
│  agents/       agent 元数据 CRUD + git 操作               ││
│      ▲                                                    ││
│      │ 保存触发                                           ││
│      ▼                                                    ││
│  dsl/          loader + schema(pydantic) + validator      ││
│      │                                                    ││
│      ▼                                                    ││
│  compiler/     DSL ─► Deep Agents / LangGraph StateGraph  ││
│                + 解析 python://tools.xxx 并 import        ││
│                + 读 SKILL.md 注入 prompt                  ││
│                + 挂 middleware                            ││
│      │  失败=返回错误阻塞保存 / 成功=Bundle               ││
│      ▼                                                    ││
│  runtime/                                                 ││
│    AgentPool    {version_id: GraphInstance} (LRU)     ────┘│
│    SessionMgr   新 thread_id / 续会话                      │
│    StreamBridge graph.astream ─► SSE/WebSocket             │
│                                                            │
│  storage/                                                  │
│    git_backend   agent dir 的 clone/pull/commit            │
│    fs_backend    本地开发用（跳过 git，直接读本地路径）    │
│                                                            │
│  [已有基础设施] Postgres  Redis  MongoDB  MinIO  Celery    │
└────────────────────────────────────────────────────────────┘
```

## 组件职责

### `dsl/`：DSL 加载与静态校验

- **schema.py**：用 Pydantic v2 镜像 JSON Schema，一对一映射 `ModelDef / PromptDef / ToolDef / ... / Node / Transition`
- **loader.py**：`AgentBundle.from_dir(path: Path)` 读 `agent.yaml` + 解析所有外部文件引用（prompt `file:` / skill `path:` / KB `root:`），返回完整 Bundle
- **validator.py**：静态校验
  - 每条 transition 的 `from`/`to` 都指向已存在的 node
  - 节点 `reads` 列出的 state 字段都已声明
  - 节点 `writes_to` 点号路径的父对象字段存在
  - 工具/技能/模型的 ref 在 `components.*` 里能找到
  - HTTP 工具必须有 `auth` 字段（即使是 `kind: none`，便于审计）
  - file/path 引用的物理文件存在
  - 中间件 hook 与 target_tools 匹配（wrap_tool_execution 必须有 target_tools 或明确全匹配）

### `compiler/`：DSL → Deep Agents 可执行图

最核心的一层。输入 `AgentBundle`，输出 `GraphInstance`（包装好的 LangGraph `CompiledGraph` + 元数据）。

- **deepagents_compiler.py**：主编译器
  - 把 `components.models` 翻译为 LangChain ChatModel
  - 把 `nodes + transitions` 翻译为 LangGraph `StateGraph`（每个节点类型一个翻译策略）
  - `LLMNode(mode=chat)` → Deep Agents 的 `create_deep_agent(...)` 或直接用 LangGraph 的 `create_react_agent`
  - `LLMNode(mode=transform)` → 直接 `model.with_structured_output(...)` 单次调用
  - `ToolNode` → 工具调用节点
  - `UIFormNode` → `interrupt`（LangGraph 的人机循环原语）
  - `HumanGateNode` → 同上
  - `SubAgentNode` → 递归编译子 Bundle 然后调用
  - `FanOutNode(mode=static)` → LangGraph 多条 edge（`add_conditional_edges` 返回分支列表，全部触发）
  - `FanOutNode(mode=map)` → LangGraph `Send` API（按 `items` 数组派发 N 个 `Send(each, {item_key: v})` 任务）
  - `FanInNode` → LangGraph 多入单出节点 + reducer 聚合；`wait=all` 靠 LangGraph 默认合流；`wait=any/race` 用 `Command(update=..., goto=END_OF_PARALLEL)` 提前收束并 cancel 其他分支
- **tool_loader.py**：`python://pkg.mod:fn` → `importlib.import_module` → 拿到函数引用。支持 `sys.path` 临时注入 agent 包的 `tools/` 目录
- **skill_loader.py**：读 SKILL.md（frontmatter + body）→ 注入到 LLM 节点 system prompt
- **middleware_registry.py**：按 `ref` 懒加载中间件类，实例化时注入 `config`
- **kb_loader.py**：`kind: file_store` → 首次编译时建向量索引到 `{config.data_dir}/kb/{agent_version_id}/`；命中缓存不重建

**关键约束**：编译器必须是**纯函数**（无副作用），产物 `GraphInstance` 序列化友好，便于以后改"保存时编译"为"发布时编译 + 对象存储"而不改业务代码。

### `runtime/`：执行与流式分发

- **AgentPool**（`agent_pool.py`）：进程内 `dict[version_id -> GraphInstance]`，LRU 驱逐。miss 时调用 `compiler` 加载。线程安全（asyncio lock）
- **SessionMgr**（`session_manager.py`）：按 `session.id` 直接当 `thread_id` 用。创建会话=写 `session` 行；继续会话=读同一个 `thread_id` 挂到当前 Bundle 对应的 GraphInstance
- **StreamBridge**（`stream_bridge.py`）：订阅 `graph.astream_events(...)`，把 LangGraph 事件翻译为平台统一事件协议（见下节），转 SSE 推前端
- **并发控制**（`concurrency.py`）：`FanOutNode.map.concurrency` 用 `asyncio.Semaphore(N)` 包住分支派发；全局还有一个平台级 semaphore 作保护性上限（默认 32，`settings.max_parallel_branches`）。两者取 min。`FanInNode.timeout` 走 `asyncio.wait_for`；超时时 pending 任务统一 `.cancel()`

### 平台运行时事件协议（前端可消费）

```typescript
// 所有事件都带
type BaseEvent = { session_id: string; node_id: string; ts: number }

// LLM（chat 模式）token 流
type LLMChunk = BaseEvent & { type: "llm_chunk"; chunk: string }

// 工具调用
type ToolCall = BaseEvent & { type: "tool_call"; tool: string; args: any }
type ToolResult = BaseEvent & { type: "tool_result"; output: any }

// 节点生命周期
type NodeStart = BaseEvent & { type: "node_start"; node_type: "llm"|"tool"|... }
type NodeEnd   = BaseEvent & { type: "node_end"; state_patch: Record<string, any> }

// 需要用户交互（关键！）
type InterruptForForm  = BaseEvent & { type: "interrupt"; reason: "ui_form";    fields: UIField[] }
type InterruptForHuman = BaseEvent & { type: "interrupt"; reason: "human_gate"; prompt: string; allowed: ("approve"|"reject"|"edit")[] }

// 图结束
type GraphEnd = BaseEvent & { type: "graph_end"; final_state: Record<string, any> }

// 并行（fan_out / fan_in）
type FanOutDispatch = BaseEvent & {
  type: "fan_out_dispatch"
  mode: "static" | "map"
  branch_count: number
  branch_ids: string[]           // 运行时生成的分支实例 id，前端用于追踪
}
type BranchStart    = BaseEvent & { type: "branch_start"; branch_id: string; item?: any }
type BranchComplete = BaseEvent & { type: "branch_complete"; branch_id: string; status: "ok"|"error"|"cancelled"; state_patch?: Record<string, any>; error?: any }
type FanInAggregate = BaseEvent & {
  type: "fan_in_aggregate"
  completed: number
  total: number
  strategy: "list"|"concat_str"|"merge_dict"|"reduce"
  state_patch: Record<string, any>
}
```

前端可以基于这组事件渲染"进度条 N/M 个分支完成"的并行执行视图；失败的分支点开看 `BranchComplete.error` 定位具体问题。

**"interrupt" 事件是 DSL 的 `ui_form` / `human_gate` 节点在运行时的具象化**——前端收到它才渲染交互组件，用户操作 = POST `/sessions/{id}/resume` 带上 payload。

### `storage/`：agent 目录持久化

- **git_backend**：每个 agent 一个 git repo。保存 = `git commit` + `git push` 到平台内置 gitea。读取 = `clone` 或 `pull` 到工作区缓存
- **fs_backend**：直接用绝对路径（开发阶段，直读 `docs/examples/*/`）
- **bundle_cache**：编译产物（如 KB 向量索引）按 `agent_version_id` 落到 `{data_dir}/bundle_cache/`，下次命中直接加载

## 数据模型

### 元数据层（SQLAlchemy / Postgres）

```python
class Agent(Base):
    id: UUID
    owner_id: UUID
    slug: str                  # URL 可读，"article-summarizer"
    name: str
    description: str
    git_repo_url: str          # gitea://org/agent-slug.git 或 github://...
    latest_version_id: UUID
    visibility: Enum["private", "org", "public"]
    created_at / updated_at

class AgentVersion(Base):
    id: UUID
    agent_id: UUID
    version: str               # semver 或 git commit sha
    git_commit: str            # 精确 commit
    dsl_hash: str              # 规范化 DSL 的内容哈希（去重）
    compile_status: Enum["pending", "success", "failed"]
    compile_error: str | None
    bundle_meta: JSONB         # 编译产物元信息（工具依赖列表、KB 路径…）
    created_at

class Session(Base):
    id: UUID                   # 直接当 thread_id 用
    agent_version_id: UUID
    user_id: UUID
    title: str                 # 自动从首条消息摘要
    created_at / last_active_at
```

### 状态层

- **LangGraph checkpointer**（`langgraph-checkpoint-postgres`）：自管 `checkpoint` / `checkpoint_blobs` / `checkpoint_writes` 三表，承载每个 `thread_id` 的 state 演化历史
- **运行时数据目录** `$DATA_DIR/`（由 `config.data_dir` 注入）：
  - `memory/<agent-slug>/<session_id>/...`：DSL `MemoryDef.path` 解析落点
  - `kb/<agent_version_id>/...`：file_store KB 的向量索引
  - `bundle_cache/<agent_version_id>/...`：编译产物缓存

## 关键时序

### T1. 创建/保存 agent

```
前端(admin)  后端                                            存储
─────────    ─────────────────────────────────────────────── ────────
 向导完成 ─► POST /agents              生成 slug + git repo   gitea
                                                              创建空库
 编辑文件
 点击保存  ─► PUT /agents/{slug}/files body:{files_diff}
                │
                ├─► storage.git_backend.commit(files_diff)  ► gitea push
                ├─► dsl.loader.from_dir(workdir)
                ├─► dsl.validator.check(bundle)
                │     失败 ─► 返回 400 + 错误行号列表（前端标红）
                ├─► compiler.compile(bundle) ─► GraphInstance
                │     失败 ─► 返回 400 + 编译错误（仍不阻止 commit，但 AgentVersion.compile_status=failed）
                ├─► 写 agent_version 行（dsl_hash / compile_status）
                ├─► AgentPool.set(version_id, GraphInstance)
                └─► 返回 200 + version_id
```

**关键**：commit 和 compile 都成功才把 `agent.latest_version_id` 指过去。失败版本保留在 `agent_version` 表里（便于排查），但 `latest` 指针不动。

### T2. 开启会话 + 执行

```
前端(client)  后端
─────────    ─────────────────────────────────────────────────
 打开 agent ─► POST /sessions body:{agent_slug}
                │
                ├─► 找 agent.latest_version_id
                ├─► 写 session 行（id = thread_id）
                └─► 返回 session_id

 发送消息   ─► POST /sessions/{id}/messages body:{content}
                │
                ├─► SessionMgr.get(id) → version_id
                ├─► AgentPool.get(version_id):
                │     命中 → 复用 GraphInstance
                │     miss  → compiler.load(version_id) → 缓存
                ├─► graph.astream_events(input, thread_id=session_id)
                │     │
                │     └─► StreamBridge 转换 LangGraph 事件 ─► SSE 推前端
                │
 订阅 SSE  ◄── /sessions/{id}/stream
                           事件流：node_start / llm_chunk / tool_call / ...
                           interrupt 事件 → 前端渲染对应交互组件

 用户操作  ─► POST /sessions/{id}/resume body:{payload}
                │
                └─► graph.astream_events(Command(resume=payload), thread_id=session_id)
                    继续流式推送直到下一个 interrupt 或 graph_end
```

### T3. 前端按节点类型分派渲染

```tsx
// client/Chat.tsx 伪代码
switch (event.type) {
  case "llm_chunk":       appendToCurrentBubble(event.chunk); break
  case "tool_call":       showToolCard(event.tool, event.args); break
  case "tool_result":     updateToolCard(event.output); break
  case "interrupt":
    if (event.reason === "ui_form")    renderForm(event.fields)       // 用 DSL 的 fields 直接生成表单
    if (event.reason === "human_gate") renderApprovalButtons(event)   // 三按钮
    break
  case "graph_end":       renderFinalState(event.final_state); break
}
```

## 前端创建 UX（混合档）

### 向导模式（创建时）

```
Step 1: 选模板
  [ ] 空白 agent
  [ ] 工作流（N 步线性流水线）       ← 生成 N 个 ui_form + tool 节点骨架
  [ ] ReAct agent（单 LLM + 工具池） ← 生成 1 个 chat LLM 节点
  [ ] HITL 审批流                   ← 生成 LLM + human_gate 节点

Step 2: 基本信息
  name / slug / description / 默认模型 / API key 命名

Step 3: 根据模板填空（可选）
  比如 ReAct 模板 → 让用户勾选哪些工具要开（有内置工具库）

Step 4: 生成骨架 → 跳转到编辑器
```

### 编辑器模式（日常修改）

- **文件树**（左）：标准 agent 目录结构，新建 prompt/skill/tool 有快捷按钮
- **Monaco 编辑器**（右上）：YAML/Markdown/Python 编辑
- **实时校验面板**（右下）：保存前就能看到 DSL 校验错误（用 DSL 的 Pydantic schema + json-schema 做客户端校验）
- **运行调试**（顶部按钮）：直接开启一个会话，实时看流式事件

### 不做的事情

- **不做纯拖拽画布**：DSL 的 transition 结构比节点画布复杂（三种 decider、condition 表达式、中间件…），画布会严重失真，维护成本高
- **不隐藏 YAML**：DSL 即产物、也即 UI 的真实来源。表单向导的一切都必须能映射回可见的 YAML

## 里程碑

- **M1（1-2 天）**：从本地 agent dir 加载 → 编译 → 跑通一次会话。仅覆盖 tool / llm(chat & transform) / condition / ui_form / human_gate / static & condition transition。用 `seedance-text-to-video` 样例验证
- **M2**：补 KB（file_store 索引）+ middleware + sub_agent + **fan_out/fan_in** → 能跑 `super-ip-agent` / `coding-agent` / `parallel-research`。并行段需要补 Semaphore + 分支事件流 + 超时 cancel 逻辑，工程量集中在 StreamBridge 和 concurrency 模块
- **M3**：前端 `client/` 的 Chat 视图，按节点类型切组件，interrupt 交互完整
- **M4**：git 存储层 + `admin/` 的文件编辑器 + 保存时编译（含错误定位）
- **M5**：`admin/` 的创建向导（模板化生成骨架）
- **M6**：多租户权限、发布/分享、registry、CLI 工具 `agentctl`

每个里程碑自带验收：一个真实能 demo 的用户路径。

## 决策补遗 / 待定

- **冷启动的懒加载阈值**：KB 索引量大时，首次激活可能要 10s+，是否需要后台预热？→ M2 时再决定
- **并发会话的资源隔离**：当前模型是"所有会话共享 GraphInstance"，Python GIL 下 LLM/IO 都是 async 的没问题，但 `code` 节点跑用户代码怎么沙箱化？→ M2 时结合 backends.filesystem=sandbox 一起设计
- **Agent 间调用**：sub_agent 目前只递归编译"本 repo 内的 subagents/"。跨 agent 引用（调别人发布的 agent）怎么做？→ M6（registry）时设计
- **用户凭据管理**：`env.*` / `secrets.*` 的实际存储？→ 建议 secrets 走 vault-like（短期用 DB 加密列，长期对接 HashiCorp Vault）；在 M4 和前端保存流程一起设计

## 参考

- `agent-dsl-v0.1.md`：DSL 规范（本文 the counterpart）
- `backend/pyproject.toml`：已锁定技术栈（FastAPI + LangGraph + Deep Agents + Postgres + Redis + MinIO + Celery）
- LangGraph checkpointer + interrupt/resume：人机循环的底层机制
- Deep Agents `create_deep_agent`：首选编译目标
