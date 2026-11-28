"""Tests for full analytics forms and optimization. Run after installing analytics extras."""
import json
import sys
import unittest
from unittest.mock import patch

import source_test_support
import pandas as pd
from zizai.form_definition import load_definition
from zizai.forms import create_form


class AnalyticsExpansionTests(unittest.TestCase):
    def test_all_actions_are_registered(self):
        d = load_definition(source_test_support.REPO / 'connectors')
        self.assertEqual(len(d['connectors']['statistics']['actions']), 7)
        self.assertEqual(len(d['connectors']['machine_learning']['actions']), 19)

    def test_ranking_outputs_are_independent_variables(self):
        shared = source_test_support.REPO / 'connectors'
        data = pd.DataFrame({'g':[1,1,2,2],'adopted':[1,0,0,1],'score':[2.,1.,1.,2.]})
        f = create_form(shared, namespace={'df':data})
        self.addCleanup(f.close)
        f.connector.value = 'machine_learning'
        f.action.value = 'evaluate_ranking'
        w = f.field_widgets
        w['input_variable'].value = 'df'
        w['target'].value = 'adopted'
        w['score_column'].value = 'score'
        w['group_column'].value = 'g'
        w['custom_metrics'].value = json.dumps({'combined':"metrics['hit@1'] + mrr"})
        self.assertFalse(f.generate_button.disabled)
        f.generate_button.click()
        scope = {'df':data}
        with patch.object(sys,'path',[str(shared/'machine_learning'),*sys.path]):
            exec(compile(f.result,'<ranking>','exec'),scope)
        self.assertEqual(len(scope['predictions_df']),4)
        self.assertEqual(len(scope['groups_df']),2)
        self.assertEqual(scope['metrics_df'].set_index('metric').loc['combined','value'],2.)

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
