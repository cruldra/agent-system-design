# DSL 核心概念：费曼式讲解

> 费曼学习法：用最朴素的语言讲给一个没听过这事的人。如果讲不清楚，就说明自己没真懂。
>
> 本文对 `agent-dsl-v0.1.md` 里最核心的 5 个概念做"讲人话"版本。
>
> 阅读顺序：**从前往后一次读完**。后面概念都建立在前面之上，跳读会懵。

---

## 0. 先对齐一个基础问题：什么是 DSL？

DSL = Domain-Specific Language，专用于某个领域的"小语言"。

生活中熟悉的 DSL：

| DSL | 专干什么 |
|---|---|
| SQL | 查数据库 |
| 正则表达式 | 从字符串里挑东西 |
| HTML | 描述网页结构 |
| Dockerfile | 描述"一个镜像怎么搭" |
| 麻辣烫菜单 | 描述"你要哪些食材 + 要不要辣" |

共同特征：**只描述"要什么 / 是什么"，不写完整程序**。

---

## 1. 什么是 Agent DSL？

### 先问自己一个问题

你想把一个聊天机器人的"行为逻辑"给朋友用。你有两个选择：

**选择 A：Python 代码**

```python
def my_agent(user_input):
    result = claude.complete(user_input)
    if result.needs_search:
        data = search(result.query)
        result = claude.complete(user_input + data)
    return result.text
```

**选择 B：一份 YAML 菜谱**

```yaml
name: my-agent
nodes:
  - id: chat
    type: llm
    model: claude
    tools: [search]
transitions:
  - { from: chat, decider: static, to: __end__ }
```

两种都能描述"同一个 agent"。它们的区别在哪？

### 关键比喻：菜谱 vs 做菜过程

**Python 代码**是"做菜过程"：
- 只能给 Python 解释器执行
- 想给产品经理看，他看不懂
- 想翻译成别的语言（比如 TypeScript），得重写
- 想贴冰箱上分享给邻居，邻居得装 Python

**DSL（YAML 菜谱）**是"菜谱"：
- 纸上印出来谁都能读
- 可以被不同的"厨师"执行（Deep Agents / CrewAI / Autogen 都是不同厨师）
- 可以扫描 / 分享 / 版本控制 / 贴 registry
- 编辑器可以做智能提示、可以静态校验

### 一句话定义

**Agent DSL = 一份"描述 agent 结构与行为"的声明式菜谱**。它定义"这个 agent 有什么组件、它的流程长什么样、每一步读什么写什么"，不关心"具体用哪个框架实现"。

### 对比直觉错误

| 错误理解 | 正确理解 |
|---|---|
| "DSL 是个 prompt" | 不是。DSL 描述整个 agent 的骨架，prompt 只是里面一个小组件 |
| "DSL 就是 LangChain 的 yaml 化" | 不是。DSL 是**框架无关**的规范；LangChain / Deep Agents / CrewAI 都是 DSL 的**翻译目标**之一 |
| "DSL 能写任意 Python 逻辑" | 不能，故意不能。DSL 里写"调这个工具"，真正的逻辑藏在工具代码里。这样 DSL 才能跨语言跨框架 |

### 自测

1. 为什么 DSL 不能直接写任意 Python 循环？
   > 因为那样就没法被 TypeScript 运行时或其他框架消费了。DSL 的价值之一就是**可翻译**。
2. DSL 和 prompt 的关系？
   > prompt 是 DSL 里 `components.prompts` 下的一种组件，只是一部分内容。
3. 同一份 DSL 可以跑在不同 agent 框架上吗？
   > 可以。这就是为什么它存在——每个框架写一个"翻译器"，DSL 不变。

---

## 2. State：Agent 的"黑板"

> 为什么先讲 State？因为后面讲 Node 时你会看到一堆 `reads` / `writes` 字段——不先理解 State 根本讲不清。

### 先问自己一个问题

一个 agent 要干 5 步：
1. 问用户视频 URL
2. 下载视频
3. 抽字幕
4. 翻译字幕
5. 合成新视频

第 5 步怎么拿到第 3 步抽出的字幕？

### 关键比喻：教室黑板

想象一个教室，学生一个接一个上台做题：

```
┌─────────────────── 黑板 ───────────────────┐
│  video_url:  "https://..."                 │
│  video_file: "/tmp/a.mp4"                  │
│  subtitles:  "你好\n世界\n..."              │
└────────────────────────────────────────────┘

        学生 A（下载工具）
        - 读：video_url
        - 写：video_file

        学生 B（抽字幕工具）
        - 读：video_file
        - 写：subtitles

        学生 C（翻译 LLM）
        - 读：subtitles
        - 写：subtitles_translated
```

**黑板就是 State**。每个学生（节点）：
- 从黑板**读**自己需要的内容
- 把自己产出的内容**写**回黑板
- 不关心黑板上其他字段，也不跟别的学生直接对话

### 为什么不让学生互相传纸条？

因为 agent 流程是图（有分支、有循环、有跳步），不是单链。
如果 A→B→C→D 都是纸条传递，B 改了意图要把结果给 D 而不是 C，你得把整条链改一遍。
有黑板就简单：每个学生说"我要哪些字段、我会写哪些字段"，运行时安排顺序、后继节点自己去黑板取。

### State 的声明长什么样

```yaml
state:
  video_url:          { type: string }
  video_file:         { type: file_ref }
  subtitles:          { type: string }
  subtitles_translated: { type: string, default: "" }
  messages:           { type: message_list, reducer: append }
  last_error:         { type: object }
```

每个字段要声明 **type**（类型）、可选 **default**（初始值）、可选 **reducer**（合并规则）。

### Reducer：多个节点同时写怎么办？

有时候一个字段会被多个节点同时写（特别是并行执行的场景）：

```
        学生 A 写: messages.append("hello")
                                            ↘
                                              messages（字段）
                                            ↗
        学生 B 写: messages.append("world")
```

运行时怎么合？由 `reducer` 决定：

| reducer | 行为 | 典型用途 |
|---|---|---|
| `overwrite`（默认） | 后写的覆盖前写的 | 普通变量：`user_name`、`score` |
| `append` | 追加到列表 | 对话历史 `messages` |
| `merge` | 字典深度合并 | 配置对象 `settings` |

### Scope：哪些字段子代理能看到？

```yaml
state:
  user_token: { type: string, scope: private }   # 私有，不传给子代理
  task_goal:  { type: string, scope: shared }    # 共享，子代理能读能写
```

默认 shared；标 private 的字段**不会跨父子代理边界传递**（隔离敏感上下文）。

### 对比直觉错误

| 错误理解 | 正确理解 |
|---|---|
| "state 就是全局变量" | 几乎是，但每次节点执行都快照（checkpointer），有完整历史 |
| "一个字段能被谁写，我得画出来" | DSL 的 `reads` / `writes` 声明会自动形成依赖图，你不需要手画 |
| "文件很大也能塞 state" | **不可以**。文件走 `file_ref` + 虚拟文件系统（见第 5 节） |

### 自测

1. 节点和节点之间的数据怎么传递？
   > 通过 state（黑板），不直接互相调用。
2. 聊天历史字段 `messages` 该用哪种 reducer？
   > `append`，因为多轮对话是不断累加的。
3. 如果我的敏感 API token 不想让子代理看到？
   > 声明 `scope: private`。

---

## 3. Node：Agent 的"工位"

### 先问自己一个问题

刚才讲 state 时有"学生 A 是下载工具、学生 B 是抽字幕工具"。那些"学生"具体是啥？能有多少种？每种干啥？

### 关键比喻：工厂流水线的工位

想象一个工厂，流水线上 7 种不同工位：

```
 [切割]  [组装]  [编码]  [外包]  [填表窗口]  [审批台]  [岔路分拣机]
   ↓       ↓      ↓       ↓         ↓           ↓            ↓
   动手做事的 4 种           等人响应的 2 种        不做事只分路的 1 种
```

