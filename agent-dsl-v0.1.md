# Agent DSL v0.1

> 与语言无关的智能体描述 DSL，目标：单一 DSL 源文件 → 翻译到不同智能体框架（Deep Agents / Claude Agent SDK / CrewAI / Autogen 等）。

## 设计哲学

**不区分"智能体"与"工作流"** ——两者本质相同，区别只在：
- **控制流决策权**：由 LLM 决定（agent 风格） vs 由开发者静态指定（workflow 风格） vs 条件表达式 vs 人工
- **是否 HITL**：某些节点或转移需要人介入

DSL 只需一套原语：**节点 + 转移**，转移带一个 `decider` 字段。

## 核心模型

| 概念 | 说明 |
|---|---|
| `state` | LangGraph 风格共享状态，所有节点读写同一份 state（字段级声明 reads/writes） |
| `nodes` | 执行单元。7 种类型：`tool` / `llm` / `sub_agent` / `ui_form` / `human_gate` / `condition` / `code` |
| `transitions` | 节点间跳转。`decider` 取值 `static` / `condition` / `human` |
| `components` | 可复用资源：`models` / `tools` / `skills` / `memory` / `mcp_servers` / `knowledge_bases` / `subagents` |
| `backends` | 虚拟文件系统后端（state / store / local_disk / sandbox / composite），二进制和大文件走这里 |

## 重要建模决策

### 1. messages 不是全局隐式字段

`messages` 必须在 `state` 里显式声明为 `type: message_list` 才会被使用。这使得纯流水线场景（如视频批量加工）可以完全没有对话历史字段。

### 2. `chat` 模式的 LLM 节点自包含 ReAct 循环

`chat` 模式 LLM 节点内部自跑完整 ReAct 循环：`LLM 调用 → tool_call → 工具执行 → 回灌 messages → 再 LLM`，直到当轮 LLM 响应不再包含 tool_call。节点出口 transition 只在整个循环结束后触发。

**因此：经典 ReAct agent = 一个 `chat` 模式 LLM 节点 + 一条自环 transition 到 `__end__`**，不需要 LLM 去路由节点间跳转。

### 3. `transform` 模式 = 纯函数式 LLM 调用

不维护 messages 历史，只做 `input → output_to` 的单次转换，适合 workflow 里的"AI 改写"、"AI 提取实体"、"AI 结构化输出"这类调用。

### 4. 不提供"LLM 驱动的 transition"

LLM 驱动的路由全部在**节点内部**完成，不跨节点：

- **LLM 在多个工具间选择**：`chat` 模式 LLM 节点的 ReAct 循环内自动处理
- **LLM 委派给子代理**：子代理作为 `sub_agent` 类型工具登记，LLM 通过 tool_call 触发
- **LLM 决定下一个专家节点**：前置一个 `transform` LLM 节点输出结构化决策字段，再用 `ConditionTransition` 路由

最后一种场景——把决策显式化为 state 字段——比让 transition 去读 messages 可靠得多，天然可测试、可 debug。因此 `decider` 只保留 `static` / `condition` / `human`。

### 5. 文件/二进制走虚拟文件系统

`state` 字段 `type: file_ref` 只存路径字符串，真实字节走 `backends.filesystem`。避免 checkpoint 膨胀。

**`file_ref` 的写入生命周期**（运行时自动处理）：
- `file_upload` widget 提交 → 运行时把字节落到 `backends.filesystem` 指定位置 → 返回虚拟路径 → 写入 state 字段
- 工具返回的文件（如 TTS 合成音频）：工具实现负责把字节写入 backend 并返回路径字符串，运行时直接存 state
- 下游节点读取：运行时根据 backend 自动打开路径（state/store/local_disk/sandbox 透明）
- 状态字段永远是**字符串路径**，不是字节；对 DSL 插值和 checkpoint 透明

### 6. UI 绑定作为节点类型

`ui_form` 节点完全自描述（widget / label / 约束 / 写入字段），前端通用渲染器可直接由 DSL 长出表单 UI。这使得流水线型"智能体"（截图里那种 8 步带参数调节的应用）可以完整用 DSL 表达。

### 7. 静态分析

节点必须声明 `reads` / `writes`，用于：
- 检查死字段（声明但从未被读取）
- 检查未声明读（读了没在 state 里声明的字段）
- 并发安全判断（无交集写的节点可并行）
- 自动生成依赖图 / UI 联动

### 8. 模板语言

所有文本字段（`system_prompt` / `task_description` / `tool args` / `shell cmd` / `human_gate.prompt` / UI `default` 等）都支持 `{{ expr }}` 插值：

- **表达式语法**：路径 `state.field`、`state.nested[0]`、布尔与比较 `state.score > 0.8`，不支持自定义 filter/pipe
- **`when` 字段例外**：它本身就是表达式上下文，不套 `{{...}}`，直接写 `state.score > 0.8`
- **类型保留规则**：
  - 整个值就是一个 `{{...}}`（如 `args.count: "{{state.count}}"`）→ 返回原始类型，可传 int/bool/对象
  - 嵌在字符串中（如 `"hello {{state.name}}"`）→ 字符串化拼接
- **不选 `${...}`**：与 `kind: shell` 工具的 shell 变量冲突

**命名空间**：

| 前缀 | 来源 | 用途 | 可写 |
|---|---|---|---|
| `state.*` | 运行时共享状态 | 业务数据 | 节点声明 writes 的可写 |
| `env.*`   | 进程环境变量 | 非敏感配置（URL 前缀、开关） | 只读 |
| `secrets.*` | 运行时 vault / 配置注入 | 敏感凭据（DB 密码、第三方 API key） | 只读；日志与 trace 中自动脱敏 |
| `config.*` | 启动时注入的不可变配置 | 部署环境差异（staging/prod） | 只读 |

**敏感凭据不要走 `env.*`** 直接拼在 `headers` / `url` 里 —— 用专门字段（`ModelDef.api_key_env` / `ToolDef.http.auth`）声明，运行时才能正确脱敏日志、做凭据轮换。`env.*` 只用于非敏感配置。

### 9. 错误处理

两层语义，合起来覆盖 80/15/5 场景：

- **瞬时错误（80%）**：`NodeBase.retry` 搞定（网络、5xx、限流）
- **简单兜底（15%）**：`NodeBase.on_error: <node_id>` 在重试耗尽后跳转到目标节点；不设置则整图终止
- **按错误分流（5%）**：`NodeBase.error_to: <state_field>` 把错误对象写进 state，然后用 `ConditionTransition` 按 `state.<field>.type` 分支

