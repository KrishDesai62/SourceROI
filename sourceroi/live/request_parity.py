"""Validate frozen decoding controls and rendered evidence against the native wire body."""

def validate_request(model, body, *, context=None, envelope=None):
    expected = {'model': model['name'], 'temperature': model['temperature'],
                'seed': model['seed'], 'cache_prompt': False, 'max_tokens': model['max_output_tokens']}
    if any(body.get(key) != value for key, value in expected.items()):
        raise ValueError('Dispatched request differs from frozen model or decoding configuration')
    if envelope and body.get('response_format') != {'type': envelope}:
        raise ValueError('Dispatched response format differs from frozen configuration')
    if context is not None:
        messages = body['messages']
        ids = [str(i+1) if model.get('compact_source_ids') else row['id']
               for i, row in enumerate(context)]
        evidence = '\n\n'.join(f'[SOURCE_ID: {cid}] [{row["title"]}]\n{row["text"]}'
                                 for cid, row in zip(ids,context,strict=True))
        # Standard chat adapter supplies a distinct empty-evidence marker.
        valid = ('EVIDENCE:\n'+evidence+'\n\nQUESTION:\n',
                 'EVIDENCE:\n(no sources available)\n\nQUESTION:\n') if not context else (
                 'EVIDENCE:\n'+evidence+'\n\nQUESTION:\n',)
        if not messages[-1]['content'].startswith(valid):
            raise ValueError('Dispatched citation identifiers differ from frozen configuration')
