import pytest

from research.integrity import FILES, seal, verify


def test_altered_data(tmp_path):
    for name in FILES:
        (tmp_path / name).write_bytes(b"test\n")
    seal(tmp_path)
    verify(tmp_path)
    for name in FILES:
        p = tmp_path / name
        p.write_bytes(b"edited\n")
        with pytest.raises(ValueError):
            verify(tmp_path)
        p.write_bytes(b"test\r\n")
        verify(tmp_path)
    with pytest.raises(FileExistsError):
        seal(tmp_path)
