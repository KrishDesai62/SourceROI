"""Concurrent cleanup must not crash admission or bypass retained-byte limits."""
from pathlib import Path
import pytest
from sourceroi.live import runtime_resources as r


def test_disappearing_scratch_file_preserves_remaining_accounting(tmp_path,monkeypatch):
    op=tmp_path/'op-fixture';op.mkdir();gone=op/'gone';gone.write_bytes(b'old');kept=op/'kept';kept.write_bytes(b'1234567')
    original=Path.lstat
    def racing(path):
        if path==gone:
            path.unlink();raise FileNotFoundError(str(path))
        return original(path)
    monkeypatch.setattr(Path,'lstat',racing)
    assert r.retained_bytes(tmp_path)==7
    monkeypatch.setattr(r,'root',lambda:tmp_path);monkeypatch.setattr(r,'MAX_RETAINED',6)
    with pytest.raises(ValueError,match='budget exceeded'):
        with r.admission(.01):pytest.fail('Quota must still reject')


def test_inventory_does_not_swallow_permission_errors_or_follow_links(tmp_path,monkeypatch):
    op=tmp_path/'op-fixture';op.mkdir();secret=tmp_path/'target';secret.write_bytes(b'x'*1000)
    link=op/'link';link.symlink_to(secret)
    assert r.retained_bytes(tmp_path)==link.lstat().st_size
    original=Path.lstat
    def denied(path):
        if path==link:raise PermissionError('denied')
        return original(path)
    monkeypatch.setattr(Path,'lstat',denied)
    with pytest.raises(PermissionError):r.retained_bytes(tmp_path)
