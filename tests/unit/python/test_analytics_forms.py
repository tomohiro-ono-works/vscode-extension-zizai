"""Exercise analytics column selectors and generated Python calls."""
import sys
import unittest
from unittest.mock import patch

import source_test_support
import pandas as pd
from ipywidgets import Checkbox
from zizai.forms import create_form


class AnalyticsFormTests(unittest.TestCase):
    def make_form(self, connector, action):
        shared = source_test_support.REPO / 'connectors'
        data = pd.DataFrame({'売上': [3, 5, 9, 11], '数量': [1, 2, 3, 4],
                             '区分': ['A', 'A', 'B', 'B']})
        form = create_form(shared, namespace={'df': data, 'other': pd.DataFrame({'別列': [1]})})
        self.addCleanup(form.close)
        form.connector.value = connector
        form.action.value = action
        self.assertTrue(form.generate_button.disabled)
        form.field_widgets['input_variable'].value = 'df'
        return shared, data, form

    def test_statistics_multiple_selection_and_execution(self):
        shared, data, form = self.make_form('statistics', 'describe')
        fields = form.field_widgets
        self.assertEqual(fields['columns'].options, ('売上', '数量'))
        self.assertEqual(fields['group_columns'].options, ('売上', '数量', '区分'))
        picker = fields['columns']
        self.assertEqual(picker.menu.layout.display, 'none')
        picker.toggle.value = True
        self.assertEqual(picker.menu.layout.display, '')
        self.assertEqual([option.description for option in picker.menu.children], ['売上', '数量'])
        for option in picker.menu.children:
            self.assertIsInstance(option, Checkbox)
            option.value = True
        picker.toggle.value = False
        self.assertEqual(picker.value, ('売上', '数量'))
        fields['group_columns'].value = ('区分',)
        self.assertFalse(form.generate_button.disabled)
        form.generate_button.click()
        self.assertIn('statistics_df = statistics_connector.describe(  # 出力DataFrame\n', form.result)
        self.assertIn("    columns=['売上', '数量'],  # 分析対象列\n", form.result)
        self.assertIn("    group_columns=['区分'],  # グループ列\n", form.result)
        self.assertIn('    data=df,  # 入力DataFrame\n', form.result)
        self.assertIn('\n)\nstatistics_df', form.result)
        scope = {'df': data}
        with patch.object(sys, 'path', [str(shared / 'statistics'), *sys.path]):
            exec(compile(form.result, '<statistics>', 'exec'), scope)
        self.assertEqual(len(scope['statistics_df']), 4)
        self.assertEqual(set(scope['statistics_df']['column']), {'売上', '数量'})

    def test_regression_selection_and_execution(self):
        shared, data, form = self.make_form('machine_learning', 'train_regression')
        fields = form.field_widgets
        fields['target'].value = '売上'
        fields['features'].value = ('数量',)
        fields['categories'].value = ('区分',)
        self.assertFalse(form.generate_button.disabled)
        fields['features'].value = ('売上',)
        self.assertTrue(form.generate_button.disabled)
        fields['features'].value = ('数量',)
        form.generate_button.click()
        scope = {'df': data}
        with patch.object(sys, 'path', [str(shared / 'machine_learning'), *sys.path]):
            exec(compile(form.result, '<regression>', 'exec'), scope)
        self.assertEqual(len(scope['model'].score(data)), len(data))
        self.assertNotIn('metrics_df', scope)

    def test_dataframe_switch_clears_old_selection(self):
        _, _, form = self.make_form('machine_learning', 'train_regression')
        fields = form.field_widgets
        fields['target'].value = '売上'
        fields['features'].value = ('数量',)
        old = fields['features']
        old.toggle.value = True
        old_option = old.menu.children[0]
        fields['input_variable'].value = 'other'
        self.assertIsNot(old, fields['features'])
        self.assertEqual(fields['features'].options, ('別列',))
        self.assertEqual(fields['features'].value, ())
        self.assertEqual(fields['target'].value, '')
        old_option.value = True
        self.assertEqual(fields['features'].value, ())
        self.assertTrue(form.generate_button.disabled)

    def test_dtype_filtered_options(self):
        shared = source_test_support.REPO / 'connectors'
        data = pd.DataFrame({
            'int': pd.Series([1, 2], dtype='int64'),
            'nullable_int': pd.Series([1, None], dtype='Int64'),
            'float': pd.Series([1.0, 2.0], dtype='float64'),
            'nullable_float': pd.Series([1.0, None], dtype='Float64'),
            'string': pd.Series(['A', 'B'], dtype='string'),
            'object_string': pd.Series(['A', None], dtype=object),
            'category': pd.Series(['A', 'B'], dtype='category'),
            'bool': pd.Series([True, False], dtype=bool),
            'nullable_bool': pd.Series([True, None], dtype='boolean'),
            'date': pd.date_range('2026-01-01', periods=2),
            'timedelta': pd.to_timedelta([1, 2], unit='D'),
            'complex': [1+1j, 2+2j],
            'mixed_object': pd.Series(['A', 1], dtype=object),
            'empty_object': pd.Series([None, None], dtype=object),
        })
        numeric = ('int', 'nullable_int', 'float', 'nullable_float')
        categorical = ('int', 'nullable_int', 'string', 'object_string', 'category',
                       'bool', 'nullable_bool')
        form = create_form(shared, namespace={'df': data, 'other': data[['float', 'date']]})
        self.addCleanup(form.close)
        form.connector.value = 'machine_learning'
        form.action.value = 'train_regression'
        fields = form.field_widgets
        fields['input_variable'].value = 'df'
        self.assertEqual(fields['features'].options, numeric)
        self.assertEqual(tuple(v for _, v in fields['target'].options), ('', *numeric))
        self.assertEqual(fields['categories'].options, categorical)
        fields['categories'].value = ('int',)
        fields['input_variable'].value = 'other'
        self.assertEqual(fields['features'].options, ('float',))
        self.assertEqual(fields['categories'].options, ())
        self.assertEqual(fields['categories'].value, ())
        self.assertTrue(fields['categories'].disabled)
        form.connector.value = 'statistics'
        form.action.value = 'describe'
        fields = form.field_widgets
        fields['input_variable'].value = 'df'
        self.assertEqual(fields['columns'].options, numeric)
        self.assertEqual(fields['group_columns'].options, categorical)
