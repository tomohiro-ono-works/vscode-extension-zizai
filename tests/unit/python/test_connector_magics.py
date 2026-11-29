
"""Notebook connector magics exercise the real IPython dispatcher without network calls."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from IPython.core.interactiveshell import InteractiveShell
import pandas as pd
from traitlets.config import Config

from zizai.forms import create_form


CONNECTORS = Path(__file__).resolve().parents[3] / 'connectors'


class ConnectorMagicTests(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(TemporaryDirectory(prefix='zizai-sql-magic-'))
        self.root = Path(scratch)
        self.shell = InteractiveShell(
            ipython_dir=scratch, config=Config({'HistoryManager': {'hist_file': ':memory:'}}))
        self.addCleanup(self.shell.history_manager.end_session)
        self.shell.run_line_magic('load_ext', 'ziz.forms')
        self.frame = pd.DataFrame({'value': [1]})

    def test_form_shortcuts_select_the_requested_connector(self):
        for name, connector in (('bq', 'bigquery'), ('duck', 'duckdb'),
                                ('csv', 'csv'), ('excel', 'excel')):
            with self.subTest(name=name), patch('zizai.forms.show_form') as show:
                self.assertIsNone(self.shell.find_line_magic(f'zizai_{name}'))
                self.shell.run_line_magic(name, '')
                show.assert_called_once_with(connector=connector)
                form = create_form(CONNECTORS, connector=connector)
                try:
                    self.assertEqual(form.connector.value, connector)
                    self.assertIsNone(form.action.value)
                finally:
                    form.close()
        with patch('zizai.forms.show_form') as show:
            self.shell.run_cell_magic('excel', '', '# フォーム表示\n')
            show.assert_called_once_with(connector='excel')
        with self.assertRaisesRegex(ValueError, 'フォーム'):
            self.shell.run_cell_magic('csv', '', 'SELECT 1')

    def test_direct_sql_form_generates_a_runnable_magic_with_its_own_connection(self):
        query = "SELECT 1 AS value\n-- notebook query\n"
        database = (self.root / "sample db.duckdb").as_posix()
        cases = (
            ('bigquery', 'project_id', 'test-project', 'bq', '--project-id', 'zizai_bq_project'),
            ('duckdb', 'db_file', database, 'duck', '--db-file', 'zizai_duck_db'),
        )
        for connector, field, target, magic, option, namespace_name in cases:
            with self.subTest(connector=connector):
                form = create_form(CONNECTORS, connector=connector)
                self.addCleanup(form.close)
                form.action.value = 'execute_sql'
                form.field_widgets[field].value = target
                form.field_widgets['sql'].value = query
                form.field_widgets['output_target'].value = 'df'
                run = Mock(return_value=self.frame)
                self.shell.user_ns[namespace_name] = 'unrelated-target'
                with patch.dict(sys.modules, {connector + '_connector': SimpleNamespace(execute_sql=run)}):
                    form.generate_button.click()
                    self.assertEqual(form.result, f'%%{magic} {option} "{target}" > df\n' + query)
                    run.assert_not_called()
                    self.shell.run_cell(form.result).raise_error()
                    run.assert_called_once_with(target, query)
                self.assertIs(self.shell.user_ns['df'], self.frame)
                self.assertEqual(self.shell.user_ns[namespace_name], 'unrelated-target')

    def test_bigquery_displays_assigns_and_exports(self):
        query = 'SELECT 1 AS value\n'
        run = Mock(return_value=self.frame)
        self.shell.user_ns['zizai_bq_project'] = 'test-project'
        with patch.dict(sys.modules, bigquery_connector=SimpleNamespace(execute_sql=run)):
            self.assertIs(self.shell.run_cell_magic('bq', '', query), self.frame)
            self.shell.run_cell_magic('bq', '> df', query)
            self.assertIs(self.shell.user_ns['df'], self.frame)
            for extension, read in (('csv', pd.read_csv), ('xlsx', pd.read_excel)):
                path = self.root / f'結果 data.{extension}'
                self.shell.run_cell_magic('bq', f'> "{path}"', query)
                pd.testing.assert_frame_equal(read(path), self.frame)
            self.assertEqual(run.call_count, 4)
            run.assert_called_with('test-project', query)

    def test_bigquery_line_magic_starts_three_files_concurrently_by_default(self):
        paths = [self.root / f'集計 {number}.sql' for number in range(4)]
        for number, path in enumerate(paths):
            path.write_text(f'SELECT {number} + {{加算}}', encoding='utf-8-sig')
        self.shell.user_ns['加算値'] = 10
        all_started = Barrier(3)

        def execute(project, query):
            self.assertEqual(project, 'test-project')
            if query != 'SELECT 3 + 10':
                all_started.wait(timeout=5)
            return query

        run = Mock(side_effect=execute)
        arguments = ['%bq --project-id "test-project" --param:加算=$加算値',
                     *(f'  "{path}"' for path in paths), '  > results']
        continued = ' ' + chr(92) + '\n'
        with (patch.dict(sys.modules, bigquery_connector=SimpleNamespace(execute_sql=run)),
              patch('zizai.core.sql_files.ThreadPoolExecutor', wraps=ThreadPoolExecutor) as pool):
            self.shell.run_cell(continued.join(arguments)).raise_error()
        pool.assert_called_once_with(max_workers=3)
        self.assertEqual(list(self.shell.user_ns['results'].items()),
                         [(str(path), f'SELECT {i} + 10') for i, path in enumerate(paths)])

    def test_duckdb_line_magic_can_run_file_jobs_serially(self):
        paths = [self.root / f'query-{number}.sql' for number in range(3)]
        for number, path in enumerate(paths):
            path.write_text(f'SELECT {number}', encoding='utf-8')
        database = self.root / 'source.duckdb'
        self.shell.user_ns['zizai_duck_db'] = database
        run = Mock(side_effect=lambda _, sql: sql)
        arguments = '--max-threads 1 ' + ' '.join(f'--sql-file "{path}"' for path in paths)
        with (patch.dict(sys.modules, duckdb_connector=SimpleNamespace(execute_sql=run)),
              patch('zizai.core.sql_files.ThreadPoolExecutor', wraps=ThreadPoolExecutor) as pool):
            result = self.shell.run_line_magic('duck', arguments)
        pool.assert_called_once_with(max_workers=1)
        queries = [f'SELECT {number}' for number in range(3)]
        self.assertEqual(list(result.values()), queries)
        self.assertEqual([call.args for call in run.call_args_list], [(database, sql) for sql in queries])

    def test_duckdb_accepts_positional_paths_with_interleaved_options(self):
        (self.root / 'sales.sql').write_text('SELECT 1', encoding='utf-8')
        (self.root / '集計 表.sql').write_text('SELECT 2', encoding='utf-8')
        self.shell.user_ns['zizai_duck_db'] = self.root / 'source.duckdb'
        run = Mock(side_effect=lambda _, sql: sql)
        with chdir(self.root), patch.dict(sys.modules, duckdb_connector=SimpleNamespace(execute_sql=run)):
            self.shell.run_cell('%duck sales.sql --max-threads 2 "集計 表.sql" > results').raise_error()
        self.assertEqual(list(self.shell.user_ns['results'].items()),
                         [('sales.sql', 'SELECT 1'), ('集計 表.sql', 'SELECT 2')])

    def test_invalid_file_batches_never_start_queries(self):
        source = self.root / 'one.sql'
        source.write_text('SELECT 1', encoding='utf-8')
        empty = self.root / 'empty.sql'
        empty.touch()
        self.shell.user_ns['zizai_bq_project'] = 'test-project'
        run = Mock(return_value=self.frame)
        option = f'--sql-file "{source}"'
        with patch.dict(sys.modules, bigquery_connector=SimpleNamespace(execute_sql=run)):
            for arguments, error in (
                (f'{option} --max-threads 0', ValueError),
                (f'{option} --max-threads 2 --max-threads 3', ValueError),
                (f'{option} --sql-file "{self.root / "missing.sql"}"', FileNotFoundError),
                (f'{option} --sql-file "{empty}"', ValueError),
                (f'{option} {option}', ValueError),
                (f'{option} --sql-file "{empty}" > result.csv', ValueError),
            ):
                with self.subTest(arguments=arguments), self.assertRaises(error):
                    self.shell.run_line_magic('bq', arguments)
        run.assert_not_called()

    def test_batch_error_identifies_the_file_and_preserves_existing_result(self):
        good = self.root / 'good.sql'
        bad = self.root / 'bad.sql'
        good.write_text('SELECT 1', encoding='utf-8')
        bad.write_text('INVALID', encoding='utf-8')
        self.shell.user_ns['zizai_bq_project'] = 'test-project'
        self.shell.user_ns['results'] = self.frame
        run = Mock(side_effect=[self.frame, ValueError('bad SQL')])
        arguments = f'--sql-file "{good}" --sql-file "{bad}" --max-threads 1 > results'
        with patch.dict(sys.modules, bigquery_connector=SimpleNamespace(execute_sql=run)):
            with self.assertRaisesRegex(RuntimeError, 'bad.sql') as raised:
                self.shell.run_line_magic('bq', arguments)
        self.assertIsInstance(raised.exception.__cause__, ValueError)
        self.assertIs(self.shell.user_ns['results'], self.frame)

    def test_one_sql_file_returns_a_dataframe_and_supports_file_output(self):
        source = self.root / 'one.sql'
        source.write_text('SELECT 1', encoding='utf-8')
        target = self.root / '結果.csv'
        self.shell.user_ns['zizai_bq_project'] = 'test-project'
        run = Mock(return_value=self.frame)
        args = f'"{source}"'
        with patch.dict(sys.modules, bigquery_connector=SimpleNamespace(execute_sql=run)):
            self.assertIs(self.shell.run_line_magic('bq', args), self.frame)
            self.assertEqual(self.shell.run_line_magic('bq', f'{args} > "{target}"'), str(target))
            with self.assertRaises(FileExistsError):
                self.shell.run_line_magic('bq', f'{args} > "{target}"')
        pd.testing.assert_frame_equal(pd.read_csv(target), self.frame)
        self.assertEqual(run.call_count, 2)

    def test_sql_parameters_expand_literals_and_notebook_variables(self):
        self.shell.user_ns['件数'] = 10
        run = Mock(return_value=self.frame)
        with patch.dict(sys.modules, bigquery_connector=SimpleNamespace(execute_sql=run)):
            self.shell.run_cell('\n'.join((
                '%%bq --param:店舗="東京 本店" \\',
                '  --project-id "test-project" \\',
                '  --param:上限=$件数 --param:そのまま="{上限}" > df',
                "SELECT '{店舗}' AS store, {上限} AS n, '{そのまま}' AS raw, '{2}' AS quantifier",
                '',
            ))).raise_error()
        run.assert_called_once_with(
            'test-project', "SELECT '東京 本店' AS store, 10 AS n, '{上限}' AS raw, '{2}' AS quantifier\n",
        )
        self.assertIs(self.shell.user_ns['df'], self.frame)

    def test_invalid_parameters_do_not_run_sql(self):
        self.shell.user_ns['zizai_bq_project'] = 'test-project'
        run = Mock(return_value=self.frame)
        with patch.dict(sys.modules, bigquery_connector=SimpleNamespace(execute_sql=run)):
            for arguments, message in (
                ('--param:x=$missing', '未定義'),
                ('--param:x=1 --param:x=2', '重複'),
                ('--param:x', '--param:'),
                ('--param:x="missing quote', '--param:'),
            ):
                with self.subTest(arguments=arguments), self.assertRaisesRegex(ValueError, message):
                    self.shell.run_cell_magic('bq', arguments, 'SELECT {x}')
        run.assert_not_called()

    def test_vec_searches_a_database_file_with_one_multiline_query(self):
        import numpy as np

        folder = self.root / '日本語 DB'
        query = '商品の返品方法を知りたい。\n返送料は誰が負担しますか？'
        with patch.object(sys, 'path', [str(CONNECTORS / 'vector'), *sys.path]):
            import vector_connector

            with patch.object(vector_connector, '_encode', return_value=np.array([[1., 0.], [0., 1.]])):
                vector_connector.embedding_vector_db(
                    folder, '利用案内', pd.DataFrame({'id': ['returns', 'delivery'], 'text': ['返品のご案内', '配送のご案内']}),
                )
            database = (folder / '利用案内.vector.duckdb').as_posix()
            for arguments in (f'"{database}"', f'"{database}" 利用案内', f'"{database}" \\\n  利用案内'):
                with self.subTest(arguments=arguments):
                    with patch.object(vector_connector, '_encode', return_value=np.array([[1., 0.]])) as embed:
                        result = self.shell.run_cell(f'%%vec {arguments}\n{query}\n')
                        result.raise_error()
                    embed.assert_called_once_with(vector_connector.DEFAULT_MODEL_NAME, [query], query=True)
                    self.assertEqual(result.result['id'].tolist(), ['returns', 'delivery'])

    def test_vec_resolves_a_collection_name_in_the_vector_connector_default_folder(self):
        search = Mock(return_value=self.frame)
        vector_dir = self.root / 'registered' / 'vector'
        connector = SimpleNamespace(__file__=str(vector_dir / 'vector_connector.py'), search_vector_db=search)
        with patch.dict(sys.modules, vector_connector=connector):
            self.assertIs(self.shell.run_cell_magic('vec', '利用案内', '問い合わせ窓口'), self.frame)
        search.assert_called_once_with(vector_dir / 'config' / 'vector-db', '利用案内', '問い合わせ窓口')

    def test_vec_rejects_a_collection_that_does_not_match_the_selected_file(self):
        search = Mock(return_value=self.frame)
        database = (self.root / '利用案内.vector.duckdb').as_posix()
        with patch.dict(sys.modules, vector_connector=SimpleNamespace(search_vector_db=search)):
            with self.assertRaisesRegex(ValueError, '一致'):
                self.shell.run_cell_magic('vec', f'"{database}" 返品FAQ', '問い合わせ窓口')
        search.assert_not_called()

    def test_rejects_bad_destinations_and_missing_connection_before_query(self):
        run = Mock(return_value=self.frame)
        with patch.dict(sys.modules, bigquery_connector=SimpleNamespace(execute_sql=run)):
            with self.assertRaisesRegex(ValueError, 'zizai_bq_project'):
                self.shell.run_cell_magic('bq', '', 'SELECT 1')
            self.shell.user_ns['zizai_bq_project'] = 'test-project'
            existing = self.root / 'existing.csv'
            existing.write_text('saved', encoding='utf-8')
            for target, error in (('file.txt', ValueError), ('class', ValueError), (existing, FileExistsError)):
                with self.subTest(target=target), self.assertRaises(error):
                    self.shell.run_cell_magic('bq', f'> {target}', 'SELECT 1')
            run.assert_not_called()
            self.assertEqual(existing.read_text(encoding='utf-8'), 'saved')

    def test_duckdb_uses_the_registered_database_connector(self):
        import duckdb
        import importlib.util

        path = self.root / 'source.duckdb'
        with duckdb.connect(str(path)) as connection:
            connection.execute('CREATE TABLE records AS SELECT 1 AS value')
        self.shell.user_ns['zizai_duck_db'] = path
        location = CONNECTORS / 'duckdb/duckdb_connector.py'
        spec = importlib.util.spec_from_file_location('duckdb_connector', location)
        connector = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(connector)
        with patch.dict(sys.modules, duckdb_connector=connector):
            self.shell.run_cell_magic('duck', '> df', 'SELECT value FROM records')
            self.shell.run_cell('%%duck --param:increment=2 \\\n'
                                '  > df_params\n'
                                'SELECT value + {increment} AS value FROM records\n').raise_error()
            first, second = self.root / 'first.sql', self.root / 'second.sql'
            first.write_text("SELECT value, current_setting('lock_configuration') AS locked, "
                             "current_setting('enable_external_access') AS external_access FROM records",
                             encoding='utf-8')
            second.write_text('SELECT value + 4 AS value FROM records', encoding='utf-8')
            args = f'"{first}" "{second}"'
            frames = self.shell.run_line_magic('duck', args)
            self.assertEqual({key: frame['value'].tolist() for key, frame in frames.items()},
                             {str(first): [1], str(second): [5]})
            self.assertEqual(frames[str(first)]['locked'].tolist(), [True])
            self.assertEqual(frames[str(first)]['external_access'].tolist(), [False])
        self.assertEqual(self.shell.user_ns['df']['value'].to_list(), [1])
        self.assertEqual(self.shell.user_ns['df_params']['value'].to_list(), [3])
