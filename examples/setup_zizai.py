"""Setup steps called by setup-zizai.ipynb before the ZizAI package is installed."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
from tempfile import NamedTemporaryFile
import tomllib


class NotebookSetup:
    def __init__(self, root, *, shared_connectors=None, use_project_venv=True,
                 installer='pip', clean_build=True):
        if sys.version_info < (3, 12):
            raise RuntimeError('Python 3.12以降のカーネルを選択してください。')

        self.root = Path(root).resolve()
        self.catalog = Path(shared_connectors or self.root / 'connectors').expanduser().resolve()
        self.available = sorted({
            definition.parent.name for definition in self.catalog.glob('*/*_definition.yaml')
            if not definition.parent.name.startswith('.') and definition.parent.name != '__pycache__'
        })
        if not self.available:
            raise ValueError('コネクタYAMLがある共通フォルダーを指定してください。')
        self.project = tomllib.loads((self.root / 'pyproject.toml').read_text(encoding='utf-8'))['project']
        if installer not in {'pip', 'uv'}:
            raise ValueError('installerは "pip" または "uv" にしてください。')
        self.installer = installer
        self.clean_build = clean_build
        self.environment = Path(sys.prefix)
        self.python = Path(sys.executable)
        if use_project_venv:
            self.environment = self.root / '.venv'
            self.python = self.environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
            if self.environment.is_symlink() or self.environment.is_junction():
                raise ValueError('.venvがリンクです。既存環境を使う場合は、対象カーネルを選び use_project_venv = False にしてください。')
            if not (self.environment / 'pyvenv.cfg').is_file() or not self.python.is_file():
                raise RuntimeError('先に冒頭のターミナル手順で.venvを作ってください。')
            if Path(sys.prefix).resolve() != self.environment.resolve():
                raise RuntimeError(f'Notebook右上のカーネル選択で、このPythonを選んでください: {self.python}')
        self._selection = None
        self._installed = None

    def show_settings(self):
        print(f'ZizAI: {self.root}')
        print(f'導入先のPython: {self.python}')
        print(f'共通コネクタ: {self.catalog}')
        print(f'インストーラー: {self.installer}')

    def _run(self, *args, **kwargs):
        return subprocess.run([str(self.python), '-I', *args], check=True, **kwargs)

    def check_environment(self):
        if self.installer == 'uv' and not shutil.which('uv'):
            raise RuntimeError('uvが見つかりません。先に導入するか、0で installer = "pip" にしてください。')
        self._run('-c', 'from pathlib import Path; import sys; '
                  "assert sys.version_info >= (3, 12), 'Python 3.12以上が必要です。'; "
                  'assert Path(sys.prefix).resolve() == Path(sys.argv[1]).resolve(), sys.prefix',
                  str(self.environment))
        print(f'準備済み: {self.python}')

    def choose_connectors(self):
        self._selection = None
        self._installed = None
        settings_file = Path(sysconfig.get_path('purelib')) / 'zizai-connectors.json'
        settings = json.loads(settings_file.read_text(encoding='utf-8')) if settings_file.is_file() else {}
        saved = settings.get('enabled_connectors') if settings.get('connectors_directory') == str(self.catalog) else None
        initial = [name for name in self.available if name in (saved or [])]
        if not initial:
            initial = ['csv'] if 'csv' in self.available else self.available[:1]

        try:
            from ipywidgets import Checkbox, HBox, VBox
        except ImportError:
            print(f"選べるコネクタ: {', '.join(self.available)}")
            entered = input(f"使うコネクタをカンマ区切りで入力 [{', '.join(initial)}]: ").strip()
            chosen = tuple(dict.fromkeys(name.strip() for name in entered.split(',') if name.strip()))
            if not entered:
                chosen = tuple(initial)
            unknown = set(chosen) - set(self.available)
            if unknown:
                raise ValueError(f"一覧にないコネクタ: {', '.join(sorted(unknown))}")

            def get_selection():
                return chosen
        else:
            from IPython.display import display

            boxes = {name: Checkbox(description=name, value=name in initial, indent=False)
                     for name in self.available}
            left_names = ('csv', 'excel', 'bigquery', 'duckdb', 'dataintegration', 'windows')
            left = [boxes[name] for name in left_names if name in boxes]
            right = [box for name, box in boxes.items() if name not in left_names]
            display(HBox([VBox(left), VBox(right)]))

            def get_selection():
                return tuple(name for name, box in boxes.items() if box.value)

        self._selection = get_selection

    def _install_for_target(self, *requirements):
        if self.installer == 'uv':
            uv = shutil.which('uv')
            if uv is None:
                raise RuntimeError('uvが見つかりません。セル0の設定を確認してください。')
            subprocess.run([uv, 'pip', 'install', '--python', str(self.python), *requirements], check=True)
        else:
            self._run('-m', 'pip', '--isolated', 'install', *requirements)

    def install(self):
        self._installed = None
        if self._selection is None:
            raise RuntimeError('先に使うコネクタを選んでください。')
        chosen = self._selection()
        if not chosen:
            raise ValueError('使うコネクタに1つ以上チェックを入れてください。')

        extras = ['forms', *(name for name in chosen if name in self.project['optional-dependencies'])]
        print('② 実行中。ZizAIと必要なライブラリをインストールしています。完了まで数分かかることがあります。', flush=True)
        self._install_for_target('ipykernel', f"{self.root}[{','.join(extras)}]")
        self._run('-c', 'import ipykernel, importlib.metadata as m; '
                  "print('ZizAI:', m.version('zizai-runtime'))")
        self._installed = chosen
        print('② 完了。ZizAIと必要なライブラリをインストールしました。')
        print(f"選択したコネクタ：{', '.join(chosen)}")

        build = self.root / 'build'
        if self.clean_build and _is_build_directory(build, self.root):
            try:
                shutil.rmtree(build)
            except OSError:
                print('インストールに使った一時ファイルが残りました。削除する必要はありません。')

        print('次は③「選択したコネクタを登録する」を実行してください。')

    def register(self):
        if self._installed is None or self._selection() != self._installed:
            raise RuntimeError('今の選択で②のライブラリ導入を先に実行してください。')

        registration_env = os.environ.copy()
        for name in ('ZIZAI_CONFIG_FILE', 'ZIZAI_CONNECTORS_DIR'):
            registration_env.pop(name, None)
        self._run('-c', 'import json, sys; from zizai.connectors import configure_connectors; '
                  "print('登録先:', configure_connectors(sys.argv[1], enabled_connectors=json.loads(sys.argv[2])))",
                  self.catalog.as_posix(), json.dumps(self._installed), env=registration_env)
        print(f'このPythonカーネルを再起動してください: {self.python}')

    def verify_registration(self):
        if Path(sys.prefix).resolve() != self.environment.resolve():
            raise RuntimeError(f'③で表示されたPythonをカーネルに選び直してください: {self.python}')

        from zizai.core.connector_config import get_connector_directory, get_enabled_connector_folders
        from zizai.form_definition import load_definition

        if get_connector_directory() != self.catalog:
            raise RuntimeError('③で登録したコネクタの場所と異なります。登録先とZIZAI_CONFIG_FILE・ZIZAI_CONNECTORS_DIRを確認してください。')
        definitions = load_definition()
        enabled = get_enabled_connector_folders()
        print(f"登録されたコネクタ: {', '.join(enabled or definitions['connectors'])}")
        print(f'使用中のPython: {sys.executable}')
        print('コネクタ登録を確認しました。下の2セルを実行してください。')

    def install_vscode_snippets(self):
        _install_vscode_snippets(self.root)


def _is_build_directory(build, root):
    def plain_directory(folder):
        return folder.is_dir() and not folder.is_symlink() and not folder.is_junction()

    if not plain_directory(build) or build.resolve().parent != root:
        return False
    for child in build.iterdir():
        if not plain_directory(child):
            return False
        if child.name == 'lib':
            if any(package.name != 'zizai' or not plain_directory(package) for package in child.iterdir()):
                return False
        elif not child.name.startswith('bdist.') or any(child.iterdir()):
            return False
    return not any(entry.is_symlink() or entry.is_junction() for entry in build.rglob('*'))


def _install_vscode_snippets(root):
    if sys.platform == "win32":
        settings_home = Path(os.environ["APPDATA"])
    elif sys.platform == "darwin":
        settings_home = Path.home() / "Library" / "Application Support"
    else:
        settings_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))

    source = root / "examples" / "zizai-notebook.code-snippets"
    snippet = source.read_text(encoding="utf-8-sig")
    published = json.loads(snippet)
    previous_names = {
        "@ziz_load": ("@zizai_load", "%load_ext zizai.forms"),
        "@ziz_form": ("@zizai_form", "%zizai_form"),
        "@bq": ("@zizai_bq", "%zizai_bq"),
        "@duck": ("@zizai_duck", "%zizai_duck"),
        "@csv": ("@zizai_csv", "%zizai_csv"),
        "@excel": ("@zizai_excel", "%zizai_excel"),
    }
    previous_published = {}
    for label, definition in published.items():
        prefix, body = previous_names[definition["prefix"]]
        previous_published[label] = {**definition, "prefix": prefix, "body": [body]}
    previous_split = {label: previous_published[label] for label in ("ZizAIを読み込む", "ZizAIフォームを開く")}
    previous_sql_snippets = {**previous_published, **{
        "BigQueryでSQLを実行する": {
            "scope": "python",
            "prefix": "@zizai_bq_sql",
            "body": [
                "%%zizai_bq",
                "$0"
            ],
            "description": "BigQueryでセル内のSQLを実行する"
        },
        "DuckDBでSQLを実行する": {
            "scope": "python",
            "prefix": "@zizai_duck_sql",
            "body": [
                "%%zizai_duck",
                "$0"
            ],
            "description": "DuckDBでセル内のSQLを実行する"
        }
    }}
    legacy = {
        "ZizAIフォームを開く": {
            "scope": "python",
            "prefix": "@zizai_form",
            "body": [
                "%load_ext zizai.forms",
                "%form"
            ],
            "description": "ZizAIフォームを開く"
        }
    }
    user_folders = [settings_home / edition / "User" for edition in ("Code", "Code - Insiders")]
    user_folders = [folder for folder in user_folders if folder.is_dir()]
    if not user_folders:
        raise FileNotFoundError(f"VS Codeのユーザー設定フォルダーを確認してください: {settings_home}")

    for user_folder in user_folders:
        folder = user_folder / "snippets"
        folder.mkdir(exist_ok=True)
        destination = folder / source.name
        try:
            with destination.open("x", encoding="utf-8", newline="\n") as file:
                file.write(snippet)
        except FileExistsError:
            existing = destination.read_text(encoding="utf-8-sig")
            if existing != snippet:
                try:
                    previous = json.loads(existing)
                except json.JSONDecodeError:
                    previous = None
                if previous not in (legacy, previous_split, previous_published, previous_sql_snippets):
                    print(f"別の内容が登録済みです。既存のファイルを保持しました: {destination}")
                    continue
                with NamedTemporaryFile(dir=folder, mode="w", encoding="utf-8", newline="\n", delete=False) as staged:
                    staged.write(snippet)
                pending = Path(staged.name)
                try:
                    pending.replace(destination)
                finally:
                    pending.unlink(missing_ok=True)
        print(f"ZizAIのスニペットを利用できます: {destination}")
