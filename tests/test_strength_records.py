import os

from strength import records


def test_big_files_are_hashed_once_and_a_change_is_seen(tmp_path, monkeypatch):
    monkeypatch.setattr(records, "BIG", 10)
    monkeypatch.setattr(records, "STORE", tmp_path/"store")
    monkeypatch.setattr(records, "_cache", {})
    file = tmp_path/"table.bin"
    file.write_bytes(b"a"*100)
    first = records.file_hash(file)
    records._cache.clear()
    note = next((tmp_path/"store").iterdir())
    note.write_text("from the store")
    assert records.file_hash(file) == "from the store"           # shared between processes
    assert records.file_hash(file, cache=False) == first         # the report reads every byte
    st = file.stat()
    file.write_bytes(b"b"*100)
    os.utime(file, ns=(st.st_atime_ns, st.st_mtime_ns))          # same size and time, other content
    assert not records.changed({"table.bin": first}, tmp_path, quick=True)
    assert records.changed({"table.bin": first}, tmp_path) == ["table.bin"]
    file.write_bytes(b"c"*101)
    assert records.changed({"table.bin": first}, tmp_path, quick=True) == ["table.bin"]
