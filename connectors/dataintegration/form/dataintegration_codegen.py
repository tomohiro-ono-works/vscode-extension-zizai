"""Generate data integration calls from the Notebook form."""
import ast
from decimal import Decimal, InvalidOperation
import json
import unicodedata

from ...connector_codegen import _identifier, _text, form_input_file_path, module_name_for, render_call
from .pandas_operations_codegen import generate_pandas_operations
from .pandas_table_codegen import COMBINE_FRAMES, JOIN_TYPES, TABLE_ACTIONS, generate_table_action


PRE_FLAGS = ('remove_spaces', 'remove_newlines', 'to_halfwidth_alnum', 'symbols_to_snake')
COLUMN_OPERATIONS = 'dataintegration.apply_column_operations'
VALUE_OPERATIONS = 'dataintegration.apply_value_operations'
ROW_OPERATIONS = 'dataintegration.filter_rows'
DATA_OPERATIONS = 'dataintegration.apply_data_operations'
INTEGRITY = 'dataintegration.validate_integrity'
INTEGRITY_CHECKS = {
    'primary_key': '主キー', 'foreign_key': '外部キー',
    'quantity': '数量の条件', 'group_total': 'キー別合計の比較',
}
DATAFRAME_OPERATIONS = {
    COLUMN_OPERATIONS: 'apply_column_operations',
    VALUE_OPERATIONS: 'apply_value_operations',
    ROW_OPERATIONS: 'filter_rows',
    DATA_OPERATIONS: 'apply_data_operations',
}
GENERATION_FIELDS = {
    **{kind: {'input_variable', 'output_variable', 'operations'} for kind in {*DATAFRAME_OPERATIONS, *TABLE_ACTIONS}},
    'dataintegration.replace_fields_forrenamelist': {
        'folder', 'filename', 'input_variable', 'output_variable', 'exclude_japanese_columns', *PRE_FLAGS,
    },
    INTEGRITY: {
        'input_variable', 'check', 'columns', 'reference_variable', 'reference_columns', 'allow_null',
        'minimum', 'minimum_inclusive', 'maximum', 'maximum_inclusive', 'quantity_column',
        'reference_quantity_column', 'output_variable',
    },
}


def _columns(values, key):
    columns = [line.strip() for line in _text(values, key, required=True).splitlines() if line.strip()]
    if len(columns) != len(set(columns)):
        raise ValueError('対象列を重複なく指定してください。')
    return tuple(columns)


def _bound(values, field):
    bound = _text(values, field).strip()
    if not bound:
        return None
    try:
        if Decimal(bound).is_finite():
            return bound
    except InvalidOperation:
        pass
    raise ValueError('数量の下限と上限には数値を入力してください。')


def _generate_integrity(values, module_path, incoming, output):
    check = values.get('check')
    if check not in INTEGRITY_CHECKS:
        raise ValueError('検証方法を選択してください。')
    columns = _columns(values, 'columns')
    parameters = {'check': check, 'columns': columns}
    references = {}
    if check in {'foreign_key', 'group_total'}:
        references['reference'] = _identifier(values, 'reference_variable')
        parameters['reference_columns'] = _columns(values, 'reference_columns')
        if len(parameters['reference_columns']) != len(columns):
            raise ValueError('入力と参照先でキーの列数をそろえてください。')
    if check in {'foreign_key', 'quantity'}:
        parameters['allow_null'] = values['allow_null']
    if check == 'group_total':
        for field in ('quantity_column', 'reference_quantity_column'):
            parameters[field] = _text(values, field, required=True).strip()
    if check == 'quantity':
        if len(columns) != 1:
            raise ValueError('数量条件では数量列を1つ指定してください。')
        minimum, maximum = _bound(values, 'minimum'), _bound(values, 'maximum')
        if minimum is not None and maximum is not None and Decimal(minimum) > Decimal(maximum):
            raise ValueError('下限は上限以下にしてください。')
        for field, value in (('minimum', minimum), ('maximum', maximum)):
            if value is not None:
                parameters[field] = value
                parameters[field + '_inclusive'] = values[field + '_inclusive']
    if unicodedata.normalize('NFKC', output) in {
        unicodedata.normalize('NFKC', name) for name in (incoming, *references.values())
    }:
        raise ValueError('入力・参照先と出力には別の変数名を指定してください。')
    arguments = [
        ast.keyword(arg=name, value=ast.Name(id=value, ctx=ast.Load()))
        for name, value in {'data': incoming, **references}.items()
    ]
    arguments.extend(ast.keyword(arg=name, value=ast.Constant(value)) for name, value in parameters.items())
    return render_call(module_name_for(module_path), 'validate_integrity', arguments, output, reading=True,
                       direct_variables=True)


