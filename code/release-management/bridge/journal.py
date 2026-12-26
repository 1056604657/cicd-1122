"""One protected Linux runner host, one durable local filesystem. No shared NFS."""

import fcntl
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from http_api import check, load_json, teams


def scope(c):
    """A state directory belongs to exactly one service and GitLab origin."""
    keys = ("gitlab", "project", "service", "source_id", "requests_id")
    return json.dumps({k: c[k] for k in keys}, sort_keys=True)


class Journal:
    def __init__(self, root, c):
        self.root = Path(root)
        self.service = c["service"]
        self.notify = c["notifications"]
        check(
            self.root.is_dir()
            and self.root.resolve() == self.root.absolute()
            and self.root.stat().st_uid == os.geteuid()
            and self.root.stat().st_mode & 0o077 == 0,
            "private state directory required",
        )
        for name in ("writer.lock", "admission.lock", "delivery.db"):
            path = self.root / name
            check(
                not os.path.lexists(path)
                or (
                    not path.is_symlink()
                    and path.is_file()
                    and path.stat().st_nlink == 1
                ),
                "unsafe state file",
            )
        self.lock = (self.root / "writer.lock").open("a")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.db = sqlite3.connect(self.root / "delivery.db")
            self.bind(scope(c))
        except Exception:
            self.close()
            raise

    def bind(self, identity):
        self.db.executescript("""
          PRAGMA trusted_schema=OFF;
          PRAGMA synchronous=FULL;
          CREATE TABLE IF NOT EXISTS releases(id TEXT PRIMARY KEY,phase TEXT,document TEXT);
          CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY,stamp INTEGER,id TEXT,phase TEXT,document TEXT,sent INTEGER);
          CREATE TABLE IF NOT EXISTS owner(id INTEGER PRIMARY KEY CHECK(id=1),identity TEXT NOT NULL);
        """)
        with self.db:
            current = self.db.execute(
                "SELECT identity FROM owner WHERE id=1"
            ).fetchone()
            if current:
                check(current == (identity,), "wrong service state directory")
                return
            # Never silently reassign pre-scope evidence to a new project.
            check(
                not self.db.execute("SELECT 1 FROM releases LIMIT 1").fetchone()
                and not self.db.execute("SELECT 1 FROM events LIMIT 1").fetchone(),
                "legacy state requires operator review",
            )
            self.db.execute("INSERT INTO owner VALUES(1,?)", (identity,))

    def close(self):
        if hasattr(self, "db"):
            self.db.close()
        self.lock.close()

    def guard(self):
        check(
            not os.path.lexists(self.root / "STOP")
            and not os.path.lexists(self.root / ("STOP-" + self.service)),
            "frozen",
        )

    @contextmanager
    def admission(self):
        # Kernel releases this distinct lease on exit, including a worker crash.
        with (self.root / "admission.lock").open("a") as lease:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield

    def get(self, rid):
        row = self.db.execute(
            "SELECT phase,document FROM releases WHERE id=?", (rid,)
        ).fetchone()
        return (row[0], load_json(row[1])) if row else ("new", {})

    def put(self, rid, phase, data):
        doc = json.dumps(data, ensure_ascii=False, sort_keys=True)
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO releases VALUES(?,?,?)", (rid, phase, doc)
            )
            self.db.execute(
                "INSERT INTO events(stamp,id,phase,document,sent) VALUES(?,?,?,?,?)",
                (int(time.time()), rid, phase, doc, int(not self.notify)),
            )
        print(rid, phase, flush=True)

    def flush(self):
        if not self.notify:
            return
        for seq, rid, phase in self.db.execute(
            "SELECT seq,id,phase FROM events WHERE sent=0 ORDER BY seq LIMIT 20"
        ):
            try:
                teams(self.service, rid, phase)
            except (OSError, ValueError, KeyError):
                print("notification pending", seq)
                break
            with self.db:
                self.db.execute("UPDATE events SET sent=1 WHERE seq=?", (seq,))