### 7 种节点类型（分 3 大类）

#### 类别 A：动手做事的（改变 state）

| 节点类型 | 比喻 | 干什么 |
|---|---|---|
| `tool` | 用工具的工人 | 调一次外部工具（API / shell / 原生函数） |
| `llm` | 有脑子的工人 | 让大模型说话或做结构化决定 |
| `code` | 手动作业 | 跑一段内联 Python / JS（不常用，小转换用） |
| `sub_agent` | 把任务外包 | 调用另一个完整的 agent（递归嵌套） |

#### 类别 B：等人响应的（会暂停流程）

| 节点类型 | 比喻 | 干什么 |
|---|---|---|
| `ui_form` | 问卷窗口 | 弹表单让用户填，填完才继续 |
| `human_gate` | 审批台 | 等人点"同意 / 拒绝 / 修改"才继续 |

#### 类别 C：只动脑不动手的（不改 state）

| 节点类型 | 比喻 | 干什么 |
|---|---|---|
| `condition` | 岔路分拣机 | 看 state 数据决定"下一步去哪"，本身不写 state |

### llm 节点为什么分 chat 和 transform 两种？

因为 LLM 有两类用法，混一起会别扭：

#### `mode: chat` —— 坐下来聊天

```yaml
- id: assistant
  type: llm
  mode: chat
  model: claude
  tools: [search_web, calculator]
  system_prompt: "你是一个耐心的助手。"
```

行为：**LLM 自己决定**什么时候调工具、什么时候说完（ReAct 循环）。典型聊天机器人、Deep Agents、Claude Code 都是这模式。

#### `mode: transform` —— 当成一个纯函数

```yaml
- id: classify
  type: llm
  mode: transform
  model: gpt4
  input:
    text: "{{state.user_post}}"
  output_to: sentiment
  response_format:
    type: string
    enum: [positive, neutral, negative]
```

行为：**一次调用一次返回**，不调工具、不聊天、不保留历史。用来做分类、抽取、改写、翻译这种"结构化转换"。

### 为什么分两种这么重要？

- `chat` 模式底层是 ReAct 循环（一轮 LLM、可能调工具、再一轮 LLM...），复杂、慢、贵
- `transform` 模式底层是一次 API 调用，简单、快、便宜

如果不分开，你想做个"情感分类"这种小活，运行时没办法知道"不用搞 ReAct 循环"，白白浪费 token。

### 节点的通用字段

所有节点都有这些字段：

```yaml
- id: some_step              # 唯一 id
  type: tool                  # 哪种节点
  label: 下载视频              # 给 UI 展示的中文名
  reads: [video_url]          # 从 state 读哪些（静态分析用）
  writes: [video_file]        # 往 state 写哪些
  retry:                      # 失败重试策略（可选）
    max_attempts: 3           # 最多重试几次（含第一次执行，所以是 1 次正式 + 2 次重试）
    backoff: exponential      # 重试间隔：none(立即) / linear(等距) / exponential(指数递增)
  on_error: show_error        # 出错跳去哪个节点
  error_to: last_error        # 错误对象写进哪个 state 字段
```

**重点**：`reads` / `writes` 不是运行时行为，是**声明给静态分析看的**。让平台能画出依赖图、能检查"你说要读 X，但 X 从来没被写过"这种错。

### 对比直觉错误

| 错误理解 | 正确理解 |
|---|---|
| "llm 节点就是调一次 LLM" | 错。chat 模式是一个 ReAct **循环**（里面可能调几十次 LLM + 工具），不是一次 |
| "condition 节点会修改 state" | 错。condition 节点只决定下一个节点是谁，本身不碰 state |
| "所有节点必须声明 reads/writes" | 不强制，但**强烈建议**。不写的话静态分析能力直接归零 |

### 自测

1. 想问用户填一个表单，用哪种节点？
   > `ui_form`。
2. 想让 LLM 判断文本是正面还是负面，用哪种模式？
   > `llm` + `mode: transform`（因为是"纯函数"式转换）。
3. 想做一个能持续对话、自主调工具的聊天助手，用哪种模式？
   > `llm` + `mode: chat`。
4. 想在流程中插一个"看分数走不同路径"的分叉，单靠 condition 节点够吗？
   > 不够。condition 节点只是个"标记"，真正分叉要靠**condition transition**（见下节）。

---

### 并行节点（扇出/扇入）—— 7 种之外再补 2 种

前面的 7 种节点都是**串行**的：一次只有一个在跑。真实场景里经常遇到"3 个子任务能同时做"，串行跑太慢。所以我们再加一对：

| 节点类型 | 作用 | 类比 |
|---|---|---|
| `fan_out` | 把一股流水拆成 N 条并行分支 | 餐厅前台把订单同时派给 3 个厨师 |
| `fan_in`  | 把 N 条并行分支合并回一股流水 | 服务员把 3 个厨师做完的菜放到一个托盘 |

关键：**必须成对出现**。fan_out 和 fan_in 中间的所有节点构成一个"并行段"，进出都是单一入口/单一出口。

#### 关键比喻：餐厅开 N 个窗口

你去快餐店，收银员说"你这单 3 个主食，我让 3 个厨师同时做"（fan_out）。3 分钟后，服务员从 3 个窗口各取一份，码到一个托盘端给你（fan_in）。

对比串行场景：1 个厨师依次做 3 份 → 9 分钟。并行就是"花厨师资源换时间"。

#### 两种模式

**① 静态（static）**：编译期就知道是哪几条分支。

```yaml
- id: dispatch
  type: fan_out
  mode: static
  branches: [research_python, research_rust, research_go]  # 3 条固定分支
  join: merge_findings
```

**② 动态 map**：运行期看数组长度派几条。

```yaml
- id: dispatch
  type: fan_out
  mode: map
  map:
    items: "{{ state.articles }}"   # 传 20 篇文章就开 20 条分支
    each: summarize_one             # 每条分支从这个节点开始跑
    item_key: article               # 子分支中通过 state.article 访问当前元素
    concurrency: 5                  # 最多 5 个同时跑（怕打爆 API）
  join: collect_summaries
```

> 想想 Python：`static` 模式像 `threading.Thread(target=...)` 写死 3 个，`map` 模式像 `multiprocessing.Pool.map(fn, items)`。

#### fan_in：怎么等、怎么合

```yaml
- id: merge_findings
  type: fan_in
  wait: all                         # all / any / n_of / race
  timeout: 300                      # 秒，超时后按 on_partial_failure 处理
  on_partial_failure: keep_partial  # skip / abort / keep_partial
  collect:
    from_state: [findings]          # 从每条分支的 state 里取哪些字段
    to: state.all_findings          # 合并结果写入主 state
    strategy: list                  # list / concat_str / merge_dict / reduce
```

三件事要配好：
- **`wait`**：等多久？`all` = 全等到；`any` = 任一个先到就继续（其余取消）；`n_of` + `n: 2` = 等够 2 个；`race` = 同 any（语义强调谁快谁赢）
- **`on_partial_failure`**：有人失败怎么办？`abort` = 整图失败；`skip` = 丢掉失败分支继续；`keep_partial` = 失败的写 `error_to`，成功的照常合
- **`collect.strategy`**：怎么拼？`list` 就是数组，`concat_str` 是字符串拼接，`merge_dict` 是 dict 合并，`reduce` 是自定义 reducer（指向一个 Python 函数）

#### State 隔离：并行最容易踩的坑

**三个厨师同时写同一块黑板 → 写花**。并行分支有三条硬规矩：

1. 分支**只读主 state，不能直接写主 state**（写会被运行时拒绝）
2. 每条分支有自己的 state 副本；分支内 `writes` 只改自己的
3. 最终只有 `fan_in.collect` 能把分支结果写回主 state —— **唯一合法路径**

`mode: map` 还多一条：子图通过 `state.<item_key>` 访问当前元素（例：`item_key: article` → `state.article`），主 state **不会**冒出一个叫 `article` 的字段，避免命名污染。

