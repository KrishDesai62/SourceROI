"""Conservative document-derived paired lookup and exact table arithmetic."""
from collections import defaultdict
from decimal import Decimal
import re

NUMBER = re.compile(r'-?\d{1,16}(?:\.\d{1,8})?')


def derive(candidates, passages, docs, maximum):
    groups = defaultdict(list)
    for subject, case in candidates:
        groups[case['evidence'][0]['document_id']].append((subject, case))
    result = []
    for group in groups.values():
        group = [(subject, case) for subject, case in group if len(case['expected']) <= 72]
        if not group:
            continue
        first_subject, first = group[0]
        for subject, second in group[1:]:
            if subject == first_subject or first['evidence'][0]['passage_id'] == second['evidence'][0]['passage_id']:
                continue
            method = 'ordered_literal_pair'
            task = {**first, 'category': 'multiple_passages', 'difficulty': 'compositional',
                    'question': 'Answer both parts in order, separating the two short answers with |. '
                                'Cite the evidence for each part. (1) ' + first['question'] +
                                ' (2) ' + second['question'],
                    'expected': f"{first['expected']} | {second['expected']}", 'scoring': 'exact',
                    'evidence': first['evidence'] + second['evidence'],
                    'derivation': {'method': method, 'operands': [first['expected'], second['expected']]},
                    'reasoning_steps': ['Locate each statement in a distinct passage.', 'Return values in question order.'],
                    'verification': method, 'evidence_sufficiency': 'two_literal_spans'}
            result.append((method, task))
            break
    for chunk in passages:
        table = chunk.get('table')
        if not table or table['issues'] or chunk['fragmented']:
            continue
        headers = table['headers']
        rows = table['rows']
        if len(headers) < 2 or len(rows) < 2:
            continue
        names = [row[0]['text'] for row in rows]
        if len(set(s.casefold() for s in names)) != len(names) or any(not n or len(n) > 100 for n in names):
            continue
        for column in range(1, len(headers)):
            operands = [rows[i][column]['text'] for i in (0, 1)]
            header = headers[column]['text']
            if len(header) > 100 or not all(NUMBER.fullmatch(value) for value in operands):
                continue
            document = docs[chunk['document_id']]
            evidence = [{'document_id': document['id'], 'source_id': document['source_id'],
                         'document_version': document['fingerprint'], 'passage_id': chunk['id'],
                         'start': chunk['start'], 'end': chunk['end'], 'quote': chunk['text']}]
            method = 'decimal_subtraction'
            result.append((method, {
                'question': f'In {document["title"]}, subtract the {header} for {names[0]} from the {header} for {names[1]}. Return only the signed difference.',
                'expected': calculate(method, operands), 'scoring': 'exact', 'split': 'development',
                'category': 'table_arithmetic', 'topic': document['title'], 'difficulty': 'calculation',
                'critical': False, 'evidence': evidence, 'status': 'pending', 'human_approval_required': True,
                'derivation': {'method': method, 'operands': operands},
                'reasoning_steps': ['Locate the two labeled rows and the common column.', 'Subtract the first value from the second.'],
                'verification': method, 'evidence_sufficiency': 'explicit_rows_and_column',
                'applicability': {}, 'confidence': 'exact decimal calculation; scope and units require review',
            }))
            break
    return result[:maximum]


def calculate(method, operands):
    if len(operands) != 2:
        raise ValueError('Exactly two operands required')
    if method == 'ordered_literal_pair':
        return ' | '.join(operands)
    if method == 'decimal_subtraction' and all(NUMBER.fullmatch(s) for s in operands):
        value = Decimal(operands[1]) - Decimal(operands[0])
        return format(value, 'f')
    raise ValueError('Unknown document-case derivation')


def verify(case):
    recipe = case['derivation']
    operands = recipe['operands']
    if recipe['method'] == 'ordered_literal_pair':
        anchors = case['evidence']
        supported = (len(anchors) == 2 and anchors[0]['passage_id'] != anchors[1]['passage_id']
                     and all(value in anchor['quote'] for value, anchor in zip(operands, anchors, strict=True)))
    else:
        supported = all(any(value in anchor['quote'] for anchor in case['evidence']) for value in operands)
    return supported and calculate(recipe['method'], operands) == case['expected']
