"""Evidence-bound development cases for a trusted project workspace."""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import json
import re

from . import db
from .config import SUPPORTED_EXTENSIONS, secure_path
from .data_ci import digest
from .ingest import scan_sources
from .retrieve import tokens

SCHEMA_VERSION = 1
MODE = 'document_cases_v1'
FIELD = re.compile(r'^\s*(?:[-*] )?(?:\*\*)?([A-Za-z][\w /()_.-]{1,60}):(?:\*\*)?\s+([^\n]{2,240})$')
DEFINITION = re.compile(r'^([A-Z][\w -]{2,60}?) (is|are) (.{6,200})[.]$')
HEADING = re.compile(r'^\s*#{1,6}\s+(.*)')
PAGE = re.compile(r'^\[Page (\d+)\]$')
SOURCE_FIELDS = ('id', 'path', 'name', 'authority', 'jurisdiction', 'effective_from',
                 'effective_to', 'policy_scope')


def _snapshot(cfg: dict) -> tuple[dict, list[dict], dict, list[dict]]:
    root = Path(cfg['_root'])
    sources = {s['id']: {key: s[key] for key in SOURCE_FIELDS if key in s} for s in cfg['sources']}
    extraction_cfg = {**cfg, 'settings': {**cfg.get('settings', {}), 'chunk_strategy': 'sentences',
                                          'table_evidence': True}}
    docs, passages = scan_sources(extraction_cfg)
    by_id = {d['id']: d for d in docs}
    by_path = {d['path'] for d in docs}
    issues = []
    for source in sources.values():
        for path in sorted(secure_path(root, source['path']).rglob('*')):
            if not path.is_file():
                continue
            relative = path.relative_to(root).as_posix()
            if path.suffix.lower() not in SUPPORTED_EXTENSIONS or relative not in by_path:
                issues.append({'source_id': source['id'], 'path': relative,
                               'issue': 'unsupported_format' if path.suffix.lower() not in SUPPORTED_EXTENSIONS
                               else 'no_extractable_text'})
    versions = {doc['id']: doc['fingerprint'] for doc in docs}
    binding = {'documents': versions, 'sources': sources, 'passages_sha256': digest(passages)}
    return binding, passages, by_id, issues


def _proposals(passages, docs, sources):
    proposals, issues = [], []
    location = defaultdict(dict)
    for passage in sorted(passages, key=lambda p: (p['document_id'], p['start'])):
        document = docs[passage['document_id']]
        metadata = sources[passage['source_id']]
        if passage['chunk_strategy'] == 'table':
            issues.append({'document_id': document['id'], 'passage_id': passage['id'],
                           'issue': 'table_retained_requires_task_authoring'})
            continue
        cursor = passage['start']
        for raw in passage['text'].splitlines(keepends=True):
            line = raw.rstrip('\r\n')
            start, cursor = cursor, cursor + len(raw)
            loc = location[document['id']]
            if match := HEADING.fullmatch(line):
                loc['section'] = match[1]
                continue
            if match := PAGE.fullmatch(line):
                loc['page'] = int(match[1])
                continue
            field = FIELD.fullmatch(line)
            definition = DEFINITION.fullmatch(line)
            match = field or definition
            if not match or (passage['fragmented'] and
                             (start == passage['start'] or start + len(line) == passage['end'])):
                continue
            subject, *parts = (part.strip() for part in match.groups())
            value = parts[-1]
            if not subject or not value or len(tokens(value)) > 40:
                continue
            label = loc.get('section') or document['title']
            question = (f'What value does {document["title"]} list for {subject} in {label}?'
                        if field and label != document['title'] else
                        f'What value does {document["title"]} list for {subject}?'
                        if field else f'Complete the statement from {document["title"]} using only the missing words: {subject} {parts[0]} ____.')
            anchor = {'document_id': document['id'], 'source_id': document['source_id'],
                      'document_version': document['fingerprint'], 'passage_id': passage['id'],
                      'start': start, 'end': start + len(line), 'quote': line, **loc}
            task = {'question': question, 'expected': value, 'scoring': 'qa_exact', 'split': 'development',
                    'category': 'factual_extraction' if field else 'statement_completion', 'topic': label,
                    'difficulty': 'direct', 'critical': False, 'evidence': [anchor],
                    'applicability': {k: metadata[k] for k in
                                      ('effective_from', 'effective_to', 'jurisdiction', 'policy_scope', 'authority')
                                      if k in metadata},
                    'reasoning_steps': ['Locate the cited field or definition and extract its value.'],
                    'verification': 'literal_rule_match', 'evidence_sufficiency': 'literal_match',
                    'confidence': 'literal extraction; semantic adequacy pending',
                    'status': 'pending', 'human_approval_required': True}
            proposals.append((subject.casefold(), task))
    return proposals, issues


