---
name: pickup
description: Find and read another local AI agent session across projects and tools. Use when the user invokes pickup or asks to find, read, or continue a previous session from a link, quote, title, topic, or screenshot.
---

# Pickup

Pickup supports macOS, Linux, and Windows with Python 3.9+ and the standard library. Use `pickup` when available. Use `python3 "<skill-directory>/scripts/pickup.py"` on macOS and Linux, or `python "<skill-directory>\scripts\pickup.py"` on Windows. Resolve `<skill-directory>` to the directory containing this file. On Windows, run printed follow-up commands in PowerShell.

Windows discovery checks the user profile (`%USERPROFILE%`) and both AppData roots (`%LOCALAPPDATA%` and `%APPDATA%`), including `devin\cli\sessions.db` under either AppData root. Store overrides include `CODEX_HOME`, `CLAUDE_CONFIG_DIR`, `PI_CODING_AGENT_DIR`, and `MINIMAX_HOME`. MiniMax Code defaults to `%USERPROFILE%\.minimax` (or `~/.minimax`, accepting the `~/.mavis` symlink).

## Open the relevant passage

```bash
pickup read <uid> --turns 8-20
pickup read <uid> --turns 12 --context 2
pickup show <id-or-link>
pickup read <uid> --grep '<keyword>' --context 1
```

With a known ID or link, open it directly. When a candidate gives a turn, run its `open match` command or use `read <uid> --turns X-Y` immediately; add `--context N` to `--turns` or `--grep` to pull `N` surrounding turns around each hit. Use `show` for the outline and `show <uid> --tail N` to adjust the number of recent turns. Avoid piping `show` or `read` through `head` or `tail`, which can clip `Next:` and `complete=`. `--with-tools` adds brief tool output snippets. For exact commands, exit codes, tool call IDs, or subagent spawns, inspect `source_file` or use `export <uid> --format raw --output <new-path>` where raw events are available.

`show` and `read` default to 8,000 UTF-8 bytes per page, including `Next:` and `complete=`. Follow the `Next:` command when more of the selected view is needed. Capture the footer. If the host clips it, rerun with a smaller `--max-bytes`. Explicit `--max-chars` alone permits up to four bytes per character. Set both flags to enforce both limits. A stale cursor prints a `Restart with:` command for its original view.

Read depth follows the request. For the full decoded dialogue, use `read <uid> --all` through `complete=yes` or verify a Markdown export from `export <uid> --output <new-path.md>`. Add repeatable `--turns 8-10` to export selected ranges. A completed outline or grep view covers that view. Keep the original extension for raw archives such as `.jsonl.zst`. Devin raw export contains the selected session's nodes and active branch pointer. MiniMax Code raw export contains a session header and complete SQLite message rows (or the fallback `messages.jsonl`); prefer SQLite history because the JSONL window is rewritten after compaction.

## Find the session when needed

```bash
pickup search '<distinctive quote, title, or topic>'
pickup list
```

`pickup` and `pickup list` list recent candidates. Search with `pickup <query>`, `pickup search <query>`, or `pickup --query TEXT`. To search for a command name or leading dash, use `pickup --query list`, `pickup --query search`, or `pickup search -- -flag`.

Use the role, excerpt, and turn to choose. Keep the exact wording of a distinctive phrase from a quote or screenshot. Use `--agent` for a known source and `--repo <dir>` (automatically covers a Git repo and all its linked worktrees), `--project`, `--since` (`YYYY-MM-DD` or relative ages like `7d`, `24h`, `30m`), or `--model` for supplied clues. Recent lists hide sessions started by Codex `exec`, including resumed sessions. Model and date filters also follow this rule. Add `--include-automated` to list them. Keyword searches and direct ID lookups include them. If several records remain plausible, present the candidates. Without a clue, list recent sessions and ask the user to choose. Use the record UID from the ambiguity message when multiple files share an ID.

Open local Antigravity, Codex, Claude Code, Qoder, Kimi Code, and MiniMax Code subagents directly by ID. Add `--include-subagents` to search or list them; in keyword search, linked subagent hits fold under their parent session when the parent is present. MiniMax Code task IDs start with `mvs_`; both the bare ID and `minimax:<id>` work. Qoder reads follow the active branch. Search and `read --grep` also find off-branch passages. Open those turns with `--all-branches --turns X`.

Nested hosts inherit caller session IDs. Search and list exclude every supplied ID, including `ANTIGRAVITY_CONVERSATION_ID`, `CODEX_SESSION_ID`, `CODEX_THREAD_ID`, `CLAUDE_SESSION_ID`, and `MINIMAX_SESSION_ID`. Use `--exclude <id>` for additional exclusions. `show <id>` and `read <id>` still open a known parent session directly.

Check stderr coverage and fidelity labels. When transcripts are missing, SQLite fallback adapters surface Antigravity indexed text or Codex projected dialogue. Search, read, and Markdown export support these dialogue turns. Inspect SQLite separately for retained tool records such as Codex command executions. Raw export requires a transcript. Metadata-only results can still identify sessions by title or ID.

## Continue the current task

Attribute historical claims to the earlier session and verify live state before acting. For code continuation, check live `git status` and `git diff` in the target workspace. When the request is only to pick up a session, identify the selected record and its last verified state.
