"""MiniMax Code stores, CLI views, and exports in an isolated home."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import pickup
import pickup_minimax


class MiniMaxTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / '.minimax'
        self.db = self.root / 'v2/sqlite/runtime-state.sqlite'
        self.db.parent.mkdir(parents=True)
        env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                   LOCALAPPDATA=str(self.home / 'AppData/Local'),
                   APPDATA=str(self.home / 'AppData/Roaming'), PYTHONDONTWRITEBYTECODE='1')
        env.pop('MINIMAX_HOME', None)
        for fixture in (patch.dict(os.environ, env, clear=True), patch.object(pickup, 'HOME', self.home)):
            fixture.start()
            self.addCleanup(fixture.stop)
        self.env = env

    def create_db(self, *, columnar=True):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.executescript('''
                CREATE TABLE local_runtime_sessions (
                    session_id TEXT PRIMARY KEY, record_json TEXT NOT NULL, updated_at_ms INTEGER NOT NULL,
                    columnar_version INTEGER, title TEXT, workspace_dir TEXT, project_workspace_dir TEXT,
                    is_default_workspace INTEGER, created_at_ms INTEGER, agent_name TEXT, session_kind TEXT,
                    parent_session_id TEXT, archived INTEGER, visibility TEXT, history_relative_dir TEXT,
                    extra_data_json TEXT);
                CREATE TABLE local_runtime_message_rows (
                    id INTEGER PRIMARY KEY, session_id TEXT, msg_id TEXT, role TEXT, turn_id TEXT,
                    created_at_ms INTEGER, data_json TEXT, source TEXT, source_context_json TEXT);
                CREATE TABLE local_runtime_token_usage (
                    id INTEGER PRIMARY KEY, session_id TEXT, model TEXT, ts INTEGER);
            ''')

    def add_session(self, sid='mvs_main', *, parent=None, kind='conversation', columnar=3,
                    title='MiniMax fixture', archived=0, visibility='visible', model='minimax/MiniMax-M4'):
        record = {'sessionId': sid, 'title': 'stale title', 'workspaceDir': '/stale',
                  'parentSessionId': 'stale-parent', 'archived': 1 - archived,
                  'visibility': 'hidden' if visibility == 'visible' else 'visible'}
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute('INSERT INTO local_runtime_sessions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                         (sid, json.dumps(record), 1700000002000, columnar, title, '/work', '/project', 0,
                          1700000000000, 'worker' if parent else 'mavis', kind, parent, archived, visibility,
                          '2026/01/01/session', json.dumps({'effectiveModel': 'fallback/model'})))
            if model:
                conn.execute('INSERT INTO local_runtime_token_usage (session_id, model, ts) VALUES (?,?,?)',
                             (sid, model, 1700000001000))
        return f'{self.db}#{sid}'

    def add_message(self, sid, role, data, *, msg_id=None):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute('INSERT INTO local_runtime_message_rows '
                         '(session_id,msg_id,role,turn_id,created_at_ms,data_json,source) VALUES (?,?,?,?,?,?,?)',
                         (sid, msg_id or f'msg-{role}-{sid}', role, 'turn', 1700000000000,
                          json.dumps(data), 'api'))

    def add_history(self, path=None):
        path = path or f'{self.db}#mvs_main'
        self.add_message('mvs_main', 'user', {'msg_content': 'early prompt'})
        self.add_message('mvs_main', 'assistant', {'msg_content': 'early answer'})
        self.add_message('mvs_main', 'user', {'msg_content': 'later prompt'})
        self.add_message('mvs_main', None, {'msg_type': 3, 'msg_content': 'todo_updated'})
        self.add_message('mvs_main', 'assistant', {'msg_content': 'final answer', 'thinking_content': 'private',
                         'tool_calls': [{'tool_name': 'read', 'tool_call_args': '{"path":"a.txt"}',
                                         'tool_call_result_data': '{"content":[{"type":"text","text":"tool output"}]}'}]})
        return path

    def metas(self, **kwargs):
        return pickup.discover_all(['minimax'], **kwargs)

    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-B', str(SCRIPTS / 'pickup.py'), *args],
                              env=self.env, encoding='utf-8', capture_output=True, timeout=15)

    def test_sqlite_metadata_is_authoritative_and_models_are_extracted(self):
        self.create_db()
        self.add_session(archived=1)
        meta = self.metas()[0]
        self.assertEqual((meta.title, meta.cwd, meta.stored_model), ('MiniMax fixture', '/project', 'minimax/MiniMax-M4'))
        self.assertFalse(meta.is_subagent)
        self.add_history()
        turns, _ = pickup.parse_session(meta)
        self.assertEqual([t.user_text for t in turns], ['early prompt', 'later prompt'])
        self.assertEqual(meta.models, {'minimax/MiniMax-M4'})
        self.assertEqual(turns[-1].assistant_texts, ['final answer'])
        self.assertEqual(turns[-1].tool_summaries, ['read({"path":"a.txt"})'])
        self.assertEqual(turns[-1].tool_outputs, ['tool output'])
        self.assertNotIn('private', json.dumps(turns[-1].assistant_texts))

    def test_legacy_record_json_is_used_without_columnar_version(self):
        self.create_db()
        self.add_session(columnar=0, title='ignored', model=None)
        meta = self.metas(include_subagents=True)[0]
        self.assertEqual((meta.title, meta.cwd), ('stale title', '/stale'))
        self.assertEqual(meta.stored_model, 'fallback/model')

    def test_subagents_are_hidden_searchable_and_directly_openable(self):
        self.create_db()
        self.add_session()
        self.add_session('mvs_child', parent='mvs_main', kind='task')
        self.add_history()
        self.add_message('mvs_child', 'user', {'msg_content': 'child prompt'})
        self.assertNotIn('mvs_child', [m.raw_id for m in self.metas()])
        self.assertTrue(self.metas(include_subagents=True)[0].is_subagent or
                        any(m.raw_id == 'mvs_child' and m.is_subagent for m in self.metas(include_subagents=True)))
        result = self.run_cli('search', 'child', '--agent', 'minimax', '--include-subagents')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('mvs_child', result.stdout)
        direct = self.run_cli('search', 'mvs_child')
        self.assertEqual(direct.returncode, 0, direct.stderr)
        opened = self.run_cli('read', 'minimax:mvs_child', '--all')
        self.assertEqual(opened.returncode, 0, opened.stderr)
        self.assertIn('child prompt', opened.stdout)

    def test_sqlite_read_only_and_corrupt_database_diagnostics(self):
        self.create_db()
        path = self.add_session()
        self.add_history()
        with closing(pickup_minimax.pickup_extra.open_readonly_db(self.db)) as conn:
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute('INSERT INTO local_runtime_token_usage (session_id,model,ts) VALUES (?,?,?)', ('x', 'x', 1))
        self.assertEqual(len(pickup_minimax.parse_minimax(path)[0]['assistant_texts']), 1)
        self.db.write_bytes(b'not sqlite')
        errors = []
        found = pickup_minimax.discover_minimax(self.root, lambda *args: errors.append(args))
        self.assertEqual(found, [])
        self.assertIn('falling back', errors[0][1])

    def test_malformed_message_and_missing_history_are_reported(self):
        self.create_db()
        path = self.add_session()
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute('INSERT INTO local_runtime_message_rows (session_id,msg_id,role,created_at_ms,data_json) VALUES (?,?,?,?,?)',
                         ('mvs_main', 'bad', 'user', 1, '{bad'))
        warnings = []
        turns = pickup_minimax.parse_minimax(path, lambda *args: warnings.append(args))
        self.assertEqual(turns, [])
        self.assertTrue(warnings)
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute('DROP TABLE local_runtime_message_rows')
        meta = self.metas()[0]
        self.assertTrue(meta.metadata_only)
        self.assertEqual(meta.path, self.db)
        directory = self.root / 'v2/sessions/2026/01/01/fallback'
        directory.mkdir(parents=True)
        (directory / 'manifest.json').write_text(json.dumps({'sessionId': 'mvs_main'}), encoding='utf-8')
        (directory / 'messages.jsonl').write_text(json.dumps({'role': 'user', 'content': 'fallback prompt'}) + '\n',
                                                  encoding='utf-8')
        upgraded = self.metas()[0]
        self.assertFalse(upgraded.metadata_only)
        self.assertEqual((upgraded.title, upgraded.cwd, upgraded.stored_model),
                         ('MiniMax fixture', '/project', 'minimax/MiniMax-M4'))

    def test_jsonl_fallback_cleans_canonical_text_and_skips_internal_rows(self):
        directory = self.root / 'v2/sessions/2026/01/01/session'
        directory.mkdir(parents=True)
        (directory / 'manifest.json').write_text(json.dumps({'sessionId': 'mvs_file', 'title': 'File title'}), encoding='utf-8')
        prefix = '<system-reminder>noise</system-reminder>\n\n'
        text = prefix + '真实输入'
        records = [
            {'message': {'role': 'compactionSummary', 'summary': 'summary'}},
            {'message': {'role': 'user', 'content': [{'type': 'text', 'text': text}],
                         'canonicalTextRange': {'startOffset': len(prefix), 'endOffset': len(text)}}},
            {'message': {'role': 'custom', 'display': False, 'content': [{'type': 'text', 'text': 'hidden'}]}},
            {'message': {'role': 'user', 'content': [{'type': 'text', 'text': '[runaway guard] stop'}]}},
            {'message': {'role': 'assistant', 'content': [{'type': 'thinking', 'thinking': 'private'},
                         {'type': 'text', 'text': 'answer'},
                         {'type': 'toolCall', 'name': 'bash', 'arguments': {'command': 'ls'}}]}},
            {'message': {'role': 'toolResult', 'content': [{'type': 'text', 'text': 'result'}]}},
        ]
        messages = directory / 'messages.jsonl'
        messages.write_text('\n'.join(json.dumps(r) for r in records) + '\n{bad\n', encoding='utf-8')
        warnings = []
        turns = pickup_minimax.parse_minimax(messages, lambda *args: warnings.append(args))
        self.assertEqual([t['user_text'] for t in turns], ['真实输入'])
        self.assertEqual(turns[0]['assistant_texts'], ['answer'])
        self.assertEqual(turns[0]['tool_summaries'], ['bash({"command": "ls"})'])
        self.assertEqual(turns[0]['tool_outputs'], ['result'])
        self.assertEqual(len(warnings), 1)
        self.assertEqual(self.metas()[0].title, 'File title')

    def test_missing_database_uses_manifest_fallback_without_duplicate(self):
        directory = self.root / 'v2/sessions/session'
        directory.mkdir(parents=True)
        (directory / 'manifest.json').write_text(json.dumps({'sessionId': 'mvs_file'}), encoding='utf-8')
        messages = directory / 'messages.jsonl'
        messages.write_text(json.dumps({'role': 'user', 'content': 'file prompt'}) + '\n', encoding='utf-8')
        self.assertEqual(self.metas()[0].raw_id, 'mvs_file')
        self.create_db()
        self.add_session()
        (directory / 'manifest.json').write_text(json.dumps({'sessionId': 'mvs_main'}), encoding='utf-8')
        metas = self.metas()
        self.assertEqual(len(metas), 1)
        self.assertIn('#mvs_main', str(metas[0].path))
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'raw.jsonl'
            fallback = self.root / 'v2/sessions/fallback'
            fallback.mkdir()
            (fallback / 'manifest.json').write_text(json.dumps({'sessionId': 'mvs_file'}), encoding='utf-8')
            messages = fallback / 'messages.jsonl'
            messages.write_text(json.dumps({'role': 'user', 'content': 'file prompt'}) + '\n', encoding='utf-8')
            meta = pickup.load_selected_meta('mvs_file')
            pickup.export_session(meta, output, 'raw', False, [])
            self.assertEqual(output.read_bytes(), messages.read_bytes())

    def test_symlink_roots_are_deduplicated_and_override_wins(self):
        (self.home / '.mavis').symlink_to(self.root, target_is_directory=True)
        self.assertEqual(pickup.minimax_roots(), [self.root])
        with patch.dict(os.environ, {'MINIMAX_HOME': str(self.home / 'custom')}):
            self.assertEqual(pickup.minimax_roots(), [self.home / 'custom'])

    def test_cli_list_show_read_filters_and_exports(self):
        self.create_db()
        self.add_session()
        self.add_history()
        listed = self.run_cli('list', '--agent', 'minimax')
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn('models=minimax/MiniMax-M4', listed.stdout)
        searched = self.run_cli('list', '--query', 'early prompt', '--agent', 'minimax')
        self.assertEqual(searched.returncode, 0, searched.stderr)
        self.assertIn('early prompt', searched.stdout)
        by_model = self.run_cli('list', '--agent', 'minimax', '--model', 'MiniMax-M4')
        self.assertEqual(by_model.returncode, 0, by_model.stderr)
        shown = self.run_cli('show', 'mvs_main', '--tail', '2')
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn('early answer', shown.stdout)
        read = self.run_cli('read', 'minimax:mvs_main', '--all', '--with-tools', '--max-chars', '2000')
        self.assertEqual(read.returncode, 0, read.stderr)
        self.assertIn('early answer', read.stdout)
        grep = self.run_cli('read', 'mvs_main', '--grep', 'tool output')
        self.assertEqual(grep.returncode, 0, grep.stderr)
        self.assertIn('tool output', grep.stdout)
        turns = self.run_cli('read', 'mvs_main', '--turns', '2')
        self.assertEqual(turns.returncode, 0, turns.stderr)
        self.assertIn('later prompt', turns.stdout)
        with tempfile.TemporaryDirectory() as out:
            raw = Path(out) / 'raw.jsonl'
            markdown = Path(out) / 'out.md'
            result = self.run_cli('export', 'mvs_main', '--format', 'raw', '-o', str(raw))
            self.assertEqual(result.returncode, 0, result.stderr)
            rows = [json.loads(line) for line in raw.read_text(encoding='utf-8').splitlines()]
            self.assertEqual(rows[0], {'type': 'session', 'session_id': 'mvs_main'})
            self.assertEqual(len(rows), 6)
            self.assertEqual(rows[-1]['role'], 'assistant')
            result = self.run_cli('export', 'mvs_main', '--with-tools', '-o', str(markdown))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('tool output', markdown.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