#### 不允许的事

- 分支里放 `ui_form` / `human_gate`（人工介入和并行 wait 语义打架，v0.1.1 禁止）
- 分支跨过 `join` 直接跳到外面（必须收敛，否则图的边界失守）

**允许**的事：
- 分支里嵌 subagent（subagent 本身是串行的，没冲突）
- 分支里再嵌 `fan_out` / `fan_in`（递归并行）

#### 完整小例子串一下

```yaml
entry: input_form
state:
  languages:    { type: array }
  all_findings: { type: array }
  final_report: { type: string }

nodes:
  - id: input_form
    type: ui_form
    fields:
      langs: { widget: text, label: 用逗号分隔语言, writes_to: languages }

  - id: dispatch
    type: fan_out
    mode: map
    map:
      items: "{{ state.languages }}"
      each: research_one
      item_key: current_language
      concurrency: 4
    join: merge

  - id: research_one             # map 模式下会被 N 次实例化
    type: llm
    mode: chat
    model: gpt4
    tools: [web_search]
    reads: [current_language]
    writes: [findings]           # 写到分支独立 state

  - id: merge
    type: fan_in
    wait: all
    on_partial_failure: keep_partial
    collect:
      from_state: [findings]
      to: state.all_findings
      strategy: list

  - id: compare
    type: llm
    mode: transform
    model: gpt4
    input: { findings: "{{ state.all_findings }}" }
    output_to: final_report

transitions:
  - { from: input_form, decider: static, to: dispatch }
  - { from: dispatch,   decider: static, to: merge }   # 广播由运行时自动展开
  - { from: merge,      decider: static, to: compare }
  - { from: compare,    decider: static, to: __end__ }
```

运行时逻辑：用户输入 "Python, Rust, Go" → `dispatch` 自动派 3 个 `research_one` 并行跑 → `merge` 等 3 个都完成 → `compare` 拿到 3 份结果产出综合报告。

#### 对比直觉错误

- ❌ "fan_out 就是 for 循环" —— 不是。for 循环是**串行**"第一个跑完再跑第二个"；fan_out 是**同时**起跑
- ❌ "既然能并行，我就让一堆 LLM 节点同时调 API 嘛" —— 并发不加 `concurrency`、不加 `timeout`，第一次跑就能把 API rate limit 打爆
- ❌ "分支里可以改主 state" —— **绝对不行**。只读主 state，结果靠 `fan_in.collect` 回流
- ❌ "fan_in.wait=any 后其他分支还在继续跑" —— 运行时会 cancel 未完成分支，别靠"慢分支最终也会完成"的侥幸

#### 自测

1. 用户上传 20 份 PDF，要并行做 OCR + 摘要，最后合成总报告。DSL 里用哪种 `mode`？
   > `mode: map`，`items: "{{ state.pdfs }}"`，`item_key: pdf`。
2. 三个调研子任务，其中 rust 那条网络抖了 5 分钟一直没回。想让整体报告仍然出，但标记"rust 缺失"。怎么配？
   > `wait: all` + `timeout: 300` + `on_partial_failure: keep_partial`；缺失信息写到 fan_in 的 `error_to`，由下游 LLM 阅读并写进报告的"局限声明"。
3. 为什么不能在分支里放 `human_gate`？
   > fan_in.wait 的语义会变成"等所有分支都等到人审批"，交互复杂度爆炸（N 个人同时要处理，任一掉线整体阻塞）。v0.1.1 禁止，留到 v0.2 配多角色 HITL 一起设计。
4. 分支里能嵌 subagent 吗？
   > 能。subagent 内部串行，对外表现为"一个节点跑完返回"，跟并行段的规则不冲突。
5. `concurrency: 5` 是什么含义？20 条分支会怎么跑？
   > 任意时刻最多 5 条同时执行，其余排队；先完成的空出槽位后后面的才开始。全部完成总共需要约 4 波。

---

## 4. Transition：工位之间的"传送带"

### 先问自己一个问题

上节 7 种节点讲完了。但"节点 A 跑完了怎么到节点 B"是谁决定的？

### 关键比喻：工位之间的传送带 + 控制器

```
 [工位 A]  ─传送带→  [工位 B]
            ↑
       谁控制开关？
```

传送带开关有三种控制方式，对应 DSL 的 **decider 三件套**：

### ① `decider: static` —— 固定直通传送带

```yaml
- { from: download, decider: static, to: extract_audio }
```

A 干完必然进 B。没有条件没有分叉。**90% 的流水线都是这种**。

### ② `decider: condition` —— 岔路分拣机

```yaml
- from: quality_check
  decider: condition
  branches:
    - { when: "state.score >= 0.9", to: publish }
    - { when: "state.score >= 0.6", to: revise }
  otherwise: reject
```

分拣机看包裹标签（state 字段的表达式），决定走哪条支线。`otherwise` 是兜底（全不命中时走）。

### ③ `decider: human` —— 审批闸门

```yaml
- from: draft_review
  decider: human
  branches:
    approve: publish
    reject:  rewrite
    edit:    apply_edits
```

传送带卡在审批台，等人敲按钮。`approve/reject/edit` 是固定三个键位（由 `human_gate` 节点定义的语义）。

### 为什么没有 "LLM 决定下一步"？

很多人第一反应："让 LLM 看一下 state 然后说下一步走哪不行吗？"

**曾经考虑过，砍掉了**。两个原因：

1. **脆弱**：LLM 输出 `"go to step_5"` 结果拼成 `"goto_step5"`，整条链路就崩
2. **重复**：你完全可以用 `llm(transform)` 节点先输出一个枚举字段（`state.route = "revise"`），再用 `condition` transition 分支。这样**中间字段是结构化的、可审计、可手动覆盖**

所以正确模式是：

```yaml
# 先用 transform LLM 产出决策字段
- id: decide_route
  type: llm
  mode: transform
  output_to: route
  response_format: { enum: [publish, revise, reject] }

# 再用 condition transition 路由
transitions:
  - from: decide_route
    decider: condition
    branches:
      - { when: "state.route == 'publish'", to: publish }
      - { when: "state.route == 'revise'",  to: revise }
    otherwise: reject
```

### `__end__`：图结束

```yaml
- { from: final_step, decider: static, to: __end__ }
```

特殊目标 `__end__` 表示"图到此结束"。任何 transition 的 `to` 都可以填 `__end__`。

### 对比直觉错误

| 错误理解 | 正确理解 |
|---|---|
| "transition 能运行代码" | 不能。它就是个路由声明。想跑代码？在节点里跑，然后再 transition |
| "condition 表达式能随便写 Python" | 不能。只能读 state 字段做布尔判断，不能 import、不能调函数 |
| "human transition 可以不接 human_gate 节点直接挂" | 不能。human decider 的"三键"语义来自 human_gate 节点声明 |

### 自测

1. 绝大多数传送带用哪种 decider？
   > `static`。
2. 想根据 state 分三路，用哪种？
   > `condition`，branches 列三条 when。
3. 想让 LLM 智能决定下一步，合法路径怎么走？
   > `llm(transform)` 节点产出路由字段 → `condition` transition 分支。不要追求"LLM 直接决定"。
4. 一条 `condition` transition 的所有 `when` 都不命中会发生什么？
   > 走 `otherwise` 指定的节点。如果 `otherwise` 也没写？运行时报错。

---

## 5. 虚拟文件系统：State 里不能放大文件

### 先问自己一个问题

刚才说 state 是黑板，黑板上写字段。那我下载了一个 500MB 视频要放哪？塞 state 吗？

### 先看塞 state 会炸哪里

1. **Checkpointer 炸**：state 每一步都要存历史快照。500MB × 100 步 = 50GB
2. **序列化炸**：跨进程 / 跨会话传 state 时要 JSON 序列化，大文件卡死
3. **可读性炸**：调试时打印 state，500MB 二进制爆屏
4. **隔离炸**：不同会话的文件混在一块大 state 里，清理困难