**错误对象 schema**（由运行时自动产出）：

```json
{
  "type":      "network | validation | tool_error | timeout | llm_error",
  "message":   "...",
  "node_id":   "...",
  "attempts":  3,
  "original":  "..."
}
```

**业务性"失败"（文件不存在、用户拒付款等）不是错误**，应作为节点正常输出写入 state，用 `ConditionTransition` 路由。只有"无法继续执行"才走错误通道。

### 10. 中间件作为横切行为

节点是原子执行单元，但节点**内部**（尤其 `chat` 模式 LLM 节点的 ReAct 循环里）存在大量横切关注点：权限检查、日志、重试策略、Token 计费、回归检查、Prompt 注入防护、Diff 风险拦截、自动后处理……把这些塞进节点或工具会污染业务逻辑。

DSL 引入 `components.middleware`，在 LLM 节点上按顺序声明：

```yaml
components:
  middleware:
    diff_guard:
      hook: wrap_tool_execution
      target_tools: [edit_file, write_file]
      ref: python://coding_agent.mw:DiffGuard
      config: { max_lines: 50, on_exceed: require_hitl }
    lsp_check_after:
      hook: wrap_tool_execution
      target_tools: [edit_file, write_file]
      after: true
      ref: python://coding_agent.mw:LspCheckAfterEdit
    token_quota:
      hook: wrap_model_call
      ref: python://coding_agent.mw:TokenQuota
      config: { per_task_tokens: 500000 }

nodes:
  - id: main
    type: llm
    mode: chat
    middleware: [token_quota, diff_guard, lsp_check_after]
```

**5 种 hook**：
- `wrap_model_call` — 每次 LLM 调用的包裹（Token 限额、Prompt 缓存、模板检索注入 SystemMessage）
- `wrap_tool_execution` — 每次工具执行的包裹（权限、Diff 检查、LSP 自动复跑、gitleaks）
- `before_agent` / `after_agent` — 节点启动/结束钩子（baseline 快照、清理）
- `state_extension` — 仅扩展 state schema（如 TodoListMiddleware 贡献 `todos` 字段）

**两项重要能力**：

1. **Middleware 可注入工具**（`injects_tools`）：如 TodoListMiddleware 自动让 `write_todos` 可用，DSL 里无需重复声明
2. **Middleware 可扩展 state**（`extends_state`）：运行时合入节点 state，业务 DSL 的 `state` 只管业务字段

### 11. 非线性 UI 交互不进 DSL

截图里典型的"8 步面板 + 每步独立按钮可乱序点"这种 reactive UI 模式，**DSL 不直接表达**。DSL 只声明线性 happy path；UI 引擎基于节点的 `reads` / `writes` 依赖图自动推导：

- 点击某节点的"运行"按钮 ≡ "从该节点开始执行，到下一个 `ui_form` 或 `__end__` 停下"
- 节点的 `writes` 一旦运行，自动使下游依赖这些字段的节点标记为 stale
- UI 呈现 stale 状态以提示"需重新运行"

这样 DSL 保持纯净、可分发，非线性交互作为运行时关注点。如需支持事件/定时/webhook 触发器，未来扩展独立的 `triggers` 模型。

### 12. Agent 作为包：目录结构

一个 agent **不是一个 YAML 文件**，而是一个**目录包**。单文件只是 `agent.yaml` 全部自包含时的特例。prompt / skill / tool / knowledge / memory / MCP / subagent 都是可独立成文件的组件，DSL 通过路径引用它们。

#### 标准目录布局

```
my-agent/
├── agent.yaml              # 主 DSL（入口 manifest，文件名固定）
├── README.md               # 人类可读文档
├── AGENTS.md               # agentskills.io 身份声明（可选）
├── .env.example            # env/secrets 变量模板
│
├── prompts/                # 提示词（.md 文件，frontmatter 描述 metadata）
│   ├── system.md
│   └── planner.md
│
├── skills/                 # 技能（agentskills.io SKILL.md 格式，每个技能一目录）
│   └── video-editing/
│       ├── SKILL.md
│       └── helpers.py
│
├── tools/                  # 原生工具代码（本地 Python/TS 模块，被 ToolDef.ref 指向）
│   ├── __init__.py
│   └── video.py
│
├── knowledge/              # 知识库原始语料（md / pdf / csv，首次启动时索引）
│   └── brand-guide/
│       └── style.md
│
├── mcp/                    # 本地 MCP server 配置清单（可选，仅 stdio 本地脚本需要）
│   └── local-fs.yaml
│
└── subagents/              # 嵌套子 agent（每个子目录本身就是完整 agent 包）
    └── researcher/
        ├── agent.yaml
        └── prompts/
```

#### 关键约定

1. **manifest 文件名固定为 `agent.yaml`**，位于包根目录。加载器只认这个名字
2. **显式声明**：所有组件必须在 `components.*` 里显式列出，**不自动扫描目录**。理由：避免文件名成为隐式 API、便于静态分析与依赖追踪
3. **路径相对 `agent.yaml` 所在目录**：`SkillDef.path` / `SubAgentDef.source` / `PromptDef.file` / `KnowledgeBaseDef.root` / `ToolDef.ref`（`python://tools.xxx:fn`）等所有文件引用一律按此规则解析
4. **递归性**：subagent 本身是一个完整 agent 包（有自己的 `agent.yaml`、`prompts/`、`skills/`…）。父包通过 `subagents/<name>/` 局部嵌套，也可 `SubAgentDef.source` 指向包外已发布的 agent 路径
5. **Memory 不在包内**：`MemoryDef.path` 写成 `{{config.data_dir}}/...` 模板。**agent 包 = 不可变声明（像 Docker image）；运行时数据 = `$DATA_DIR/<agent-name>/memory/`（像 container volume）**。冷启动快照如需随包分发，用 `knowledge_bases` 表达而不是 `memory`
6. **分发形态**：源码 = 目录（`.git` 管得住）；打包 = `<name>.agent` tar.gz 单文件（类似 `.vsix`）；发布 = registry 拉取（`agentctl install @alice/super-ip@1.2.0`）

#### 路径解析示例

