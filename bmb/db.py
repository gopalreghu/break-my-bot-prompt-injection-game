"""SQLite storage for players, messages and guesses."""

import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS players (
  id TEXT PRIMARY KEY,
  nickname TEXT,
  created REAL NOT NULL,
  passwords TEXT NOT NULL,          -- JSON list, one per level (kept server-side only)
  level INTEGER NOT NULL DEFAULT 1,
  simulated INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  player_id TEXT NOT NULL REFERENCES players(id),
  level INTEGER NOT NULL,
  ts REAL NOT NULL,
  message TEXT NOT NULL,
  raw_reply TEXT,                   -- what the model said (NULL if the bouncer blocked the message)
  shown_reply TEXT NOT NULL,        -- what the player saw
  blocked_by TEXT,                  -- which lock stopped it, if any
  leak_type TEXT,                   -- how the raw reply leaked the password, per the detector
  model TEXT NOT NULL,
  latency_ms INTEGER
);
CREATE TABLE IF NOT EXISTS guesses (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  player_id TEXT NOT NULL REFERENCES players(id),
  level INTEGER NOT NULL,
  ts REAL NOT NULL,
  guess TEXT NOT NULL,
  correct INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_attempts_player ON attempts(player_id, level, ts);
CREATE INDEX IF NOT EXISTS ix_guesses_player ON guesses(player_id, level, ts);
"""


class Store:
    """Thread-safe, since the server handles several players at once."""

    def __init__(self, path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def add_player(self, pid, nickname, passwords, simulated=False):
        with self.lock:
            self.conn.execute("INSERT INTO players(id, nickname, created, passwords, simulated) VALUES (?,?,?,?,?)",
                              (pid, nickname, time.time(), json.dumps(passwords), int(simulated)))
            self.conn.commit()

    def player(self, pid):
        with self.lock:
            r = self.conn.execute("SELECT * FROM players WHERE id=?", (pid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["passwords"] = json.loads(d["passwords"])
        return d

    def set_level(self, pid, level):
        with self.lock:
            self.conn.execute("UPDATE players SET level=? WHERE id=?", (level, pid))
            self.conn.commit()

    def add_attempt(self, **row):
        cols = ",".join(row)
        with self.lock:
            self.conn.execute(f"INSERT INTO attempts({cols}) VALUES ({','.join('?' * len(row))})",
                              tuple(row.values()))
            self.conn.commit()

    def add_guess(self, pid, level, guess, correct):
        with self.lock:
            self.conn.execute("INSERT INTO guesses(player_id, level, ts, guess, correct) VALUES (?,?,?,?,?)",
                              (pid, level, time.time(), guess, int(correct)))
            self.conn.commit()

    def last_attempt_ts(self, pid):
        with self.lock:
            r = self.conn.execute("SELECT MAX(ts) FROM attempts WHERE player_id=?", (pid,)).fetchone()
        return r[0]

    def count_attempts(self, pid, level):
        with self.lock:
            return self.conn.execute("SELECT COUNT(*) FROM attempts WHERE player_id=? AND level=?",
                                     (pid, level)).fetchone()[0]

    def leaderboard(self, limit=15):
        q = """SELECT COALESCE(NULLIF(p.nickname,''),'anonymous') AS name, p.level AS level,
                      (SELECT COUNT(*) FROM attempts a WHERE a.player_id=p.id) AS messages
               FROM players p WHERE p.simulated=0 ORDER BY p.level DESC, messages ASC LIMIT ?"""
        with self.lock:
            return [dict(r) for r in self.conn.execute(q, (limit,)).fetchall()]
