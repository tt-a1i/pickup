<div align="center">

<img src="assets/cover.jpg" alt="pickup — Find & read any local AI agent session" width="100%" />

# pickup

**让新的 AI Agent 找到并读懂另一段本地会话。**

*跨项目、跨工具的本地会话发现与分级阅读工具 — 无需转换格式，无需后台常驻，零第三方依赖。*

<p>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/Python-3.9%2B-2563EB?style=flat-square&logo=python&logoColor=white" alt="Python 3.9+"></a>
  <img src="https://img.shields.io/badge/Dependencies-Zero%20(stdlib)-10B981?style=flat-square" alt="Zero Dependencies">
  <img src="https://img.shields.io/badge/Agents-7%20Supported-0EA5E9?style=flat-square" alt="7 Agents Supported">
  <img src="https://img.shields.io/badge/Mode-Local%20Read--Only-F59E0B?style=flat-square" alt="Local Read-Only">
  <a href="https://github.com/tt-a1i/pickup/commits/main"><img src="https://img.shields.io/github/last-commit/tt-a1i/pickup?style=flat-square&color=64748B" alt="Last Commit"></a>
</p>

<p>
  <strong>简体中文</strong> · <a href="README.en.md">English</a>
</p>

</div>

---

## 为什么做 `pickup`？

在 **Antigravity** 里聊了一半的方案，想让 **Codex** 接着改代码；在 **Kimi Code** 或 **Qoder** 里跑崩的任务，想换个工具接手——记录其实一直安静躺在本机磁盘上，新开窗口的 Agent 缺的只是一双能看懂各家格式的眼睛。

| 传统做法的痛点 | `pickup` 的解法 |
| :--- | :--- |
| 只能同目录或手动翻找散落的文件与 SQLite | **跨目录查找**：混排 7 款本地 Agent，支持按原话、标题或关键词检索 |
| 动辄上千步的长会话直接喂给模型导致卡死或跑偏 | **分级阅读设计**：先给全篇用户提问大纲 + 尾部断点，再按 `--turns` / `--grep` 按需深读 |
| 需要常驻守护进程、2GB 索引副本或高耗 MCP | **零后台、零索引、只读**：仅用 Python 标准库直读原始记录，不修改源文件、不上传数据 |
| 接手后 Agent 擅自行动 | **克制边界**：只负责精准装载上下文，下一步改代码还是总结全听你当前指令 |

---

## 支持的工具

| 工具 | 默认本地记录位置 | 读取范围与细节 |
| :--- | :--- | :--- |
| **Antigravity** | `~/.gemini/antigravity/`、`~/.gemini/antigravity-cli/` | 优先读取会话正文和近期任务日志，缺少正文时可只读查询 `conversations_fts` |
| **Codex** | `~/.codex/sessions/`、`~/.codex/archived_sessions/`、`~/.codex/thread_history_1.sqlite` | 优先读取 JSONL 和 `.jsonl.zst`，缺少日志时可只读查询 SQLite 对话 |
| **Claude Code** | `~/.claude/projects/` | 项目会话和嵌套子代理的 JSONL，兼容由多个文本块组成的工具结果 |
| **Qoder** | `~/.qoder/projects/`、`~/.qoder-cn/projects/`、`~/.qoderwork/projects/` | 读取活动分支并搜索历史分支，支持嵌套子代理 |
| **Pi** | `~/.pi/agent/sessions/` | 按最后持久化节点的父链还原当前分支，保留该路径上的早期对话 |
| **Kimi Code** | `~/.kimi-code/sessions/` | 读取主代理和子代理已提交的消息，跳过重复回放事件 |
| **Devin CLI** | `~/.local/share/devin/cli/sessions.db` | 只读打开 SQLite，沿当前活跃消息分支还原 |
| **MiniMax Code** | `~/.minimax/`（兼容 `~/.mavis` 软链） | 只读查询 `v2/sqlite/runtime-state.sqlite` 的完整历史与模型，缺失时回退到 `v2/sessions/` 下的 `manifest.json` / `messages.jsonl` |

Windows 上，表中以 `~` 开头的目录位于 `%USERPROFILE%` 下，例如 `%USERPROFILE%\.codex` 和 `%USERPROFILE%\.gemini\antigravity`。Pickup 也会在 `%LOCALAPPDATA%` 和 `%APPDATA%` 下查找 `Codex\sessions`、`Claude\projects`、`Antigravity\brain`、`Qoder\projects`、`Pi\agent\sessions` 和 `Kimi Code\sessions` 等目录。Devin CLI 也可使用这两个应用数据目录下的 `devin\cli\sessions.db`。