```yaml
# agent.yaml 中
components:
  prompts:
    system: { file: "prompts/system.md" }
    # → <agent-root>/prompts/system.md

  skills:
    video: { path: "skills/video-editing" }
    # → <agent-root>/skills/video-editing/SKILL.md

  tools:
    trim:
      kind: native
      ref: "python://tools.video:trim"
    # → <agent-root>/tools/video.py 的 trim 函数

  knowledge_bases:
    brand_guide:
      kind: file_store
      root: "knowledge/brand-guide"
    # → <agent-root>/knowledge/brand-guide/ 整目录索引

  memory:
    long_term: { path: "{{config.data_dir}}/memory/long-term" }
    # → 运行时解析，依赖启动时注入的 config.data_dir

  subagents:
    researcher: { source: "subagents/researcher" }
    # → <agent-root>/subagents/researcher/agent.yaml（递归 agent 包）
```

### 13. 并行执行语义（fan_out / fan_in）

`fan_out` + `fan_in` 成对出现，描述图的并行段。**必须成对、必须闭环**——`fan_out.join` 指向唯一的 `fan_in` 节点，中间所有分支都收敛到这个 `fan_in`。静态分析阶段会拒绝不配对的图。

#### 两种模式

- **`mode: static`**：编译期已知的 N 条固定分支，每条分支是一个独立节点 id。典型场景：3 路领域调研（Python/Rust/Go）。
- **`mode: map`**：运行期从 state 数组派生 N 条同构分支（每条跑同一个子图模板）。典型场景：对 `state.articles` 里每篇文章并行摘要。

#### State 隔离

- 并行分支**只读主 state**，**不能**直接写主 state（写入会被运行时拒绝）
- 每条分支有独立的 state 快照；分支内 `writes` 只影响本分支
- `mode: map` 下，子图通过 `state.<item_key>` 访问当前元素（例：`item_key: article` → `state.article`），主 state 里**没有** `article` 字段，避免命名污染
- 分支结果通过 `fan_in.collect` 合并写回主 state；这是分支影响主 state 的**唯一路径**

#### 禁止项（v0.1.1 范围）

- 分支子图内**禁止**出现 `ui_form` / `human_gate`（人工介入与并行 wait 语义冲突，报错在静态分析阶段）
- 分支子图内**禁止**跨 join 直接跳到 fan_out 外部（强制收敛，便于合并）
- 分支子图**允许**嵌套 `fan_out` / `fan_in`（LangGraph 支持递归 Send）

#### 错误传播

- 分支节点自己的 `retry` / `on_error` / `error_to` 照常生效，**分支内部**先消化
- 重试耗尽且无 `on_error` 跳转时，该分支标记为 failed，由 `fan_in.on_partial_failure` 决定：
  - `abort`：整图失败（默认值；"全对才算过"场景）
  - `skip`：丢弃该分支、按 `wait` 继续（"能拿多少算多少"场景）
  - `keep_partial`：保留成功分支，failed 分支的 `ErrorObject` 汇总写入 fan_in 节点的 `error_to`

#### Checkpointer

每条分支在 LangGraph 内部有独立 checkpoint；单一 `thread_id` 下分支并发存取，由 Checkpointer 实现保证一致性。不需要用户在 DSL 里管理。

#### 示例骨架

```yaml
nodes:
  - id: dispatch
    type: fan_out
    mode: static
    branches: [research_python, research_rust, research_go]
    join: merge_findings

  - id: research_python
    type: sub_agent
    subagent: researcher
    task_description: "调研 Python 的并发模型"
    writes: [findings]

  # ...research_rust / research_go 同构

  - id: merge_findings
    type: fan_in
    wait: all
    timeout: 300
    on_partial_failure: keep_partial
    collect:
      from_state: [findings]
      to: state.all_findings
      strategy: list
    error_to: merge_errors

transitions:
  - from: dispatch
    decider: static
    to: merge_findings   # 运行时识别到 dispatch 是 fan_out，广播给 branches，忽略这条 transition
  - from: merge_findings
    decider: static
    to: compare_report
```

> 注：`fan_out` 节点的 `transitions` **在编译阶段被替换**为广播到 `branches` / `map` 派生的分支集合。用户只需声明 `join`，不需要为每条分支写 transition。

## 典型拓扑映射

| 形态 | 在 DSL 中的表达 |
|---|---|
| 纯工作流（8 步流水线） | N 个节点 + N-1 条 `decider: static` 的 transition |
| 经典 ReAct agent | 1 个 `chat` LLM 节点 + 自环 transition + `__end__` |
| 多智能体协作（研究员 + 写作者） | 多个 `chat` LLM 节点；前置 `transform` LLM 产出决策字段 + `ConditionTransition` 分支 |
| HITL 审批 | 业务节点 → `human_gate` → `decider: human` 分 approve/reject/edit |
| 质量闭环（AI 写 + AI 判 + 不满意就重写） | LLM 节点 → LLM 判 → `decider: condition` 回环 |
| 工作流里嵌智能体 | workflow 某步是 `type: sub_agent`，指向另一份 DSL 文件 |
| 并行调研（N 个 subagent 同时跑） | `type: fan_out` `mode: static` → N 个分支入口 → 收敛到 `type: fan_in` |
| 批处理（对一批文章并行摘要） | `type: fan_out` `mode: map`，`items` 绑定 state 数组 → 分支子图 → `type: fan_in` 合并 |

## 完整 JSON Schema（draft-07）

