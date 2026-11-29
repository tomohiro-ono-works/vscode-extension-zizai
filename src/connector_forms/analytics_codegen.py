"""Declarative analytics form generation using AST literals and variable references."""
import ast
import json
import math
import keyword

from ..connector_codegen import _identifier, _text, module_name_for
from .analytics_controls import AnalyticsControls, columns_argument


def _literal(value):
    if isinstance(value, dict):
        return ast.Dict(keys=[_literal(k) for k in value], values=[_literal(v) for v in value.values()])
    if isinstance(value, list):
        return ast.List(elts=[_literal(v) for v in value], ctx=ast.Load())
    if value is None or type(value) in (str, int, bool) or (type(value) is float and math.isfinite(value)):
        return ast.Constant(value)
    raise ValueError('JSONには有限の数値、文字列、真偽値、配列、オブジェクトを指定してください。')


def _json(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError) as error:
        raise ValueError('JSONの記法を確認してください。') from error


def _name(value):
    if not isinstance(value, str) or not value.isidentifier() or keyword.iskeyword(value):
        raise ValueError('Python変数名を指定してください。')
    return ast.Name(id=value, ctx=ast.Load())


def _mapping(node, field):
    if not isinstance(node, ast.Dict):
        raise ValueError(field+'はJSONオブジェクトで指定してください。')
    return node


def _convert(values, key, spec):
    mode = spec['mode']
    if mode == 'columns':
        return _literal(columns_argument(values,key,required=spec['required']))
    if mode == 'value':
        return _literal(values[key])
    text = _text(values,key,required=spec['required'])
    if mode == 'ref':
        return _name(text) if text.strip() else ast.Constant(None)
    if mode == 'refs':
        mapping = _json(text or '{}')
        if not isinstance(mapping,dict) or (spec['required'] and not mapping):
            raise ValueError('名前と変数の対応をJSONオブジェクトで指定してください。')
        return ast.Dict(keys=[ast.Constant(k) for k in mapping], values=[_name(v) for v in mapping.values()])
    if mode == 'json':
        return _literal(_json(text))
    if mode == 'scalar':
        try:
            value = json.loads(text)
        except ValueError:
            value = text
        if isinstance(value,(dict,list)) or value is None:
            raise ValueError('単一のグループ値を指定してください。')
        return _literal(value)
    if mode in ('float','optional_int'):
        if mode == 'optional_int' and not text.strip():
            return ast.Constant(None)
        try:
            value = float(text) if mode=='float' else int(text)
        except ValueError as error:
            raise ValueError('数値を指定してください。') from error
        if not math.isfinite(value) or (mode=='optional_int' and value<0):
            raise ValueError('数値の範囲を確認してください。')
        return _literal(value)
    if mode == 'column':
        return ast.Constant(text or None)
    return ast.Constant(text)


def _check_columns(values, params):
    # Disallow leakage/overlap for training and grouped statistics.
    keys = ('features','categories','target','group_column') if 'features' in params else ('columns','group_columns')
    selected = []
    for key in keys:
        if key not in params:
            continue
        if params[key]['mode']=='columns':
            selected.extend(columns_argument(values,key))
        elif values.get(key):
            selected.append(values[key])
    if len(set(selected)) != len(selected):
        raise ValueError('目的変数・説明変数・グループ列は重複なく指定してください。')
    if values.get('interactions') and not columns_argument(values,'categories'):
        raise ValueError('交互作用を含める場合はカテゴリ説明変数を選択してください。')


