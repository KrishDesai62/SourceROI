"""Content-addressed retrieval state and deterministic model inputs."""
import re
from .data_ci import digest


def ranking_receipt(*, membership, index_sha256, schema, statistics_sha256,
                    filters, reranker_sha256, embedding=None, fusion=None):
    """Record global dependencies independently of the issuer filter or returned hits."""
    data={'schema_version':1,'membership_sha256':digest(membership),'index_sha256':index_sha256,
          'index_schema':schema,'ranking_statistics_sha256':statistics_sha256,
          'filters':filters,'reranker_sha256':reranker_sha256,'embedding':embedding,'fusion':fusion,
          'dependency_scope':'corpus_wide'}
    return {'id':digest(data),**data}


def deterministic_input_key(*, wire, ordered_evidence, runtime_sha256, model_sha256, tool_responses=()):
    hashes=(runtime_sha256,model_sha256)
    if (wire.get('temperature') != 0 or type(wire.get('seed')) is not int
            or wire.get('cache_prompt') is not False
            or not wire.get('model') or not wire.get('messages')
            or any(not isinstance(h,str) or not re.fullmatch(r'[0-9a-f]{64}',h) for h in hashes)):
        raise ValueError('Reuse requires a pinned deterministic request and runtime')
    return digest({'wire':wire,'evidence':ordered_evidence,'runtime_sha256':runtime_sha256,
                   'model_sha256':model_sha256,'tool_responses':tool_responses})