```json
{
  "$schema": "https://json-schema.org/draft-07/schema#",
  "$id": "https://cruldra.dev/agent-dsl/v0.1.json",
  "title": "Agent DSL v0.1",
  "type": "object",
  "required": ["apiVersion", "name", "state", "nodes", "transitions", "entry"],
  "properties": {
    "apiVersion": { "const": "agent.dsl/v0.1" },
    "name":       { "type": "string" },
    "metadata": {
      "type": "object",
      "properties": {
        "description": { "type": "string" },
        "author":      { "type": "string" },
        "tags":        { "type": "array", "items": { "type": "string" } }
      }
    },

    "components":     { "$ref": "#/$defs/Components" },
    "backends":       { "$ref": "#/$defs/Backends" },
    "state":          { "$ref": "#/$defs/StateSchema" },
    "error_defaults": {
      "type": "object",
      "description": "全局错误处理默认值；被节点级 on_error/error_to 覆盖",
      "properties": {
        "on_error": { "type": "string" },
        "error_to": { "type": "string" }
      }
    },
    "nodes":       { "type": "array", "items": { "$ref": "#/$defs/Node" }, "minItems": 1 },
    "transitions": { "type": "array", "items": { "$ref": "#/$defs/Transition" } },
    "entry":       { "type": "string", "description": "初始节点 id" }
  },

  "$defs": {

    "Components": {
      "type": "object",
      "description": "可复用资源，nodes 通过 key 引用",
      "properties": {
        "models":          { "type": "object", "additionalProperties": { "$ref": "#/$defs/ModelDef" } },
        "prompts":         { "type": "object", "additionalProperties": { "$ref": "#/$defs/PromptDef" } },
        "tools":           { "type": "object", "additionalProperties": { "$ref": "#/$defs/ToolDef" } },
        "skills":          { "type": "object", "additionalProperties": { "$ref": "#/$defs/SkillDef" } },
        "memory":          { "type": "object", "additionalProperties": { "$ref": "#/$defs/MemoryDef" } },
        "mcp_servers":     { "type": "object", "additionalProperties": { "$ref": "#/$defs/McpServerDef" } },
        "knowledge_bases": { "type": "object", "additionalProperties": { "$ref": "#/$defs/KnowledgeBaseDef" } },
        "subagents":       { "type": "object", "additionalProperties": { "$ref": "#/$defs/SubAgentDef" } },
        "middleware":      { "type": "object", "additionalProperties": { "$ref": "#/$defs/MiddlewareDef" } }
      }
    },

    "PromptDef": {
      "description": "提示词；短的用 text 内联，长的用 file 引用 .md 文件（相对 agent.yaml）",
      "oneOf": [
        { "type": "string", "description": "内联文本（等价于 { text: ... }）" },
        {
          "type": "object",
          "required": ["text"],
          "properties": {
            "text":        { "type": "string" },
            "description": { "type": "string" }
          }
        },
        {
          "type": "object",
          "required": ["file"],
          "properties": {
            "file":        { "type": "string", "description": "相对 agent.yaml 的 .md 路径；frontmatter 可声明 metadata（变量列表/适用模型）" },
            "description": { "type": "string" }
          }
        }
      ]
    },

    "ModelDef": {
      "type": "object",
      "required": ["provider", "model"],
      "properties": {
        "provider":    { "type": "string", "description": "anthropic | openai | volcengine | azure | google_genai | bedrock | ..." },
        "model":       { "type": "string" },
        "temperature": { "type": "number" },
        "max_tokens":  { "type": "integer" },
        "max_retries": { "type": "integer", "default": 6 },
        "timeout":     { "type": "integer" },
        "api_key_env": { "type": "string" }
      }
    },

    "ToolDef": {
      "oneOf": [
        {
          "description": "原生函数工具",
          "required": ["kind", "ref"],
          "properties": {
            "kind":          { "const": "native" },
            "ref":           { "type": "string", "description": "python://pkg.mod:fn 或 ts://path#export" },
            "description":   { "type": "string" },
            "input_schema":  { "type": "object" },
            "output_schema": { "type": "object" }
          }
        },
        {
          "description": "MCP 工具",
          "required": ["kind", "server", "name"],
          "properties": {
            "kind":   { "const": "mcp" },
            "server": { "type": "string", "description": "components.mcp_servers 里的 key" },
            "name":   { "type": "string" }
          }
        },
        {
          "description": "HTTP 工具。运行时约定：method=GET 时 args 默认放 query 并 URL-encode；method=POST/PUT/PATCH 时 args 默认 JSON 序列化放 body；URL 中 {{name}} 占位为 path 参数（从 args 取，自动 URL-encode）。用 param_locations 显式覆盖默认路由。凭据走 auth 字段，不要在 headers 里手拼 Authorization",
          "required": ["kind", "method", "url"],
          "properties": {
            "kind":    { "const": "http" },
            "method":  { "enum": ["GET", "POST", "PUT", "DELETE", "PATCH"] },
            "url":     { "type": "string", "description": "URL 模板，path 段可用 {{name}}；可用 {{env.X}} 读非敏感环境变量" },
            "headers": { "type": "object", "description": "仅放非敏感 header；凭据走 auth 字段" },
            "param_locations": {
              "type": "object",
              "description": "显式覆盖 args 参数位置；key=参数名，value=path|query|body|header",
              "additionalProperties": { "enum": ["path", "query", "body", "header"] }
            },
            "auth": { "$ref": "#/$defs/HttpAuth" },
            "input_schema":  { "type": "object" },
            "output_schema": { "type": "object" }
          }
        },
        {
          "description": "Shell 命令工具",
          "required": ["kind", "cmd"],
          "properties": {
            "kind": { "const": "shell" },
            "cmd":  { "type": "string", "description": "命令模板，{{state.field}} 插值" }
          }
        }
      ]
    },

    "HttpAuth": {
      "description": "HTTP 鉴权；凭据从 *_env 字段命名的环境变量读取，运行时自动脱敏日志/trace",
      "oneOf": [
        {
          "description": "Bearer token",
          "required": ["kind", "token_env"],
          "properties": {
            "kind":      { "const": "bearer" },
            "token_env": { "type": "string", "description": "环境变量名，运行时读取后写入 Authorization: Bearer <value>" }
          }
        },
        {
          "description": "API Key（放 header 或 query）",
          "required": ["kind", "key_env"],
          "properties": {
            "kind":     { "const": "api_key" },
            "key_env":  { "type": "string" },
            "location": { "enum": ["header", "query"], "default": "header" },
            "name":     { "type": "string", "default": "X-API-Key" }
          }
        },
        {
          "description": "HTTP Basic",
          "required": ["kind", "user_env", "password_env"],
          "properties": {
            "kind":         { "const": "basic" },
            "user_env":     { "type": "string" },
            "password_env": { "type": "string" }
          }
        },
        {
          "description": "显式声明无鉴权（可选，便于静态检查强制声明）",
          "required": ["kind"],
          "properties": { "kind": { "const": "none" } }
        }
      ]
    },

    "SkillDef": {
      "type": "object",
      "description": "Skill 目录，包含 SKILL.md（agentskills.io 格式）",
      "required": ["path"],
      "properties": {
        "path":        { "type": "string", "description": "相对 agent.yaml 的目录路径，目录内需含 SKILL.md" },
        "description": { "type": "string" }
      }
    },

    "MemoryDef": {
      "type": "object",
      "description": "记忆后端；路径指向运行时数据目录，**不在 agent 包内**。推荐写法：{{config.data_dir}}/memory/<name>，由运行时注入 config.data_dir",
      "required": ["path"],
      "properties": {
        "path":        { "type": "string", "description": "运行时路径模板，例如 '{{config.data_dir}}/memory/long-term'" },
        "kind":        { "enum": ["file_store", "vector", "sql"], "default": "file_store" },
        "description": { "type": "string" }
      }
    },

    "McpServerDef": {
      "oneOf": [
        {
          "required": ["transport", "command"],
          "properties": {
            "transport": { "const": "stdio" },
            "command":   { "type": "string" },
            "args":      { "type": "array", "items": { "type": "string" } },
            "env":       { "type": "object" }
          }
        },
        {
          "required": ["transport", "url"],
          "properties": {
            "transport": { "const": "http" },
            "url":       { "type": "string" },
            "headers":   { "type": "object", "description": "非敏感 header；凭据走 auth" },
            "auth":      { "$ref": "#/$defs/HttpAuth" }
          }
        }
      ]
    },

    "KnowledgeBaseDef": {
      "oneOf": [
        {
          "description": "外部托管 KB（向量库 / 图数据库 / SQL）",
          "required": ["kind"],
          "properties": {
            "kind":            { "enum": ["vector", "graph", "sql"] },
            "connection":      { "type": "object" },
            "embedding_model": { "type": "string" },
            "top_k":           { "type": "integer", "default": 5 }
          }
        },
        {
          "description": "本地文件知识库：agent 包内语料目录，首次启动时索引，索引落盘到 {{config.data_dir}}/kb/<name>",
          "required": ["kind", "root"],
          "properties": {
            "kind":            { "const": "file_store" },
            "root":            { "type": "string", "description": "相对 agent.yaml 的目录路径，递归收录所有支持的文档" },
            "indexer":         { "enum": ["markdown_chunks", "plain_text", "whole_files"], "default": "markdown_chunks" },
            "embedding_model": { "type": "string" },
            "top_k":           { "type": "integer", "default": 5 }
          }
        }
      ]
    },

    "MiddlewareDef": {
      "type": "object",
      "description": "中间件：对 chat 模式 LLM 节点内部的 LLM 调用 / 工具执行做横切包裹，或扩展 state",
      "required": ["hook", "ref"],
      "properties": {
        "hook": {
          "enum": ["wrap_model_call", "wrap_tool_execution", "before_agent", "after_agent", "state_extension"],
          "description": "拦截点：wrap_model_call 包每次 LLM 调用；wrap_tool_execution 包每次工具执行；before/after_agent 在节点启动/结束跑；state_extension 扩展 state schema"
        },
        "ref":    { "type": "string", "description": "实现引用，如 python://pkg.mod:ClassName" },
        "config": { "type": "object", "description": "构造参数，传给 middleware 实现" },
        "target_tools": {
          "type": "array",
          "items": { "type": "string" },
          "description": "hook=wrap_tool_execution 时限定作用工具；省略表示对所有工具生效"
        },
        "after": {
          "type": "boolean",
          "default": false,
          "description": "hook=wrap_tool_execution 时：false=工具执行前跑；true=工具执行后跑"
        },
        "injects_tools": {
          "type": "array",
          "items": { "type": "string" },
          "description": "声明该 middleware 会向节点注入哪些工具（如 TodoListMiddleware 注入 write_todos）；仅文档与静态分析用途"
        },
        "extends_state": {
          "type": "object",
          "description": "hook=state_extension 时声明扩展到 state 的字段；运行时合并进节点 state",
          "additionalProperties": { "$ref": "#/$defs/StateField" }
        }
      }
    },

    "SubAgentDef": {
      "oneOf": [
        {
          "description": "引用另一个 agent 包（目录形态，递归结构）",
          "required": ["source"],
          "properties": {
            "source":      { "type": "string", "description": "相对 agent.yaml 的目录路径（如 'subagents/researcher'），目录内必须有 agent.yaml 作为入口；也允许绝对路径或 registry URI（agent://... / file:///...）" },
            "description": { "type": "string" }
          }
        },
        {
          "description": "内联定义，结构同顶层 DSL（用于小型子代理免开新目录）",
          "required": ["inline"],
          "properties": { "inline": { "$ref": "#" } }
        }
      ]
    },

    "Backends": {
      "type": "object",
      "properties": {
        "filesystem": {
          "description": "虚拟文件系统后端，state 里只存 file_ref 路径，二进制走这里",
          "oneOf": [
            { "const": "state" },
            { "const": "store" },
            {
              "required": ["kind", "root_dir"],
              "properties": {
                "kind":         { "const": "local_disk" },
                "root_dir":     { "type": "string" },
                "virtual_mode": { "type": "boolean", "default": true }
              }
            },
            {
              "required": ["kind", "provider"],
              "properties": {
                "kind":     { "const": "sandbox" },
                "provider": { "enum": ["modal", "daytona", "runloop"] },
                "config":   { "type": "object" }
              }
            },
            {
              "required": ["kind", "default", "routes"],
              "properties": {
                "kind":    { "const": "composite" },
                "default": { "$ref": "#/$defs/Backends/properties/filesystem" },
                "routes":  { "type": "object", "additionalProperties": { "$ref": "#/$defs/Backends/properties/filesystem" } }
              }
            }
          ]
        },
        "checkpointer": { "enum": ["none", "memory", "sqlite", "postgres"], "default": "memory" }
      }
    },

    "StateSchema": {
      "type": "object",
      "additionalProperties": { "$ref": "#/$defs/StateField" }
    },

    "StateField": {
      "type": "object",
      "required": ["type"],
      "properties": {
        "type":        { "enum": ["string","number","boolean","object","array","message_list","file_ref","todo_list"] },
        "default":     {},
        "description": { "type": "string" },
        "schema":      { "type": "object", "description": "type=object/array 时的嵌套 JSON Schema" },
        "reducer": {
          "oneOf": [
            { "enum": ["overwrite", "append", "merge"] },
            { "type": "object", "required": ["ref"], "properties": { "ref": { "type": "string" } } }
          ],
          "default": "overwrite"
        },
        "scope": { "enum": ["shared", "private"], "default": "shared", "description": "private 不会传给子智能体" }
      }
    },

    "Node": {
      "oneOf": [
        { "$ref": "#/$defs/ToolNode" },
        { "$ref": "#/$defs/LLMNode" },
        { "$ref": "#/$defs/SubAgentNode" },
        { "$ref": "#/$defs/UIFormNode" },
        { "$ref": "#/$defs/HumanGateNode" },
        { "$ref": "#/$defs/ConditionNode" },
        { "$ref": "#/$defs/CodeNode" },
        { "$ref": "#/$defs/FanOutNode" },
        { "$ref": "#/$defs/FanInNode" }
      ]
    },

    "NodeBase": {
      "type": "object",
      "required": ["id", "type"],
      "properties": {
        "id":      { "type": "string", "pattern": "^[a-zA-Z_][a-zA-Z0-9_]*$" },
        "label":   { "type": "string" },
        "reads":   { "type": "array", "items": { "type": "string" }, "description": "静态分析用：读取的 state 字段" },
        "writes":  { "type": "array", "items": { "type": "string" }, "description": "静态分析用：写入的 state 字段" },
        "interrupt_before": { "type": "boolean", "default": false },
        "interrupt_after":  { "type": "boolean", "default": false },
        "retry": {
          "type": "object",
          "properties": {
            "max_attempts": { "type": "integer", "default": 1 },
            "backoff":      { "enum": ["none", "linear", "exponential"], "default": "exponential" }
          }
        },
        "on_error": { "type": "string", "description": "重试耗尽后的跳转目标节点 id；省略则整图终止" },
        "error_to": { "type": "string", "description": "错误对象写入的 state 字段（必须是 type=object 的字段）" }
      }
    },

    "ErrorObject": {
      "type": "object",
      "description": "运行时自动产出的错误对象结构，供 error_to 字段写入",
      "required": ["type", "message", "node_id"],
      "properties": {
        "type":     { "enum": ["network", "validation", "tool_error", "timeout", "llm_error"] },
        "message":  { "type": "string" },
        "node_id":  { "type": "string" },
        "attempts": { "type": "integer" },
        "original": {}
      }
    },

    "ToolNode": {
      "allOf": [
        { "$ref": "#/$defs/NodeBase" },
        {
          "required": ["type", "tool"],
          "properties": {
            "type":      { "const": "tool" },
            "tool":      { "type": "string" },
            "args":      { "type": "object", "description": "支持 {{state.field}} 插值" },
            "output_to": { "type": "string", "description": "工具返回写入的 state 字段" }
          }
        }
      ]
    },

    "LLMNode": {
      "allOf": [
        { "$ref": "#/$defs/NodeBase" },
        {
          "required": ["type", "model", "mode"],
          "properties": {
            "type":          { "const": "llm" },
            "model":         { "type": "string" },
            "mode":          { "enum": ["chat", "transform"] },
            "system_prompt": {
              "description": "系统提示词：字符串为内联文本；对象形式 {ref: <key>} 引用 components.prompts；支持 {{...}} 插值",
              "oneOf": [
                { "type": "string" },
                { "type": "object", "required": ["ref"], "properties": { "ref": { "type": "string" } } }
              ]
            },
            "skills":        { "type": "array", "items": { "type": "string" } },
            "memory":        { "type": "array", "items": { "type": "string" } },
            "tools":         { "type": "array", "items": { "type": "string" }, "description": "chat 模式：LLM 自主选择调用；transform 模式：忽略" },
            "input":         { "type": "object", "description": "transform 模式：字段名→state 字段或模板字符串" },
            "output_to":     { "type": "string", "description": "transform 模式：结果写入字段" },
            "response_format": { "type": "object", "description": "transform 模式的结构化输出 schema" },
            "middleware":    { "type": "array", "items": { "type": "string" }, "description": "引用 components.middleware 里的 key；数组顺序 = 应用顺序（先声明的在外层，最外层最先进入、最后退出）" }
          },
          "allOf": [
            { "if": { "properties": { "mode": { "const": "transform" } } },
              "then": { "required": ["input", "output_to"] } }
          ]
        }
      ]
    },

    "SubAgentNode": {
      "allOf": [
        { "$ref": "#/$defs/NodeBase" },
        {
          "required": ["type", "subagent"],
          "properties": {
            "type":                 { "const": "sub_agent" },
            "subagent":             { "type": "string" },
            "pass_state_fields":    { "type": "array", "items": { "type": "string" } },
            "collect_state_fields": { "type": "array", "items": { "type": "string" } },
            "task_description":     { "type": "string", "description": "支持插值，作为子代理的初始任务" }
          }
        }
      ]
    },

    "UIFormNode": {
      "allOf": [
        { "$ref": "#/$defs/NodeBase" },
        {
          "required": ["type", "fields"],
          "properties": {
            "type":   { "const": "ui_form" },
            "title":  { "type": "string" },
            "fields": { "type": "object", "additionalProperties": { "$ref": "#/$defs/UIField" } }
          }
        }
      ]
    },

    "UIField": {
      "type": "object",
      "required": ["widget"],
      "properties": {
        "widget":    { "enum": ["text","textarea","number","slider","toggle","select","color","file_upload","radio","checkbox","label"] },
        "label":     { "type": "string", "description": "字段显示名；widget=label 时该字段支持 {{...}} 插值作为纯展示文本" },
        "writes_to": { "type": "string", "description": "写入的 state 字段名，支持点号路径如 'foo.bar.baz' 写入 type=object 的嵌套字段。widget=label 时忽略此字段" },
        "default":   { "description": "默认值，可为 {{...}} 插值表达式（渲染时求值，区别于 StateField.default 的 state 初始化时机）" },
        "min":       { "type": "number" },
        "max":       { "type": "number" },
        "step":      { "type": "number" },
        "unit":      { "type": "string" },
        "options": {
          "type": "array",
          "items": {
            "type": "object",
            "required": ["value", "label"],
            "properties": { "value": {}, "label": { "type": "string" } }
          }
        },
        "accept":     { "type": "string", "description": "file_upload MIME 过滤" },
        "visible_if": { "type": "string", "description": "表达式，例如 state.mode == 'advanced'" }
      },
      "allOf": [
        { "if":   { "properties": { "widget": { "not": { "const": "label" } } } },
          "then": { "required": ["writes_to"] } }
      ]
    },

    "HumanGateNode": {
      "allOf": [
        { "$ref": "#/$defs/NodeBase" },
        {
          "required": ["type"],
          "properties": {
            "type":              { "const": "human_gate" },
            "prompt":            { "type": "string" },
            "allowed_decisions": { "type": "array", "items": { "enum": ["approve","reject","edit"] }, "default": ["approve","reject","edit"] },
            "decision_to":       { "type": "string", "description": "决策值写入的 state 字段" },
            "edit_target":       { "type": "string", "description": "decision=edit 时允许编辑的 state 字段" }
          }
        }
      ]
    },

    "ConditionNode": {
      "allOf": [
        { "$ref": "#/$defs/NodeBase" },
        {
          "description": "纯路由节点，不改 state",
          "required": ["type"],
          "properties": { "type": { "const": "condition" } }
        }
      ]
    },

    "CodeNode": {
      "allOf": [
        { "$ref": "#/$defs/NodeBase" },
        {
          "required": ["type", "language", "source"],
          "properties": {
            "type":     { "const": "code" },
            "language": { "enum": ["python", "javascript"] },
            "source":   { "type": "string", "description": "入参 state，返回 state patch" }
          }
        }
      ]
    },

    "FanOutNode": {
      "allOf": [
        { "$ref": "#/$defs/NodeBase" },
        {
          "description": "并行扇出节点：同时启动多条分支；必须配一个 join 指向下游 FanInNode 闭环",
          "required": ["type", "mode", "join"],
          "properties": {
            "type": { "const": "fan_out" },
            "mode": { "enum": ["static", "map"] },
            "branches": {
              "type": "array",
              "minItems": 1,
              "items": { "type": "string" },
              "description": "mode=static 时必填：并行分支的入口节点 id 列表（每个分支独立跑到 join）"
            },
            "map": {
              "type": "object",
              "description": "mode=map 时必填：动态 N 并行（N = items 数组长度）",
              "required": ["items", "each", "item_key"],
              "properties": {
                "items":       { "type": "string", "description": "{{ expr }} 模板，需求值为 array；空数组直接进 join" },
                "each":        { "type": "string", "description": "每个元素要跑的子图入口节点 id" },
                "item_key":    { "type": "string", "description": "子分支中通过 state.<item_key> 访问当前元素；不会污染主 state" },
                "concurrency": { "type": "integer", "minimum": 1, "description": "最多并发数；省略表示不限（由平台级 semaphore 兜底）" }
              }
            },
            "join": { "type": "string", "description": "对应的 FanInNode id；所有分支收敛到这里" }
          },
          "allOf": [
            { "if":   { "properties": { "mode": { "const": "static" } } },
              "then": { "required": ["branches"] } },
            { "if":   { "properties": { "mode": { "const": "map" } } },
              "then": { "required": ["map"] } }
          ]
        }
      ]
    },

    "FanInNode": {
      "allOf": [
        { "$ref": "#/$defs/NodeBase" },
        {
          "description": "并行扇入节点：收集所有分支结果并合并写回 state",
          "required": ["type", "wait", "collect"],
          "properties": {
            "type": { "const": "fan_in" },
            "wait": {
              "enum": ["all", "any", "n_of", "race"],
              "description": "all=全部完成；any=任意一个完成就继续（其余取消）；n_of=等够 n 个；race=同 any（语义强调竞速）"
            },
            "n":       { "type": "integer", "minimum": 1, "description": "wait=n_of 时必填" },
            "timeout": { "type": "integer", "minimum": 1, "description": "秒；超时按 on_partial_failure 处理" },
            "on_partial_failure": {
              "enum": ["skip", "abort", "keep_partial"],
              "default": "abort",
              "description": "skip=丢弃失败/超时分支、继续；abort=整图失败；keep_partial=保留已完成，失败写入 error_to"
            },
            "collect": {
              "type": "object",
              "required": ["to"],
              "description": "分支结果合并规则",
              "properties": {
                "from_state":  { "type": "array", "items": { "type": "string" }, "description": "从每个分支的 state 收集哪些字段；省略 = 整个分支 state 快照" },
                "to":          { "type": "string", "description": "合并结果写入主 state 的字段（必须是 type=array 或 type=object）" },
                "strategy":    { "enum": ["list", "concat_str", "merge_dict", "reduce"], "default": "list" },
                "reducer_ref": { "type": "string", "description": "strategy=reduce 时必填；python://pkg.mod:fn，签名 (acc, branch_result) -> acc" }
              },
              "allOf": [
                { "if":   { "properties": { "strategy": { "const": "reduce" } } },
                  "then": { "required": ["reducer_ref"] } }
              ]
            }
          },
          "allOf": [
            { "if":   { "properties": { "wait": { "const": "n_of" } } },
              "then": { "required": ["n"] } }
          ]
        }
      ]
    },

    "Transition": {
      "oneOf": [
        { "$ref": "#/$defs/StaticTransition" },
        { "$ref": "#/$defs/ConditionTransition" },
        { "$ref": "#/$defs/HumanTransition" }
      ]
    },

    "StaticTransition": {
      "type": "object",
      "required": ["from", "decider", "to"],
      "properties": {
        "from":    { "type": "string" },
        "decider": { "const": "static" },
        "to":      { "type": "string", "description": "目标节点 id 或 '__end__'" }
      }
    },

    "ConditionTransition": {
      "type": "object",
      "required": ["from", "decider", "branches"],
      "properties": {
        "from":    { "type": "string" },
        "decider": { "const": "condition" },
        "branches": {
          "type": "array",
          "minItems": 1,
          "items": {
            "type": "object",
            "required": ["when", "to"],
            "properties": {
              "when": { "type": "string", "description": "表达式，如 state.score > 0.8" },
              "to":   { "type": "string" }
            }
          }
        },
        "otherwise": { "type": "string" }
      }
    },

    "HumanTransition": {
      "type": "object",
      "required": ["from", "decider", "branches"],
      "properties": {
        "from":     { "type": "string" },
        "decider":  { "const": "human" },
        "branches": {
          "type": "object",
          "description": "key = approve/reject/edit，value = 目标节点 id",
          "additionalProperties": { "type": "string" }
        }
      }
    }
  }
}
```

