"""Versioned deterministic field comparison, independent of envelope validity."""
from __future__ import annotations

import json
import math
from decimal import Decimal
from typing import Any

from .grade import normalized
from .advanced_cases import NUMBER


def expected_fields(task: dict) -> dict[str, str]:
    if 'components' in task:
        return task['components']
    recipe = task.get('derivation', {})
    if recipe.get('method') == 'ordered_literal_pair':
        return dict(zip(('first', 'second'), recipe['operands'], strict=True))
    return {'answer': task['expected']}


def _equal(actual: Any, expected: str, numeric: bool) -> bool:
    if numeric:
        return type(actual) in (str, int, float) and bool(NUMBER.fullmatch(str(actual))) and (
            Decimal(str(actual)) == Decimal(expected))
    return isinstance(actual, str) and normalized(actual) == normalized(expected)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key')
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f'Invalid nonfinite JSON value {value}')


def assess(task: dict, raw: str, *, retrieved: list[dict] | None = None,
           aliases: dict[str, str] | None = None, historical: bool = False,
           finish_reason: str = 'stop') -> dict:
    expected = expected_fields(task)
    try:
        obj = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    except (TypeError, ValueError):
        obj = None
    fields = obj.get('fields') if isinstance(obj, dict) else None
    named = isinstance(fields, dict)
    declared_citations = obj.get('citations') if isinstance(obj, dict) else None
    scores_citations = retrieved is not None
    keys = {'fields', 'citations'} if scores_citations else {'fields'}
    format_valid = (named and set(fields) == set(expected) and set(obj) == keys
                    and all(type(value) in (str, int) or type(value) is float and math.isfinite(value)
                            for value in fields.values())
                    and (not scores_citations or isinstance(declared_citations, list)
                         and all(isinstance(cid, str) for cid in declared_citations)))
    if not named:
        fields = {}
        scalar = obj.get('answer') if isinstance(obj, dict) else raw
        if isinstance(scalar, str):
            if len(expected) == 1:
                fields = {next(iter(expected)): scalar}
            elif historical and scalar.count('|') == len(expected)-1:
                fields = dict(zip(expected, map(str.strip, scalar.split('|')), strict=True))
            elif historical:
                matches = [key for key, answer in expected.items() if _equal(scalar, answer, False)]
                if len(matches) == 1:
                    fields = {matches[0]: scalar}
    numeric = task.get('derivation', {}).get('method') == 'decimal_subtraction'
    checks = {name: {'actual': fields.get(name), 'expected': value,
                     'status': ('missing' if name not in fields else
                                'correct' if _equal(fields[name], value, numeric) or (name == 'lookup_value'
                                             and type(fields[name]) is int and str(fields[name]) == value) else 'incorrect')}
              for name, value in expected.items()}
    ids = {p['id'] for p in retrieved or []}
    aliases = aliases or {}
    citation_shape_valid = isinstance(declared_citations, list) and all(
        isinstance(cid, str) for cid in declared_citations)
    cites = []
    for cid in declared_citations if isinstance(declared_citations, list) else []:
        if isinstance(cid, str):
            cites.append(aliases.get(cid, cid))
        elif type(cid) is int and str(cid) in aliases:
            cites.append(aliases[str(cid)])
        else:
            cites.append(None)
    refs = task.get('evidence', [])
    def quote_hits(passages):
        return [any(c['document_id'] == ref['document_id'] and ref['quote'] in c['text']
                    for c in passages) for ref in refs]
    return {'schema_version': 1, 'fields': checks,
            'content_correct': all(v['status'] == 'correct' for v in checks.values()),
            'format_valid': bool(format_valid) and finish_reason == 'stop',
            'response_complete': finish_reason == 'stop',
            'citation_schema_valid': citation_shape_valid if scores_citations else None,
            'citation_ids_valid': (bool(cites) and all(c in ids for c in cites)) if scores_citations else None,
            'cited_passage_ids': cites if scores_citations else None,
            'retrieved_quote_hits': quote_hits(retrieved) if scores_citations and refs else None,
            'cited_quote_hits': quote_hits([p for p in retrieved if p['id'] in cites]) if scores_citations and refs else None,
            'semantic_grounding': None}