def generate_dataintegration(kind, values, module_path):
    if kind not in GENERATION_FIELDS:
        raise ValueError('未対応のデータ統合操作です。')
    incoming = _identifier(values, 'input_variable')
    output = _identifier(values, 'output_variable')
    if kind == INTEGRITY:
        return _generate_integrity(values, module_path, incoming, output)
    if kind in TABLE_ACTIONS:
        try:
            settings = json.loads(_text(values, 'operations', required=True))
        except json.JSONDecodeError as error:
            raise ValueError('処理の設定を確認してください。') from error
        if not isinstance(settings, dict):
            raise ValueError('処理の設定を確認してください。')
        kwargs = {}
        if kind == COMBINE_FRAMES and settings.get('kind') in JOIN_TYPES:
            keys = settings.get('keys', [])
            if settings.get('match_policy', 'all') != 'all' or (
                isinstance(keys, list) and any(isinstance(key, dict) and key.get('match', 'exact') != 'exact'
                                              for key in keys)
            ):
                kwargs['connector_module'] = module_name_for(module_path)
        return generate_table_action(kind, incoming, output, settings, **kwargs)
    if kind in DATAFRAME_OPERATIONS:
        label = {COLUMN_OPERATIONS: '列操作', VALUE_OPERATIONS: '値加工', ROW_OPERATIONS: '行の条件',
                 DATA_OPERATIONS: '処理'}[kind]
        if unicodedata.normalize('NFKC', incoming) == unicodedata.normalize('NFKC', output):
            raise ValueError('入力と出力には別の変数名を指定してください。')
        try:
            operations = json.loads(_text(values, 'operations', required=True))
        except json.JSONDecodeError as error:
            raise ValueError(f'{label}の設定を確認してください。') from error
        if not isinstance(operations, list) or not operations or any(not isinstance(op, dict) for op in operations):
            raise ValueError(f'{label}を1件以上設定してください。')
        if kind == DATA_OPERATIONS:
            return generate_pandas_operations(incoming, output, operations)
        module = module_name_for(module_path)
        arguments = [ast.keyword(arg='data', value=ast.Name(id=incoming, ctx=ast.Load())),
                     ast.keyword(arg='operations', value=ast.parse(repr(operations), mode='eval').body)]
        return render_call(module, DATAFRAME_OPERATIONS[kind], arguments, output, reading=True,
                           direct_variables=True, temporary_prefix='_zizai_')
    module = module_name_for(module_path)
    arguments = [
        ast.keyword(arg='data', value=ast.Name(id=incoming, ctx=ast.Load())),
        ast.keyword(arg='rename_list_path', value=ast.Constant(form_input_file_path(values))),
    ]
    pre_cleaning = tuple(flag for flag in PRE_FLAGS if values.get(flag) is True)
    if pre_cleaning:
        arguments.append(ast.keyword(arg='pre_rename_cleansing', value=ast.Constant(pre_cleaning)))
    if values.get('exclude_japanese_columns') is True:
        arguments.append(ast.keyword(arg='exclude_japanese_columns', value=ast.Constant(True)))
    return render_call(module, 'replace_fields_forrenamelist', arguments, output, reading=True)
