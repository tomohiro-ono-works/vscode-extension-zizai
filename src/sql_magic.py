"""Run explicitly invoked SQL cells or SQL files and route their results."""

from functools import partial
from importlib import import_module
from importlib.util import find_spec
import json
from keyword import iskeyword
from pathlib import Path
import re
from unicodedata import normalize

from .connector_forms import form_support
from .core.sql_files import DEFAULT_MAX_THREADS, run_sql_file_batch


_PARAMETER = re.compile(r'--param:([^\s=]+)=')
_PLACEHOLDER = re.compile(r'\{([^{}]+)\}')


def _destination(line):
    line = line.strip()
    if not line:
        return None
    operator, target = line[0], line[1:].strip()
    if operator != '>' or not target:
        raise ValueError('出力先は > 変数名、> ファイル名.csv、> ファイル名.xlsx の形式で指定してください。')
    if target.startswith(('"', "'")):
        if len(target) < 2 or not target.endswith(target[0]):
            raise ValueError('出力先を同じ引用符で囲んでください。')
        target = target[1:-1]
    if not target.strip() or target.startswith('>'):
        raise ValueError('出力先を指定してください。')

    path = Path(target)
    extension = path.suffix.lower()
    if extension:
        if extension not in {'.csv', '.xlsx'}:
            raise ValueError('出力ファイルの拡張子には .csv または .xlsx を指定してください。')
        return path

    name = normalize('NFKC', target)
    if not name.isidentifier() or iskeyword(name):
        raise ValueError('出力先はPythonの変数名、または .csv / .xlsx ファイルにしてください。')
    return name


def render_sql_magic(connector, connection, sql, output):
    support = form_support(connector)
    magic = support.MAGIC_NAME
    option, _, _ = support.SQL_CONNECTION
    target = output.strip()
    if any(character in target for character in '\r\n\0'):
        raise ValueError('出力先は1行で指定してください。')
    redirect = f' > {target}' if target else ''
    _destination(redirect)
    header = f'%%{magic} {option} {json.dumps(connection, ensure_ascii=False)}{redirect}'
    return f'{header}\n{sql}' + ('' if sql.endswith('\n') else '\n')


def _read_connection(option, argument):
    try:
        connection, end = json.JSONDecoder().raw_decode(argument)
    except json.JSONDecodeError as error:
        raise ValueError(f'{option} の接続先は二重引用符で囲んでください。') from error
    if not isinstance(connection, str) or not connection.strip():
        raise ValueError(f'{option} に接続先を指定してください。')
    return connection, argument[end:]


def _read_parameter(line, namespace):
    message = '--param:名前=値 の形式で指定してください。空白を含む値は二重引用符で囲みます。'
    match = _PARAMETER.match(line)
    if not match or not match[1].isidentifier():
        raise ValueError(message)
    name = match[1]
    argument = line[match.end():]
    if argument.startswith('"'):
        try:
            value, end = json.JSONDecoder().raw_decode(argument)
        except json.JSONDecodeError as error:
            raise ValueError(message) from error
    else:
        token = re.match(r'\S+', argument)
        if not token or token[0] == '>':
            raise ValueError(message)
        value, end = token[0], token.end()
        if value.startswith('$'):
            variable = normalize('NFKC', value[1:])
            if not variable.isidentifier():
                raise ValueError('--param のPython変数は $変数名 の形式で指定してください。')
            if variable not in namespace:
                raise ValueError(f'Python変数 {variable} が未定義です。')
            value = str(namespace[variable])
    remaining = argument[end:]
    if remaining and not (remaining[0].isspace() or remaining.startswith('>')):
        raise ValueError(message)
    return name, value, remaining


def _read_sql_path(argument):
    message = 'SQLファイルのパスを指定してください。空白を含むパスは引用符で囲みます。'
    if argument.startswith(('"', "'")):
        path, delimiter, remaining = argument[1:].partition(argument[0])
        if not delimiter:
            raise ValueError(message)
    else:
        token = re.match(r'[^\s>]+', argument)
        if not token or token[0].startswith('--'):
            raise ValueError(message)
        path, remaining = token[0], argument[token.end():]
    if (not path.strip() or any(c in path for c in '\r\n\0') or
            (remaining and not (remaining[0].isspace() or remaining[0] == '>'))):
        raise ValueError(message)
    return path, remaining