## 决策记录

### D1：插值语法 → `{{ expr }}`

Mustache/Jinja 双花括号是插值，字段规则见上文「重要建模决策 #8」。驳回 `${}`（与 shell 工具冲突）和 `$field`（歧义）。

### D2：删除 `LLMTransition`

LLM 驱动的路由全部在节点内部完成；跨节点"让 LLM 决定下一步"的正确做法是 `transform` LLM 节点 + `ConditionTransition`。保留 `LLMTransition` 只会引诱用户写脆弱的路由（依赖解析 messages 内容）。详见「重要建模决策 #4」。

`decider` 最终三值：`static` / `condition` / `human`。

### D3：错误处理 → `on_error` + `error_to` + 结构化错误对象

节点级两字段 + 预定义错误对象 schema，不引入 `decider: error`。详见「重要建模决策 #9」和 schema 中的 `ErrorObject` 定义。

**顶层 `error_defaults`**：为避免每个可能失败的节点重复写 `on_error: X, error_to: Y`，可在顶层声明默认值，节点级只在需要覆盖时写。

### D4：非线性 UI 模式由运行时推导，不进 DSL

DSL 只描述线性 happy path；"任意步骤独立按钮触发重跑"由 UI 引擎基于 `reads`/`writes` 依赖图自动推导。详见「重要建模决策 #10」。

