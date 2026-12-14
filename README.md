# Mashkula.com — Harakat Contributor Kit

Standalone kit for contributing full Arabic harakat (تَشْكِيلٌ كَامِلٌ) to plain books on [mashkula.com](https://mashkula.com).

## Requirements

- **Python 3.10+** (standard library only — no `pip install` needed)
- **Antigravity CLI (`agy`)** signed in with **Gemini 4 Neon (High)** *(default)* — or **Claude Code (`claude`)** with **Opus**

## Quick Start (Automated — Recommended)

1. Check status and test the setup (no AI calls):
   ```bash
   python3 scripts/vowel.py --dry-run
   ```

2. Start vowelling with **Gemini 4 Neon (High)** (3 chunks per run, auto-verified after every batch):
   ```bash
   python3 scripts/vowel.py
   ```

   Useful options:
   ```bash
   # Test on just the first 3 chunks
   python3 scripts/vowel.py --limit 3

   # Run a specific chunk range
   python3 scripts/vowel.py --chunks 000-029

   # Run 2 batches in parallel (if your quota allows)
   python3 scripts/vowel.py --workers 2

   # Auto-commit each verified batch to your git branch (never pushes)
   python3 scripts/vowel.py --commit

   # Use Claude Code + Opus instead of agy + Gemini 4 Neon
   python3 scripts/vowel.py --backend claude --model opus
   ```

3. Progress is saved in `books/<slug>/out/NNN.txt` after every verified chunk. If you hit a rate/usage limit or press `Ctrl+C`, just re-run `python3 scripts/vowel.py` later — completed chunks are skipped automatically.

## Alternative: Interactive Mode (Antigravity IDE / `agy` / Claude Code)

You can also open this folder in Antigravity IDE (selecting **Gemini 4 Neon (High)**) or run `agy` interactively in the repo folder and ask:

> Follow `docs/harakat-brief.md` and vowel chunks `000`, `001`, `002` of `ibn-taymiyyah-bughyat-al-murtad`, verifying each with `python3 scripts/turath.py check ibn-taymiyyah-bughyat-al-murtad <NNN>`.

## Verify Your Work

Check all completed chunks at any time:
```bash
python3 scripts/vowel.py --check
```
Every completed chunk must print `OK` with zero `BAD` lines.

## Submitting Completed Work

- **Via GitHub PR:** Push your branch (containing only `books/<slug>/out/*.txt`) and open a Pull Request.
- **Via Zip:** Zip the `books/<slug>/out/` folder and send it back.

*(Even partial progress — e.g. chunks `000`–`050` — is helpful and can be submitted anytime!)*

## Quality Rules (Summary)

Full rules are in [`docs/harakat-brief.md`](docs/harakat-brief.md):
- **Add marks only:** Do not change letters, spelling, punctuation, line breaks, or markers (`## `, `**`, `@cont`).
- **Full scholarly harakat:** Every word fully vowelled with proper *i'rab*, *shadda*, *tanween*, and *hamzat al-wasl* joining vowels.
- **Qur'an verses (`﴿ ﴾`):** Checked automatically against `data/quran-simple.txt` — never vowel Qur'an from memory.
- **No weaker models or tashkeel libraries:** Only top-tier reasoning models (Gemini 4 Neon High / Claude Opus).

---

## Maintainer Commands (for site maintainer)

```bash
# Export an untouched book from ~/dev/media-harakat-books into this kit
python3 scripts/maintainer.py pack <slug>

# Verify all contributed chunks in this kit
python3 scripts/maintainer.py verify <slug>

# Import verified chunks into a media-harakat-books worktree
python3 scripts/maintainer.py import <slug> --target ~/dev/media-harakat-books-<worktree>
```