def _read_arguments(connector, line, namespace, *, file_mode=False):
    option, variable, accepted_types = form_support(connector).SQL_CONNECTION
    connection = namespace.get(variable)
    connection_specified = False
    parameters = {}
    paths = []
    max_threads = None
    line = line.strip()
    while line.startswith('--') or (file_mode and line and not line.startswith('>')):
        if not line.startswith('--'):
            path, line = _read_sql_path(line)
            paths.append(path)
        elif line.startswith('--param:'):
            name, value, line = _read_parameter(line, namespace)
            if name in parameters:
                raise ValueError(f'--param の名前 {name} が重複しています。')
            parameters[name] = value
        else:
            parts = line.split(maxsplit=1)
            name = parts[0]
            argument = parts[1] if len(parts) == 2 else ''
            if name == option and not connection_specified:
                connection, line = _read_connection(option, argument)
                connection_specified = True
            elif file_mode and name == '--sql-file':
                path, line = _read_sql_path(argument)
                paths.append(path)
            elif file_mode and name == '--max-threads':
                count = re.match(r'[0-9]+(?=\s|>|$)', argument)
                if max_threads is not None or not count or int(count[0]) < 1:
                    raise ValueError('--max-threads には1以上の整数を1回指定してください。')
                max_threads, line = int(count[0]), argument[count.end():]
            else:
                raise ValueError(f'接続先は {option} "接続先" の形式で1回指定してください。'
                                 if not file_mode or name == option else f'未対応のオプションです: {name}')
        line = line.lstrip()
    destination = _destination(line)
    if isinstance(connection, str):
        connection = connection.strip()
    if not isinstance(connection, accepted_types) or not connection:
        raise ValueError(f'先にPythonセルで {variable} に接続先を指定してください。')
    return connection, destination, parameters, paths, max_threads or DEFAULT_MAX_THREADS


def _check_file_destination(path):
    if path.exists() or path.is_symlink():
        raise FileExistsError(f'出力先が既にあります: {path}')
    if not path.parent.is_dir():
        raise FileNotFoundError(f'出力先フォルダーがありません: {path.parent}')
    if path.suffix.lower() == '.xlsx' and find_spec('openpyxl') is None:
        raise ModuleNotFoundError('Excel出力にはZizAIの excel 追加ライブラリが必要です。')


def _write_table(frame, path):
    stream = path.open('xb')
    try:
        with stream:
            if path.suffix.lower() == '.csv':
                frame.to_csv(stream, encoding='utf-8-sig', index=False)
            else:
                from pandas import ExcelWriter
                with ExcelWriter(stream, engine='openpyxl') as writer:
                    frame.to_excel(writer, index=False)
                    for row in writer.book.worksheets[0].iter_rows():
                        for cell in row:
                            if cell.data_type == 'f':
                                cell.data_type = 's'
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return str(path)


def _prepare_destination(destination):
    if isinstance(destination, Path):
        destination = destination.absolute()
        _check_file_destination(destination)
    return destination


def _expand_sql(sql, parameters):
    return _PLACEHOLDER.sub(lambda match: parameters.get(match[1], match[0]), sql) if parameters else sql


def _route_result(result, destination, namespace):
    if isinstance(destination, Path):
        return _write_table(result, destination)
    if destination is not None:
        namespace[destination] = result
        return None
    return result


def run_sql_cell(connector, line, sql, namespace):
    if not sql.strip():
        raise ValueError('マジックの次の行にSQLを入力してください。')
    connection, destination, parameters, _, _ = _read_arguments(connector, line, namespace)
    destination = _prepare_destination(destination)
    module = import_module(connector + '_connector')
    result = module.execute_sql(connection, _expand_sql(sql, parameters))
    return _route_result(result, destination, namespace)


def run_sql_files(connector, line, namespace):
    connection, destination, parameters, paths, max_threads = _read_arguments(connector, line, namespace, file_mode=True)
    if not paths:
        raise ValueError('実行するSQLファイルを指定してください。')
    if len(paths) > 1 and isinstance(destination, Path):
        raise ValueError('複数のSQLファイルを実行するときは出力先にPython変数名を指定してください。')
    destination = _prepare_destination(destination)
    execute = import_module(connector + '_connector').execute_sql
    results = run_sql_file_batch(paths, partial(execute, connection), max_threads=max_threads,
                                 transform=partial(_expand_sql, parameters=parameters) if parameters else None)
    result = results[paths[0]] if len(paths) == 1 else results
    return _route_result(result, destination, namespace)
