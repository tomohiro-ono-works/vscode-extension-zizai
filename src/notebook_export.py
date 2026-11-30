"""Export the saved VS Code notebook as Python source."""
from collections import deque
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import tokenize


def _contains_magic(source, transformer):
    if '%' not in source and not any(name in source for name in ('run_line_magic', 'run_cell_magic')):
        return False
    tokens = deque(maxlen=6)
    try:
        transformed = transformer.transform_cell(source)
        for token in tokenize.generate_tokens(StringIO(transformed).readline):
            if token.type not in (tokenize.NAME, tokenize.OP):
                tokens.clear()
                continue
            tokens.append(token.string)
            if tuple(tokens) in (
                ('get_ipython', '(', ')', '.', 'run_line_magic', '('),
                ('get_ipython', '(', ')', '.', 'run_cell_magic', '('),
            ):
                return True
    except (SyntaxError, tokenize.TokenError):
        # The compile check reports syntax errors in the cells that remain.
        pass
    return False


def _render_python(cells, output):
    from IPython.core.inputtransformer2 import TransformerManager

    transformer = TransformerManager()
    sources = []
    starts = []
    first_line = 1
    for number, cell in enumerate(cells, start=1):
        if not isinstance(cell, dict):
            raise ValueError(f'Notebookのセル {number} の形式が正しくありません。')
        if cell.get('cell_type') != 'code':
            continue
        source = cell.get('source')
        if isinstance(source, list) and all(isinstance(line, str) for line in source):
            source = ''.join(source)
        if not isinstance(source, str):
            raise ValueError(f'Notebookのセル {number} のソースを読み込めません。')
        if not source.strip():
            continue
        source = source.replace('\r\n', '\n').replace('\r', '\n').rstrip('\n')
        if _contains_magic(source, transformer):
            continue
        starts.append((first_line, number))
        sources.append(source)
        first_line += source.count('\n') + 2

    content = '\n\n'.join(sources) + '\n' if sources else ''
    try:
        compile(content, str(output), 'exec', dont_inherit=True)
    except SyntaxError as error:
        line = error.lineno or 1
        number = next(cell for start, cell in reversed(starts) if start <= line)
        raise ValueError(f'Notebookのセル {number} をPythonとして書き出せません: {error.msg}') from error
    return content


def _write_new_script(output, content):
    stream = NamedTemporaryFile(mode='w', encoding='utf-8', newline='\n', dir=output.parent,
                                prefix='.zizai-export-', suffix='.tmp', delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(content)
        if os.name == 'nt':
            temporary.rename(output)
        else:
            os.link(temporary, output)
    except FileExistsError as error:
        raise FileExistsError(f'同名のPythonファイルがすでにあります: {output}') from error
    finally:
        temporary.unlink(missing_ok=True)


def export_notebook(notebook_path):
    """Write a sibling .py from the saved notebook and return its path."""
    if not isinstance(notebook_path, str) or not notebook_path:
        raise ValueError('VS CodeでNotebookを保存してから %export を実行してください。')
    notebook = Path(notebook_path)
    if not notebook.is_absolute() or notebook.suffix.lower() != '.ipynb' or not notebook.is_file():
        raise ValueError('保存済みのNotebookファイルを確認できません。')

    try:
        document = json.loads(notebook.read_text(encoding='utf-8-sig'))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError('Notebookファイルの内容を読み込めません。') from error
    if not isinstance(document, dict) or document.get('nbformat') != 4 or not isinstance(document.get('cells'), list):
        raise ValueError('Notebookファイルのセル一覧を読み込めません。')

    output = notebook.with_suffix('.py')
    _write_new_script(output, _render_python(document['cells'], output))
    return output
