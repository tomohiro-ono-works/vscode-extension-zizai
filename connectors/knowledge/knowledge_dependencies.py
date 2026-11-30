"""Traverse bounded, explicitly stored RDF dependency edges."""
from collections import deque
from graphlib import CycleError, TopologicalSorter
import re

import pandas as pd
from rdflib import URIRef


def dependency_uri(value, label):
    if not isinstance(value, str) or not re.fullmatch(r'''[A-Za-z][A-Za-z0-9+.-]*:[^\s<>"{}|\\^\x60]+''', value):
        raise ValueError(f'{label}には絶対URIを指定してください。')
    return URIRef(value)


def dependency_roots(values):
    if isinstance(values, pd.DataFrame):
        if 'node_uri' not in values or not values.columns.is_unique:
            raise ValueError('起点DataFrameには node_uri 列が必要です。')
        values = values['node_uri'].tolist()
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, (list, tuple)) or not values:
        raise ValueError('起点のURIを1件以上指定してください。')
    return sorted({dependency_uri(value, '起点') for value in values})


def _known(graph, node):
    return (node, None, None) in graph or (None, None, node) in graph


def _topological_order(dependencies, issues):
    sorter = TopologicalSorter({
        node: sorted(dependencies[node] - {node}) for node in sorted(dependencies)
    })
    try:
        sorter.prepare()
    except CycleError as error:
        cycle = tuple(str(node) for node in reversed(error.args[1]))
        issues.append(('cycle', cycle[0], None, cycle))
        return []
    if issues:
        return []
    order = []
    while sorter.is_active():
        ready = sorted(sorter.get_ready())
        order.extend(ready)
        sorter.done(*ready)
    return order


def traverse_dependencies(graph, roots, relation, registration, *, max_depth, max_nodes, max_edges):
    issues = []
    if len(roots) > max_nodes:
        issues.append(('max_nodes', str(roots[max_nodes]), None, None))
        roots = roots[:max_nodes]

    root_set = set(roots)
    depth = {node: 0 for node in roots}
    dependencies = {node: set() for node in roots}
    queue = deque(roots)
    edge_count = 0
    edge_limit = False
    reported_limits = {kind for kind, *_ in issues}
    missing_roots = {root for root in roots if not _known(graph, root)}
    issues.extend(('missing_root', str(root), None, None) for root in sorted(missing_roots))

    while queue and not edge_limit:
        node = queue.popleft()
        for target in graph.objects(node, relation):
            if edge_count == max_edges:
                issues.append(('max_edges', str(node), None, None))
                edge_limit = True
                break
            edge_count += 1
            if not isinstance(target, URIRef):
                issues.append(('non_uri_dependency', str(node), target.n3(), None))
                continue
            if target not in depth:
                limit = ('max_depth' if depth[node] >= max_depth
                         else 'max_nodes' if len(depth) >= max_nodes else None)
                if limit is not None:
                    if limit not in reported_limits:
                        issues.append((limit, str(node), str(target), None))
                        reported_limits.add(limit)
                    continue
                depth[target] = depth[node] + 1
                dependencies[target] = set()
                queue.append(target)
            dependencies[node].add(target)
            if target == node:
                issues.append(('self_dependency', str(node), str(node), None))

    if registration is not None:
        for node in sorted(depth):
            if node not in missing_roots and (node, registration, None) not in graph:
                issues.append(('unregistered_node', str(node), None, None))
    order = _topological_order(dependencies, issues)
    return {
        'nodes': pd.DataFrame([(str(node), depth[node], node in root_set) for node in sorted(depth)],
                              columns=['node_uri', 'depth', 'is_root']),
        'edges': pd.DataFrame([(str(node), str(target)) for node in sorted(dependencies)
                               for target in sorted(dependencies[node])],
                              columns=['node_uri', 'dependency_uri']),
        'order': pd.DataFrame([(rank, str(node)) for rank, node in enumerate(order, 1)],
                              columns=['position', 'node_uri']),
        'issues': pd.DataFrame(issues, columns=['issue', 'node_uri', 'dependency_uri', 'cycle_path']),
    }
