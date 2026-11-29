"""Tests for full analytics forms and optimization. Run after installing analytics extras."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import source_test_support
import pandas as pd
from zizai.form_definition import load_definition
from zizai.forms import create_form


class AnalyticsExpansionTests(unittest.TestCase):
    def test_all_actions_are_registered(self):
        d = load_definition(source_test_support.REPO / 'connectors')
        self.assertEqual(len(d['connectors']['statistics']['actions']), 7)
        self.assertEqual(list(d['connectors']['machine_learning']['actions']), [
            'compare_classification', 'train_classification', 'compare_regression',
            'train_regression', 'predict',
        ])

    def test_ranking_outputs_are_independent_variables(self):
        shared = source_test_support.REPO / 'connectors'
        data = pd.DataFrame({'g':[1,1,2,2],'adopted':[1,0,0,1],'score':[2.,1.,1.,2.]})
        with patch.object(sys,'path',[str(shared/'machine_learning'),*sys.path]):
            import machine_learning_connector as ml
            result = ml.evaluate_ranking(
                data, target='adopted', group_column='g',
                custom_metrics={'combined': "metrics['hit@1'] + mrr"},
            )
        self.assertEqual(len(result['predictions_df']),4)
        self.assertEqual(len(result['groups_df']),2)
        self.assertEqual(result['metrics_df'].set_index('metric').loc['combined','value'],2.)

    def test_compare_classifiers_and_apply_trained_model(self):
        shared = source_test_support.REPO / 'connectors'
        data = pd.DataFrame({'x': range(20), 'target': [0, 1] * 10})
        scope = {'df': data}
        form = create_form(shared, namespace=scope)
        self.addCleanup(form.close)
        form.connector.value = 'machine_learning'

        def generate_and_run():
            self.assertFalse(form.generate_button.disabled, form.message.value)
            form.generate_button.click()
            with patch.object(sys, 'path', [str(shared / 'machine_learning'), *sys.path]):
                exec(compile(form.result, '<machine learning form>', 'exec'), scope)

        form.action.value = 'compare_classification'
        fields = form.field_widgets
        fields['input_variable'].value = 'df'
        fields['features'].value = ('x',)
        fields['target'].value = 'target'
        algorithms = fields['algorithms']
        algorithms.toggle.value = True
        self.assertEqual([option.description for option in algorithms.menu.children],
                         ['ロジスティック回帰', '決定木', 'ランダムフォレスト'])
        for option in algorithms.menu.children[:2]:
            option.value = True
        algorithms.toggle.value = False
        self.assertEqual(algorithms.value, ('fit_logistic_regression', 'fit_decision_tree'))
        fields['model_settings'].value = json.dumps({
            'fit_decision_tree': {'parameter_space': {'max_depth': [1, 2]}},
        })
        fields['metric'].value = 'combined'
        fields['custom_metrics'].value = '{"combined":"0.5 * f1 + 0.5 * accuracy"}'
        fields['folds'].value = 2
        generate_and_run()
        table = scope['comparison_df']
        self.assertEqual(table['algorithm'].value_counts().to_dict(), {
            'fit_decision_tree': 2, 'fit_logistic_regression': 1,
        })
        self.assertTrue(table['status'].eq('ok').all())
        self.assertTrue(table['mean_combined'].notna().all())
        self.assertNotIn('model', scope)

        form.action.value = 'train_classification'
        fields = form.field_widgets
        fields['algorithm'].value = 'fit_decision_tree'
        fields['params'].value = '{"max_depth":2}'
        self.assertEqual(fields['folds'].layout.display, 'none')
        fields['evaluate'].value = True
        self.assertIsNone(fields['folds'].layout.display)
        fields['folds'].value = 2
        generate_and_run()
        self.assertEqual(scope['model'].estimator.max_depth, 2)
        self.assertIn('f1', scope['metrics_df']['metric'].values)

        form.action.value = 'predict'
        form.field_widgets['model'].value = 'model'
        generate_and_run()
        self.assertEqual(len(scope['predictions_df']), len(data))
        self.assertLessEqual(set(scope['predictions_df']['prediction']), {0, 1})

        with tempfile.TemporaryDirectory() as folder:
            model_file = Path(folder) / 'classifier.joblib'
            form.action.value = 'train_classification'
            fields = form.field_widgets
            fields['features'].value = ('x',)
            fields['target'].value = 'target'
            fields['file_path'].value = str(model_file)
            generate_and_run()
            self.assertTrue(model_file.is_file())

            form.action.value = 'predict'
            form.field_widgets['file_path'].value = str(model_file)
            self.assertTrue(form.generate_button.disabled)
            form.field_widgets['trusted'].value = True
            generate_and_run()
            self.assertEqual(len(scope['predictions_df']), len(data))

    def test_compare_regressors_without_tuning(self):
        shared = source_test_support.REPO / 'connectors'
        data = pd.DataFrame({'x': range(12), 'y': range(12)})
        scope = {'df': data}
        form = create_form(shared, namespace=scope)
        self.addCleanup(form.close)
        form.connector.value = 'machine_learning'
        form.action.value = 'compare_regression'
        fields = form.field_widgets
        fields['input_variable'].value = 'df'
        fields['features'].value = ('x',)
        fields['target'].value = 'y'
        fields['algorithms'].value = ('fit_linear_regression', 'fit_decision_tree')
        fields['folds'].value = 3
        self.assertFalse(form.generate_button.disabled, form.message.value)
        form.generate_button.click()
        with patch.object(sys, 'path', [str(shared / 'machine_learning'), *sys.path]):
            exec(compile(form.result, '<regression candidate form>', 'exec'), scope)
        table = scope['comparison_df']
        self.assertEqual(table['algorithm'].tolist(), ['fit_linear_regression', 'fit_decision_tree'])
        self.assertTrue(table['valid_folds'].eq(3).all())
        self.assertEqual(table.loc[0, 'rank'], 1)

    def test_constrained_regression(self):
        shared = source_test_support.REPO / 'connectors'
        with patch.object(sys,'path',[str(shared/'machine_learning'),*sys.path]):
            import machine_learning_connector as ml
            d=pd.DataFrame({'x':[1.,2.,0.,3.],'z':[0.,1.,3.,2.],'y':[2.,4.,0.,6.]})
            m=ml.fit_linear_regression(d,features=['x','z'],target='y',params={
                'fit_intercept':False,'coefficient_bounds':{'x':[0,1],'z':[0,1]},'coefficient_sum':1})
            self.assertAlmostEqual(m.estimator.coef_.sum(),1.,places=6)
            self.assertTrue((m.estimator.coef_>=-1e-6).all())
            self.assertTrue((m.estimator.coef_<=1+1e-6).all())

    def test_joint_search(self):
        shared=source_test_support.REPO/'connectors'
        with patch.object(sys,'path',[str(shared/'machine_learning'),*sys.path]):
            import machine_learning_connector as ml
            d=pd.DataFrame({'x':range(12),'z':[1,0]*6,'y':range(12)})
            r=ml.optimize_parameters(d,fit_function=ml.fit_decision_tree,
                fit_kwargs={'features':['x','z'],'target':'y'},
                parameter_space={'max_depth':{'min':1,'max':2,'steps':2,'type':'int'}},
                metric='mae',direction='minimize',folds=3,explore_features=True)
            self.assertEqual(len(r['trials_df']),6)
            self.assertEqual(len(r['predictions_df']),12)