### 关键比喻：运单号 vs 包裹本身

快递不会把包裹本身送给每个中转站，它们只传**运单号**。拿着运单号去**仓库**（文件系统后端）领包裹。

Agent DSL 同构：

```
┌──── State (黑板) ────┐       ┌──── 虚拟文件系统（仓库）────┐
│  video: "job-42/a.mp4"│ ─────►│ job-42/                     │
│  audio: "job-42/a.mp3"│       │   ├── a.mp4  (500MB)        │
│                      │       │   └── a.mp3  (30MB)         │
└──────────────────────┘       └──────────────────────────────┘
         只存路径                          真的字节在这
```

- state 里字段声明 `type: file_ref`，值是路径字符串
- 工具/节点要"读"文件时，运行时拿路径去仓库取；要"写"时，运行时把文件落到仓库、路径回填 state
- **对工具代码透明**：工具看到的就是"读 path / 写 path" 的标准接口，底层换不同仓库它不关心

### 在 DSL 里长这样

```yaml
state:
  video_file: { type: file_ref }     # 注意 type
  audio_file: { type: file_ref }

backends:
  filesystem: local_disk             # 选哪种仓库
  # 或 state / store / sandbox / composite

nodes:
  - id: extract_audio
    type: tool
    tool: ffmpeg_extract
    args:
      input:  "{{state.video_file}}"   # 运行时自动"取包裹"给工具
      output: "audio/{{session_id}}.mp3"
    writes: [audio_file]                # 运行时把 output 路径回填 state.audio_file
```

### 5 种仓库（backends.filesystem）

| 后端 | 适用 | 比喻 |
|---|---|---|
| `state` | 小文件、demo、测试 | 小包裹直接装信封里（文件也放进 state） |
| `store` | 一般生产 | 存 OSS/S3/MinIO，state 里只留对象 URL |
| `local_disk` | 单机开发 | 存在本地某个目录下 |
| `sandbox` | 跑不可信代码 | 存沙箱容器内部（Modal/Daytona/Runloop） |
| `composite` | 混合策略 | 按路径前缀路由（小文件走 state、大文件走 store） |

**关键性质**：**DSL 不变，换 backend 换一行**。

```yaml
# 开发
backends:
  filesystem: local_disk
  
# 生产
backends:
  filesystem: store

# 不信任的用户代码
backends:
  filesystem:
    kind: sandbox
    provider: daytona
```

工具代码、节点定义、state schema 都不用改。这就是"虚拟"的含义——抽象掉后端差异。

### 对比直觉错误

| 错误理解 | 正确理解 |
|---|---|
| "file_ref 存的是文件内容" | 错。只存路径（运单号），内容在 backend |
| "换 backend 要改工具代码" | 错。工具看到的永远是"读路径写路径"的统一接口 |
| "只能整个 agent 用一种 backend" | 错。`composite` 可以按路径前缀路由到不同 backend |

### 自测

1. 为什么文件不应该塞 state？
   > checkpointer 快照炸、序列化炸、可读性炸、隔离炸。
2. `file_ref` 字段存的是什么？
   > 路径字符串（运单号），不是字节。
3. 开发阶段想肉眼看生成的文件用哪个 backend？
   > `local_disk`，文件真的落磁盘，能直接打开看。
4. 要跑不受信任的代码且怕它读 `/etc/passwd`，用哪个 backend？
   > `sandbox`，文件隔离在容器内。
5. 换 backend 要改工具代码吗？
   > 不用。工具接口统一，只改 DSL 的 `backends.filesystem`。

---

## 6. 把 5 个概念串起来

现在回看一个极简 agent，你应该能一眼看懂每一行在干啥：

```yaml
apiVersion: agent.dsl/v0.1
name: video-subtitle-translator

# ── 虚拟文件系统：文件存本地磁盘 ─────────────────────
backends:
  filesystem: local_disk
  checkpointer: sqlite

# ── State：黑板上的字段 ──────────────────────────────
state:
  video_url:           { type: string }
  video_file:          { type: file_ref }           # 只存路径
  original_subtitles:  { type: string }
  translated:          { type: string }
  route:               { type: string, default: "" }
  last_error:          { type: object }

error_defaults:
  on_error: show_error
  error_to: last_error

# ── Nodes：工位 ──────────────────────────────────────
entry: ask_url
nodes:
  - id: ask_url                           # ui_form 工位：问用户
    type: ui_form
    writes: [video_url]
    fields:
      url: { widget: text, writes_to: video_url }

  - id: download                           # tool 工位：下载
    type: tool
    tool: http_download
    reads: [video_url]
    writes: [video_file]

  - id: extract                            # tool 工位：抽字幕
    type: tool
    tool: whisper_extract
    reads: [video_file]
    writes: [original_subtitles]

  - id: decide_quality                     # llm transform 工位：判决策
    type: llm
    mode: transform
    model: gpt4
    input: { text: "{{state.original_subtitles}}" }
    output_to: route
    response_format: { enum: [translate, skip] }

  - id: translate                          # llm transform 工位：翻译
    type: llm
    mode: transform
    model: gpt4
    input: { text: "{{state.original_subtitles}}" }
    output_to: translated

  - id: show_result                        # ui_form 工位：展示
    type: ui_form
    reads: [translated]
    fields:
      out: { widget: label, label: "{{state.translated}}" }

  - id: show_error                         # 出错的兜底展示
    type: ui_form
    reads: [last_error]
    fields:
      err: { widget: label, label: "出错：{{state.last_error.message}}" }

# ── Transitions：传送带 ──────────────────────────────
transitions:
  - { from: ask_url,        decider: static,    to: download }
  - { from: download,       decider: static,    to: extract }
  - { from: extract,        decider: static,    to: decide_quality }
  - from: decide_quality                         # 岔路分拣机
    decider: condition
    branches:
      - { when: "state.route == 'translate'", to: translate }
    otherwise: show_result
  - { from: translate,      decider: static,    to: show_result }
  - { from: show_result,    decider: static,    to: __end__ }
```

对应到 5 个概念：

| 概念 | 这个例子里的体现 |
|---|---|
| **Agent DSL** | 整份 YAML 就是 DSL，谁都能读，可翻译成任何 agent 框架 |
| **State** | `state` 块声明黑板字段；`video_file` 是 file_ref，大文件不塞 state |
| **Node** | 7 个节点覆盖 4 种类型：ui_form（问/展示）/ tool（下载 + 抽字幕）/ llm(transform)（判/翻） |
| **Transition** | 大部分 static 传送带；`decide_quality → translate/show_result` 是 condition 分拣机 |
| **虚拟文件系统** | `backends.filesystem: local_disk` 让 video_file 真正落本地磁盘；state 里只存路径 |

### 最后的自测：你已经理解了吗？

读完上例如果你能回答下面 5 题，说明 5 个概念已经嵌进脑子了：

1. `video_file` 字段为什么是 `file_ref` 而不是 `string`？
   > 因为视频是大二进制，走虚拟文件系统；state 里只存路径。
2. `decide_quality` 节点会改 state 吗？
   > 会，它写 `state.route`（llm transform 节点是纯转换，output_to 就是写入点）。
3. 如果 `decide_quality` 输出的 route 既不是 `translate` 也不是其他合法值，流程会去哪？
   > 走 `otherwise: show_result`。
4. `show_error` 节点什么时候会被执行？
   > 当任何节点抛错且没有节点级 `on_error` 覆盖时，走 `error_defaults.on_error: show_error`。
5. 想把这份 agent 从"本地开发"切到"生产 + 存 OSS"，要改几处？
   > 一处：`backends.filesystem: store`。其他都不动。

---

## 7. Components 九件套：工位的"共享资源"

> 前 5 个概念讲的是"流程骨架"（怎么跑），第 6 节把它们串起来。现在讲"资源层"（跑起来需要哪些东西），也就是 **Components**。

