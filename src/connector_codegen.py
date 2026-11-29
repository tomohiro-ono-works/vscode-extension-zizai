"""Shared validation and AST rendering for form-generated connector calls."""
import ast
from collections import defaultdict
import keyword
from pathlib import Path
from unicodedata import normalize

from .core.sql_files import DEFAULT_MAX_THREADS


def _text(values, name, *, required=False):
    value = values.get(name)
    if not isinstance(value, str) or (required and not value.strip()):
        raise ValueError(f'{name}を入力してください。')
    return value


def _identifier(values, name):
    value = _text(values, name, required=True)
    if not value.isidentifier() or keyword.iskeyword(value):
        raise ValueError('入出力変数には単一のPython変数名を指定してください。')
    return value


def _integer(values, name, minimum):
    value = values.get(name)
    if type(value) is not int or value < minimum:
        raise ValueError(f'{name}は{minimum}以上の整数にしてください。')
    return value


def module_name_for(module_path):
    if not isinstance(module_path, str) or not Path(module_path).is_absolute() or Path(module_path).suffix.lower() != '.py':
        raise ValueError('コネクタモジュールの絶対パスが必要です。')
    module_name = Path(module_path).stem
    if not module_name.isidentifier() or keyword.iskeyword(module_name):
        raise ValueError('コネクタのファイル名はPythonのモジュール名にしてください。')
    return module_name


def form_file_path(values, *, default_extension=None):
    folder = _text(values, 'folder', required=True)
    if not Path(folder).is_absolute():
        raise ValueError('フォルダーは絶対パスで指定してください。')
    filename = _text(values, 'filename', required=True)
    if default_extension and not Path(filename).suffix:
        filename += default_extension
    return (Path(folder) / filename).as_posix()


def absolute_file_path(values, name):
    path = Path(_text(values, name, required=True))
    if not path.is_absolute():
        raise ValueError('入力ファイルは絶対パスで指定してください。')
    return path.as_posix()


def form_input_file_path(values):
    if 'file_path' not in values:  # Accept existing folder/filename definitions.
        return form_file_path(values)
    return absolute_file_path(values, 'file_path')


def sql_file_call(values):
    paths = tuple(Path(line.strip()) for line in _text(values, 'sql_file', required=True).splitlines() if line.strip())
    if not paths or any(not path.is_absolute() for path in paths):
        raise ValueError('SQLファイルは1行に1件、絶対パスで指定してください。')
    if len(set(paths)) != len(paths):
        raise ValueError('SQLファイルは重複なく指定してください。')
    encoding = _text(values, 'encoding', required=True)
    if len(paths) == 1:
        return 'execute_sql_file', {'sql_file': paths[0].as_posix(), 'encoding': encoding}
    max_threads = _integer(values, 'max_threads', 1) if 'max_threads' in values else DEFAULT_MAX_THREADS
    return 'execute_sql_files', {'sql_files': tuple(path.as_posix() for path in paths),
                                 'encoding': encoding, 'max_threads': max_threads}


def _reserve_name(base, reserved):
    name = base
    suffix = 2
    while name in reserved:
        name = f'{base}_{suffix}'
        suffix += 1
    reserved.add(name)
    return name


def _prepare_connector_call(module_name, function, arguments, reserved, *, direct_variables=False, temporary_prefix=''):
    reserved.update(argument.value.id for argument in arguments if isinstance(argument.value, ast.Name))
    handle = '_zizai_' + module_name if module_name in reserved else module_name
    while handle in reserved:
        handle = '_' + handle
    body = [ast.Import(names=[ast.alias(name=module_name, asname=handle if handle != module_name else None)])]
    reserved.add(handle)
    for argument in arguments:
        if direct_variables and isinstance(argument.value, ast.Name):
            continue
        name = _reserve_name(temporary_prefix + argument.arg, reserved)
        body.append(ast.Assign(targets=[ast.Name(id=name, ctx=ast.Store())], value=argument.value))
        argument.value = ast.Name(id=name, ctx=ast.Load())
    call = ast.Call(func=ast.Attribute(value=ast.Name(id=handle, ctx=ast.Load()), attr=function, ctx=ast.Load()),
                    args=[], keywords=arguments)
    return body, call


def render_call(module_name, function, arguments, variable, *, reading, direct_variables=False, temporary_prefix=''):
    outputs = (variable,) if isinstance(variable, str) else variable
    body, call = _prepare_connector_call(module_name, function, arguments, set(outputs),
                                         direct_variables=direct_variables, temporary_prefix=temporary_prefix)
    if reading:
        def output_expression(context):
            names = [ast.Name(id=name, ctx=context) for name in outputs]
            return names[0] if len(names) == 1 else ast.Tuple(elts=names, ctx=context)
        body.extend([ast.Assign(targets=[output_expression(ast.Store())], value=call),
                     ast.Expr(value=output_expression(ast.Load()))])
    else:
        body.append(ast.Expr(value=call))
    return ast.unparse(ast.fix_missing_locations(ast.Module(body=body, type_ignores=[]))) + '\n'


