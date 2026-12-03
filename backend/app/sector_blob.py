"""Sectors & Themes blobs: gzip-compressed pickles, streamed so neither side holds the whole uncompressed pickle in memory.

Written only by this app's own code, into its own database and the pipeline's temp files. Reads also accept an uncompressed pickle
(it starts with b"\x80", a gzip stream with b"\x1f\x8b"), so blobs and test fixtures written before compression still load.
"""
import gzip
import io
import pickle

LEVEL = 6


def dump(obj, f) -> None:
    with gzip.GzipFile(fileobj=f, mode="wb", compresslevel=LEVEL, mtime=0) as z:
        pickle.dump(obj, z, protocol=pickle.HIGHEST_PROTOCOL)


def load(f):
    legacy = f.read(1) == b"\x80"
    f.seek(0)
    return pickle.load(f if legacy else gzip.GzipFile(fileobj=f, mode="rb"))


def dumps(obj) -> bytes:
    out = io.BytesIO()
    dump(obj, out)
    return out.getvalue()


def loads(blob: bytes | memoryview):
    return load(io.BytesIO(blob))