### 先问自己一个问题

你写 3 个 LLM 节点都要用 Claude。每个节点都重复写 provider / model_name / api_key_env / 温度吗？

如果某天要从 Claude 切到 GPT，得改 3 处、漏一处就不一致——这明显是坏设计。

还有：一个 prompt 可能 500 字 Markdown；一个 tool 可能是 200 行 Python。这些东西塞 YAML 节点的字符串里合适吗？

### 关键比喻：工厂的"共享资源区"

如果 Node 是工位，**Components 就是工厂的"共享资源区"**——工具间、物料仓库、技术手册、档案室、外包合同……工位用到的所有"非流程性"东西都在这。

```
┌─ 流程区 (nodes) ───────────┐    ┌─ 资源区 (components) ──────────┐
│ 工位 A（下载）──────────────►│   models.gpt4                    │
│ 工位 B（LLM 思考）──────────►│   prompts.system                 │
│ 工位 C（查资料）────────────►│   skills.markdown_polish         │
│ 工位 D（调工具）────────────►│   tools.http_download            │
│ 工位 E（外包任务）──────────►│   knowledge_bases.brand_voice    │
└────────────────────────────┘    │   subagents.researcher        │
                                  └────────────────────────────────┘
```

工位通过 **key** 引用资源：`model: gpt4` 就是"用资源区里叫 gpt4 的那个模型"。

### 为什么要有 Components

三个好处：

1. **去重**：同一个 model / prompt / tool 被多个节点复用，写一次引用 N 次
2. **外部化**：prompt 可以放 `prompts/system.md`，tool 代码可以放 `tools/fetch.py`，各归其位、各司其职
3. **可替换**：换模型改一处；切换 LLM 提供商只动 `components.models`，节点完全不知情

### 九件套按"扮演角色"分三大类

| 类别 | 成员 | 比喻 |
|---|---|---|
| ① **大脑怎么想** | `models` + `prompts` + `skills` | 大脑型号 + 说明书 + 技能手册 |
| ② **大脑可调的能力** | `tools` + `mcp_servers` + `knowledge_bases` + `memory` + `subagents` | 工具 / 外包供应商 / 图书馆 / 笔记本 / 下属部门 |
| ③ **横切增强** | `middleware` | 工头、质检员 |

### 类别 ①：大脑的输入（想）

#### 1. `models` —— 大脑型号

```yaml
components:
  models:
    gpt4:
      provider: openai
      model: gpt-4o
      temperature: 0.3
      api_key_env: OPENAI_API_KEY
    claude:
      provider: anthropic
      model: claude-3-5-sonnet
      api_key_env: ANTHROPIC_API_KEY
```

一份 agent 可以定义多个模型。不同节点用不同模型是常态（简单分类用便宜模型、复杂对话用旗舰模型）。

#### 2. `prompts` —— 说明书

```yaml
components:
  prompts:
    system: "你是一个耐心的助手。"              # 内联短文本
    planner:
      file: "prompts/planner.md"              # 外部 .md 文件（推荐长文本用）
```

**为什么要外部化**：300 字以上的 prompt 塞 YAML 里就失去 Markdown 高亮、独立 review、git diff、frontmatter 声明变量等能力。外部化之后每个 prompt 一个 `.md` 文件，享受完整编辑器支持。

#### 3. `skills` —— 技能手册

```yaml
components:
  skills:
    markdown_polish:
      path: "skills/markdown-polish"          # 目录内必须有 SKILL.md
```

Skill 是**一本打包好的"方法论 + 配套小工具"**。比如 `markdown-polish` 技能目录含：
- `SKILL.md`：规则（标题层级 / 列表风格 / 代码块）
- 可能的 `helpers.py`：辅助函数

节点引用 skill → 运行时把 SKILL.md 作为上下文注入给 LLM，让它按这套方法论工作。这是 agentskills.io 标准格式。

**Skill vs Prompt 区别**：prompt 通常是一段文字，skill 是**一个目录包**（可以带代码、示例、配套工具）。

### 类别 ②：大脑可调的能力（做 / 查 / 记 / 外包）

#### 4. `tools` —— 可直接调用的工具

四种 `kind`：

```yaml
components:
  tools:
    # ① 原生函数
    trim_video:
      kind: native
      ref: "python://tools.video:trim"        # 指向 tools/video.py 的 trim 函数

    # ② MCP 协议工具
    read_file:
      kind: mcp
      server: local_fs                        # 引用下面的 mcp_servers.local_fs
      name: read_file

    # ③ HTTP API
    call_seedance:
      kind: http
      method: POST
      url: "https://api.bytedance.com/seedance/generate"
      auth: { kind: bearer, token_env: BYTEDANCE_API_KEY }

    # ④ Shell 命令
    ffmpeg_extract:
      kind: shell
      cmd: "ffmpeg -i {{state.video_file}} {{state.audio_file}}"
```

工具 = 大脑的"手"。`tool` 节点直接调用；chat 模式 LLM 节点可以**自主挑工具调**（"给你这些工具，你看着办"）。

#### 5. `mcp_servers` —— MCP 协议的工具供应商

```yaml
components:
  mcp_servers:
    local_fs:
      transport: stdio
      command: "npx"
      args: ["@modelcontextprotocol/server-filesystem", "/workspace"]
```

**MCP（Model Context Protocol）是一个协议**。一个 server 能一次性提供多个工具。你配一次 server，就能通过 `tools.*.kind = mcp` 引用里面所有工具。

**类比**：`tools` 是自己厨房的刀；`mcp_servers` 是"某个外包供应商"，它一次带来整套厨具。

#### 6. `knowledge_bases` —— 档案室

```yaml
components:
  knowledge_bases:
    brand_voice:
      kind: file_store
      root: "knowledge/tone"                  # 目录内的 .md 首次启动时索引
      indexer: markdown_chunks
      top_k: 3
```

RAG 用的长期知识。节点（或 LLM 自主）可以"查档案"——给一个问题，KB 返回最相关的 N 段内容。

**KB vs Memory 的区别**：
- **KB = 预置静态语料**（品牌文档、产品说明、历史论文）——**跟着 agent 包分发**
- **Memory = 运行时积累的动态记忆**（用户聊过的话、作过的决定）——**跟着会话积累**

#### 7. `memory` —— 笔记本

```yaml
components:
  memory:
    long_term:
      path: "{{config.data_dir}}/memory/long-term"
      kind: file_store
```

长期记忆：agent 跨会话记住东西。**路径在运行时解析**（`{{config.data_dir}}` 由平台注入），因为记忆是**运行时数据**，不属于 agent 包本身（回顾第 1 节的硬约定："memory 不在包内"）。

#### 8. `subagents` —— 下属部门

```yaml
components:
  subagents:
    researcher:
      source: "subagents/researcher"          # 相对 agent.yaml 的另一个 agent 包路径
```

一个 subagent **本身是一个完整 agent 包**——有自己的 agent.yaml、prompts、tools、甚至自己的 subagents。父 agent 通过 `sub_agent` 节点调用它。

这构成了**递归结构**：agent → subagent → subagent → ...，每一层都是标准 agent 包。做多智能体系统（研究员 + 写手 + 审校）时，每个角色都是一个独立子包。

### 类别 ③：横切增强

#### 9. `middleware` —— 拦截器

```yaml
components:
  middleware:
    token_quota:
      hook: wrap_model_call                   # 在每次 LLM 调用外包一层
      ref: "python://middleware.quota:TokenQuota"
      config: { limit: 100000 }
    diff_guard:
      hook: wrap_tool_execution               # 在特定工具执行外包一层
      target_tools: [edit_file, write_file]
      ref: "python://middleware.guard:DiffGuard"
      config: { max_lines: 50 }
```

Middleware 是**对 chat 模式 LLM 节点内部的 LLM 调用 / 工具执行做"横切包裹"**——类似 Django / FastAPI middleware 的角色。

**五个 hook 位点**：

