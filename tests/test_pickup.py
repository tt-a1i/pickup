import contextlib
from contextlib import closing
import importlib.util
import io
import json
import os
from pathlib import Path, PureWindowsPath
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location('pickup', SCRIPTS / 'pickup.py')
p = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = p
spec.loader.exec_module(p)


class WindowsPathTests(unittest.TestCase):
    def test_antigravity_workspaces_decode_drives_escapes_and_unc_shares(self):
        cases = {
            '["file:///c%3A/Users/foo/Some%20Project%23"]': 'c:/Users/foo/Some Project#',
            'file:///C:/Users/foo/proj': 'C:/Users/foo/proj',
            'file://server/share/folder': '//server/share/folder',
            'file:///home/user/%E6%9C%83%E8%A9%B1': '/home/user/會話',
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(p.antigravity_workspace(value), expected)

    def test_windows_record_keys_ignore_drive_case_and_separator_style(self):
        with patch.object(p, 'HOME', PureWindowsPath(r'C:\Users\Foo')):
            native = p.record_key(PureWindowsPath(r'C:\Users\Foo\.codex\sessions\rollout.jsonl'))
            mixed = p.record_key(PureWindowsPath('c:/users/foo/.CODEX/Sessions/rollout.jsonl'))
            external = p.record_key(PureWindowsPath('d:/users/foo/.codex/sessions/rollout.jsonl'))
        self.assertEqual(native, mixed)
        self.assertNotEqual(native, external)

    def test_windows_devin_discovery_checks_both_appdata_roots_and_respects_home(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'profile'
            local = home / 'redirected local'
            roaming = home / 'redirected roaming'
            for root, sid in ((local, 'local'), (roaming, 'roaming'),
                              (home / '.local/share', 'unix-style'),
                              (Path(temp) / 'external appdata', 'outside')):
                db = root / 'devin/cli/sessions.db'
                db.parent.mkdir(parents=True)
                with closing(sqlite3.connect(db)) as connection, connection:
                    connection.execute('CREATE TABLE sessions (id, working_directory, title, last_activity_at, hidden)')
                    connection.execute('INSERT INTO sessions VALUES (?, ?, ?, ?, ?)',
                                       (sid, r'C:\Users\Foo\Project', '会话', 1700000000, 0))
            env = {'LOCALAPPDATA': str(local), 'APPDATA': str(roaming)}
            with patch.object(p, 'IS_WINDOWS', True), patch.object(p, 'HOME', home), patch.dict(os.environ, env, clear=True):
                self.assertEqual({meta.raw_id for meta in p.discover_all(['devin'])}, {'local', 'roaming', 'unix-style'})
                os.environ.update(LOCALAPPDATA=str(Path(temp) / 'external appdata'), APPDATA=str(Path(temp) / 'external appdata'))
                self.assertEqual([meta.raw_id for meta in p.discover_all(['devin'])], ['unix-style'])

    def test_windows_output_validation_rejects_device_names_and_streams(self):
        for value in (r'C:\Exports\NUL.md', r'C:\AUX\out.md', r'C:\Exports\out.md:stream',
                      r'C:\Exports\out.md.', r'C:\Exports\COM¹.jsonl'):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'Invalid Windows output path'):
                p.validate_windows_destination(PureWindowsPath(value))
        p.validate_windows_destination(PureWindowsPath(r'C:\Exports\..\New Folder\会话.md'))


class SelectionTests(unittest.TestCase):
    def meta(self, sid='target', mtime=1):
        return p.SessionMeta('codex:' + sid, 'codex', sid, Path('/unused'), mtime)

    def test_no_query_lists_without_loading_overview(self):
        m = self.meta()
        turn = p.Turn(1, '', 'a real prior request')
        output = io.StringIO()
        with patch.object(sys, 'argv', ['pickup']), patch.object(p, 'discover_all', return_value=[m]), patch.object(p, 'parse_session', return_value=([turn], [])), contextlib.redirect_stdout(output):
            self.assertEqual(p.main(), 0)
        self.assertIn('codex:target', output.getvalue())
        self.assertNotIn('All User Prompts Outline', output.getvalue())

    def test_exact_caller_excluded_but_other_pickup_history_kept(self):
        own, prior = self.meta('own', 2), self.meta('prior')
        with patch.dict(os.environ, {'CODEX_THREAD_ID': 'own'}, clear=True), patch.object(p, 'parse_session', return_value=([p.Turn(1, '', '/pickup')], [])):
            found = p.find_matching_sessions([own, prior], None)
        self.assertEqual([m.raw_id for m, _, _ in found], ['prior'])

    def test_candidate_preview_handles_wrappers_without_rewriting_turns(self):
        event = '<TASK-NOTIFICATION id="1"><task-notification>nested</task-notification></TASK-NOTIFICATION>'
        review = '<USER_ACTION>\n<Context>User initiated a review task.</Context></USER_ACTION>'
        other = '<user_action><action>explain</action>Quote: User initiated a review task</user_action>'
        explicit_other = review.replace('</USER_ACTION>', '<action>explain</action></USER_ACTION>')
        for agent, prompts, expected in [
                ('claude', [], ''), ('claude', [' ', event, '<bash-input/>'], ''),
                ('claude', ['question', '<command-name>/run</command-name>', event, '\t'], 'question'),
                ('claude', ['question', '<SyStEm_MeSsAgE>internal</SyStEm_MeSsAgE>'], 'question'),
                ('claude', [event + '<local-command-stdout>ok</local-command-stdout> Real question?'], 'Real question?'),
                ('claude', ['<local-commandant>real</local-commandant>'], '<local-commandant>real</local-commandant>'),
                ('codex', [review], '[Codex review]'), ('codex', [other], p.one_line(other, 70)),
                ('codex', [explicit_other], p.one_line(explicit_other, 70)),
                ('codex', ['<user_action><action>review</action></user_action>'], '[Codex review]'),
                ('claude', [review], p.one_line(review, 70)), ('codex', [event], p.one_line(event, 70))]:
            with self.subTest(agent=agent, prompts=prompts):
                turns = [p.Turn(i, '', prompt) for i, prompt in enumerate(prompts, 1)]
                turns.append(p.Turn(99, '', 'off branch', off_branch=True))
                self.assertEqual(p.format_last_prompt(turns, agent), expected)
                self.assertEqual([turn.user_text for turn in turns[:-1]], prompts)

    def test_claude_uses_explicit_local_id_instead_of_remote_id(self):
        with patch.dict(os.environ, {'CLAUDE_SESSION_ID': 'local-id',
                                     'CLAUDE_CODE_BRIDGE_SESSION_ID': 'session_remote'}, clear=True):
            self.assertEqual(p.caller_session_ids(), {'local-id'})

    def test_old_match_beyond_previous_search_cap(self):
        with tempfile.TemporaryDirectory() as directory:
            files = []
            for i in range(305):
                file = Path(directory) / str(i)
                file.write_text('needle' if i == 304 else 'other', encoding='utf-8')
                meta = self.meta(str(i))
                meta.path = file
                files.append(meta)
            with patch.dict(os.environ, {}, clear=True), patch.object(p, 'parse_session', side_effect=lambda meta, **kw: ([p.Turn(1, '', meta.path.read_text(encoding='utf-8'))], [])):
                found = p.find_matching_sessions(files, 'needle')
            self.assertEqual(found[0][0].raw_id, '304')

    def test_seconds_and_milliseconds_dates_agree(self):
        self.assertEqual(p.fmt_ts(1794800000), p.fmt_ts(1794800000000))
        self.assertEqual(p.fmt_ts(10**30), "")

    def test_ambiguous_short_id_rejected(self):
        with self.assertRaises(ValueError):
            p.resolve_by_id([self.meta('abcd1'), self.meta('abcd2')], 'codex:abcd')

    def test_explicit_full_id_resolves(self):
        target = self.meta('abcd1')
        self.assertIs(p.resolve_by_id([target, self.meta('abcd2')], 'abcd1'), target)


class HistoryRegressionTests(unittest.TestCase):
    def write(self, directory, agent, rows, name='history.jsonl'):
        path = Path(directory) / name
        path.write_text('\n'.join(json.dumps(row, ensure_ascii=True) for row in rows), encoding='utf-8')
        return p.SessionMeta(agent + ':test', agent, 'test', path, 1)

    def codex_message(self, role, text, **extra):
        return dict(type='response_item', payload=dict(type='message', role=role,
                    content=[dict(type='input_text' if role == 'user' else 'output_text', text=text)]), **extra)

    def test_search_finds_escaped_chinese_and_rejects_unrelated_fields(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            meta = self.write(directory, 'codex', [self.codex_message('user', '中文关键词', unrelated='phantomword')])
            self.assertEqual(len(p.find_matching_sessions([meta], '中文关键词')), 1)
            self.assertEqual(p.find_matching_sessions([meta], 'phantomword'), [])

    def test_unreadable_session_does_not_hide_other_matches(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            good = self.write(directory, 'codex', [self.codex_message('user', 'needle')])
            missing = p.SessionMeta('codex:missing', 'codex', 'missing', Path(directory) / 'gone.jsonl', 2)
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                matches = p.find_matching_sessions([missing, good], 'needle')
            self.assertEqual([meta.raw_id for meta, _, _ in matches], ['test'])
            self.assertIn('codex:missing', errors.getvalue())

    def test_search_accepts_words_across_metadata_and_dialogue(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            meta = self.write(directory, 'codex', [self.codex_message('user', 'needle')])
            self.assertEqual(len(p.find_matching_sessions([meta], 'codex needle')), 1)

    def test_matching_codex_file_skips_reasoning_and_unrelated_tool_payloads(self):
        rows = [
            self.codex_message('user', 'question'),
            dict(type='response_item', payload=dict(type='reasoning', encrypted_content='needle' * 10_000)),
            dict(type='response_item', payload=dict(type='function_call_output', output='directory entry' * 10_000)),
            self.codex_message('assistant', 'needle in the answer'),
        ]
        lines = [json.dumps({'timestamp': '2025-05-01T09:00:00Z', **row},
                            separators=(',', ':')).encode() for row in rows]
        meta = p.SessionMeta('codex:test', 'codex', 'test', Path('/unused'), 1)
        with patch.object(p.json, 'loads', wraps=json.loads) as decode:
            turns, _ = p.parse_codex_records(meta, lines, search_only=True, prefilter=p.QueryPrefilter('needle'))
        self.assertEqual(decode.call_count, 2)
        self.assertEqual(turns[0].assistant_texts, ['needle in the answer'])

    def test_antigravity_search_and_read_share_full_history(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            rows = [dict(type='USER_INPUT', content='original')]
            meta = self.write(directory, 'antigravity', rows, 'transcript.jsonl')
            self.write(directory, 'antigravity', rows + [dict(type='USER_INPUT', content='full-only needle')], 'transcript_full.jsonl')
            matches = p.find_matching_sessions([meta], 'needle')
            self.assertEqual(len(matches), 1)
            self.assertEqual(len(matches[0][1]), len(p.parse_session(meta, use_full=True)[0]))

    def test_grep_shows_context_around_late_assistant_hit(self):
        meta = p.SessionMeta('codex:test', 'codex', 'test', Path('/unused'), 1)
        turn = p.Turn(1, '', 'request', assistant_texts=['x' * 1300 + 'before needle after'])
        result = p.render_read_turns(meta, [turn], None, False, 'needle', False, 60000)
        self.assertIn('before needle after', result)

    def test_pi_candidates_have_unique_resolvable_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            root = home / '.pi/agent/sessions/project'
            root.mkdir(parents=True)
            for suffix in ('1', '2'):
                sid = '12345678-0000-0000-0000-00000000000' + suffix
                (root / ('2026-11-16_' + sid + '.jsonl')).write_text(
                    json.dumps(dict(type='session', id=sid, cwd='/example')), encoding='utf-8')
            with patch.object(p, 'HOME', home), patch.dict(os.environ, {}, clear=True):
                sessions = p.discover_pi()
            self.assertEqual(len({meta.uid for meta in sessions}), 2)
            for meta in sessions:
                self.assertIs(p.resolve_by_id(sessions, meta.uid), meta)

    def test_pi_discovery_uses_header_id_for_custom_filenames(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            root = home / '.pi/agent/sessions/project'
            root.mkdir(parents=True)
            (root / 'custom.jsonl').write_text(json.dumps(dict(type='session', id='header-session-id')), encoding='utf-8')
            with patch.object(p, 'HOME', home), patch.dict(os.environ, {}, clear=True):
                sessions = p.discover_pi()
            self.assertEqual(sessions[0].raw_id, 'header-session-id')
            self.assertEqual(sessions[0].uid, 'pi:header-session-id')

    def test_claude_and_qoder_text_block_tool_results(self):
        for agent in ('claude', 'qoder'):
            with self.subTest(agent=agent), tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
                rows = [dict(type='user', message=dict(content='request')),
                        dict(type='user', message=dict(content=[dict(type='tool_result', content='string output')])),
                        dict(type='user', message=dict(content=[dict(type='tool_result', content=[
                            dict(type='text', text='array needle'),
                            dict(type='image', source=dict(data='image-only')),
                            dict(type='text', text='second block')])]))]
                meta = self.write(directory, agent, rows)
                turns, _ = p.parse_session(meta)
                self.assertEqual(len(turns), 1)
                self.assertEqual(turns[0].tool_outputs, ['string output', 'array needle\nsecond block'])
                self.assertEqual(len(p.find_matching_sessions([meta], 'needle')), 1)
                self.assertEqual(p.find_matching_sessions([meta], 'image-only'), [])
                result = p.render_read_turns(meta, turns, None, True, None, True, 60000)
                self.assertIn('array needle', result)

    def test_pi_broken_chain_is_not_a_summary_only_candidate(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            meta = self.write(directory, 'pi', [dict(type='session', id='pi-session'),
                dict(type='message', id='a', parentId='missing', message=dict(role='user', content=[]))])
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(p.find_matching_sessions([meta], None), [])
                self.assertEqual(p.find_matching_sessions([meta], 'broken'), [])
            self.assertEqual(meta.status, 'UNREADABLE')

    def test_pi_summary_only_history_can_be_found_and_opened(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            meta = self.write(directory, 'pi', [dict(type='session', id='pi-session'),
                dict(type='compaction', id='a', parentId=None, summary='summary needle')])
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                self.assertEqual(len(p.find_matching_sessions([meta], 'needle')), 1)
                self.assertEqual(len(p.find_matching_sessions([meta], None)), 1)
                turns, notes = p.parse_session(meta)
            self.assertEqual(errors.getvalue(), '')
            self.assertEqual(turns, [])
            overview = p.render_session_overview(meta, turns, notes)
            self.assertIn('summary needle', overview)
            grep = p.render_read_turns(meta, turns, None, False, 'needle', False, 60000, notes=notes)
            self.assertIn('summary needle', grep)

    def test_pi_search_and_read_only_active_branch(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            def message(node_id, parent, role, text):
                return dict(type='message', id=node_id, parentId=parent,
                            message=dict(role=role, content=[dict(type='text', text=text)]))
            rows = [dict(type='session', id='pi-session'),
                    message('a', None, 'user', 'request'),
                    message('b', 'a', 'assistant', 'abandoned-answer'),
                    dict(type='compaction', id='c', parentId='a', summary='prior context'),
                    message('d', 'c', 'assistant', 'active-answer')]
            meta = self.write(directory, 'pi', rows)
            turns, notes = p.parse_session(meta)
            self.assertEqual(len(turns), 1)
            self.assertEqual(turns[0].assistant_texts, ['active-answer'])
            self.assertIn('prior context', notes[0])
            self.assertEqual(len(p.find_matching_sessions([meta], 'prior context')), 1)
            excerpt = p.render_read_turns(meta, turns, None, False, 'prior context', False, 60000, notes=notes)
            self.assertIn('prior context', excerpt)
            self.assertNotIn('No dialogue', excerpt)
            self.assertEqual(excerpt.count('**Session Note**'), 1)
            self.assertEqual(p.find_matching_sessions([meta], 'abandoned-answer'), [])
            self.assertEqual(len(p.find_matching_sessions([meta], 'active-answer')), 1)
            shown = p.render_read_turns(meta, turns, None, True, None, False, 60000)
            self.assertIn('active-answer', shown)
            self.assertNotIn('abandoned-answer', shown)

    def test_pi_tool_result_is_searchable_and_visible(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            rows = [dict(type='message', message=dict(role='user', content=[dict(type='text', text='request')])),
                    dict(type='message', message=dict(role='toolResult', isError=True,
                         content=[dict(type='text', text='build needle failed')]))]
            meta = self.write(directory, 'pi', rows)
            turns, _ = p.parse_session(meta)
            self.assertEqual(turns[0].tool_outputs, ['build needle failed'])
            self.assertEqual(turns[0].errors, ['build needle failed'])
            self.assertEqual(len(p.find_matching_sessions([meta], 'needle')), 1)
            result = p.render_read_turns(meta, turns, None, True, None, True, 60000)
            self.assertIn('build needle failed', result)


if __name__ == '__main__':
    unittest.main()