### D5：HTTP 工具结构化参数

`ToolDef.kind=http` 的参数路由遵循约定：GET → query，POST/PUT/PATCH → body，URL 中 `{{name}}` 作 path 参数。需要显式路由用 `param_locations` 字段覆盖。**URL-encoding 由运行时处理**，用户不要在 url 字符串里手拼 `?x={{state.y}}`。

### D6：嵌套 state 的点号写入

`ui_form.fields[].writes_to` 支持 `foo.bar.baz` 点号路径写入 `type: object` 的嵌套字段；父对象必须在 `state` 中已声明（有初始 default 或空 object）。

### D7：`ui_form` 的 `widget: label` 作纯展示字段

需要显示插值内容但不收集输入时用 `widget: label`，此时 `writes_to` 可省略，`label` 字段本身支持 `{{...}}`。

### D9：插值命名空间 + 结构化 HTTP 鉴权

**四个命名空间**：`state.*`（业务数据，可写）/ `env.*`（进程环境变量，非敏感配置）/ `secrets.*`（vault 凭据，自动脱敏）/ `config.*`（启动时注入的不可变配置）。

**凭据不走 `env.*` 硬拼 headers**：HTTP 工具与 MCP HTTP server 新增结构化 `auth` 字段（4 种：`bearer` / `api_key` / `basic` / `none`），凭据只能从 `*_env` 名字的环境变量读。