| hook | 在哪拦截 | 典型用途 |
|---|---|---|
| `wrap_model_call` | 每次 LLM 调用前后 | token 配额、消息压缩、成本统计 |
| `wrap_tool_execution` | 每次工具调用前后 | 权限检查、diff 校验、审计日志 |
| `before_agent` | 节点启动前 | 初始化会话上下文 |
| `after_agent` | 节点结束后 | 汇总 metrics、清理资源 |
| `state_extension` | 扩展 state schema | 给节点注入额外字段（如 TodoList） |

**为什么不把 middleware 行为拆成独立节点？** 因为它们是**循环内的横切关注点**（ReAct 每一轮都可能触发），不是 happy path 上的线性步骤。拆节点会让流程图被"每轮都跑一次"的噪音污染。

### 节点如何引用组件？

全部通过 **key** 引用：

```yaml
components:
  models:      { gpt4: {...} }
  prompts:     { system: {...} }
  tools:       { search: {...}, fetch: {...} }
  skills:      { markdown_polish: {...} }
  middleware:  { token_quota: {...} }

nodes:
  - id: think
    type: llm
    model: gpt4                       # ← 引用 components.models.gpt4
    mode: chat
    system_prompt: { ref: system }    # ← 引用 components.prompts.system
    tools: [search, fetch]            # ← 引用 components.tools.search / fetch
    skills: [markdown_polish]         # ← 引用 components.skills.markdown_polish
    middleware: [token_quota]         # ← 引用 components.middleware.token_quota
```

**关键设计**：组件定义与节点流程**完全解耦**。想换模型改 `components.models.gpt4` 一处；想给所有 LLM 加 token 限制，定义一个 middleware、节点按需挂上就行。

### 对比直觉错误

| 错误理解 | 正确理解 |
|---|---|
| "tool 和 skill 是一回事" | 不一样。**tool** 是单个函数/API/命令；**skill** 是一本方法论 + 配套辅助代码（目录包） |
| "memory 就是 state" | 不一样。**state** 是本次会话的"黑板"；**memory** 是跨会话持久记忆，独立存储 |
| "knowledge_bases 就是 memory" | 不一样。**KB** 是预置静态语料（随包发布）；**memory** 是动态积累（运行时写入） |
| "subagent 是内联在父 YAML 里的节点" | 不一样。subagent 是**另一个完整 agent 包**（自己的目录 + 自己的 agent.yaml），父 agent 通过 `sub_agent` 节点调用 |
| "middleware 是一个节点" | 不是。middleware 是"**包裹 LLM 节点内部行为**"的切面，**不进节点列表**，只在 LLM 节点的 `middleware:` 列表里被挂载 |
| "一份 agent 只能用一个模型" | 不是。`components.models` 可以定义多个，不同节点按需选 |

### 再看一眼九件套

用一句话串起来：

> 一个 agent 用 **models**（选大脑）+ **prompts/skills**（教大脑怎么想）驱动思考，通过 **tools/mcp_servers**（动手）+ **knowledge_bases**（查资料）+ **memory**（记事本）+ **subagents**（外包）扩展能力，最后用 **middleware**（切面）做横切增强。

### 自测

1. 同一个 prompt 要被 3 个 LLM 节点复用，怎么做？
   > 在 `components.prompts` 里定义一次，节点用 `system_prompt: { ref: <key> }` 引用。

2. 一个工具代码 200 行 Python，放哪？
   > 放 agent 包的 `tools/xxx.py`；DSL 里写 `tools.<name> = { kind: native, ref: "python://tools.xxx:fn" }`。

3. `knowledge_bases` 和 `memory` 怎么区分？
   > KB = 预置语料（随包发布，静态，git commit 进去）；memory = 运行时积累（跨会话，动态，在 `{{config.data_dir}}` 下）。

4. subagent 和普通节点最大的区别？
   > subagent 是**另一个完整 agent 包**（有自己的目录 + agent.yaml），被 `sub_agent` 节点调用；普通节点只是当前 agent 里的一个工位。

5. 想限制 LLM 节点每次最多烧 10k token 怎么做？
   > 定义一个 `middleware` 用 `wrap_model_call` hook，在节点的 `middleware:` 列表里挂上。**不用动节点流程**。

6. `tools` 和 `mcp_servers` 的关系？
   > mcp_servers 是"工具的供应商"（一个 server 提供多个工具）；单个工具仍通过 `tools.xxx.kind = mcp` 引用到具体的 server + name。

---

## 8. 插值与命名空间：DSL 里的"动态窗口"

### 先问自己一个问题

DSL 是声明式的静态 YAML，但很多地方需要"动态填充"：
- tool 的 URL 要拼用户输入的视频 ID
- prompt 里要插入 state 字段
- HTTP 请求的 API key 要从环境变量读

这些"占位符"怎么写？怎么和普通字符串区分？一个 agent 既要读业务数据（state）、又要读配置（env）、又要读凭据（secrets）、又要读平台常量（config），怎么分得清？

### 关键比喻：给 YAML 开几个"动态窗口"

Moustache / Jinja 风格的 `{{ ... }}` 是一个"动态窗口"——窗口里的内容**在运行时被替换**，窗口外是普通字面量。

```yaml
url: "https://api.example.com/videos/{{state.video_id}}/info"
#                                    └──────────┬──────────┘
#                             动态窗口，运行时被 state.video_id 替换
```

但**不同类型的内容来自不同地方**，要让人一眼看懂"这个窗口从哪取值"。DSL 分成 4 个命名空间：

### 四个命名空间

| 命名空间 | 存什么 | 可写？ | 敏感？ | 谁来注入 |
|---|---|---|---|---|
| `state.*` | 业务数据（本次会话的黑板字段） | ✅ 可读可写 | ❌ | 节点执行时累加 |
| `env.*` | 进程环境变量（非敏感配置） | ❌ 只读 | ❌ | 系统环境 / 启动参数 |
| `secrets.*` | 凭据（API key / token / password） | ❌ 只读，**自动脱敏** | ✅ | 密钥管理系统（Vault / DB 加密列） |
| `config.*` | 启动时注入的不可变配置 | ❌ 只读 | ❌ | 平台启动时填 |

### 每个命名空间举例

```yaml
# state.* — 业务数据
url: "https://api.example.com/videos/{{state.video_id}}"

# env.* — 非敏感配置（region / URL 前缀 / feature flag）
endpoint: "{{env.API_BASE_URL}}/v1/search"

# secrets.* — 凭据（推荐走结构化 auth，不要手拼 header）
# 见 §6 tools.kind=http 的 auth 字段

# config.* — 平台启动时注入的常量
memory:
  notes: { path: "{{config.data_dir}}/memory/notes" }
```

### 为什么 env 和 secrets 必须分开？

都是"读环境变量"，为什么要两个命名空间？

**答：一个灵活不脱敏，一个强约束自动脱敏。**

- `{{env.X}}` 是通用插值，**日志/trace 里会原样打印**。适合 region、URL 前缀、feature flag 这类**看见了也无所谓**的值
- `secrets.*` 是强约束入口，运行时**自动脱敏 log/trace**、可做凭据轮换、静态分析阶段强制"每个 HTTP 工具都声明了 auth（哪怕是 `kind: none`）"

**更强的约束**：HTTP 工具和 MCP HTTP server 不允许在 `headers` 里手拼 `Authorization`。必须走结构化 `auth` 字段：

```yaml
# ✗ 反例：静态检查拦截
tools:
  bad_tool:
    kind: http
    headers:
      Authorization: "Bearer {{env.API_KEY}}"   # ← 不行

# ✓ 正例：结构化 auth，运行时自动脱敏
tools:
  good_tool:
    kind: http
    auth:
      kind: bearer
      token_env: API_KEY
```

这种强约束保证凭据不会"不小心"出现在 trace / 日志里。

### 对比直觉错误

