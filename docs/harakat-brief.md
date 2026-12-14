# Task: put FULL harakat on a classical Arabic book for mashkula.com

The text is already typed (from a printed scholarly edition): you only ADD harakat.
Input: `books/<slug>/chunks/NNN.txt` (~400 words each). Output: `books/<slug>/out/NNN.txt`, the same file with marks.
`000.txt` is the book title (one line): vowel it too.

## Rules
1. Change NOTHING but the marks. Same words, letters, spelling (even odd spellings and typos), punctuation, digits,
   brackets, spaces, line breaks and line order. The markers `@cont`, `## `, `**` stay exactly where they are; the
   editor's headings in [ ] keep their brackets. One output line per input line, no blank lines added. Marks already
   in the text may be corrected. Never "fix" a typo: vowel a clearly misspelt word as written as best you can.
2. FULL harakat on every word, as in a carefully vowelled scholarly edition: fatha/damma/kasra/sukun/shadda/tanween on
   every letter that takes one, correct i'rab endings, hamzat al-wasl joining vowels (مِنَ الْ… but مِنِ اتِّبَاعِ، عَنِ الْ…، هُمُ الْ…),
   لفظ الجلالة as اللهُ/اللهِ/اللهَ. This is classical scholarly prose: think about the grammar of every
   sentence (long conditionals, «إِنَّ» clauses, حال and تمييز, the syllogisms of kalam debates) before you vowel
   it; a wrong haraka is worse than none. Names and sects right (ابْنُ تَيْمِيَّةَ، الْجَهْمِيَّةُ، الْمُعْتَزِلَةُ، الْأَشْعَرِيُّ،
   ابْنُ سِينَا، الْقَرَامِطَةُ…). Quoted ḥadīth, athar, poetry (with correct metre) and scholars' words: vowel them fully.
3. Qur'an inside ﴿ ﴾ is already copied from the mushaf (`data/quran-simple.txt`): copy it UNCHANGED, with its
   `•` aya separators. If a ﴿ ﴾ verse has no or few marks (the extractor could not find it), replace its words with
   the exact mushaf text of the quoted portion (grep `data/quran-simple.txt` with python3 after stripping marks
   U+064B–U+0652, U+0670, U+06D6–U+06ED); keep gaps (… •). If the book's wording differs from the mushaf (a
   variant reading, a paraphrase), keep the book's letters, vowel it, and say so in your reply. A verse quoted
   WITHOUT ﴿ ﴾: keep the chunk's letters and brackets and take the harakat from the mushaf, never from memory.
4. Never a haraka on a bare alif (ا): where the text dropped a hamza, leave the alif unmarked. Never a sukun right
   before a hamzat al-wasl word except at a real pause. Where an accusative's alif is missing, put the fathatan on the
   last letter, adding no alif.
5. ﷺ stays as written; formulae written out (رَضِيَ اللهُ عَنْهُ، سُبْحَانَهُ وَتَعَالَى، عَزَّ وَجَلَّ…) are vowelled like any words.

## Method
For each chunk: Read `chunks/NNN.txt` (or take it from the prompt), then ONE Write of `out/NNN.txt` (the whole chunk,
vowelled), then run `python3 scripts/turath.py check <slug> NNN` from the repo folder. If it says BAD, fix the named
spots with Edit and run it again until it prints only OK lines. Vowel every word yourself: no subagents, no tashkeel
libraries or scripts that add marks. Do not run git and change no other files.

When done, reply in 3 lines max: which chunks are OK, and any spot you were unsure of. Do not paste the text back.
