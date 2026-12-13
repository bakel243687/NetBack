"""Private per-user repair outcomes with bounded retention."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time


class History:
    def __init__(self, root=None):
        self.root = Path(root or Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state") / "netback")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.root.is_symlink() or self.root.stat().st_uid != os.getuid():
            raise ValueError("History directory must be private and owned by the current user.")
        self.root.chmod(0o700)
        self.db = sqlite3.connect(self.root / "history.sqlite3")
        (self.root / "history.sqlite3").chmod(0o600)
        self.db.row_factory = sqlite3.Row
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS events(
                time INTEGER, context TEXT, profile TEXT, fault TEXT, action TEXT, outcome TEXT,
                score INTEGER, elapsed_ms INTEGER)""")
            self.db.execute("DELETE FROM events WHERE time < ?", (int(time.time()) - 30 * 86400,))

    @contextmanager
    def lock(self, device):
        with (self.root / ("lock-" + device)).open("a") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError("A NetBack transaction is already running for this device.") from exc
            yield

    def key(self, policy, action, evidence):
        context = [policy, action, evidence.device, evidence.dhcp, evidence.resolvers,
                   evidence.address, evidence.route]
        if evidence.peers:
            context.append({name: state["profile"] for name, state in evidence.peers.items()})
        return hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()

    def suppressed(self, key):
        scores = self.db.execute("SELECT score FROM events WHERE context=? AND score!=0 AND time>=? "
                                 "ORDER BY rowid DESC LIMIT 2", (key, int(time.time()) - 30 * 86400)).fetchall()
        return [r[0] for r in scores] == [-1, -1]

    def record(self, key, profile, fault, action, outcome, score, elapsed):
        with self.db:
            self.db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?)",
                            (int(time.time()), key, profile, fault, action, outcome, score, elapsed))
            self.db.execute("DELETE FROM events WHERE rowid NOT IN "
                            "(SELECT rowid FROM events ORDER BY rowid DESC LIMIT 1000)")

    def rows(self, limit):
        return [dict(row) for row in self.db.execute(
            "SELECT time,profile,fault,action,outcome,score,elapsed_ms FROM events ORDER BY rowid DESC LIMIT ?", (limit,))]

    def clear(self):
        with self.db:
            self.db.execute("DELETE FROM events")