| 错误理解 | 正确理解 |
|---|---|
| "`{{env.X}}` 和 `{{secrets.X}}` 可以混用" | 不可以。secrets 强脱敏，env 不脱敏。**凭据一律走 secrets 或结构化 auth** |
| "插值可以写 `state.a + state.b`" | 不行。只支持"字段访问"（`state.a.b.c`），不支持算术、函数调用、比较 |
| "只有 state 能被节点写入" | 对，**写只能写 state**；其他三个命名空间运行时全都只读 |

### 自测

1. API key 应该用哪个命名空间？
   > 走结构化 `auth.token_env`（自动脱敏）；不要用 `{{env.X}}` 拼 header。

2. 存 `data_dir` 路径用哪个命名空间？
   > `{{config.data_dir}}`，config 是平台启动时注入的常量。

3. state 和 env 能互相写吗？
   > 不能。state 运行时可写，env 进程级只读。

4. 为什么 secrets 和 env 不合并成一个？
   > 一个要自动脱敏、一个不要。放一起就没法在运行时区分策略。

---

## 9. 错误处理三件套：节点炸了怎么办

### 先问自己一个问题

流水线第 3 步调 OpenAI，超时了。你希望：
- 整条链路崩溃？
- 原地重试几次？
- 跳到"错误展示"节点告诉用户？
- 把错误信息记到某个字段让下游节点看？

理想情况是**你来决定**，不是运行时硬编码某种策略。

### 关键比喻：工厂的三道保险丝

**保险丝 ①：节点级 `retry`（原地重试）**

```yaml
- id: call_llm
  type: llm
  retry:
    max_attempts: 3
    backoff: exponential
```

失败先原地重试。网络抖动、临时限流这种，重试通常就好了。

**保险丝 ②：节点级 `on_error`（跳转到兜底节点）**

```yaml
- id: call_llm
  type: llm
  retry:
    max_attempts: 3
  on_error: show_error        # 重试耗尽后跳到 show_error 节点
  error_to: last_error        # 错误对象写到 state.last_error
```

重试还不行？跳到兜底节点（通常是个 `ui_form` 展示错误给用户）。

**保险丝 ③：顶层 `error_defaults`（全局兜底）**

```yaml
error_defaults:
  on_error: show_error
  error_to: last_error

nodes:
  - id: call_llm
    type: llm
    retry: { max_attempts: 3 }
    # 不写 on_error / error_to，自动用 error_defaults

  - id: critical_step
    type: tool
    on_error: retry_manually    # 覆盖默认
```

三道保险丝层层兜底：**原地重试 → 节点级跳转 → 全局默认**。

### 错误对象长什么样

`error_to` 指向的 state 字段必须是 `type: object`，运行时自动填入**结构化错误对象**：

```yaml
state:
  last_error:
    type: object
    schema: { $ref: "#/$defs/ErrorObject" }
```

**ErrorObject 结构**：

```jsonc
{
  "type":     "network|validation|tool_error|timeout|llm_error",
  "message":  "Connection refused: ...",
  "node_id":  "call_llm",
  "attempts": 3,
  "original": { /* 原始异常，可选 */ }
}
```

兜底节点可以直接读这个对象来展示：

```yaml
- id: show_error
  type: ui_form
  reads: [last_error]
  fields:
    err:
      widget: label
      label: "出错：{{state.last_error.message}}（节点 {{state.last_error.node_id}}，重试 {{state.last_error.attempts}} 次）"
```

### 为什么不用 `decider: error` 分支？

曾经考虑过把错误当成一种 transition 分支：

```yaml
# ✗ 驳回的方案
- from: call_llm
  decider: error
  branches:
    timeout:   retry_manually
    llm_error: show_error
```

**驳回原因**：错误处理是**横切关注点**（所有节点都可能出错），不是正常流程的一部分。做成 transition 会让每个节点都声明 error 分支，噪音爆炸。

现在的 `on_error` 是**节点的一个属性**（"出事了去哪"），transitions 保持干净。

### 对比直觉错误

| 错误理解 | 正确理解 |
|---|---|
| "有了 on_error 就不需要 retry" | 不对。**两者互补**：retry 处理临时抖动、on_error 处理彻底失败 |
| "`error_to` 可以是 type: string" | 不对。必须是 `type: object`，因为错误是结构化的 |
| "顶层 defaults 和节点级 on_error 冲突时谁赢" | 节点级赢。节点 = 局部覆盖；顶层 = 全局默认 |
| "没配 on_error 就自动静默失败" | 不对。没配就**整图终止**（加上顶层 error_defaults 才有兜底） |

### 自测

1. 网络偶发超时，第一反应配哪个？
   > `retry`（原地重试），别急着跳 on_error。

2. 所有节点都想走同一个兜底，每个都写一遍 on_error？
   > 不需要。写一次顶层 `error_defaults`，节点按需覆盖。

3. 兜底节点想显示"是哪个节点出的错"怎么办？
   > 读 `state.<error_field>.node_id`。

4. 为什么错误不设计成 transition 分支？
   > 错误是横切的，所有节点都可能出错。做分支会污染 transitions 结构。

---

## 10. Checkpointer：给 state 开存档

### 先问自己一个问题

一条 agent 链路跑到第 7 步，进程崩了 / 用户重启了 / 服务器断电了。前面 6 步累积的 state（下载的文件、LLM 生成的草稿）**全丢吗**？

### 关键比喻：游戏存档

玩 RPG 游戏，每走一段流程自动存档。挂了从存档点读回来继续，不用从头打。

**Checkpointer = state 的存档机制**。每个节点执行完，state 自动写入持久化存储。重启时从存档点读回来继续。

### DSL 里的 Checkpointer

```yaml
backends:
  checkpointer: postgres        # 选哪种存档后端
```

**四种后端**：

| 后端 | 比喻 | 适用场景 |
|---|---|---|
| `none` | 不存档 | 纯临时调用，挂了不找回 |
| `memory`（默认） | 内存存档 | 开发调试，重启清空 |
| `sqlite` | 本地硬盘存档 | 单机部署 / 轻量生产 |
| `postgres` | 中心化数据库存档 | 多进程共享、正经生产 |

路飞平台生产环境一律用 `postgres`（`langgraph-checkpoint-postgres` 已在依赖里）。

### thread_id：存档位的"槽位"

一个 checkpointer 同时管很多会话（不同用户、不同对话）。每个会话用唯一的 **thread_id** 区分：

```
┌─ Checkpointer (postgres) ────────────────────┐
│ thread_id=sess-001 → 历史 [步骤 1,2,3]        │  ← 用户 A 的会话
│ thread_id=sess-042 → 历史 [步骤 1,2]          │  ← 用户 B 的会话
│ thread_id=sess-099 → 历史 [步骤 1..7]         │  ← 用户 C 的会话
└───────────────────────────────────────────────┘
```

平台层（见 `platform-architecture-v0.1.md`）把 `session.id` 直接当 `thread_id` 用。每条消息进来时运行时：
1. 用 thread_id 查 checkpointer → 读回最新 state
2. 接着跑（从 interrupt 点或新 input 继续）
3. 每个节点完成自动 checkpoint 存回去

### 完整历史 vs 最新快照

checkpointer **不只存最新 state**，存的是**完整历史**：

```
thread_id = sess-001:
  step 1: {user_input: "下载视频"}
  step 2: {user_input: "...", video_url: "https://..."}
  step 3: {user_input: "...", video_url: "...", video_file: "/tmp/a.mp4"}
  ...
```

好处：**可回溯、可分叉、可断点续跑**。用户到第 5 步说"重来"，可以回滚到第 2 步 checkpoint 再走一次；同一状态可以分叉出两条不同路径做对比（A/B 实验）。

### 对比直觉错误