def format_python_calls(source):
    """Put each argument of a single-line, multi-argument call on its own line."""
    # AST columns count UTF-8 bytes, including in Japanese names and literals.
    lines = source.encode('utf-8').split(b'\n')
    calls = defaultdict(list)
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or node.lineno != node.end_lineno:
            continue
        arguments = sorted([*node.args, *node.keywords], key=lambda arg: arg.col_offset)
        if len(arguments) < 2:
            continue
        line = lines[node.lineno - 1]
        opening = line.index(b'(', node.func.end_col_offset, arguments[0].col_offset)
        closing = node.end_col_offset - 1
        separators = tuple(line.rindex(b',', previous.end_col_offset, current.col_offset)
                           for previous, current in zip(arguments, arguments[1:]))
        calls[node.lineno - 1].append((opening, closing, separators))

    for index, line_calls in calls.items():
        line = lines[index]
        leading = line[:len(line) - len(line.lstrip(b' \t'))]
        parents = []
        edits = []
        for opening, closing, separators in sorted(line_calls):
            while parents and parents[-1] < opening:
                parents.pop()
            indent = leading + b'    ' * len(parents)
            for delimiter in (opening, *separators):
                start = delimiter + 1
                end = len(line) - len(line[start:].lstrip(b' \t'))
                edits.append((start, end, b'\n' + indent + b'    '))
            last_argument = line[:closing].rstrip(b' \t')
            comma = b'' if last_argument.endswith(b',') else b','
            edits.append((len(last_argument), closing, comma + b'\n' + indent))
            parents.append(closing)
        for start, end, replacement in sorted(edits, reverse=True):
            line = line[:start] + replacement + line[end:]
        lines[index] = line
    return b'\n'.join(lines).decode('utf-8')


def describe_generated_variables(source, fields, values, action):
    """Describe generated variables and arguments using their form labels."""
    tree = ast.parse(source)
    action = ' '.join(action.split())
    labels = {name: ' '.join(field['label'].split()) for name, field in fields.items()}
    assignments = {}
    for statement in tree.body:
        if isinstance(statement, ast.Assign):
            for target in statement.targets:
                for name in target.elts if isinstance(target, ast.Tuple) else (target,):
                    if isinstance(name, ast.Name):
                        assignments.setdefault(name.id, statement)

    descriptions = {}
    parameter_labels = {
        **labels,
        'data': labels.get('input_variable', ''),
        'input_data': labels.get('input_variable', ''),
        'script_file': labels.get('file_path', ''),
        'sql_files': labels.get('sql_file', ''),
        'rename_list_path': labels.get('file_path', '列名の対応を記載したRENAMEリスト'),
        'write_disposition': labels.get('mode', ''),
        'output_path': '保存先ファイルのパス',
        'target_file_path': '作成するファイルのパス',
    }
    if action == '書き出し' and 'input_variable' in fields:
        parameter_labels['data'] = '書き出すデータ（DataFrame）'
    comments = defaultdict(list)
    explained_inputs = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.keyword) or not (label := parameter_labels.get(node.arg)):
            continue
        name = node.value.id if isinstance(node.value, ast.Name) else None
        if name in assignments:
            descriptions.setdefault(name, label)
        else:
            comments[node.end_lineno].append(label)
            if name is not None:
                explained_inputs.add(name)

    output_fields = ('output_variable', 'output_model', 'output_metrics_df',
                     'output_validation_df', 'output_predictions_df', 'output_text_df', 'output_images_df')
    for field in output_fields:
        if not isinstance(value := values.get(field), str):
            continue
        name = normalize('NFKC', value)
        if name in assignments:
            label = labels[field]
            descriptions[name] = f'{action}の結果を受け取る変数' if label == '出力変数' else label
    if tree.body and isinstance(last := tree.body[-1], ast.Expr) and isinstance(last.value, ast.Name):
        if last.value.id in assignments:
            descriptions.setdefault(last.value.id, f'{action}の結果を受け取る変数')

    lines = source.split('\n')
    for name, label in descriptions.items():
        assignment = assignments[name]
        line = assignment.end_lineno
        if lines[assignment.lineno - 1].rstrip().endswith(('(', '[', '{')):
            line = assignment.lineno
        comments[line].append(label)
        if isinstance(assignment.value, ast.Name):
            explained_inputs.add(assignment.value.id)

    statement_lines = {}
    for statement in tree.body:
        for node in ast.walk(statement):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                statement_lines.setdefault(node.id, statement.end_lineno)
    for field in ('input_variable', 'query_input_variable', 'model', 'metric_function'):
        if not isinstance(value := values.get(field), str):
            continue
        name = normalize('NFKC', value)
        if name in statement_lines and name not in explained_inputs:
            comments[statement_lines[name]].append(f'{name} は{labels[field]}')

    for number, labels_on_line in comments.items():
        comment = ' / '.join(dict.fromkeys(labels_on_line)).replace('\0', '')
        lines[number - 1] += f'  # {comment}'
    return '\n'.join(lines)
