from contextlib import closing
import json
import os
import sqlite3
import sys
import tempfile
import unittest
import warnings
from pathlib import Path, PureWindowsPath
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import pickup_extra as extra


class ReadersTest(unittest.TestCase):
    def test_sqlite_readonly_uris_escape_windows_drive_and_filename(self):
        for path, expected in (
            (PureWindowsPath(r'C:\Users\A B\records#1?.db'), 'file:///C:/Users/A%20B/records%231%3F.db'),
            (PureWindowsPath(r'\\server\share\records #1.db'), 'file:////server/share/records%20%231.db'),
        ):
            with self.subTest(path=path), warnings.catch_warnings(), patch.object(extra, 'Path') as path_factory, \
                    patch.object(sqlite3, 'connect') as connect:
                warnings.filterwarnings('ignore', message=r'pathlib.PurePath.as_uri\(\) is deprecated',
                                        category=DeprecationWarning)
                path_factory.return_value.resolve.return_value = path
                extra.open_readonly_db(str(path))
                path_factory.assert_called_once_with(str(path))
                connect.assert_called_once_with(expected + '?mode=ro', uri=True, timeout=0.2)

    def test_sqlite_special_characters_open_a_real_database_read_only(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / ('记录 # %.db' if os.name == 'nt' else '记录 # ? %.db')
            with closing(sqlite3.connect(db)) as connection, connection:
                connection.execute('CREATE TABLE test (value)')
                connection.execute('INSERT INTO test VALUES (42)')
            with closing(extra.open_readonly_db(db)) as connection:
                self.assertEqual(connection.execute('SELECT value FROM test').fetchone(), (42,))
                with self.assertRaisesRegex(sqlite3.OperationalError, 'readonly'):
                    connection.execute('INSERT INTO test VALUES (43)')

    def test_antigravity_invalid_step_offsets_fall_back_to_chunk_text(self):
        for offsets in ('{}', '{"0": [1, 0]}', '[{}]', '[[1]]', '[[1, 0], [2, 2]]',
                        '[[true, 0]]', '["10"]', 'null'):
            with self.subTest(offsets=offsets):
                self.assertEqual(extra._indexed_steps(' 一问 ', offsets, 7), [(7, '一问')])

    def test_kimi_uses_committed_messages_not_replayed_events(self):
        with tempfile.TemporaryDirectory() as temp:
            session = Path(temp) / 'wd_project' / 'session_abc'
            main = session / 'agents' / 'main'
            main.mkdir(parents=True)
            (session / 'state.json').write_text(json.dumps({'id': 'abc', 'cwd': '/project', 'title': 'test'}), encoding='utf-8')
            def msg(role, content, **fields):
                return {'type': 'agent.message.appended', 'time': 1700000000000, 'message': {'message': {'role': role, 'content': [{'type': 'text', 'text': content}], **fields}}}
            records = [msg('user', 'question'), {'type': 'context.append_loop_event', 'event': {'type': 'content.part', 'part': {'type': 'text', 'text': 'duplicate'}}}, msg('assistant', 'answer', toolCalls=[{'name': 'Shell', 'arguments': '{"cmd":"ls"}'}]), msg('tool', 'result')]
            (main / 'wire.jsonl').write_text('\n'.join(map(json.dumps, records)), encoding='utf-8')
            self.assertEqual(extra.discover_kimi(temp)[0]['raw_id'], 'abc')
            turns = extra.parse_kimi(session)
            self.assertEqual(turns[0]['assistant_texts'], ['answer'])
            self.assertEqual(turns[0]['tool_outputs'], ['result'])
            self.assertTrue(turns[0]['tool_summaries'][0].startswith('Shell('))

    def test_devin_follows_active_branch(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / 'sessions.db'
            with closing(sqlite3.connect(db)) as c, c:
                c.executescript('CREATE TABLE sessions (id TEXT, working_directory TEXT, title TEXT, last_activity_at INTEGER, hidden INTEGER, main_chain_id INTEGER); CREATE TABLE message_nodes (session_id TEXT, node_id INTEGER, parent_node_id INTEGER, chat_message TEXT, created_at INTEGER);')
                c.execute('INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)', ('s', '/project', 'test', 1700000000, 0, 3))
                for node, parent, message in [(1, None, {'role': 'user', 'content': 'question', 'metadata': {'is_user_input': True}}), (2, 1, {'role': 'assistant', 'content': 'abandoned'}), (3, 1, {'role': 'assistant', 'content': 'active'})]:
                    c.execute('INSERT INTO message_nodes VALUES (?, ?, ?, ?, ?)', ('s', node, parent, json.dumps(message), 1700000000))
            item = extra.discover_devin(db)[0]
            self.assertEqual(extra.parse_devin(item['path'])[0]['assistant_texts'], ['active'])

if __name__ == '__main__':
    unittest.main()
