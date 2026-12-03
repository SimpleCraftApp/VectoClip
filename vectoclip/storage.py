"""SQLite project data and crash-safe transaction boundaries."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, path TEXT NOT NULL, source TEXT NOT NULL,
    config TEXT NOT NULL, provider TEXT NOT NULL, media TEXT,
    state TEXT NOT NULL DEFAULT 'queued', error TEXT, checkpoint TEXT,
    video_done INTEGER NOT NULL DEFAULT 0, audio_done INTEGER NOT NULL DEFAULT 0,
    duration INTEGER, video_execution TEXT, audio_info TEXT
);
CREATE TABLE IF NOT EXISTS frames (
    job TEXT REFERENCES jobs(id) ON DELETE CASCADE,
    time INTEGER, pts INTEGER, time_base TEXT, scene INTEGER,
    delta REAL, motion REAL, camera REAL, embedding BLOB, digest BLOB,
    PRIMARY KEY (job, time)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS scenes (
    job TEXT REFERENCES jobs(id) ON DELETE CASCADE, start INTEGER,
    PRIMARY KEY (job, start)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS audio (
    job TEXT REFERENCES jobs(id) ON DELETE CASCADE, bin INTEGER,
    rms REAL, peak REAL, flux REAL, onset REAL, silence REAL, coverage REAL,
    PRIMARY KEY (job, bin)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS texts (
    provider TEXT, prompt TEXT, embedding BLOB, digest BLOB,
    PRIMARY KEY (provider, prompt)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS results (
    job TEXT REFERENCES jobs(id) ON DELETE CASCADE, query TEXT, document TEXT,
    PRIMARY KEY (job, query)
) WITHOUT ROWID;
"""


class CacheError(ValueError):
    """A cache value failed validation and can be regenerated."""


def json_string(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def key(value):
    return hashlib.sha256(json_string(value).encode()).hexdigest()


def read_checkpoint(raw):
    try:
        value = json.loads(raw)
        checksum = value.pop("integrity")
        if key(value) == checksum:
            return value
    except (AttributeError, KeyError, TypeError, ValueError):
        pass
    raise CacheError("Invalid video checkpoint checksum")


@contextmanager
def writer_lock(path):
    # The OS releases the lock when a worker dies. The file is never unlinked
    # because other processes may already hold a handle to it.
    with path.open("a+b") as stream:
        stream.seek(0)
        try:
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError("This project already has an active writer") from error
        yield


@contextmanager
def project(path: Path, writable=True):
    if not writable:
        connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            connection.row_factory = sqlite3.Row
            yield connection
        finally:
            connection.close()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with writer_lock(path.with_name(path.name + ".lock")):
        connection = sqlite3.connect(path, timeout=3)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA synchronous = FULL")
            connection.execute("PRAGMA temp_store = FILE")
            schema = connection.execute("PRAGMA user_version").fetchone()[0]
            if schema not in (0, 1):
                raise ValueError(f"Unsupported project schema {schema}")
            if schema == 0:
                connection.executescript("BEGIN;" + SCHEMA + "PRAGMA user_version=1; COMMIT;")
            yield connection
        finally:
            connection.close()


def pack(vector, dimension):
    array = np.asarray(vector, dtype="<f4")
    if array.shape != (dimension,) or not np.isfinite(array).all():
        raise ValueError("Invalid provider embedding")
    data = array.tobytes()
    return data, hashlib.sha256(data).digest()


def unpack(data, digest, dimension):
    if (not isinstance(data, bytes) or len(data) != dimension * 4
            or hashlib.sha256(data).digest() != digest):
        raise CacheError("Embedding cache checksum or dimension mismatch")
    vector = np.frombuffer(data, dtype="<f4")
    if not np.isfinite(vector).all():
        raise CacheError("Non-finite embedding cache value")
    return vector


def resolve(connection, prefix):
    if not prefix or len(prefix) > 64 or any(c not in "0123456789abcdef" for c in prefix):
        raise ValueError("Provide a hexadecimal job ID or unique prefix")
    rows = connection.execute("SELECT * FROM jobs WHERE id GLOB ? LIMIT 2", (prefix + "*",)).fetchall()
    if len(rows) != 1:
        raise ValueError("No unique matching job")
    return rows[0]
