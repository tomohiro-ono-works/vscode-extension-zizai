"""Regression tests for the three form actions and their generated code."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

import pandas as pd
from pandas.testing import assert_frame_equal
from zizai.forms import create_form


CATALOG = Path(__file__).resolve().parents[3] / 'connectors'


class TaskActionTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(sys, 'path', [
            str(CATALOG / 'dataintegration'), str(CATALOG / 'knowledge'), *sys.path,
        ]))

    def form(self, connector, action, namespace):
        form = create_form(CATALOG, connector=connector, namespace=namespace)
        self.addCleanup(form.close)
        form.action.value = action
        return form

    def test_python_loop_generates_without_running_body_and_switches_fields(self):
        namespace = {'source_df': pd.DataFrame({'amount': [7, 9]}), 'received': []}
        form = self.form('python', 'generate_loop', namespace)
        fields = form.field_widgets
        self.assertNotIn('loop_variable', fields)
        self.assertIn('# ここに処理コードを入れてください', fields['body'].value)
        self.assertEqual(fields['input_variable'].layout.display, 'none')
        self.assertIn('pass', form.model.generate())
        fields['count'].value = 0
        fields['body'].value = 'received.append(i)'
        exec(form.model.generate(), namespace)
        self.assertEqual(namespace['received'], [])
        fields['count'].value = -1
        self.assertTrue(form.generate_button.disabled)
        fields['mode'].value = 'dataframe'
        self.assertEqual(fields['count'].layout.display, 'none')
        fields['input_variable'].value = 'source_df'
        self.assertTrue(form.model.generate().startswith('for i in source_df.itertuples(index=False):'))
        fields['body'].value = '    if i.amount > 7:\n        received.append(i.amount)'
        form.generate_button.click()
        self.assertEqual(namespace['received'], [])
        exec(form.result, namespace)
        self.assertEqual(namespace['received'], [9])
        fields['body'].value = 'received.append("""first\nsecond""")'
        exec(form.model.generate(), namespace)
        self.assertEqual(namespace['received'][-1], 'first\nsecond')
        fields['body'].value = 'if incorrect:'
        self.assertTrue(form.generate_button.disabled)
        fields['body'].value = ''
        self.assertIn('pass', form.model.generate())

    def test_integrity_primary_foreign_quantity_checks_preserve_original_rows(self):
        from dataintegration_connector import validate_integrity

        data = pd.DataFrame({'shop': ['a', 'a', 'b', None, 'q'], 'id': [1, 1, 2, 3, 4],
                             'qty': [2, -1, 'bad', None, '3']}, index=[8, 8, 6, 7, 5])
        reference = pd.DataFrame({'r_shop': ['a', 'a', 'b'], 'r_id': [1, 1, 2]})
        original = data.copy(deep=True)
        primary = validate_integrity(data, check='primary_key', columns=['shop', 'id'])
        self.assertEqual(primary.reason.tolist(), ['duplicate_key', 'duplicate_key', None, 'null_key', None])
        foreign = validate_integrity(data, check='foreign_key', columns=['shop', 'id'], reference=reference,
                                     reference_columns=['r_shop', 'r_id'], allow_null=True)
        self.assertEqual(foreign.loc[foreign.side == 'input', 'reason'].tolist(),
                         ['reference_duplicate', 'reference_duplicate', None, None, 'reference_missing'])
        self.assertEqual(foreign.loc[foreign.side == 'reference', 'row_number'].tolist(), [1, 2])
        quantity = validate_integrity(data, check='quantity', columns=['qty'], minimum=0)
        self.assertEqual(quantity.reason.tolist(), [None, 'below_minimum', 'not_numeric', 'null_quantity', None])
        self.assertEqual(quantity.row_number.tolist(), [1, 2, 3, 4, 5])
        self.assertEqual(quantity.row_index.tolist(), [8, 8, 6, 7, 5])
        assert_frame_equal(data, original)
        bounded = validate_integrity(pd.DataFrame({'qty': [0, 1, 2, True, float('inf'), None]}),
                                     check='quantity', columns=['qty'], minimum=0, maximum=2,
                                     minimum_inclusive=False, maximum_inclusive=False, allow_null=True)
        self.assertEqual(bounded.reason.tolist(),
                         ['below_minimum', None, 'above_maximum', 'not_numeric', 'not_numeric', None])
        self.assertTrue(validate_integrity(data.iloc[:0], check='primary_key', columns=['id']).empty)
        with self.assertRaises(ValueError):
            validate_integrity(data, check='primary_key', columns=['absent'])

        namespace = {'data': data, 'reference': reference}
        form = self.form('dataintegration', 'validate_integrity', namespace)
        fields = form.field_widgets
        fields['input_variable'].value = 'data'
        fields['check'].value = 'foreign_key'
        fields['columns'].value = 'shop\nid'
        fields['reference_variable'].value = 'reference'
        fields['reference_columns'].value = 'r_shop\nr_id'
        fields['allow_null'].value = True
        exec(form.model.generate(), namespace)
        assert_frame_equal(namespace['integrity_df'], foreign)

    def test_integrity_group_totals_checks_missing_groups_and_invalid_amounts(self):
        from dataintegration_connector import validate_integrity

        data = pd.DataFrame({'key': ['a', 'a', 'b', 'c', 'd'], 'qty': [2, 3, 4, 'bad', 1]})
        reference = pd.DataFrame({'other_key': ['a', 'b', 'c', 'e'], 'qty': [5, 10, 3, 4]})
        result = validate_integrity(data, check='group_total', columns=['key'], reference=reference,
                                    reference_columns=['other_key'],
                                    quantity_column='qty', reference_quantity_column='qty')
        reasons = {key[0]: reason for key, reason in zip(result['key'], result.reason)}
        self.assertEqual(reasons, {'a': None, 'b': 'total_mismatch', 'c': 'not_numeric',
                                   'd': 'reference_missing', 'e': 'input_missing'})
        invalid = result.loc[(result.side == 'input') & (result.reason == 'not_numeric')]
        self.assertEqual(invalid.row_number.tolist(), [4])

    def test_knowledge_dependency_traversal_uses_selected_graph_and_is_read_only(self):
        from knowledge_connector import add_triples, resolve_dependencies

        with TemporaryDirectory() as path:
            db = Path(path).resolve() / 'graphs.sqlite'
            graph_uri = 'urn:graph:project'
            triples = pd.DataFrame([
                ('<urn:a>', '<urn:depends>', '<urn:b>'),
                ('<urn:a>', '<urn:depends>', '<urn:c>'),
                ('<urn:b>', '<urn:depends>', '<urn:d>'),
                ('<urn:c>', '<urn:depends>', '<urn:d>'),
                ('<urn:d>', '<urn:registered>', '"approved"'),
            ], columns=['subject', 'predicate', 'object'])
            add_triples(db, triples, graph_uri)
            add_triples(db, pd.DataFrame([('<urn:d>', '<urn:depends>', '<urn:a>')],
                                        columns=triples.columns), 'urn:graph:other')
            original = db.read_bytes()
            options = {'graph_uri': graph_uri, 'root_uris': ['urn:a', 'urn:c', 'urn:a'],
                       'dependency_uri': 'urn:depends'}
            result = resolve_dependencies(db, **options)
            self.assertEqual(result['order'].node_uri.tolist(), ['urn:d', 'urn:b', 'urn:c', 'urn:a'])
            self.assertEqual(len(result['edges']), 4)
            self.assertTrue(result['issues'].empty)
            limited = resolve_dependencies(db, **options, max_depth=0)
            self.assertTrue(limited['order'].empty)
            self.assertIn('max_depth', limited['issues'].issue.tolist())
            strict = resolve_dependencies(db, **options, registration_uri='urn:registered')
            self.assertTrue(strict['order'].empty)
            self.assertIn('unregistered_node', strict['issues'].issue.tolist())
            missing = resolve_dependencies(db, graph_uri=graph_uri, root_uris=['urn:absent'],
                                           dependency_uri='urn:depends')
            self.assertEqual(missing['issues'].issue.tolist(), ['missing_root'])
            for option, issue in (({'max_nodes': 2}, 'max_nodes'), ({'max_edges': 1}, 'max_edges')):
                with self.subTest(issue=issue):
                    capped = resolve_dependencies(db, **options, **option)
                    self.assertIn(issue, capped['issues'].issue.tolist())
                    self.assertTrue(capped['order'].empty)
            with self.assertRaisesRegex(ValueError, '起点'):
                resolve_dependencies(db, **{**options, 'root_uris': []})
            using_dataframe = resolve_dependencies(
                db, **{**options, 'root_uris': pd.DataFrame({'node_uri': ['urn:a', 'urn:c']})},
            )
            assert_frame_equal(using_dataframe['order'], result['order'])
            self.assertEqual(db.read_bytes(), original)

            namespace = {}
            form = self.form('knowledge', 'resolve_dependencies', namespace)
            for key, value in {'db_file': str(db), **options, 'root_uris': 'urn:a\nurn:c'}.items():
                form.field_widgets[key].value = value
            exec(form.model.generate(), namespace)
            assert_frame_equal(namespace['dependency_result']['order'], result['order'])

    def test_knowledge_distinguishes_cycle_and_self_dependency(self):
        from knowledge_connector import add_triples, resolve_dependencies

        with TemporaryDirectory() as path:
            db = Path(path) / 'graphs.sqlite'
            add_triples(db, pd.DataFrame([
                ('<urn:a>', '<urn:dep>', '<urn:b>'), ('<urn:b>', '<urn:dep>', '<urn:a>'),
                ('<urn:a>', '<urn:dep>', '<urn:a>'),
            ], columns=['subject', 'predicate', 'object']), 'urn:graph')
            result = resolve_dependencies(db, graph_uri='urn:graph', root_uris=['urn:a'], dependency_uri='urn:dep')
            self.assertTrue(result['order'].empty)
            self.assertEqual(set(result['issues'].issue), {'cycle', 'self_dependency'})

    def test_knowledge_sorts_available_nodes_and_allows_reference_only_leaves(self):
        from knowledge_connector import add_triples, resolve_dependencies

        with TemporaryDirectory() as path:
            db = Path(path) / 'graphs.sqlite'
            add_triples(db, pd.DataFrame([
                ('<urn:a>', '<urn:dep>', '<urn:y>'),
                ('<urn:b>', '<urn:dep>', '<urn:x>'),
            ], columns=['subject', 'predicate', 'object']), 'urn:graph')
            result = resolve_dependencies(db, graph_uri='urn:graph', root_uris=['urn:b', 'urn:a'],
                                          dependency_uri='urn:dep')
            self.assertTrue(result['issues'].empty)
            self.assertEqual(result['order'].node_uri.tolist(), ['urn:x', 'urn:y', 'urn:a', 'urn:b'])
