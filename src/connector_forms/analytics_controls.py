"""Column selection and safe code generation for analytics forms."""
import ast
import json
from collections import Counter

from ..connector_codegen import _identifier, _text, module_name_for, render_call
from .controls import FormControls


def decode_columns(value):
    if value == '':
        return []
    try:
        columns = json.loads(value)
    except (TypeError, ValueError) as error:
        raise ValueError('列を候補から選択してください。') from error
    if (not isinstance(columns, list) or
            any(not isinstance(c, str) or not c.strip() for c in columns) or
            len(set(columns)) != len(columns)):
        raise ValueError('列は重複なく選択してください。')
    return columns


def encode_columns(columns):
    return json.dumps(list(columns), ensure_ascii=False) if columns else ''


def columns_argument(values, name, required=False):
    columns = decode_columns(_text(values, name, required=required))
    if required and not columns:
        raise ValueError(f'{name}を選択してください。')
    return columns


def generate_call(values, module_path, action, parameters):
    arguments = [ast.keyword(arg='data', value=ast.Name(
        id=_identifier(values, 'input_variable'), ctx=ast.Load()))]
    for name, value in parameters.items():
        node = (ast.List(elts=[ast.Constant(v) for v in value], ctx=ast.Load())
                if isinstance(value, list) else ast.Constant(value))
        arguments.append(ast.keyword(arg=name, value=node))
    return render_call(module_name_for(module_path), action, arguments,
                       _identifier(values, 'output_variable'), reading=True)


def eligible_columns(frame, role):
    """Return unique, named columns matching the analytics dtype policy."""
    from pandas.api.types import (
        infer_dtype, is_bool_dtype, is_float_dtype, is_integer_dtype,
        is_object_dtype, is_string_dtype,
    )
    import pandas as pd

    if role not in ('numeric', 'categorical'):
        raise ValueError('未対応の列分類です。')
    if not isinstance(frame, pd.DataFrame):
        return ()
    counts = Counter(frame.columns)
    columns = []
    for name, dtype in zip(frame.columns, frame.dtypes):
        if not isinstance(name, str) or not name.strip() or counts[name] != 1:
            continue
        if role == 'numeric':
            allowed = not is_bool_dtype(dtype) and (is_integer_dtype(dtype) or is_float_dtype(dtype))
        elif is_object_dtype(dtype):
            # object can hold arbitrary Python values, not only strings.
            allowed = infer_dtype(frame[name], skipna=True) in ('string', 'unicode')
        else:
            allowed = (is_integer_dtype(dtype) or is_bool_dtype(dtype)
                       or isinstance(dtype, pd.CategoricalDtype) or is_string_dtype(dtype))
        if allowed:
            columns.append(name)
    return tuple(columns)


class AnalyticsControls(FormControls):
    """Use the existing Notebook namespace and ipywidgets column controls."""
    multi_fields = ()
    single_fields = ()
    column_roles = {}

    def widget(self, name, label, value):
        if name == 'input_variable':
            return self.form._dataframe_picker(name, label)
        if name in (*self.multi_fields, *self.single_fields):
            return self._picker(name, label)
        return None

    def _columns(self, name):
        form = self.form
        frame = form._namespace.get(form.model.values.get('input_variable'))
        return eligible_columns(frame, self.column_roles[name])

    def _picker(self, name, label):
        form = self.form
        columns = self._columns(name)
        current = form.model.values[name]
        if name in self.multi_fields:
            from .checkbox_dropdown import CheckboxDropdown

            try:
                saved = decode_columns(current)
            except ValueError:
                saved = []
            selected = tuple(c for c in saved if c in columns)
            form.model.set_value(name, encode_columns(selected))
            picker = CheckboxDropdown(label, ((column, column) for column in columns), value=selected)
        else:
            selected = current if current in columns else ''
            form.model.set_value(name, selected)
            placeholder = '選択してください' if columns else '入力DataFrameの列を確認してください'
            picker = form._widgets.Dropdown(
                description=label, options=[(placeholder, ''), *((c, c) for c in columns)],
                value=selected, disabled=not columns)
        picker.description_allow_html = True
        picker.style.description_width = 'initial'
        return picker

    def value_changed(self, name, value):
        form = self.form
        if name in self.multi_fields:
            # NotebookForm initially validates the raw tuple as a text value.
            # Store its serialized representation and clear that transient error.
            if isinstance(value, tuple) and set(value) <= set(self._columns(name)):
                form.model.set_value(name, encode_columns(value))
                form._invalid_fields.discard(name)
            return
        if name != 'input_variable':
            return
        # Replace widgets, as Vector does, so queued indices from the old
        # DataFrame cannot be interpreted against the new candidate list.
        for field in (*self.multi_fields, *self.single_fields):
            previous = form.field_widgets[field]
            form.model.set_value(field, '')
            form._invalid_fields.discard(field)
            picker = self._picker(field, previous.description)
            picker.layout = previous.layout
            form._mark_field_size(field, picker)
            picker.observe(lambda change, key=field:
                           form._value_changed(key, change['new']), names='value')
            form.details.children = tuple(picker if item is previous else item
                                          for item in form.details.children)
            form.field_widgets[field] = picker
            form._dynamic[form._dynamic.index(previous)] = picker
            previous.unobserve_all('value')
            previous.close()

    def rows(self):
        # Column pickers are direct children of the form grid.
        return self.form._field_rows(())