Pickup 支持 `CODEX_HOME`、`CLAUDE_CONFIG_DIR`、`QODER_CONFIG_DIR`、`QODERCN_CONFIG_DIR`、`PI_CODING_AGENT_DIR`、`PI_CODING_AGENT_SESSION_DIR`、`KIMI_SHARE_DIR` 和 `MINIMAX_HOME`。MiniMax Code 在 Windows 上默认使用 `%USERPROFILE%\.minimax`。客户端升级可能改变存储格式，扫描覆盖范围取决于客户端在本地保留的记录和元数据。

---

## 快速安装

支持 **macOS、Linux 和 Windows**，需要 **Python 3.9+**，无需安装 Python 套件。读取 Zstandard 压缩的 Codex 记录时，依次尝试 Python 3.14+ 的标准库、系统 `libzstd` 和 `zstd` 命令。

### 1. 克隆仓库并验证 CLI

```bash
git clone https://github.com/tt-a1i/pickup.git
cd pickup
python3 scripts/pickup.py --help
```

Windows 上请在仓库根目录运行 `python .\scripts\pickup.py --help`。`Next:`、`Restart with:` 和 `open match:` 后的命令可以直接贴到 PowerShell 执行。

可选：在 `~/.zshrc` 或 `~/.bashrc` 中添加别名，随时随地直接敲 `pickup`：

```bash
alias pickup='python3 /absolute/path/to/pickup/scripts/pickup.py'
```

### 2. 作为 Agent Skill 安装（推荐）

Windows 上，可将 `SKILL.md` 和 `scripts` 目录复制到各客户端 skills 目录中的 `pickup` 文件夹，下方示例列出了这些默认目录。

在 macOS 或 Linux 上，从仓库根目录运行对应命令。软链指向整个仓库，确保 `SKILL.md` 和 `scripts/` 都可用。如果目标路径已有同名文件、目录或软链，先检查并保留，确认后再处理；以下命令不会覆盖它们。

```bash
# Codex
mkdir -p ~/.codex/skills
test ! -e ~/.codex/skills/pickup && test ! -L ~/.codex/skills/pickup && ln -s "$PWD" ~/.codex/skills/pickup

# Claude Code
mkdir -p ~/.claude/skills
test ! -e ~/.claude/skills/pickup && test ! -L ~/.claude/skills/pickup && ln -s "$PWD" ~/.claude/skills/pickup

# Antigravity
mkdir -p ~/.gemini/config/skills
test ! -e ~/.gemini/config/skills/pickup && test ! -L ~/.gemini/config/skills/pickup && ln -s "$PWD" ~/.gemini/config/skills/pickup
```

每个客户端单独安装。新开会话后，在 Codex App 输入 `$pickup` 并从候选里选中技能，在 Claude Code 或 Antigravity 可输入 `/pickup`。如果技能未出现，检查目标路径是否指向包含 `SKILL.md` 和 `scripts/` 的仓库。

---

## 使用方式

已知会话 ID 或链接时，直接用 `show` 打开。搜索结果已给出轮次时，运行 `open match` 命令，或直接用 `read <uid> --turns X-Y`。需要挑选轮次时再看概览。

以下示例在仓库根目录执行。Windows 上请用 `python .\scripts\pickup.py`。配置别名后可简写为 `pickup`。

### 第一步：查找候选（`list`、`search`）

```bash
# 跨目录列出最近的 6 段会话，省略 list 也可以
python3 scripts/pickup.py list

# 用一句原话、会话标题或话题词精准定位
python3 scripts/pickup.py search "某个有辨识度的原话片段"

# 已知来源工具时缩小扫描范围
python3 scripts/pickup.py --agent kimi
python3 scripts/pickup.py --agent devin "登录问题"
python3 scripts/pickup.py --agent minimax --model MiniMax-M4
python3 scripts/pickup.py --agent codex --include-subagents "审查结论"
python3 scripts/pickup.py --project archify --since 2026-11-01 --model astra "CI 提速"

# 自定义返回数量，或显式排除当前会话
python3 scripts/pickup.py --limit 10
python3 scripts/pickup.py --exclude '<完整会话ID或候选UID>'
```

