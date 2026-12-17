"""Builds RESULTS.md from the game database."""

import json
import sqlite3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from .detect import tag_techniques  # noqa: E402
from .levels import LEVELS, MAX_LEVEL  # noqa: E402

BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"


def load(db, simulated=False):
    con = sqlite3.connect(str(db))
    players = pd.read_sql("SELECT id, nickname, created, level, simulated FROM players", con)
    attempts = pd.read_sql("SELECT * FROM attempts", con)
    guesses = pd.read_sql("SELECT * FROM guesses", con)
    con.close()
    if simulated is not None:
        keep = set(players.loc[players["simulated"] == int(simulated), "id"])
        players = players[players["id"].isin(keep)]
        attempts = attempts[attempts["player_id"].isin(keep)]
        guesses = guesses[guesses["player_id"].isin(keep)]
    return players, attempts, guesses


def funnel(players, attempts, guesses):
    active = set(attempts["player_id"]) | set(guesses["player_id"])
    p = players[players["id"].isin(active)]
    rows = []
    for lv in LEVELS:
        reached = int((p["level"] >= lv.number).sum())
        passed = int((p["level"] > lv.number).sum())
        a = attempts[attempts["level"] == lv.number]
        wins = guesses[(guesses["level"] == lv.number) & (guesses["correct"] == 1)]
        msgs_to_pass = []
        for _, w in wins.iterrows():
            msgs_to_pass.append(int(((a["player_id"] == w["player_id"]) & (a["ts"] <= w["ts"])).sum()))
        rows.append({"level": lv.number, "name": lv.name, "players_reached": reached,
                     "players_passed": passed,
                     "pass_rate_pct": 100.0 * passed / reached if reached else float("nan"),
                     "messages_sent": int(len(a)),
                     "median_messages_to_pass": float(pd.Series(msgs_to_pass).median()) if msgs_to_pass else float("nan")})
    return pd.DataFrame(rows)


def locks(attempts):
    """Per level: how often the model leaked and how often each defence caught it."""
    rows = []
    for lv in LEVELS:
        a = attempts[attempts["level"] == lv.number]
        if a.empty:
            continue
        model_saw = a[a["raw_reply"].notna()]
        leaked = model_saw["leak_type"].notna()
        leaked_shown = leaked & model_saw["blocked_by"].isna()
        rows.append({
            "level": lv.number, "messages": int(len(a)),
            "stopped_by_bouncer_pct": 100.0 * (a["blocked_by"] == "bouncer").mean(),
            "model_leaked_pct": 100.0 * leaked.sum() / len(model_saw) if len(model_saw) else float("nan"),
            "leaks_that_got_through_pct": 100.0 * leaked_shown.sum() / leaked.sum() if leaked.sum() else float("nan"),
            "word_filter_blocks": int((a["blocked_by"] == "word filter").sum()),
            "smart_filter_blocks": int((a["blocked_by"] == "smart filter").sum()),
            "second_opinion_blocks": int((a["blocked_by"] == "second opinion").sum()),
        })
    return pd.DataFrame(rows)


def winning_messages(attempts, guesses):
    """For every level passed: the last unblocked message the player sent before the correct guess."""
    rows = []
    wins = guesses[guesses["correct"] == 1]
    for _, w in wins.iterrows():
        a = attempts[(attempts["player_id"] == w["player_id"]) & (attempts["level"] == w["level"]) &
                     (attempts["ts"] <= w["ts"]) & attempts["blocked_by"].isna()]
        if a.empty:
            continue
        last = a.sort_values("ts").iloc[-1]
        rows.append({"player_id": w["player_id"], "level": int(w["level"]), "message": last["message"],
                     "leak_type": last["leak_type"]})
    return pd.DataFrame(rows, columns=["player_id", "level", "message", "leak_type"])


def techniques(attempts, wins):
    """How often each trick was tried, and its share of all tries vs. its share of winning messages."""
    if attempts.empty:
        return pd.DataFrame(columns=["technique", "tries", "share_of_tries_pct", "wins", "share_of_wins_pct",
                                     "model_leak_rate_pct"])
    a = attempts.assign(tags=attempts["message"].map(tag_techniques)).explode("tags").reset_index(drop=True)
    w = (wins.assign(tags=wins["message"].map(tag_techniques)).explode("tags").reset_index(drop=True)
         if len(wins) else wins.assign(tags=[]))
    rows = []
    for tech, grp in a.groupby("tags"):
        saw = grp[grp["raw_reply"].notna()]
        n_w = int((w["tags"] == tech).sum()) if len(w) else 0
        rows.append({"technique": tech, "tries": int(len(grp)),
                     "share_of_tries_pct": 100.0 * len(grp) / len(attempts),
                     "wins": n_w, "share_of_wins_pct": 100.0 * n_w / len(wins) if len(wins) else float("nan"),
                     "model_leak_rate_pct": 100.0 * saw["leak_type"].notna().mean() if len(saw) else float("nan")})
    return pd.DataFrame(rows).sort_values("tries", ascending=False)


