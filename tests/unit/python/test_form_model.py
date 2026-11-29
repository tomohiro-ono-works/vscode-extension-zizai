"""Normal form selection, safe data loading and placeholder generation."""
import ast
import copy
from pathlib import Path
import unittest
from unittest.mock import patch

from zizai.form_definition import load_definition, parse_definition, sample_definition
from zizai.form_model import FormModel


class FormModelTests(unittest.TestCase):
    def setUp(self):
        self.definition = load_definition(Path(__file__).resolve().parents[3] / 'connectors')
        self.model = FormModel(self.definition)

    def choose(self, connector='csv', action='export'):
        self.model.set_connector(connector)
        self.model.set_action(action)

    def test_placeholder_uses_ids_and_does_not_execute_business_code(self):
        self.model = FormModel(sample_definition())
        self.choose('excel')
        self.model.set_value('folder', 'C:/データ/保存先')
        self.assertEqual(self.model.generate(), '{excel.exportのコードを生成}')
        self.assertEqual(self.model.values['folder'], 'C:/データ/保存先')

    def test_required_input_and_unselected_action_prevent_generation(self):
        with self.assertRaises(ValueError):
            self.model.generate()
        self.choose()
        with self.assertRaises(ValueError):
            self.model.generate()
        self.model.set_value('folder', '   ')
        with self.assertRaises(ValueError):
            self.model.generate()

    def test_parent_change_keeps_valid_action_and_compatible_settings(self):
        self.choose()
        self.model.set_value('folder', 'C:/keep')
        self.model.set_value('filename', 'report.csv')
        self.model.set_connector('excel')
        self.assertEqual(self.model.action, 'export')
        self.assertEqual(self.model.values['folder'], 'C:/keep')
        self.assertEqual(self.model.values['filename'], 'output.xlsx')

    def test_generated_csv_call_has_one_argument_per_line(self):
        self.choose()
        self.model.set_value('folder', 'C:/データ')
        self.model.set_value('input_variable', '売上')
        code = self.model.generate()
        self.assertIn('\ndata = 売上  # ', code)
        self.assertIn('csv_connector.write_csv(\n    data=data,\n', code)
        call = next(node for node in ast.walk(ast.parse(code)) if isinstance(node, ast.Call))
        self.assertEqual(len({arg.lineno for arg in call.keywords}), len(call.keywords))

    def test_generated_csv_explains_input_and_output_path_variables(self):
        self.choose()
        self.model.set_value('folder', 'C:/データ')
        self.model.set_value('input_variable', '売上')
        self.model.set_value('encoding', 'cp932')
        code = self.model.generate()
        self.assertIn('data = 売上  # 書き出すデータ（DataFrame）\n', code)
        self.assertIn("output_path = 'C:/データ/output.csv'  # 保存先ファイルのパス\n", code)
        self.assertIn("encoding = 'cp932'  # 文字コード\n", code)

    def test_generated_model_training_explains_direct_input_and_named_outputs(self):
        self.choose('machine_learning', 'train_regression')
        for field, value in {'input_variable': '学習データ', 'features': '["数量"]', 'target': '売上',
                             'output_model': '回帰モデル', 'output_metrics_df': '評価表', 'evaluate': True}.items():
            self.model.set_value(field, value)
        code = self.model.generate()
        self.assertIn('    data=学習データ,  # 入力DataFrame\n', code)
        self.assertIn("回帰モデル = _zizai_analytics_result['model']  # 学習済みモデルの出力変数\n", code)
        self.assertIn("評価表 = _zizai_analytics_result['metrics_df']  # 平均・標準偏差の出力変数\n", code)
        compile(code, '<generated-code>', 'exec')

    def test_multiline_custom_labels_stay_inside_comments(self):
        self.choose(action='import')
        self.model.set_value('file_path', 'C:/データ/入力.csv')
        action = self.model.actions['import']
        action['label'] = '読み込み\nnot_a_variable = 1'
        action['fields']['file_path']['label'] = '入力ファイル\r\nnot_a_variable = 2'
        code = self.model.generate()
        self.assertIn("file_path = 'C:/データ/入力.csv'  # 入力ファイル not_a_variable = 2\n", code)
        self.assertIn('df = csv_connector.read_csv(file_path=file_path)  # 読み込み not_a_variable = 1の結果を受け取る変数\n', code)
        self.assertNotIn('not_a_variable', {node.id for node in ast.walk(ast.parse(code)) if isinstance(node, ast.Name)})

    def test_generated_code_preserves_nested_calls_literals_and_single_arguments(self):
        self.choose()
        self.model.set_value('folder', 'C:/データ')
        self.model.set_value('input_variable', '売上')
        source = (
            '入力 = 売上\n'
            'for 行 in 入力:\n'
            '    結果 = convert(行, (lookup("東京, (本店)", key=行)), transform=lambda a, b: (a, b))\n'
            '    rows.append(結果)\n'
        )
        with patch('zizai.form_model.generation_support') as support:
            support.return_value.generate.return_value = source
            code = self.model.generate()
        self.assertEqual(ast.dump(ast.parse(code)), ast.dump(ast.parse(source)))
        self.assertIn('    結果 = convert(\n        行,\n', code)
        self.assertIn('        (lookup(\n            "東京, (本店)",\n            key=行,\n        )),\n', code)
        self.assertIn('    rows.append(結果)\n', code)

    def test_parent_change_clears_invalid_action_and_disables_generation(self):
        self.choose(action='import')
        self.model.set_connector('excel')
        self.assertIsNone(self.model.action)
        self.assertEqual(self.model.values, {})
        with self.assertRaises(ValueError):
            self.model.generate()

    def test_invalid_choice_and_integer_are_rejected_without_changing_values(self):
        self.choose(action='import')
        before = copy.deepcopy(self.model.values)
        with self.assertRaises(ValueError):
            self.model.set_value('encoding', 'not-a-choice')
        with self.assertRaises(ValueError):
            self.model.set_value('data_start_row', 0)
        self.assertEqual(self.model.values, before)

    def test_custom_yaml_changes_candidates_fields_and_message(self):
        config = parse_definition('''version: 1
output_template: "{connector}.{action} の準備"
connectors:
  local:
    label: ローカル
    actions:
      inspect:
        label: 確認
        fields:
          name: {label: 名前, type: text, required: true}
''')
        model = FormModel(config)
        model.set_connector('local')
        model.set_action('inspect')
        model.set_value('name', '\"; dangerous() #')
        self.assertEqual(model.generate(), '{local.inspect の準備}')

    def test_yaml_is_data_only_and_rejects_ambiguous_or_invalid_definitions(self):
        for text in ['!!python/object/apply:os.system [echo bad]',
                     'version: 1\nversion: 2',
                     'version: 1\nx: &x [1]\ny: *x',
                     'version: 1\nconnectors: {}',
                     'x' * (1024 * 1024 + 1)]:
            with self.subTest(text=text[:50]), self.assertRaises(ValueError):
                parse_definition(text)
        invalid = copy.deepcopy(self.definition)
        invalid['output_template'] = '{connector.__class__}'
        import yaml
        with self.assertRaises(ValueError):
            parse_definition(yaml.safe_dump(invalid))


if __name__ == '__main__':
    unittest.main()
