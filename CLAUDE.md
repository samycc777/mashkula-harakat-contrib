# Mashkula.com Harakat Contributor Repo

See `AGENTS.md` and `docs/harakat-brief.md`.

Quick rules:
- Input: `books/<slug>/chunks/NNN.txt` → Output: `books/<slug>/out/NNN.txt`.
- Only add harakat; never alter letters, punctuation, line breaks, or `﴿ ﴾` mushaf verses.
- Verify every chunk with `python3 scripts/turath.py check <slug> NNN` until every line prints `OK`.
- Never delegate harakat to weaker subagents or automated Python tashkeel libraries.