def build_support(connector, specs):
    fields = {}
    for action,spec in specs.items():
        outputs = {'output_'+k for k in spec['outputs']} if spec['outputs'] else {'output_variable'}
        fields[connector+'.'+action] = set(spec['params']) | outputs | ({'input_variable'} if spec['has_data'] else set())

    class Controls(AnalyticsControls):
        @property
        def params(self):
            return specs.get(self.form.model.action,{}).get('params',{})

        @property
        def multi_fields(self):
            return tuple(k for k,p in self.params.items() if p['mode']=='columns')

        @property
        def single_fields(self):
            return tuple(k for k,p in self.params.items() if p['mode']=='column')

        @property
        def column_roles(self):
            return {k:p['role'] for k,p in self.params.items() if p['role']}

        def rows(self):
            # No custom packing: preserve the existing form's widget layout.
            return self.form._field_rows(())

    def generate(kind, values, module_path):
        if kind not in fields:
            raise ValueError('未対応の分析アクションです。')
        action = kind.split('.',1)[1]
        spec = specs[action]
        evaluation = spec.get('optional_evaluation', {}) if not values.get('evaluate', True) else {}
        active_params = {k:p for k,p in spec['params'].items() if k not in evaluation.get('params', ())}
        _check_columns(values,active_params)
        params = {k:_convert(values,k,p) for k,p in active_params.items()}
        params.update({k:_literal(v) for k,v in spec.get('fixed', {}).items()})
        if spec['has_data']:
            params['data'] = _name(_identifier(values,'input_variable'))
        if 'params' in params:
            _mapping(params['params'],'モデルパラメータ')
        if 'parameter_space' in params:
            _mapping(params['parameter_space'],'探索候補')
        if 'custom_metrics' in params:
            formulas = _mapping(params['custom_metrics'],'カスタム評価式')
            functions = _mapping(params.pop('metric_functions'),'カスタム評価関数')
            if {k.value for k in formulas.keys} & {k.value for k in functions.keys}:
                raise ValueError('カスタム指標名が重複しています。')
            formulas.keys.extend(functions.keys)
            formulas.values.extend(functions.values)
        if 'threshold' in params and not 0 <= params['threshold'].value <= 1:
            raise ValueError('閾値は0〜1にしてください。')
        if 'confidence' in params and not 0 < params['confidence'].value < 1:
            raise ValueError('信頼水準は0〜1の間にしてください。')
        if action=='load_model' and not values['trusted']:
            raise ValueError('信頼できるモデルファイルのみ読み込めます。')
        output = ({k:_identifier(values,'output_'+k) for k in spec['outputs']
                   if k not in evaluation.get('outputs', ())} if spec['outputs']
                  else {'result':_identifier(values,'output_variable')})
        if len(set(output.values())) != len(output):
            raise ValueError('出力変数名を重複なく指定してください。')
        reserved = set(output.values()) | {n.id for node in params.values() for n in ast.walk(node) if isinstance(n,ast.Name)}
        module = module_name_for(module_path)
        alias = module
        while alias in reserved:
            alias = '_'+alias
        reserved.add(alias)
        body = [ast.Import(names=[ast.alias(name=module,asname=alias if alias!=module else None)])]
        if 'fit_function' in params:
            algorithm = values['fit_function']
            allowed = {'fit_linear_regression','fit_logistic_regression','fit_decision_tree','fit_random_forest','fit_pairwise_ranking','fit_lambdamart'}
            if algorithm not in allowed:
                raise ValueError('学習アルゴリズムを指定してください。')
            fit = {k:params.pop(k) for k in ('features','target','categories','interactions','scale','params')}
            fit_task = params.pop('fit_task')
            if algorithm in ('fit_decision_tree','fit_random_forest'):
                fit['task'] = fit_task
            if algorithm in ('fit_pairwise_ranking','fit_lambdamart'):
                if not values.get('group_column') or values['task']!='ranking':
                    raise ValueError('ランキング学習にはグループ列とranking評価が必要です。')
                fit['group_column'] = params['group_column']
            if values['task']=='ranking' and not values.get('group_column'):
                raise ValueError('ランキング評価にはグループ列が必要です。')
            if values['task']=='classification' and not (algorithm=='fit_logistic_regression' or algorithm in ('fit_decision_tree','fit_random_forest') and fit_task.value=='classification'):
                raise ValueError('分類評価には分類モデルを指定してください。')
            params['fit_function'] = ast.Attribute(value=ast.Name(id=alias,ctx=ast.Load()),attr=algorithm,ctx=ast.Load())
            params['fit_kwargs'] = ast.Dict(keys=[ast.Constant(k) for k in fit],values=list(fit.values()))
        call = ast.Call(func=ast.Attribute(value=ast.Name(id=alias,ctx=ast.Load()),attr=spec.get('function', action),ctx=ast.Load()),args=[],keywords=[ast.keyword(arg=k,value=v) for k,v in params.items()])
        def assign(name,node):
            return ast.Assign(targets=[ast.Name(id=name,ctx=ast.Store())],value=node)
        if spec['outputs'] and len(output) == 1:
            key, name = next(iter(output.items()))
            body.extend([assign(name, ast.Subscript(value=call, slice=ast.Constant(key), ctx=ast.Load())),
                         ast.Expr(value=_name(name))])
        elif spec['outputs']:
            temp = '_zizai_analytics_result'
            while temp in reserved:
                temp = '_'+temp
            body.append(assign(temp,call))
            for key,name in output.items():
                body.append(assign(name,ast.Subscript(value=ast.Name(id=temp,ctx=ast.Load()),slice=ast.Constant(key),ctx=ast.Load())))
            body.append(ast.Delete(targets=[ast.Name(id=temp,ctx=ast.Del())]))
            body.append(ast.Expr(value=ast.Tuple(elts=[_name(n) for n in output.values()],ctx=ast.Load())))
        else:
            body.extend([assign(output['result'],call),ast.Expr(value=_name(output['result']))])
        return ast.unparse(ast.fix_missing_locations(ast.Module(body=body,type_ignores=[])))+'\n'

    return fields, Controls, generate
