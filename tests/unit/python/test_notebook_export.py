"""Exercise the notebook export magic through the installed IPython extension."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from IPython.core.interactiveshell import InteractiveShell
from traitlets.config import Config


class NotebookExportTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.notebook = self.folder / '売上 分析.ipynb'
        self.output = self.notebook.with_suffix('.py')
        self.shell = InteractiveShell(ipython_dir=str(self.folder / 'ipython'),
                                      config=Config({'HistoryManager': {'hist_file': ':memory:'}}))
        self.addCleanup(self.shell.history_manager.end_session)
        self.shell.run_line_magic('load_ext', 'ziz.forms')
        self.shell.user_ns['__vsc_ipynb_file__'] = str(self.notebook)

    def write_notebook(self, *cells):
        document = {'nbformat': 4, 'nbformat_minor': 5, 'metadata': {}, 'cells': [
            {'cell_type': 'code', 'source': cell} if isinstance(cell, (str, list)) else cell
            for cell in cells
        ]}
        self.notebook.write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')

    def test_export_uses_saved_current_notebook_and_omits_entire_magic_cells(self):
        self.write_notebook(
            {'cell_type': 'markdown', 'source': '説明文'},
            ['label = "%bq"\n', 'remainder = 5 % 2\n'],
            'hidden = 1\n%gcs\nhidden = 2',
            '\n%%bq\nselect 1',
            'result = %time sum([1])',
            'unfinished =\n%unregistered_magic',
            'note = """\n%gcs\n%%duck\n"""',
            'value = (5\n         % 2)',
            '%export',
            'total = remainder + value',
        )
        original = self.notebook.read_bytes()
        self.shell.user_ns['total'] = 'Variable in the running kernel'
        self.shell.run_line_magic('export', '')
        self.assertEqual(self.notebook.read_bytes(), original)
        self.assertEqual(self.output.read_text(encoding='utf-8'), (
            'label = "%bq"\nremainder = 5 % 2\n\n'
            'note = """\n%gcs\n%%duck\n"""\n\n'
            'value = (5\n         % 2)\n\n'
            'total = remainder + value\n'
        ))
        self.assertEqual(self.shell.user_ns['total'], 'Variable in the running kernel')

    def test_existing_output_is_preserved(self):
        self.write_notebook('value = 42')
        self.output.write_bytes(b'previous script')
        with self.assertRaises(FileExistsError):
            self.shell.run_line_magic('export', '')
        self.assertEqual(self.output.read_bytes(), b'previous script')

    def test_reports_cell_with_non_python_syntax_and_creates_no_file(self):
        self.write_notebook('%load_ext ziz.forms', 'value = 1', '!echo hello')
        with self.assertRaisesRegex(ValueError, 'セル 3'):
            self.shell.run_line_magic('export', '')
        self.assertFalse(self.output.exists())

    def test_missing_current_notebook_and_arguments_are_reported(self):
        self.write_notebook('value = 42')
        with self.assertRaisesRegex(ValueError, '引数'):
            self.shell.run_line_magic('export', 'another.ipynb')
        for path in (None, 'another.ipynb', str(self.notebook.with_name('missing.ipynb'))):
            with self.subTest(path=path):
                self.shell.user_ns['__vsc_ipynb_file__'] = path
                with self.assertRaisesRegex(ValueError, 'Notebook'):
                    self.shell.run_line_magic('export', '')
        self.assertFalse(self.output.exists())
