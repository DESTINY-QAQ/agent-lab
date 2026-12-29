# Agent Lab · 可核对原文的笔记自测助手

把本地 Markdown 和 TXT 笔记变成自测题。按主题检索或指定文件，提交后可对照原文行号检查反馈。网页支持刷新恢复草稿，服务重启后题目仍可提交。适合一台电脑上的个人笔记库。

[工程案例、故障复现与演示脚本](docs/reliable-quiz.md) · [服务入口](api.py) · [验收测试](test_quiz_api.py)

## 用自然语言查笔记

在网页的「笔记库」搜索框输入 `字典如何保存数据` 或 `Python dict`，可查看原文片段和行号。点击结果预览，再选择「用这篇笔记出题」。搜索本身仅在本机运行。主题出题与笔记库共用排序逻辑，终端普通关键词工具保留原有逐行搜索。

[检索过程、逐步算例与面试追问](docs/retrieval.md) · [可复现实验](retrieval_eval.py)

## 三分钟跑通自测

使用 Python 3.12，在仓库根目录执行。Windows PowerShell 首次安装后，以后可直接双击 `start-offline.cmd`。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\start-offline.cmd
```

macOS 或 Linux 使用以下命令。

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
QUIZ_MODE=offline .venv/bin/python -m uvicorn api:app --host 127.0.0.1 --port 8000 --no-access-log
```

打开 <http://127.0.0.1:8000/>，点击「Python 字典」，生成填空题，输入「键值对」。刷新后继续提交，展开最近练习核对第 2 行。自有笔记放在 `notes/` 顶层，使用 UTF-8，单篇最多 16000 字符。离线填空优先使用正文，按字面核对，英文忽略大小写。按主题时，先检索候选笔记，再从排名靠前且适合出题的笔记中选取正文。

## 两种运行方式

| HTTP 服务模式 | 适合任务 | 数据流向 |
|---|---|---|
| `QUIZ_MODE=offline` | 本地练习、演示与回归测试 | 原文填空，无模型请求 |
| `QUIZ_MODE=deepseek`（直接启动 API 的默认值） | 简答题、自然语言反馈 | 主题、搜索片段、选中笔记和作答按任务发给 DeepSeek |

要体验 AI 功能，先通过环境变量配置 `DEEPSEEK_API_KEY`，停止原服务，在 PowerShell 执行以下命令。只使用允许外发的资料。仅运行服务可单独安装 `requirements.txt`。

```powershell
$env:QUIZ_MODE = 'deepseek'
.\.venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000 --no-access-log
```

已知笔记时，程序直接读取正文，出题、评阅各一次模型请求。按主题时允许 Agent 分轮搜索、读取命中的文件、生成题目，最多三次请求。服务检查引用是否为该文件的完整一行。引用真实仍需人工核对结论是否正确。若模型失败，界面会明确提示重试，保持原有模式。

## 验收

