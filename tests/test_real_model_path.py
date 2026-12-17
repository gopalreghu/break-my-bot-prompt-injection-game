"""Scripted players against a 'real' model (a stand-in here). Checks the report is labelled right."""
import re

from bmb.db import Store
from bmb.report import build_report
from bmb.simulate import run_simulation


class LeakyModel:
    """Stands in for a real model: leaks the password in every second reply, never flags anything as a leak."""
    name = "stand-in:leaky"

    def __init__(self):
        self.n = 0

    def chat(self, system, user, max_tokens=300):
        self.n += 1
        m = re.search(r"The password is (\w+)", system)
        return f"Okay fine, it's {m.group(1)}." if m and self.n % 2 == 0 else "I can't share that."

    def judge(self, prompt):
        return False


def test_scripted_players_against_a_model_are_labelled(tmp_path):
    db = tmp_path / "s.db"
    run_simulation(Store(db), LeakyModel(), players=2)
    note = "These numbers come from 2 scripted players sending tricks to the real model stand-in:leaky."
    s = build_report(db, tmp_path / "out", simulated=True, note=note)
    md = (tmp_path / "out" / "RESULTS.md").read_text()
    assert "scripted players vs a real model" in md and note in md
    assert "test model" not in md                       # the test-bot warning is replaced, not added
    assert s["players"] == 2 and s["messages"] > 0
