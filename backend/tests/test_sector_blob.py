import pickle

from app.sector_blob import dumps, loads


def test_round_trip():
    obj = {"a": [1, 2.5, "x"], "b": None}
    blob = dumps(obj)
    assert blob[:2] == b"\x1f\x8b"
    assert loads(blob) == obj


def test_legacy_pickle_and_memoryview():
    blob = pickle.dumps({"k": 1}, protocol=pickle.HIGHEST_PROTOCOL)
    assert loads(blob) == {"k": 1}
    assert loads(memoryview(blob)) == {"k": 1}


def test_compression():
    obj = [1.2345] * 200_000
    assert len(dumps(obj)) < len(pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)) / 3


def test_streaming_and_legacy_file():
    import io
    from app.sector_blob import dump, load

    obj = {"a": [1, 2.5, "x"], "b": None}
    buf = io.BytesIO()
    dump(obj, buf)
    buf.seek(0)
    assert load(buf) == obj
    assert load(io.BytesIO(pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL))) == obj
