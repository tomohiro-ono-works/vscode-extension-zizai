"""Exercise the short setup cells without installing packages or writing user settings."""

import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[3]
NOTEBOOK = REPO / 'examples' / 'setup-zizai.ipynb'


class SetupNotebookTests(unittest.TestCase):
    def test_notebook_calls_setup_helpers_in_order(self):
        cells = {cell['id']: ''.join(cell['source'])
                 for cell in json.loads(NOTEBOOK.read_bytes())['cells']}

        def run_cell(name):
            exec(compile(cells[name], name, 'exec'), namespace)

        # The alternate environment option allows using the test interpreter as-is.
        cells['setup-settings'] = cells['setup-settings'].replace('use_project_venv = True', 'use_project_venv = False')
        cells['setup-settings'] = cells['setup-settings'].replace('clean_build = True', 'clean_build = False')
        for cwd in (REPO, NOTEBOOK.parent):
            with self.subTest(cwd=cwd), patch.object(Path, 'cwd', return_value=cwd):
                namespace = {}
                run_cell('setup-settings')
                setup = namespace['setup']
                self.assertEqual(setup.root, REPO)
                with patch.dict(sys.modules, {'ipywidgets': None}), patch('builtins.input', return_value='duckdb,csv'):
                    run_cell('show-connector-checkboxes')
                with patch.object(setup, '_run') as run:
                    with self.assertRaisesRegex(RuntimeError, '②'):
                        run_cell('configure-connectors')
                    run.assert_not_called()
                    run_cell('install-packages')
                    self.assertEqual(run.call_args_list[0].args, (
                        '-m', 'pip', '--isolated', 'install', 'ipykernel', f'{REPO}[forms,duckdb,csv]',
                    ))
                    with patch.dict(os.environ, {'ZIZAI_CONNECTORS_DIR': 'unrelated'}):
                        run_cell('configure-connectors')
                    self.assertEqual(json.loads(run.call_args.args[-1]), ['duckdb', 'csv'])
                    self.assertNotIn('ZIZAI_CONNECTORS_DIR', run.call_args.kwargs['env'])