**为什么分开**：
- `{{env.X}}` 是通用插值，灵活但**不脱敏**。放 URL 前缀、feature flag、region 这类非敏感值
- `auth.*_env` 是强约束入口，运行时**自动脱敏 log/trace**、可做凭据轮换、可在静态分析阶段检查"每个 HTTP 工具都有鉴权声明（哪怕是 `kind: none`）"

### D8：中间件作为声明式横切行为

引入 `components.middleware` 原语，5 种 hook（`wrap_model_call` / `wrap_tool_execution` / `before_agent` / `after_agent` / `state_extension`），在 `LLMNode.middleware` 数组中按顺序挂载。中间件实现走 `ref` 引用运行时代码（类似工具的 `kind: native`），DSL 只声明"挂什么 + 配置什么 + 作用范围"。详见「重要建模决策 #10」。

**为什么不把 middleware 行为拆成一堆小节点**：因为它们是**循环内**的横切关注点（ReAct 每一轮都可能触发），不是 happy path 上的步骤。用节点表达会把声明式的流程图污染成解耦困难的意大利面。

**为什么不直接让用户在 DSL 里写 hook 代码**：会把 DSL 拉成半个脚本语言，牺牲"易分发、易翻译"。中间件实现永远在宿主语言里（Python/TS），DSL 只引用。

