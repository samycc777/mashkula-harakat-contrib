# Mashkula.com Harakat Contributor Repo

When asked to put harakat (tashkeel) on chunks of a book in `books/<slug>/`:

1. Read and follow `docs/harakat-brief.md` strictly.
2. Input chunks live in `books/<slug>/chunks/NNN.txt`. Write vowelled output to `books/<slug>/out/NNN.txt`.
3. Never modify `chunks/`, `meta.txt`, `data/`, or `scripts/`. Only write inside `books/<slug>/out/`.
4. Verify every single written chunk from the repo root:
   ```bash
   python3 scripts/turath.py check <slug> NNN
   ```
   Fix every `BAD` spot until the command prints only `OK`.
5. **Strict model rule:** ONLY use **Gemini 4 Neon (High)** (or Claude Opus if explicitly on Claude) for every harakat chunk. NEVER use Flash, Flash Lite, Pro, or any weaker/fallback model — not directly and not via subagents (if spawning subagents for parallel chunks, ALWAYS pass `Model: "inherit"`). Never use Python tashkeel libraries or external scripts to generate harakat.
6. Qur'anic verses inside `﴿ ﴾` must match `data/quran-simple.txt` verbatim (never vowel Qur'an from memory).