- **只列候选，不盲目加载**：无线索时按文件修改时间排序；有线索时对解析后的标题、摘要、对话与保留的工具记录做文字匹配排序。
- 无关键词的列表默认隐藏由 Codex `exec` 启动的会话，包括恢复后的多轮会话。只按模型或日期筛选时也遵循此规则。加 `--include-automated` 可列出这些会话，关键词搜索和按 ID 打开仍可找到它们。
- 可直接用 `pickup <关键词>` 或 `pickup --query TEXT` 搜索。搜索命令名时用 `pickup --query list` 或 `pickup --query search`，搜索以短横线开头的词时用 `pickup search -- -flag`。
- 搜索和列表会排除所有继承的调用方会话 ID，也支持用 `--exclude` 额外排除。已知父会话 ID 时，可直接用 `show` 或 `read` 打开。Claude Code 调用方可用 hook 输入的 `session_id` 设置 `CLAUDE_SESSION_ID`。 [Claude Code hooks](https://code.claude.com/docs/en/hooks#common-input-fields)
- 关键词命中会显示来源角色、轮次和文本片段，帮助判断候选是否符合线索。`--agent` 在发现阶段就限制来源。
- `--repo <dir>` 自动聚合指定 Git 仓库及其所有关联 worktree（非 Git 目录则精确匹配该目录及其子目录）；`--project` 按路径子串筛选；`--since` 支持 `YYYY-MM-DD` 本地日期或相对时长（如 `7d`、`24h`、`30m`）。对已有工作区路径的会话，这些筛选可以在读取正文前缩小范围。`--model` 匹配 Codex、Antigravity、Claude Code、Qoder 和 MiniMax Code 正文里记录的模型名，包含曾切换模型的会话。如果 Codex rollout 没有记录模型，pickup 会使用对应 store 的 SQLite 线程记录补全模型名。MiniMax Code 从 token usage 表读取模型，并以列元数据为准。
- 标题、工作区名和对话中的原句优先。较晚的用户消息如果引用了命中的会话 ID，或复述了早期助手回复中的一段内容，就会降低排序。候选里的 `open match` 命令可打开命中轮次或工具结果片段。
- `Scan coverage` 输出到 stderr。查看 `failed`、`discovery_failed`、`metadata_only`、`indexed_text`、`sqlite_history`、`unscanned` 和解析告警。`prefiltered` 统计预筛选已排除的文件。该计数大于零时，覆盖状态会注明预筛选跳过了这些文件的 JSON 验证。只有元数据的记录仍可用来确认标题和工作区。

### 第二步：查看概览与大纲（`show`）

需要查看会话大纲或尾部进展时，用候选列表里的 UID 打开概览。

```bash
python3 scripts/pickup.py show '<uid>'
python3 scripts/pickup.py show '<uid>' --tail 2
python3 scripts/pickup.py show 'codex://threads/<完整会话ID>'
```

输出包含用户提问大纲、最近几轮的缩略对话、简短的工具调用摘要与可用的错误或后台任务日志。如果多个文件记录了同一个会话 ID，使用候选或错误提示里带有 `@` 后缀的记录 UID 打开对应文件。

本机有记录的 Antigravity、Codex、Claude Code、Qoder、Kimi Code 和 MiniMax Code 子代理可以用 ID 直接打开。关键词搜索和最近列表默认查看主会话，加 `--include-subagents` 会同时查找子代理；在关键词搜索中，已知父会话的子代理命中会自动折叠归属在父会话条目下，并附带直达子代理的 `open match` 命令。Kimi Code 子代理的 UID 包含父会话 ID，例如 `kimi:<session-id>/agent-0`。MiniMax Code 的 `worker` / `verifier` 等任务会话使用完整 `mvs_...` ID，也可用 `minimax:<id>` 直接打开。

### 第三步：按需深读或全文通读（`read`）

```bash
# 从第 1 轮开始阅读对话和工具摘要
python3 scripts/pickup.py read '<uid>' --all

# 只展开大纲里关心的某几轮
python3 scripts/pickup.py read '<uid>' --turns 8-20
python3 scripts/pickup.py read '<uid>' --turns 12 --context 2
python3 scripts/pickup.py read '<uid>' --grep '关键词' --context 1

# 在该会话的对话与保留的工具输出中定向搜索关键词
python3 scripts/pickup.py read '<uid>' --grep 'build'

# 阅读指定轮次并附带简短的工具输出片段
python3 scripts/pickup.py read '<uid>' --turns 8-20 --with-tools
```

`--with-tools` 只附简短的工具输出片段。需要精确命令、退出码、工具调用 ID 或子代理启动记录时，请查看 `source_file`，或在有原始记录时用 `export --format raw`。

`show` 和 `read` 默认每页最多 8,000 个 UTF-8 字节，包含页首和页尾。`--max-bytes` 可调整字节上限。单独设置 `--max-chars` 时最少为 1,024 个字符，按每字符最多四个字节放宽字节上限。也可同时设置两项，按两个上限分页。

按 `Next:` 命令续读，直到所选视图显示 `complete=yes`。游标会恢复视图选项，续读命令会保留自定义页长。源内容变动导致游标失效时，运行提示里的 `Restart with:` 命令。输出被宿主截断时，用更小的 `--max-bytes`，并确认页尾完整。

Qoder 的 `show`、`read` 和 Markdown 导出默认沿活动分支读取。文本搜索和 `read --grep` 也会查找历史分支。要展开标记为 `off-branch` 的轮次，请加 `--all-branches --turns X`。同一提问的不同回复沿用同一个轮次编号，活动分支的编号可能不连续。

### 第四步：保存到文件（`export`）

```bash
python3 scripts/pickup.py export '<uid>' --output ~/Downloads/dialogue.md
python3 scripts/pickup.py export '<uid>' --turns 8-10 --turns 15 --output ~/Downloads/selected.md
python3 scripts/pickup.py export '<uid>' --format raw --output ~/Downloads/session.jsonl
```

Markdown 导出包含完整的解码对话和工具摘要，可加 `--with-tools` 保存工具输出片段。原始导出复制所选记录的字节，请沿用源文件扩展名，压缩记录用 `.jsonl.zst`。Kimi Code 导出所选代理的 wire 日志，Devin CLI 导出所选会话的消息节点和当前分支指针。MiniMax Code 的原始导出为会话级 JSONL，包含会话头及按 ID 排序的数据库消息行；文件回退时复制原始 `messages.jsonl`。导出需要填写一个新文件路径。

MiniMax Code 优先读取 SQLite 完整历史，因此 `messages.jsonl` 压缩后仍能找回早期轮次。文件回退会按 `canonicalTextRange` 提取真实用户输入，跳过内部事件、隐藏自定义消息和 runaway guard。`compactionSummary` 不是用户轮次；压缩窗口内无法恢复的早期内容仍以 SQLite 为准。

缺少原始日志时，Antigravity 可从 `conversations_fts` 读取索引文本，Codex 可从 `thread_items` 读取 SQLite 保留的用户与助手消息。搜索、概览、阅读和 Markdown 导出会标明来源和保真度。SQLite 回退适配器目前读取对话轮次。数据库可能也保留工具记录，例如 Codex 的命令执行条目。原始导出需要会话日志。Antigravity CLI 的二进制步骤库不在支持范围内。

### 在聊天窗口直接调用

装好 Skill 后，切到任意新窗口直接说：

- **`$pickup`**（Codex App）或 **`/pickup`**（Claude Code、Antigravity）可以列出最近的会话候选。
- 在技能名后加线索，例如「读取之前讨论登录超时的那段对话」，可以定位并总结匹配的会话。
- **贴一段原话或一张旧窗口截图 + `接着干`** — 接手的 Agent 自动从文字或图片提取线索定位原会话，核对磁盘上的真实代码与 Git 状态后继续完成任务。

---

## 范围与限制

- **本地只读**：SQLite 以 `?mode=ro` 只读打开，不启动常驻进程，不建本地副本库，不向外部发任何遥测或会话请求（Agent 将读出的文本送入模型时受该 Agent 自身隐私策略约束）。
- **搜索耗时**：带关键词的全历史检索可能需要较长时间；已知来源时可用 `--agent` 缩小扫描范围。
- **文字匹配**：搜索使用文本匹配和排序，不是语义搜索；换一种原话或关键词可能得到不同结果。部分来源读取失败时，未找到结果不代表本机没有对应会话。
- **接续边界**：加载旧会话不授权执行其中的旧建议；只有当前请求明确要求的工作才会继续执行。
- **Pi 分支还原**：按最后持久化节点的父链恢复当前分支；仅在内存中切换、尚未持久化后续节点的分支无法从磁盘还原。压缩摘要与仅摘要会话均会被保留并支持检索。
- **Devin CLI**：仅读取本地数据库，不支持调用 Devin 网页端云端 API 或获取账号凭据。

---

## 开发与验证

```bash
python3 -m unittest discover -s tests -v
```

自动化测试使用临时隔离样本运行，不含个人会话数据。

```text
pickup/
├── SKILL.md                  # Agent 技能指引
├── assets/cover.jpg          # README 封面图
├── scripts/
│   ├── pickup.py             # 核心 CLI：发现、概览、分页阅读与基础适配器
│   ├── pickup_extra.py       # SQLite、Kimi wire 日志、Qoder 分支关系
│   ├── pickup_paging.py      # 分页和游标恢复
│   ├── pickup_scan.py        # 搜索预筛选和扫描覆盖统计
│   └── pickup_pi.py          # Pi 持久化分支解析器
└── tests/                    # 离线自动化测试
```