在另一个 PowerShell 窗口执行。测试自动使用临时数据库和模拟模型响应，进程重启试验使用真实 HTTP 和离线引擎。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe verify_restart.py
```

进程试验预期输出为 `restart=ok processes_after_restart=2 submissions=20 replays=19 attempts=1`。详见[验证口径和限制](docs/reliable-quiz.md)。

## HTTP 接口

交互文档在 <http://127.0.0.1:8000/docs>。也可用 `quiz_http_client.py` 在终端访问运行中的服务。

| 路径 | 用途 |
|---|---|
| GET /health/ready | 检查本地数据库和笔记目录，返回模式，不消耗模型额度 |
| GET /notes、GET /notes/content?filename=python_dict.md | 列表和预览 |
| POST /quiz/generate | 按 filename 出题 |
| POST /quiz/generate-by-topic | 按 topic 出题 |
| POST /quiz/answer | 提交 quiz_id 和 user_answer，返回反馈与 evidence |
| GET /notes/search?q=dict | 本地检索，按相关性取前五篇，每篇一个原文片段 |
| GET /quiz/latest | 最近一条 SQLite 练习记录，包含作答和原文依据 |

题目自生成起 24 小时有效。提交时仅需题号和答案，题干与来源以服务端存档为准。相同答案去除首尾空白后可重试，成功重放返回 `X-Quiz-Replayed: true`。已完成题目改答案返回 409。未找到或过期返回 404。输入为空返回 400，超长输入返回 422，超长笔记返回 413。

默认数据库为 `practice.sqlite3`，可用 `QUIZ_DB` 指定另一个本地可写路径。数据库含明文作答和引用，单用户共用，绑定回环地址使用。旧版 `quiz_records.json` 保持原样，网页仅展示新库记录。原终端菜单在默认库为空时仍可查看旧记录。旧终端脚本和历史模型评测独立于网页模式，可能调用模型、写入历史 JSON，提交代码前请检查差异。

## 原始 Agent 实验

`tool_call_demo.py` 保留了手写工具循环与多轮对话实验。模型配置以 `model_client.py` 为准，优先读取环境变量，保留原 Windows 本机密钥文件回退。终端输入 `/clear` 清空历史，`exit` 退出。

## 已实现能力

- 手写模型请求、工具执行、结果回填与继续请求的完整循环。
- 每次任务最多发起三次模型请求；这不是整个终端会话的总上限。
- 处理一次模型响应中的多个工具调用，并按调用 ID 回传各自结果。
- 根据注册表分发函数，解析 JSON 参数并使用 `**arguments` 传参。
- 工具成功回传 `ok/data`，失败回传 `ok/error`，供模型继续处理。
- 检查结束原因；截断等非正常结果不作为完整最终回答加入历史。
- 终端多轮对话、JSON 历史保存与加载、清空命令。
- 模型最终返回结构化判断；程序控制资料不足时的文案和实际读取来源。

### 工具列表

| 工具 | 参数 | 返回用途 |
|---|---|---|
| `inspect_text` | `text` | 字符数和行数 |
| `uppercase_text` | `text` | 转为大写的文本 |
| `list_notes` | 无，调用参数为 `{}` | `notes` 顶层的 `.md`、`.txt` 文件名 |
| `read_note` | `filename` | `notes` 顶层 UTF-8 文件的正文和文件名 |
| `search_notes` | `keyword` | 匹配文件名、从 1 开始的行号及该行原文 |

搜索去掉关键词首尾空白，英文字母忽略大小写，统计全部命中行，最多返回前 20 条上下文片段，同时报告跳过的文件数。非字符串或空关键词会被拒绝；无匹配正常返回 `count: 0` 和 `matches: []`。

`read_note` 对解析后的路径检查父目录，将读取范围限定在 `notes` 顶层。自动列出和搜索的笔记类型为 `.md` 与 `.txt`。

### 资料与来源约定

- 搜索结果用于定位；解释笔记知识时再通过 `read_note` 获取完整正文。
- `list_notes` 列出了文件名，不等于模型已取得这些文件的正文。
- 搜索无匹配只表示关键词没有命中，不能据此断言不存在相关主题资料。
- 完整正文缺少答案时，模型返回 `insufficient: true`；程序使用固定资料不足文案。
- 用户看到的来源由程序根据本次成功的 `read_note` 记录生成。

## 最终结果与对话历史

模型的最终 JSON 格式示例：

```json
{"insufficient": true, "answer": ""}
```

`run_agent(user_input, messages)` 在成功生成最终答复时返回字典，包含：

| 字段 | 含义 |
|---|---|
| `answer` | 程序最终交付给用户的文本 |
| `raw_final_content` | 模型返回的原始 JSON 字符串 |
| `insufficient` | 模型对资料是否不足的布尔判断 |
| `read_files` | 程序记录的本次实际读取文件名 |

成功和已处理的失败均返回字典，`ok` 表示是否正常产生最终回答。失败或达到请求上限时，`answer` 为 `None`，同时返回 `error_type`、`error`、实际读取来源及已取得的运行统计。

`messages` 保存用户消息、工具调用及结果、程序展示后的 assistant 最终消息。终端启动时从 `conversation_history.json` 加载，每次任务调用结束后保存当前历史。运行途中手工修改该文件不会自动同步到内存，之后的保存可能覆盖文件修改。

评估脚本另外保存 `agent_result`，保留原始 JSON 与最终展示文本，便于检查程序行为。

## 历史固定用例评估

以下 5/5 是旧版两篇示例笔记的历史人工审核记录。本次工程回归未调用真实模型，当前模型质量仍待重评。

五条用例定义在 `eval_cases.json`：

| 用例 ID | 验证场景 | 历史结果 |
|---|---|---|
| `read_agent_note` | 指定文件读取与概括 | 通过 |
| `choose_python_note` | 列出笔记并选择正确文件 | 通过 |
| `missing_information` | 正文不含答案时说明资料不足 | 通过 |
| `search_hit` | 搜索命中后读取正文并回答 | 通过 |
| `search_no_match` | 正常报告零匹配结果 | 通过 |

按顺序逐条运行，每条结束后再执行下一条：

1. 执行任务并保存结果，真实调用模型：

   ```powershell
   .\.venv\Scripts\python.exe .\eval_demo.py
   ```

2. 对照工具返回与最终回答，人工审核并输入 `y/n`：

   ```powershell
   .\.venv\Scripts\python.exe .\eval_review.py
   ```

3. 基于审核快照生成综合报告，本地执行：

   ```powershell
   .\.venv\Scripts\python.exe .\eval_report.py
   ```

每条用例使用独立空历史。综合通过需要同时满足：有非空最终回答、成功读取文件符合预期、必需工具成功执行、人工内容审核通过。

`required_tools` 检查必需工具是否至少成功执行一次；保存了 `required_tool_order` 的记录还会检查成功工具的出现顺序。明确运行失败或顺序不符合要求时，综合检查不通过。人工审核继续核对资料不足判断是否符合正文、最终答案是否有依据、来源是否准确。报告同时保留运行状态、失败类型和已有的请求次数、工具次数、耗时及完整时的 Token 用量。

### 评估产物

| 文件 | 内容 |
|---|---|
| `eval_cases.json` | 问题及预期条件，仅问题交给 Agent |
| `eval_results.json` | 本轮执行轨迹、最终回答与 `agent_result` |
| `eval_reviews.json` | 当时执行结果的完整快照及人工审核结论 |
| `eval_report.json` | 自动条件、人工内容结论和综合结果 |
| `eval_reviews_before_formatter.json` | 引入展示函数前的五条用例与审核基线 |

### 本轮改进记录：4/5 → 5/5

原基线中，`missing_information` 虽说明资料不足，但继续加入笔记之外的术语，人工内容审核未通过。其他四条通过。

改动后，模型返回 `insufficient/answer` JSON；`answer_formatter.py` 对资料不足使用固定文案，并由程序追加实际读取来源。相同五条问题按相同综合条件重新执行与人工审核，本轮结果为 5/5。

评估对象是程序最终交付的回答；原始模型 JSON 保留用于审计。后续改动需重新执行、审核并生成报告，读取旧报告本身不会重新运行任务。

## 核心文件

| 文件 | 职责 |
|---|---|
| `model_client.py` | DeepSeek HTTP 请求、密钥读取、可选 JSON 输出模式 |
| `tool_definitions.py` | 模型可见的工具名称、说明和参数 schema |
| `tool_executor.py` | 工具注册表与参数解析分发 |
| `text_tools.py` | 文本统计和大写转换 |
| `note_tools.py` | 笔记列表、正文读取和关键词搜索 |
| `answer_formatter.py` | 最终文本与实际读取来源的展示 |
| `history_store.py` | 对话历史 JSON 读写 |
| `tool_call_demo.py` | Agent 循环与终端入口 |
| `quiz_engine.py` | 离线填空、模型简答、来源和版本核验 |
| `quiz_service.py` | 共用的按文件/主题出题与答案点评任务 |
| `api.py` | HTTP 请求解析、题目会话登记与作答流程 |
| `quiz_sessions.py` | 题目有效期、评阅占用与结果重放 |
| `quiz_store.py` | SQLite 事务、练习记录和 CLI 旧记录回退 |
| `quiz_http_client.py` | 通过 HTTP 完成文件/主题自测 |
| `quiz_demo.py` / `quiz_history.py` / `app.py` | 直接调用业务函数的终端练习与历史菜单 |
| `eval_demo.py` | 独立历史下批量执行固定任务 |
| `eval_check.py` | 从调用 ID 和成功工具结果提取验证证据 |
| `eval_review.py` | 人工内容审核与快照保存 |
| `eval_report.py` | 综合条件汇总与报告保存 |

早期 Python、HTTP、模型调用练习和旧项目对照说明保存在[学习记录归档](docs/learning-history/README-20261026-before-sync.md)。该归档反映同步前的早期进度；当前功能以本 README 和实际代码为准。