| 错误理解 | 正确理解 |
|---|---|
| "checkpointer 只存一份最新 state" | 错。**存完整历史**，可以回溯任一步 |
| "checkpointer 默认是 postgres" | 错。**默认是 memory**（进程级，重启清空）。生产要显式配 postgres |
| "每个节点执行要手动存档" | 错。运行时**自动 checkpoint**，节点一完成就存 |
| "thread_id 是 agent id" | 错。thread_id 是**会话级** id。一个 agent 跑成百上千个 thread（每个 session 一个） |

### 自测

1. 单机 demo 想要持久化但不想装 postgres 用哪种？
   > `sqlite`，文件落本地。

2. 用户发消息，运行时怎么知道他之前跑到哪一步？
   > 用 session.id 当 thread_id，checkpointer 里查历史、拿最新状态。

3. 一个 agent 同时被 100 个用户用，怎么互不串台？
   > 每个会话独立 thread_id，checkpointer 按槽位隔离。

4. checkpointer 的"完整历史"有什么用？
   > 回溯（回到某步重来）、分叉（同状态走两条路径）、断点续跑。

---

## 11. Interrupt / Resume：图怎么"暂停等人操作"

### 先问自己一个问题

agent 跑到 `ui_form` 节点——要等用户填表。
或者跑到 `human_gate` 节点——要等审批。

这时候**整个进程卡死在这儿等吗**？显然不行：
- 用户可能 30 分钟才填完，进程卡 30 分钟浪费资源
- 用户可能换设备接着填，原来的进程早没了
- 平台同时服务 100 个用户，不可能每人独占一个进程

### 关键比喻：电影的暂停键

看电影按暂停，电影**不会从头放**——下次点播放就从暂停点继续。

Agent 的 `ui_form` 和 `human_gate` 节点就是**暂停键**：图跑到这里，运行时**吐出一个 interrupt 事件**、保存当前 state 到 checkpointer、**释放进程**。等用户操作后，平台拿同一个 thread_id **resume** 回来继续跑。

### 运行时的两个动作

**Interrupt（暂停）**：

```
图执行到 ui_form 节点
    ↓
运行时检测到"要等人"
    ↓
发事件给前端：{ type: "interrupt", reason: "ui_form", fields: [...] }
    ↓
state 写进 checkpointer（thread_id = session_id）
    ↓
释放进程，图不再跑
```

**Resume（继续）**：

```
前端收到用户填表结果，POST /sessions/{id}/resume body={url: "..."}
    ↓
后端读出 thread_id 对应的 state
    ↓
把用户 payload 写入 state（按 fields.writes_to 映射）
    ↓
graph.astream(Command(resume=payload), thread_id=session_id)
    ↓
图从 interrupt 点继续跑，到下一个 interrupt 或 __end__
```

### 在 DSL 里看起来是"普通节点"

开发者写 DSL 时**不用手动管 interrupt**——只要用了 `ui_form` 或 `human_gate`，运行时自动处理暂停/恢复：

```yaml
nodes:
  - id: ask_name
    type: ui_form                     # 运行时自动 interrupt
    fields:
      name: { widget: text, writes_to: user_name }

  - id: review
    type: human_gate                  # 运行时自动 interrupt
    allowed_decisions: [approve, reject, edit]
    decision_to: review_result
```

**DSL 是声明式的**——你说"这一步要等人"，运行时自动做 interrupt/resume 的脏活。

### 平台事件协议（前端视角）

前端订阅 SSE / WebSocket，收到统一事件流。interrupt 来时按 reason 切渲染：

```typescript
// 前端伪代码
onEvent(event) {
  if (event.type === "interrupt") {
    if (event.reason === "ui_form")    renderForm(event.fields)
    if (event.reason === "human_gate") renderApprovalButtons(event)
  }
  if (event.type === "llm_chunk")      appendTokenToBubble(event.chunk)
  if (event.type === "tool_call")      showToolCard(event.tool)
  if (event.type === "graph_end")      showFinalResult(event.final_state)
}
```

用户操作 → POST `/sessions/{id}/resume` → 后端把 payload 注入 state、图继续。前端开始收到后续事件。

### 为什么这个机制是核心

没有 interrupt/resume，`ui_form` / `human_gate` 都不成立、HITL 流程做不了。
有了它，这两种节点在 DSL 里**和普通 `tool` 节点一样清爽**——"等人"这个复杂的生命周期被完全隐藏在运行时。

### Interrupt 不是抛异常

这是最常见的误解。从 DSL/运行时视角看：
- **异常** = 流程**不应该**到这一步但到了（出错 → 走 on_error）
- **Interrupt** = 流程**预期**会到这一步，就是来等人的（保存快照 + 退出 + 等 resume）

两者调用的代码路径完全不同，事件协议也不同（interrupt 有 reason+fields；error 有 ErrorObject）。

### 对比直觉错误

| 错误理解 | 正确理解 |
|---|---|
| "ui_form 节点要手写 interrupt 代码" | 不用。运行时自动处理，DSL 声明节点类型就行 |
| "用户 30 分钟才回来，进程一直活着" | 不用。interrupt 时释放进程，resume 时另一个进程接手 |
| "resume 只能发给原来那个进程" | 不用。thread_id 是"槽位"，任意 worker 都能 resume |
| "interrupt 是抛异常" | 不是。interrupt 是**正常控制流**（保存快照 + 退出）；异常走 on_error |
| "同一个会话只能 interrupt 一次" | 不对。一个图可以被多次 interrupt（每个 HITL 节点一次） |

### 自测

1. `ui_form` 节点要我手动实现"等人"逻辑吗？
   > 不用。运行时自动 interrupt/resume，DSL 只声明 fields。

2. 用户填完表单按提交，前端调什么？
   > `POST /sessions/{id}/resume` 带 payload。

3. 用户填表时原进程挂了还能继续吗？
   > 能。state 已落 checkpointer（§10），任何 worker 拿 thread_id 都能 resume。

4. interrupt 跟 checkpointer 什么关系？
   > interrupt = "触发一次 checkpoint + 释放进程"；resume = "从 checkpoint 读回来 + 注入 payload + 继续"。两者配合。

5. interrupt 和 error 的区别？
   > interrupt 是预期的控制流（等人）；error 是异常（出错）。事件协议不同、处理路径不同。

---

## 把 11 个概念串起来的地图

到此所有核心概念齐了。一张图组织起来：

```
                   ┌─── Agent DSL（顶层语言）────┐
                   │                             │
     ┌─── 结构 ───┤                             ├─── 资源 ───┐
     │             │                             │             │
     │  State      │                             │ Components  │
     │   (黑板)    │                             │  九件套      │
     │             │                             │             │
     │  Nodes      │                             │ models /    │
     │   (工位     │                             │ prompts /   │
     │   +扇出扇入)│                             │ tools /     │
     │  Transitions│                             │ skills /    │
     │   (传送带)  │                             │ memory /    │
     │             │                             │ KB /        │
     │  虚拟文件系统│                             │ mcp_servers/│
     │   (仓库)    │                             │ subagents / │
     │             │                             │ middleware  │
     └─────────────┘                             └─────────────┘
                              │
                ┌── 运行时机制（跑起来才看得到）──┐
                │                                 │
                │  插值 + 命名空间                 │  — 字符串里的"动态窗口"
                │  错误处理三件套                  │  — 失败的三道保险丝
                │  Checkpointer                   │  — state 的游戏存档
                │  Interrupt / Resume             │  — HITL 的暂停 / 继续
                │                                 │
                └─────────────────────────────────┘
```

**一句话串起来**：

> **Agent DSL** 描述一个 agent；结构由 **State（黑板）+ Nodes（工位，含并行扇出/扇入）+ Transitions（传送带）+ 虚拟文件系统（仓库）** 构成；可复用资源放在 **Components 九件套** 里；运行起来由 **插值**（动态字符串）、**错误处理**（失败兜底）、**Checkpointer**（状态持久化）、**Interrupt/Resume**（HITL 暂停）四套机制共同支撑。

再回头翻 `agent-dsl-v0.1.md`，你应该能一眼看懂任何章节——所有术语都是从上面这张地图长出来的。