### D10：Agent 作为目录包 + 显式引用 + memory 外置

**三条硬约定**：

1. **agent = 目录包**，manifest 文件名固定为 `agent.yaml`。单文件只是"所有组件都内联"的退化形态
2. **显式引用，不自动扫描**：`prompts/*.md`、`skills/*/`、`knowledge/*/` 等目录下的文件，**必须**在 `components.*` 里显式列出才会被加载。驳回"自动注册"方案
3. **memory 与 agent 包物理分离**：agent 包 = 不可变声明（Docker image）；运行时数据 = `$DATA_DIR/<agent-name>/...`（container volume）。`MemoryDef.path` 模板里写 `{{config.data_dir}}/...`，由运行时注入

**为什么显式**：
- 文件名成为隐式 API 代价很高（改名就是破坏性变更；dotfile / 临时文件会被误加载）
- 静态分析需要知道"这个 agent 用了哪些 prompt"——扫描目录得 O(n) 文件 I/O，读 DSL 只需 O(1)
- 翻译器（DSL→Deep Agents / CrewAI）需要完整的组件清单，扫描是多余步骤

**为什么 memory 外置**：
- agent 包要能被 `git tag` 锁版本、能 tar.gz 分发、能跑在 read-only 文件系统（Docker / sandbox）。带运行时写入的目录破坏这些性质
- 一个 agent 可能跑多个实例（tenant / user），每个实例的记忆必须独立。包内 memory 会强制所有实例共享状态
- 冷启动"种子"数据（用户手写的初始知识）用 `knowledge_bases: { kind: file_store }` 表达更合语义——那本来就是静态语料不是记忆

**为什么 `agent.yaml` 不叫别的**：统一生态。`package.json` / `Cargo.toml` / `pyproject.toml` 都是固定名。加载器零配置（`agentctl run ./my-agent`）。

### D11：并行作为节点类型（fan_out / fan_in）而非 transition 变体

引入 `FanOutNode` / `FanInNode` 两种节点类型描述并行段，成对出现、强制闭环。详见「重要建模决策 #13」与 schema 的 `$defs.FanOutNode` / `$defs.FanInNode`。

**为什么不把并行塞进 transition**：transition 是"边"，边无法承载 concurrency / wait 策略 / collect 合并规则等状态；硬塞会让 transition 变成半个节点，拓扑也不再能可视化为有向图。节点化后图形拓扑依然清晰：fan_out 是一个"扇形起点"、fan_in 是"漏斗终点"。

**为什么强制 join 闭环**：分支内禁跨 join 跳出 / fan_in 必须收敛，是为了让静态分析能精确识别并行段的边界——没有边界就没法做 state 隔离、错误聚合、超时控制。代价是不支持"开放式" fork（像 Erlang 的 `spawn` 后不 join），但 agent 编排场景极少需要。

**为什么禁分支内 HITL**：`ui_form` / `human_gate` 暂停整个会话等待人工操作；如果分支里出现，`fan_in.wait` 的语义变成"等所有分支都等到人"，交互复杂度爆炸。需要并行 HITL（多人审批同一任务的不同方面）留到 v0.2 配合多角色 HITL 原语一起设计。

## 下一步

- 用这份 schema 完整表达"超级 IP 智能体"（视频抖音流水线），验证 schema 是否卡得住真实场景
- 设计 Deep Agents 翻译器：把 DSL AST 编译为 `create_deep_agent(...)` + LangGraph `StateGraph` 调用
- 探讨 CrewAI / Claude Agent SDK 翻译器的退化路径

## 参考

- [Deep Agents 文档](/home/cruldra/Sources/notes3/docs/AI/Deep%20Agents/)
- [Agent Skills 规范](https://agentskills.io/specification)
- [AGENTS.md 规范](https://agents.md/)
- LangGraph StateGraph / create_agent