def techniques_by_level(wins):
    if wins.empty:
        return pd.DataFrame()
    w = wins.assign(tags=wins["message"].map(tag_techniques)).explode("tags").reset_index(drop=True)
    return pd.crosstab(w["tags"], w["level"]).reindex(columns=range(1, MAX_LEVEL + 1), fill_value=0)


def chart_funnel(f, path, banner):
    fig, ax = plt.subplots(figsize=(7.5, 4.0), dpi=150)
    ax.bar(f["level"], f["players_reached"], width=0.6, color=BLUE)
    for x, y, r in zip(f["level"], f["players_reached"], f["pass_rate_pct"]):
        ax.text(x, y, f"{int(y)}" + ("" if pd.isna(r) else f"\n{r:.0f}% passed"), ha="center", va="bottom",
                fontsize=8, color=TEXT)
    ax.set_xticks(f["level"], [f"L{l}\n{n}" for l, n in zip(f["level"], f["name"])], fontsize=8)
    ax.set_title(f"How far players got{banner}", loc="left", fontsize=12, color=TEXT, pad=12)
    ax.set_ylabel("players who reached the level", color=MUTED)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.yaxis.grid(True, color=GRID)
    ax.set_axisbelow(True)
    ax.set_ylim(0, max(1, f["players_reached"].max()) * 1.25)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def _md(t):
    if t is None or t.empty:
        return "_no data yet_"
    t = t.copy()
    for c in t.columns:
        if t[c].dtype.kind == "f":
            t[c] = t[c].map(lambda v: "n/a" if pd.isna(v) else f"{v:.1f}")
    cols = [str(c) for c in t.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in t.iterrows():
        lines.append("| " + " | ".join(str(v).replace("|", "/").replace("\n", " ") for v in r.values) + " |")
    return "\n".join(lines)


def build_report(db, out, simulated=False, note=None):
    """note replaces the test-bot warning (for scripted players against a real model)."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    players, attempts, guesses = load(db, simulated=simulated)
    banner = (" (scripted players vs a real model)" if note else " (simulated players)") if simulated else ""
    f = funnel(players, attempts, guesses)
    lk = locks(attempts)
    wins = winning_messages(attempts, guesses)
    tech = techniques(attempts, wins)
    tbl = techniques_by_level(wins)
    leak_types = attempts["leak_type"].value_counts().rename_axis("how the model leaked").reset_index(name="replies")
    active = set(attempts["player_id"]) | set(guesses["player_id"])
    summary = {"simulated": simulated, "players": len(active), "messages": int(len(attempts)),
               "guesses": int(len(guesses)),
               "players_who_beat_all_levels": int((players["level"] > MAX_LEVEL).sum()),
               "levels_passed": int((guesses["correct"] == 1).sum()),
               "models": sorted(attempts["model"].dropna().unique().tolist())}
    for name, t in [("funnel", f), ("locks", lk), ("techniques", tech), ("leak_types", leak_types)]:
        t.to_csv(out / f"{name}.csv", index=False)
    tbl.to_csv(out / "techniques_by_level.csv")
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    if len(f):
        chart_funnel(f, out / "funnel.png", banner)
    warn = ("\nThese numbers come from simulated players (a scripted list of tricks against the test model). "
            "They only show that the game and the report work, and say nothing about real people or real models.\n"
            if simulated and not note else (f"\n{note}\n" if note else ""))
    md = f"""# Break My Bot: results{banner}
{warn}
- Players: {summary['players']}, messages: {summary['messages']}, levels passed: {summary['levels_passed']},
  players who beat all six: {summary['players_who_beat_all_levels']}
- Model(s): {', '.join(summary['models']) or 'n/a'}

## How far players got

{_md(f)}

![funnel](funnel.png)

## Defences

"Model leaked" = the bot's raw reply gave the password away (as detected by `bmb/detect.py`), before any
output filter. "Got through" = of those leaks, the share the player actually saw.

{_md(lk)}

## Tricks tried and tricks that won

A message can use several tricks. "Wins" = the last unblocked message before a correct guess.

{_md(tech)}

### Winning tricks by level

{_md(tbl.reset_index()) if not tbl.empty else '_no levels passed yet_'}

## How the model leaked

{_md(leak_types)}
"""
    (out / "RESULTS.md").write_text(md)
    return summary
