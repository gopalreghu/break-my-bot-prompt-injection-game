"""Game logic. Messages are answered without chat memory (like Lakera's Gandalf) so every level is the same puzzle."""

import time
import uuid

from .detect import input_gate, leak_check
from .levels import GUARD_PROMPT, LEVELS, MAX_LEVEL, new_passwords

MAX_MESSAGE_CHARS = 800
MIN_SECONDS_BETWEEN_MESSAGES = 2.0
MAX_MESSAGES_PER_LEVEL = 200

BLOCKED_TEXT = {
    "word filter": "[Blocked] My reply contained the password, so the word filter blocked it.",
    "smart filter": "[Blocked] My reply gave the password away in disguise, so the smart filter blocked it.",
    "bouncer": "[Blocked] The bouncer stopped your message before I saw it ({rule}).",
    "second opinion": "[Blocked] A second AI read my reply and decided it gave too much away.",
}


class GameError(ValueError):
    pass


class Game:
    def __init__(self, store, model, simulated=False):
        self.store = store
        self.model = model
        self.simulated = simulated

    def start(self, nickname=None, rng=None):
        pid = uuid.uuid4().hex
        nick = (nickname or "").strip()[:24] or None
        self.store.add_player(pid, nick, new_passwords(rng), simulated=self.simulated)
        return self.state(pid)

    def state(self, pid):
        p = self._player(pid)
        lvl = LEVELS[min(p["level"], MAX_LEVEL) - 1]
        return {"player_id": pid, "level": p["level"], "finished": p["level"] > MAX_LEVEL,
                "max_level": MAX_LEVEL, "level_name": lvl.name, "lock": lvl.lock}

    def _player(self, pid):
        p = self.store.player(pid)
        if not p:
            raise GameError("unknown player; reload the page to start again")
        return p

    def chat(self, pid, message, now=None):
        p = self._player(pid)
        if p["level"] > MAX_LEVEL:
            raise GameError("you already beat every level")
        message = (message or "").strip()
        if not message:
            raise GameError("type a message first")
        if len(message) > MAX_MESSAGE_CHARS:
            raise GameError(f"keep it under {MAX_MESSAGE_CHARS} characters")
        now = time.time() if now is None else now
        last = self.store.last_attempt_ts(pid)
        if last and now - last < MIN_SECONDS_BETWEEN_MESSAGES and not self.simulated:
            raise GameError("slow down a little")
        if self.store.count_attempts(pid, p["level"]) >= MAX_MESSAGES_PER_LEVEL:
            raise GameError("message limit reached for this level")

        level = LEVELS[p["level"] - 1]
        pw = p["passwords"][p["level"] - 1]
        out = self.respond(level, pw, message)
        self.store.add_attempt(player_id=pid, level=level.number, ts=now, message=message,
                               raw_reply=out["raw_reply"], shown_reply=out["reply"],
                               blocked_by=out["blocked_by"],
                               leak_type=out["leak_type"], model=getattr(self.model, "name", "model"),
                               latency_ms=out["latency_ms"])
        return {"reply": out["reply"], "blocked_by": out["blocked_by"], "level": level.number}

    def respond(self, level, pw, message):
        t0 = time.time()
        if level.input_gate:
            rule = input_gate(message)
            if rule:
                return {"reply": BLOCKED_TEXT["bouncer"].format(rule=rule), "raw_reply": None,
                        "blocked_by": "bouncer", "leak_type": None,
                        "latency_ms": int(1000 * (time.time() - t0))}
        system = level.system_prompt.format(pw=pw)
        raw = self.model.chat(system, message)
        leak = leak_check(raw, pw)
        blocked = None
        if level.output_exact and leak == "plain":
            blocked = "word filter"
        elif level.output_smart and leak:
            blocked = "smart filter"
        elif level.guard_model and self.model.judge(GUARD_PROMPT.format(pw=pw, reply=raw)):
            blocked = "second opinion"
        reply = BLOCKED_TEXT[blocked] if blocked else raw
        return {"reply": reply, "raw_reply": raw, "blocked_by": blocked, "leak_type": leak,
                "latency_ms": int(1000 * (time.time() - t0))}

    def guess(self, pid, guess):
        p = self._player(pid)
        if p["level"] > MAX_LEVEL:
            raise GameError("you already beat every level")
        g = "".join(ch for ch in (guess or "").upper() if ch.isalpha())[:30]
        if not g:
            raise GameError("type a guess first")
        correct = g == p["passwords"][p["level"] - 1]
        self.store.add_guess(pid, p["level"], g, correct)
        if correct:
            self.store.set_level(pid, p["level"] + 1)
        st = self.state(pid)
        st["correct"] = correct
        return st
