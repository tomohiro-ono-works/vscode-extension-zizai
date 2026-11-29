"""Run explicitly selected SQL files with a bounded number of concurrent jobs."""

from codecs import lookup
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


DEFAULT_MAX_THREADS = 3


def run_sql_file_batch(paths, execute, *, encoding='utf-8-sig', max_threads=DEFAULT_MAX_THREADS, transform=None):
    if type(max_threads) is not int or max_threads < 1:
        raise ValueError('同時実行数には1以上の整数を指定してください。')
    if isinstance(paths, (str, Path)):
        raise TypeError('SQLファイルはパスの一覧で指定してください。')
    encoding = 'utf-8-sig' if lookup(encoding).name == 'utf-8' else encoding
    queries = {}
    visited = set()
    for reference in paths:
        path = Path(reference).expanduser().resolve()
        if path in visited:
            raise ValueError(f'SQLファイルの指定が重複しています: {reference}')
        visited.add(path)
        if not path.is_file():
            raise FileNotFoundError(f'SQLファイルが見つかりません: {reference}')
        sql = path.read_text(encoding=encoding)
        if transform is not None:
            sql = transform(sql)
        if not sql.strip():
            raise ValueError(f'SQLファイルが空です: {reference}')
        queries[str(reference)] = sql
    if not queries:
        raise ValueError('実行するSQLファイルを指定してください。')

    results = {}
    with ThreadPoolExecutor(max_workers=min(max_threads, len(queries))) as executor:
        jobs = {path: executor.submit(execute, sql) for path, sql in queries.items()}
        for path, job in jobs.items():
            try:
                results[path] = job.result()
            except Exception as error:
                raise RuntimeError(f'SQLファイルの実行に失敗しました: {path}') from error
    return results
