"""One protected Linux runner host, one durable local filesystem. No shared NFS."""

import fcntl
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from http_api import check, teams


class Journal:
    def __init__(self, root, c):
        self.root = Path(root)
        self.service = c["service"]
        self.notify = c["notifications"]
        check(
            self.root.is_dir()
            and not self.root.is_symlink()
            and self.root.stat().st_mode & 0o077 == 0,
            "private state directory required",
        )
        self.lock = (self.root / "writer.lock").open("a")
        fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.db = sqlite3.connect(self.root / "delivery.db")
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS releases(id TEXT PRIMARY KEY,phase TEXT,document TEXT);
          CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY,stamp INTEGER,id TEXT,phase TEXT,document TEXT,sent INTEGER);
        """)

    def close(self):
        self.db.close()
        self.lock.close()

    def guard(self):
        check(
            not (self.root / "STOP").exists()
            and not (self.root / ("STOP-" + self.service)).exists(),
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
        return (row[0], json.loads(row[1])) if row else ("new", {})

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
