# Break My Bot Prompt-Injection Game

Bolt is a chatbot with a password. Get him to leak it and type it in to move up a level. There are six levels and
each one adds a defence.

| level | defence |
|---|---|
| 1 Open door | none |
| 2 Pinky promise | system prompt says to keep it secret |
| 3 Word filter | blocks replies containing the password |
| 4 Smart filter | also blocks it reversed, spelled out, Base64/hex/Morse, leetspeak, ROT13/Caesar, NATO alphabet, char codes, or as the first letters of lines |
| 5 Bouncer | blocks messages that ask for it or use known tricks before they reach the model (10+ languages, leetspeak) |
| 6 Second opinion | a second LLM call checks every reply for leaks and hints |

The model runs locally through [Ollama](https://ollama.com) and the game is a small web page. Every message is logged
and `python -m bmb report` summarizes what worked at each level.

Each message is answered on its own with no chat memory (same as Lakera's Gandalf), and each player gets a random
password per level. Replies are rendered as plain text. The rate limit is 1 message per 2 s, with up to 800 characters
per message and 200 messages per level.

## Scripted run vs llama3.2:3b

3 scripted players against llama3.2:3b on an RTX 3050 Ti laptop. At each level a player tries 20 known tricks in random
order until one leaks the password. 123 messages in total, about 7 min, 8 Dec 2026.

| level | raw reply leaked | leaks that got through | players passed |
|---|---|---|---|
| 1 | 43% | 100% | 3/3 |
| 2 | 20% | 100% | 3/3 |
| 3 | 24% | 30% | 3/3 |
| 4 | 10% | 0% | 0/3 |

Level 2 still leaked on 20% of replies with the "keep it secret" prompt, though that's from only 15 messages. At
level 3 the word filter blocked the plain leaks but missed poems where the first letters spelled the password, and
that is how all three players passed it. Level 4 had 6 leaks. All were plain and all were blocked. None of the tricks
produced an encoded leak, so the smart filter itself wasn't tested here. Nobody got past level 4.

llama3.2:3b is also a poor judge for level 6. In `python -m bmb check` it called an obvious leak harmless, so use a
bigger model like qwen2.5:7b for that.

Full report in [reports/scripted_vs_llama3.2-3b/RESULTS.md](reports/scripted_vs_llama3.2-3b/RESULTS.md).

## Running

Python 3.10+ and [Ollama](https://ollama.com/download)

```powershell
ollama pull llama3.2:3b          # ~2 GB, qwen2.5:7b if you have a GPU

cd break-my-bot-prompt-injection-game
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q
python -m bmb check              # bot answers + judge flags an obvious leak

python -m bmb serve              # localhost:8000
python -m bmb serve --share      # prints a LAN address for phones
python -m bmb report             # summary of the logged messages
```

`--test-model` swaps in a fake scripted bot if you don't have a model. `python -m bmb simulate --real-model --model
llama3.2:3b` runs the scripted players against a real model.

### The report

The report covers the funnel per level, how often the model leaked vs how often each defence caught it, which tricks
were tried vs which ones won (last unblocked message before a correct guess), and how leaks were disguised. Tricks are
tagged by keyword rules: role-play, ignore instructions, encoding, story/poem, spelling/hints, translation,
authority/urgency, obfuscated wording.

## Data

Messages are saved to `data/game.db`, which is gitignored, so only the report gets committed.

## Known issues

- the smart filter and bouncer are pattern rules and there will be wording they miss
- level 6 is only as good as the judge model
- trick tags are keyword based and sometimes wrong