def _seal(value: dict) -> dict:
    return {**value, 'id': digest(value)}


def _validate(batch: dict) -> None:
    if (batch.get('schema_version') != SCHEMA_VERSION or batch.get('id') !=
            digest({k: v for k, v in batch.items() if k != 'id'})):
        raise ValueError('Case revision integrity check failed')


def generate(cfg: dict, *, budget: int = 20, priority_sources: list[str] | None = None,
             use_case: str = '', advanced: bool = False) -> dict:
    if type(budget) is not int or not 1 <= budget <= 100 or len(use_case) > 500:
        raise ValueError('Use a case budget of 1–100 and a use case of at most 500 characters')
    binding, passages, docs, issues = _snapshot(cfg)
    priorities = set(priority_sources or [])
    if not priorities <= binding['sources'].keys():
        raise ValueError('Priority includes an unknown source')
    candidates, retained_issues = _proposals(passages, docs, binding['sources'])
    values = defaultdict(set)
    for subject, task in candidates:
        values[subject].add(task['expected'].casefold())
    if advanced:
        from .advanced_cases import derive
        from .catalog_cases import derive_catalog
        linked = derive_catalog(passages, docs, budget)
        candidates = linked + derive(candidates, passages, docs, budget)
        from .component_grading import expected_fields
        for _, task in candidates:
            task['components'] = expected_fields(task)
    queues = defaultdict(list)
    seen = set()
    focus = set(tokens(use_case))
    candidates.sort(key=lambda entry: (-len(focus & set(tokens(entry[1]['question']))),
                                       entry[1]['question'], entry[1]['evidence'][0]['start']))
    for subject, task in candidates:
        anchor = task['evidence'][0]
        key = (anchor['document_id'], subject, task['expected'].casefold())
        if key in seen:
            continue
        seen.add(key)
        if len(values[subject]) > 1:
            task.update(verification='competing_values_require_review',
                        evidence_sufficiency='scope_or_conflict_unresolved')
        task['id'] = digest({'question': task['question'], 'evidence': task['evidence']})
        queues[anchor['document_id']].append(task)
    cases = []
    ordering = sorted(queues, key=lambda key: (docs[key]['source_id'] not in priorities, key))
    for index in range(min(budget, max(map(len, queues.values()), default=0))):
        for document_id in ordering:
            if index < len(queues[document_id]) and len(cases) < budget:
                cases.append(queues[document_id][index])
        if len(cases) == budget:
            break
    coverage = {field: dict(Counter(case[field] for case in cases)) for field in ('category', 'topic')}
    for field in ('source_id', 'document_version', 'document_id'):
        coverage[field] = dict(Counter(value for case in cases for value in {anchor[field] for anchor in case['evidence']}))
    return _seal({'schema_version': SCHEMA_VERSION, 'system_type': 'RAG',
                  'binding': binding, 'cases': cases, 'coverage': coverage, 'use_case': use_case,
                  'issues': issues + retained_issues, 'budget': budget, 'parent_id': None,
                  'release_authorized': False, **({'advanced': True} if advanced else {})})


