"""Questions with an explicit cross-document lookup dependency."""
from collections import Counter
from .tables import csv_table

SCHEMAS = (('lookup_key', 'next_key'), ('next_key', 'lookup_value'))
METHOD = 'unique_catalog_join'


def _rows(table, schema):
    if not table or table['issues'] or tuple(c['text'] for c in table['headers']) != schema:
        return []
    return [tuple(c['text'] for c in row) for row in table['rows']]


def derive_catalog(passages, docs, maximum):
    records = []
    counts = [Counter(), Counter()]
    for chunk in passages:
        table = chunk.get('table')
        if not table or table['format'] != 'csv' or chunk['fragmented']:
            continue
        for index, schema in enumerate(SCHEMAS):
            for key, value in _rows(table, schema):
                counts[index][key] += 1
                if key and value and len(key) <= 100 and len(value) <= 120:
                    records.append((index, key, value, chunk))
    right = {key:(value,chunk) for index,key,value,chunk in records
             if index == 1 and counts[1][key] == 1}
    result = []
    for index, key, link, first in records:
        if index != 0 or counts[0][key] != 1 or link not in right:
            continue
        value, second = right[link]
        if first['document_id'] == second['document_id']:
            continue
        evidence = []
        for chunk in (first, second):
            document = docs[chunk['document_id']]
            evidence.append({'document_id':document['id'], 'document_version':document['fingerprint'],
                             'source_id':document['source_id'], 'passage_id':chunk['id'],
                             'start':chunk['start'], 'end':chunk['end'], 'quote':chunk['text']})
        case = {
            'question': (f'In {first["title"]}, look up the next_key for lookup_key {key!r}. '
                         f'Then use that next_key in {second["title"]} to find lookup_value. '
                         'Return next_key and lookup_value as named fields. Cite both tables.'),
            'expected': f'{link} | {value}', 'components': {'next_key':link,'lookup_value':value},
            'scoring':'exact', 'split':'development', 'category':'dependent_catalog_lookup',
            'topic':first['title'],'difficulty':'dependent','critical':False,'evidence':evidence,
            'status':'pending','human_approval_required':True,'verification':METHOD,
            'evidence_sufficiency':'unique_exact_key_join','applicability':{},
            'confidence':'exact join within the explicitly structured catalogues',
            'reasoning_steps':['Resolve lookup_key to next_key.', 'Use next_key to resolve lookup_value.'],
            'derivation':{'method':METHOD,'lookup_key':key,'operands':[link,value]},
        }
        result.append((METHOD,case))
        if len(result) == maximum:
            break
    return result


def verify_catalog(case):
    first, second = case['evidence']
    link, value = case['derivation']['operands']
    left = _rows(csv_table(first['quote']), SCHEMAS[0])
    right = _rows(csv_table(second['quote']), SCHEMAS[1])
    key = case['derivation']['lookup_key']
    return (first['document_id'] != second['document_id']
            and [v for k,v in left if k == key] == [link]
            and [v for k,v in right if k == link] == [value]
            and case['components'] == {'next_key':link,'lookup_value':value}
            and case['expected'] == f'{link} | {value}')
