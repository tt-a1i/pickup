"""MiniMax Code SQLite history and JSONL fallback stores."""
import json
from pathlib import Path
import sqlite3
from contextlib import closing

import pickup_extra


def _clean_user_text(text, canonical_range=None):
    if isinstance(canonical_range, dict):
        start, end = canonical_range.get('startOffset'), canonical_range.get('endOffset')
        if type(start) is int and type(end) is int and 0 <= start < end <= len(text):
            return text[start:end].strip()
    return text


def _content_text(content, canonical_range=None):
    text = pickup_extra._text(content)
    return _clean_user_text(text, canonical_range)


def _tool_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return '' if value is None else str(value)


def _tool_summary(call):
    name = call.get('tool_name') or call.get('name') or call.get('toolName') or 'tool'
    args = call.get('tool_call_args')
    if args is None:
        args = call.get('arguments', call.get('input', ''))
    return pickup_extra._tool({'name': name, 'arguments': args})


def _tool_output(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return value
    if isinstance(value, dict):
        content = value.get('content')
        if isinstance(content, list):
            return pickup_extra._text(content) or _tool_text(value)
    return pickup_extra._text(value) or _tool_text(value)


def _db_path(path):
    db, sep, sid = str(path).rpartition('#')
    if not sep or not db or not sid:
        raise ValueError('MiniMax session path must include database path and session ID')
    return db, sid


def _session_rows(path):
    db, sid = _db_path(path)
    with closing(pickup_extra.open_readonly_db(db)) as conn:
        conn.row_factory = sqlite3.Row
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if 'local_runtime_message_rows' not in tables:
            raise ValueError('MiniMax message history table is unavailable')
        rows = conn.execute(
            'SELECT msg_id, role, turn_id, created_at_ms, data_json FROM local_runtime_message_rows '
            'WHERE session_id = ? ORDER BY id', (sid,),
        ).fetchall()
    return rows


def _append_message(turns, message, role, stamp):
    if role == 'compactionSummary':
        return
    if role == 'custom' and message.get('display') is False:
        return
    if role not in ('user', 'assistant', 'toolResult', 'tool'):
        return
    text = _content_text(message.get('msg_content', message.get('content')),
                         message.get('canonicalTextRange'))
    if role == 'user':
        if text and not text.startswith('[runaway guard]'):
            turns.append(pickup_extra._turn(text, stamp))
        return
    if not turns:
        return
    turn = turns[-1]
    if role == 'assistant':
        if text:
            turn['assistant_texts'].append(text)
        calls = message.get('tool_calls')
        if not calls and isinstance(message.get('content'), list):
            calls = [part for part in message['content'] if isinstance(part, dict) and part.get('type') == 'toolCall']
        for call in calls or []:
            if not isinstance(call, dict):
                continue
            turn['tool_summaries'].append(_tool_summary(call))
            output = _tool_output(call.get('tool_call_result_data'))
            if output:
                turn['tool_outputs'].append(output)
    else:
        if text:
            turn['tool_outputs'].append(text)
        calls = message.get('tool_calls') or []
        for call in calls:
            if isinstance(call, dict):
                output = _tool_output(call.get('tool_call_result_data'))
                if output:
                    turn['tool_outputs'].append(output)


def _parse_messages(messages, on_error=None):
    turns = []
    for role, message, stamp in messages:
        try:
            if not isinstance(message, dict):
                raise ValueError('message must be an object')
            _append_message(turns, message, role, stamp)
        except (ValueError, TypeError):
            if on_error:
                on_error('minimax', 'Malformed message record')
    return turns


def parse_minimax(path, on_error=None):
    if '#' in str(path):
        messages = []
        for row in _session_rows(path):
            try:
                message = json.loads(row['data_json'])
            except (ValueError, TypeError):
                if on_error:
                    on_error('minimax', 'Malformed SQLite message record')
                continue
            messages.append((row['role'], message, row['created_at_ms']))
        return _parse_messages(messages, on_error)
    messages = []
    with Path(path).open(encoding='utf-8') as stream:
        for line in stream:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                if not isinstance(record, dict):
                    raise ValueError('record must be an object')
            except (ValueError, TypeError):
                if on_error:
                    on_error('minimax', 'Malformed transcript record')
                continue
            message = record.get('message') or record
            messages.append((message.get('role'), message,
                             message.get('timestamp') or record.get('timestamp')))
    return _parse_messages(messages, on_error)


def export_minimax_records(path, stream):
    if '#' not in str(path):
        with Path(path).open('rb') as original:
            while True:
                chunk = original.read(1024 * 1024)
                if not chunk:
                    break
                stream.write(chunk)
        return
    db, sid = _db_path(path)
    with closing(pickup_extra.open_readonly_db(db)) as conn:
        conn.execute('BEGIN')
        columns = {row[1] for row in conn.execute('PRAGMA table_info(local_runtime_message_rows)')}
        fields = ('id', 'msg_id', 'role', 'turn_id', 'created_at_ms', 'data_json', 'source', 'source_context_json')
        select = ', '.join(field if field in columns else 'NULL' for field in fields)
        stream.write((json.dumps({'type': 'session', 'session_id': sid}, ensure_ascii=False) + '\n').encode('utf-8'))
        rows = conn.execute(
            f'SELECT {select} FROM local_runtime_message_rows WHERE session_id = ? ORDER BY id', (sid,),
        )
        for row in rows:
            stream.write((json.dumps({'type': 'message_row', 'id': row[0], 'msg_id': row[1],
                                      'role': row[2], 'turn_id': row[3], 'created_at_ms': row[4],
                                      'data_json': row[5], 'source': row[6],
                                      'source_context_json': row[7]}, ensure_ascii=False) + '\n').encode('utf-8'))


def _manifest_metadata(path):
    try:
        obj = json.loads((path / 'manifest.json').read_text(encoding='utf-8'))
        if isinstance(obj, dict):
            return obj
    except (OSError, ValueError, UnicodeError):
        pass
    return {}


def _fallback_sessions(root, found, on_error):
    sessions = root / 'v2' / 'sessions'
    try:
        paths = sorted(sessions.rglob('manifest.json'))
    except OSError:
        if on_error:
            on_error('minimax', 'Cannot enumerate session directories')
        return
    for manifest in paths:
        directory = manifest.parent
        metadata = _manifest_metadata(directory)
        sid = metadata.get('sessionId')
        if not sid:
            continue
        sid = str(sid)
        existing = found.get(sid) or {}
        if existing and not existing.get('metadata_only'):
            continue
        messages = directory / 'messages.jsonl'
        try:
            if not messages.is_file():
                continue
            mtime = messages.stat().st_mtime
        except OSError:
            continue
        found[sid] = dict(raw_id=sid, path=messages, mtime=mtime,
                          cwd=existing.get('cwd') or metadata.get('workspaceDir') or '',
                          title=existing.get('title') or metadata.get('title') or '',
                          is_subagent=bool(existing.get('is_subagent') or metadata.get('parentSessionId')),
                          stored_model=existing.get('stored_model', ''),
                          metadata_only=False)


def discover_minimax(root, on_error=None, *, include_subagents=False):
    root = Path(root)
    db = root / 'v2' / 'sqlite' / 'runtime-state.sqlite'
    found = {}
    if db.is_file():
        try:
            with closing(pickup_extra.open_readonly_db(db)) as conn:
                conn.execute('BEGIN')
                columns = {row[1] for row in conn.execute('PRAGMA table_info(local_runtime_sessions)')}
                if not {'session_id', 'record_json', 'updated_at_ms'} <= columns:
                    raise ValueError('MiniMax session table is unavailable')
                fields = ('session_id', 'record_json', 'updated_at_ms', 'columnar_version', 'title', 'workspace_dir',
                          'project_workspace_dir', 'is_default_workspace', 'created_at_ms', 'agent_name',
                          'session_kind', 'parent_session_id', 'archived', 'visibility',
                          'history_relative_dir', 'extra_data_json')
                select = ', '.join(field if field in columns else 'NULL' for field in fields)
                rows = conn.execute(f'SELECT {select} FROM local_runtime_sessions').fetchall()
                has_messages = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'local_runtime_message_rows'"
                ).fetchone() is not None
                models = {}
                if conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'local_runtime_token_usage'").fetchone():
                    token_columns = {row[1] for row in conn.execute('PRAGMA table_info(local_runtime_token_usage)')}
                    if {'session_id', 'model'} <= token_columns:
                        stamp = 'ts' if 'ts' in token_columns else 'rowid'
                        for sid, model in conn.execute(
                                f"SELECT session_id, model FROM local_runtime_token_usage "
                                f"WHERE model IS NOT NULL AND model <> '' ORDER BY {stamp} DESC, rowid DESC"):
                            models.setdefault(sid, model)
            for row in rows:
                (sid, record_json, updated_ms, columnar, title, workspace, project_workspace, default_workspace,
                 created, agent_name, kind, parent, archived, visibility, history_dir, extra) = row
                if not sid:
                    continue
                try:
                    record = json.loads(record_json)
                    if not isinstance(record, dict):
                        raise ValueError('session record must be an object')
                except (ValueError, TypeError):
                    record = {}
                if columnar and type(columnar) is int and columnar > 0:
                    metadata = dict(title=title, workspaceDir=workspace, projectWorkspaceDir=project_workspace,
                                    isDefaultWorkspace=default_workspace, createdAtMs=created, agentName=agent_name,
                                    sessionKind=kind, parentSessionId=parent, archived=archived, visibility=visibility)
                else:
                    metadata = record
                try:
                    extra = json.loads(extra) if isinstance(extra, str) else {}
                except (ValueError, TypeError):
                    extra = {}
                model = models.get(sid) or (extra.get('effectiveModel') if isinstance(extra, dict) else '')
                cwd = metadata.get('projectWorkspaceDir') or metadata.get('workspaceDir') or ''
                found[sid] = dict(raw_id=sid, path=f'{db}#{sid}' if has_messages else str(db),
                                  mtime=(updated_ms or created or 0) / 1000, cwd=cwd or '',
                                  title=metadata.get('title') or '',
                                  is_subagent=bool(metadata.get('parentSessionId') or kind == 'task'),
                                  parent_id=str(metadata.get('parentSessionId') or ''),
                                  stored_model=model or '', metadata_only=not has_messages)
        except (OSError, sqlite3.Error, ValueError, TypeError):
            if on_error:
                on_error('minimax', 'Cannot read session database or its schema; falling back to transcripts')
    _fallback_sessions(root, found, on_error)
    return [data for data in found.values() if include_subagents or not data['is_subagent']]