def review(cfg: dict, batch: dict, case_id: str, *, decision: str, reviewer: str,
           question: str | None = None, expected: str | None = None, rationale: str = '',
           critical: bool | None = None) -> dict:
    _validate(batch)
    if decision not in ('approve', 'reject', 'edit') or not reviewer.strip() or len(reviewer) > 200:
        raise ValueError('Review requires a reviewer and approve, reject or edit')
    if any(value is not None and (not value.strip() or len(value) > limit)
           for value, limit in ((question, 6000), (expected, 3000))) or len(rationale) > 2000:
        raise ValueError('Invalid edited question, answer or rationale')
    version = deepcopy({k: v for k, v in batch.items() if k != 'id'})
    case = next((c for c in version['cases'] if c['id'] == case_id), None)
    if case is None:
        raise ValueError('Unknown case')
    if decision == 'edit' and question is None and expected is None and critical is None:
        raise ValueError('Specify a question, answer or critical-task edit')
    if decision != 'edit' and (question is not None or expected is not None):
        raise ValueError('Submit edits as a separate revision before approval')
    if decision == 'edit':
        case.update(question=question if question is not None else case['question'],
                    expected=expected if expected is not None else case['expected'],
                    verification='edited_requires_review', status='pending')
    if decision == 'approve':
        _check_snapshot(cfg, batch)
        if not rationale.strip():
            raise ValueError('Approval requires a rationale')
        if case.get('derivation'):
            from .advanced_cases import verify
            from .catalog_cases import METHOD, verify_catalog
            check = verify_catalog if case['derivation']['method'] == METHOD else verify
            if not check(case):
                raise ValueError('Expected answer differs from recomputed evidence derivation')
        elif not any(case['expected'] in anchor['quote'] for anchor in case['evidence']):
            raise ValueError('Expected answer must occur literally in bound evidence')
        case['status'] = 'approved'
    if decision == 'reject':
        case['status'] = 'rejected'
    if critical is not None:
        case['critical'] = critical
    case['review'] = {'reviewer': reviewer, 'decision': decision, 'rationale': rationale}
    version['parent_id'] = batch['id']
    return _seal(version)


def _check_snapshot(cfg, batch):
    binding, passages, _, _ = _snapshot(cfg)
    if binding != batch['binding']:
        raise ValueError('Source snapshot changed. Generate a new case set.')
    passages_by_id = {passage['id']: passage for passage in passages}
    for case in batch['cases']:
        for anchor in case['evidence']:
            passage = passages_by_id.get(anchor['passage_id'])
            if passage is None or any(anchor[key] != passage[key] for key in ('document_id', 'source_id')):
                raise ValueError('Evidence passage is outside the current snapshot')
            start, end = anchor['start'] - passage['start'], anchor['end'] - passage['start']
            if (not 0 <= start < end <= len(passage['text'])
                    or passage['text'][start:end] != anchor['quote']
                    or binding['documents'][anchor['document_id']] != anchor['document_version']):
                raise ValueError('Evidence span or document version does not match the snapshot')


def export(cfg: dict, batch: dict) -> list[dict]:
    _validate(batch)
    _check_snapshot(cfg, batch)
    fields = ('id', 'question', 'expected', 'scoring', 'split', 'category', 'evidence', 'critical')
    return [{**{field: case[field] for field in fields},
             **{field: case[field] for field in ('components', 'derivation') if field in case},
             'review_status': 'approved',
             'reviewer': case['review']['reviewer'], 'group_id': case['evidence'][0]['document_id']}
            for case in batch['cases'] if case['status'] == 'approved']


def save(cfg: dict, batch: dict) -> dict:
    _validate(batch)
    now = datetime.now(timezone.utc).isoformat()
    with db.connect(cfg) as conn:
        conn.execute('INSERT OR IGNORE INTO runs VALUES (?,?,?,?,?,?,?,?)',
                     (batch['id'], now, now, 'completed', MODE, '[]',
                      json.dumps(batch, ensure_ascii=False), None))
        conn.commit()
    return batch


def get(cfg: dict, identifier: str) -> dict:
    row = db.get(cfg, identifier)
    if row is None or row['mode'] != MODE:
        raise ValueError('Unknown document case revision')
    _validate(row['report'])
    return row['report']
