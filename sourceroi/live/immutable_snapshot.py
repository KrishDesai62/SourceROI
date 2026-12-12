"""A registered local snapshot capability backed by private, pinned bytes."""
from contextlib import nullcontext
from pathlib import Path
import sqlite3
from types import FunctionType, SimpleNamespace

from .data_ci import digest
from .experiment import sha
from .ingest import scan_sources


class ImmutableSnapshot:
    def __init__(self,cfg,index_bytes,expected_index,expected_manifest):
        if not index_bytes or sha(index_bytes)!=expected_index:
            raise ValueError('Index bytes differ from the frozen receipt')
        docs,chunks=scan_sources(cfg)
        registry={d['id']:d['fingerprint'] for d in docs}
        if registry!=expected_manifest:
            raise ValueError('Source registry differs from the frozen receipt')
        self._root=Path(cfg['_root']).resolve()
        self._manifest=registry
        self._ids=frozenset(c['id'] for c in chunks)
        self._scope=digest(cfg)
        self.identity=digest({'scope':self._scope,'index':expected_index,'manifest':registry})
        self._connection=sqlite3.connect(':memory:')
        try:
            self._connection.deserialize(index_bytes)
            self._connection.execute('PRAGMA query_only=ON')
        except BaseException:
            self._connection.close()
            raise
        self._closed=False

    def registry(self,cfg):
        if self._closed or digest(cfg)!=self._scope:
            raise ValueError('Immutable session is closed or belongs to a different configuration/workspace')
        return dict(self._manifest),self._ids

    def validate_payloads(self,expected):
        rows=self._connection.execute(
            'SELECT m.chunk_id, m.payload, p.text FROM metadata m JOIN passages p ON p.rowid=m.id')
        import json
        if {key:(json.loads(body),text) for key,body,text in rows} != {
                key:(row,row['text']) for key,row in expected.items()}:
            raise ValueError('Indexed passages differ from registered payloads')

    def bind_read_method(self,method,path):
        """Bind the trusted application's existing SQL to this receipt's immutable connection."""
        location=Path(path).resolve()
        if not location.is_relative_to(self._root):
            raise ValueError('Immutable index path is outside the registered workspace')
        allowed=location.as_uri()
        def connect(database,**options):
            if self._closed or not options.get('uri') or database != allowed+'?mode=ro':
                raise ValueError('Unexpected SQLite open in immutable application path')
            return nullcontext(self._connection)
        fn=method.__func__
        globals_={**fn.__globals__,'sqlite3':SimpleNamespace(connect=connect)}
        bound=FunctionType(fn.__code__,globals_,fn.__name__,fn.__defaults__,fn.__closure__)
        bound.__kwdefaults__=fn.__kwdefaults__
        return bound.__get__(method.__self__,type(method.__self__))

    def close(self):
        if not self._closed:
            self._connection.close()
            self._closed=True
