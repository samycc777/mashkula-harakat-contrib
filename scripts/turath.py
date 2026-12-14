#!/usr/bin/env python3
"""Classical books (Ibn Taymiyyah, Ibn al-Qayyim, ...) from Shamela's text (files.turath.io), with full harakat.
Same chunk layout as rabee.py: src/ -> chunks/NNN.txt (~400 words) -> helpers write out/ -> `rabee.py check` ->
`rabee.py assemble` -> build.py. Only the author's text: the editor's footnotes and introduction are left out.

  turath.py toc <id>                        headings of Shamela book <id> with page index and running word count
  turath.py fetch <slug> <id> [<from>|auto [<to>]] [--sub ibn-taymiyyah|ibn-al-qayyim] [--title T]
                                            pages <from>..<to> (indexes from `toc`, <to> inclusive) -> books/<slug>/;
                                            auto: skip the card and the editor's introduction, stop at the indexes
  turath.py check <slug> [NNN ...]          rabee.py check + no mark on a bare alif, no sukun before hamzat al-wasl
  turath.py fetch-queue                     fetch every book in the queue that has no chunks/ yet
  turath.py queue                           books in docs/notes/classics-queue.tsv with their progress

files.turath.io is fetched directly (r.jina.ai as the fallback), cached in
~/.cache/harakat/turath/<id>.json.
"""
import html, json, re, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rabee import ROOT, BRACKETS, DIG, MARKS, QSPAN, chunk, cmd_check, mark_verses, mushaf_ok, strip  # noqa: E402

CACHE = Path.home() / ".cache/harakat/turath"
QUEUE = ROOT / "docs/notes/classics-queue.tsv"
SUBS = {
    "ibn-taymiyyah": "تَأْلِيفُ شَيْخِ الْإِسْلَامِ أَحْمَدَ بْنِ عَبْدِ الْحَلِيمِ ابْنِ تَيْمِيَّةَ",
    "ibn-al-qayyim": "تَأْلِيفُ الْإِمَامِ شَمْسِ الدِّينِ مُحَمَّدِ بْنِ أَبِي بَكْرٍ ابْنِ قَيِّمِ الْجَوْزِيَّةِ",
}


def load(bid):
    """{'meta': card text, 'pages': [{'text', 'vol', 'page'}]} (keys of turath's JSON are obfuscated: found by shape)."""
    f = CACHE / f"{bid}.json"
    if not f.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        for k in range(6):
            direct = k % 2 == 0                                 # direct works again; r.jina.ai as the fallback
            url = f"https://files.turath.io/books-v3/{bid}.json"
            r = subprocess.run(["curl", "-sS", "--compressed", "--connect-timeout", "8", "-m", "900", "-H", "Accept: application/json",
                                url if direct else "https://r.jina.ai/" + url], capture_output=True)
            try:
                j = json.loads(r.stdout)
                b = j if direct else json.loads(j["data"]["content"])
                break
            except Exception:
                time.sleep(10 * (k + 1))
        else:
            sys.exit(f"{bid}: could not fetch ({r.stdout[:200]!r})")
        pages, meta = None, ""
        for v in b.values():
            if isinstance(v, list) and v and isinstance(v[0], dict) and "text" in v[0]:
                pages = v
            elif isinstance(v, dict):
                for v2 in v.values():
                    if isinstance(v2, str) and v2.startswith("الكتاب:"):
                        meta = v2
        if not pages:
            sys.exit(f"{bid}: no pages in the file")
        f.write_text(json.dumps({"meta": meta, "pages": pages}, ensure_ascii=False))
    return json.loads(f.read_text())


TITLE = re.compile(r'''<span data-type=["']title["'][^>]*>(.*?)</span>''', re.S)
FN_SEP = re.compile(r"^\s*_{5,}\s*$", re.M)
TAG = re.compile(r"<[^>]+>")


def title_sub(m):
    """a title span that starts a line -> '## ' heading; one inside a sentence (an index anchor) stays plain text."""
    t = re.sub(r"\s+", " ", TAG.sub("", m.group(1))).strip()
    if m.string[:m.start()].rsplit("\n", 1)[-1].strip():
        return m.group(1)
    return "\n## " + t + "\n"


def page_lines(text):
    """one page -> (lines, footnote markers): body only, headings as '## ', editor's footnotes dropped."""
    text = re.sub(r"[ \t\xa0]*\(\^[0-9٠-٩]+\)(?:[ \t\xa0]+(?=[،.؛:]))?", "", html.unescape(text))     # عطاءات العلم footnote markers (often two spaces before)
    text = re.sub(r"[ \t\xa0]?\[[0-9٠-٩]+ ?/? ?[أب]\]", "", text)             # manuscript folio marks «[٣٣/ ب]», also inside verses
    parts = FN_SEP.split(text, maxsplit=1)
    body = parts[0]
    fns = set(re.findall(r"^\s*\(([0-9٠-٩]+)\)", parts[1], re.M)) if len(parts) > 1 else set()
    body = TITLE.sub(title_sub, body)
    body = TAG.sub("", body)
    body = re.sub(r"(?<!﴾)(?<!﴾ )\[ص:\s*[0-9٠-٩]+\]", "", body)      # page marks; «﴾ [ص: ٧٥]» = Surat Sad, kept
    out = []
    for l in body.split("\n"):
        l = re.sub(r"[ \t ]+", " ", l).strip()
        if not l:
            continue
        for n in fns:                                   # marker of a dropped footnote
            l = re.sub(r"\s?\(" + n + r"\)", "", l)
        out.append(honorifics(l.translate(DIG)))
    return out


HONOR = {"\ufd40": "رحمه الله", "\ufd41": "رضي الله عنه", "\ufd42": "رضي الله عنها", "\ufd43": "رضي الله عنهم",
         "\ufd44": "رضي الله عنهما", "\ufd45": "رضي الله عنهن", "\ufd46": "صلى الله عليه وآله", "\ufd47": "عليه السلام",
         "\ufd48": "عليهم السلام", "\ufd49": "عليهما السلام", "\ufd4a": "عليه الصلاة والسلام", "\ufd4b": "قدس سره",
         "\ufd4c": "صلى الله عليه وآله وسلم", "\ufd4d": "عليها السلام", "\ufd4e": "تبارك وتعالى", "\ufd4f": "رحمهم الله",
         "\ufdfe": "سبحانه وتعالى", "\ufdff": "عز وجل", "\ufdfb": "جل جلاله", "\ufdf2": "الله",
         "\ufdfd": "بسم الله الرحمن الرحيم"}
HONOR_RX = re.compile("(\\S?)([" + "".join(HONOR) + "])(\\S?)")


def honorifics(l):
    """Shamela's one-glyph formulae (the book font has no glyph for them) -> the words; ﷺ stays."""
    return HONOR_RX.sub(lambda m: m.group(1) + (" " if m.group(1) and not m.group(1).isspace() else "") + HONOR[m.group(2)]
                        + (" " if m.group(3) and m.group(3)[0].isalpha() else "") + m.group(3), l)


ENDS = re.compile(r"[.:؟!»\"”)\]﴾…]\s*$")


def joined(pages):
    """pages -> paragraphs: a page that ends mid-sentence (or inside ﴿ ( «) continues on the next one."""
    lines = []
    for p in pages:
        pl = page_lines(p["text"])
        if pl and lines and not lines[-1].startswith("## ") and not pl[0].startswith("## "):
            last = lines[-1]
            open_ = last.count("﴿") > last.count("﴾") or last.count("(") > last.count(")") or last.count("«") > last.count("»")
            if open_ or not ENDS.search(last):
                lines[-1] = last + " " + pl.pop(0)
        lines += pl
    return lines


def cmd_toc(bid):
    b = load(bid)
    print(b["meta"][:400])
    words = 0
    for i, p in enumerate(b["pages"]):
        for t in TITLE.findall(p["text"]):
            print(f"{i:5d}  v{p.get('vol', '')} p{p.get('page', '')}  {words:7d}w  {TAG.sub('', t).strip()[:90]}")
        words += len(FN_SEP.split(p["text"], maxsplit=1)[0].split())
    print(f"{len(b['pages'])} pages, {words} words")


END = re.compile(r"^\s*(الفهارس|فهرس|(ال)?مصادر|(ال)?مراجع|ثبت المصادر)")


def auto_range(pages):
    """author's text only: skip the card and the editor's introduction (vol «المقدمة»), stop at the indexes."""
    a = 0
    while a < len(pages) and (pages[a].get("vol") == "المقدمة" or re.match(r"\s*(الكتاب:|ـ\[)", pages[a]["text"])):
        a += 1
    z = len(pages) - 1
    for i in range(a + 1, len(pages)):
        if any(END.match(strip(TAG.sub("", t)).lstrip("*[ \n")) for t in TITLE.findall(pages[i]["text"])):
            z = i - 1
            break
    return a, z


def cmd_fetch(slug, bid, a, z, sub, title):
    book = ROOT / "books" / slug
    if (book / "out").exists() and any((book / "out").iterdir()):
        sys.exit(f"{slug}: out/ already has work; not re-fetching")
    b = load(bid)
    aa, zz = auto_range(b["pages"])
    a = aa if a is None else a
    z = zz if z is None else z
    pages = b["pages"][a:z + 1]
    warn = []
    lines = [mark_verses(l, warn, BRACKETS[:1]) for l in joined(pages)]    # Shamela already brackets verses ﴿ ﴾
    warn = [w for w in warn if len(w.split("﴿")[1].split()) < 3]
    lines = [re.sub("﴿([^﴾]+)﴾", lambda m: m.group(0) if mushaf_ok(m.group(1)) or len(m.group(1).split()) < 3
                    else (warn.append("not in the mushaf, so ﴿ ﴾ -> « » (a ḥadīth in Shamela's verse brackets)") or
                          "«" + m.group(1) + "»"), l) for l in lines]
    lines = [l for l in lines if re.search("[ء-ي]", l)]           # ornament lines (* * *) dropped
    for d in ("src", "chunks"):
        (book / d).mkdir(parents=True, exist_ok=True)
    for f in (book / "chunks").glob("*.txt"):
        f.unlink()
    title = title or re.sub(r"\s*-\s*(ط|ت) .*$", "", re.search(r"^الكتاب:\s*(.*)$", b["meta"], re.M).group(1)).strip()
    chunks = chunk(lines, [])
    (book / "chunks" / "000.txt").write_text(title + "\n", encoding="utf-8")
    for i, c in enumerate(chunks, 1):
        (book / "chunks" / f"{i:03d}.txt").write_text("\n".join(c) + "\n", encoding="utf-8")
    (book / "src" / "text.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (book / "src" / "card.txt").write_text(b["meta"] + f"\n\nShamela book {bid}, pages {a}-{z} (vol {pages[0].get('vol')} "
                                           f"p{pages[0].get('page')} to vol {pages[-1].get('vol')} p{pages[-1].get('page')})\n",
                                           encoding="utf-8")
    (book / "src" / "sources.tsv").write_text(f"{bid}\t\thttps://shamela.ws/book/{bid}\t{title}\n", encoding="utf-8")
    (book / "src" / "subtitle.txt").write_text(SUBS[sub] + "\n", encoding="utf-8")
    words = sum(len(l.split()) for c in chunks for l in c)
    (book / "src" / "report.md").write_text(f"- {words} words, {len(chunks)} chunks\n" +
                                            "".join(f"  - {w}" + (f" (x{warn.count(w)})" if warn.count(w) > 1 else "") + "\n" for w in sorted(set(warn))), encoding="utf-8")
    print(f"{slug}: {len(chunks)} chunks, {words} words, {len(set(warn))} verse warnings")


BARE_ALIF = re.compile(r"\S*ا[ً-ْ]\S*")
SUKUN_WASL = re.compile(r"(\S+ْ)\s+(ال\S*)")


def _slots(s):
    """[offset, char, marks] per letter/char of s; a mark (or tatweel) joins the char before it."""
    out = []
    for k, ch in enumerate(s):
        if MARKS.match(ch) and out:
            out[-1][2].add(ch)
        else:
            out.append([k, ch, set()])
    return out


def _word_at(s, k):
    return s[s.rfind(" ", 0, k) + 1:(s.find(" ", k) + 1 or len(s) + 1) - 1]


def printed_marks_lost(a, b):
    """Errors for marks (and tatweels) of chunk lines a that the out lines b dropped or changed (books with a
    KEEP_MARKS file: the print's own marks stay, the helper only adds). Verses in ﴿ ﴾ are left out."""
    errs = []
    for i, (x, y) in enumerate(zip(a, b), 1):
        x, y = QSPAN.sub("﴿﴾", x), QSPAN.sub("﴿﴾", y)
        sx, sy = _slots(x), _slots(y)
        if len(sx) != len(sy) or strip(x) != strip(y):
            continue                                  # letters differ: cmd_check reports it
        for (kx, _, mx), (ky, _, my) in zip(sx, sy):
            if mx - my:
                errs.append(f"line {i}: the print's mark lost in «{_word_at(x, kx)}» → out «{_word_at(y, ky)}» "
                            f"(keep every printed mark exactly; only add marks)")
    return errs


def cmd_lint(slug, names):
    """rabee.py check (only marks added, verses from the mushaf, fully vowelled) + prose lint:
    no mark on a bare alif, no sukun right before a hamzat al-wasl «ال…» word; with a KEEP_MARKS file in the
    book folder also: every mark already in the chunk is still there."""
    book = ROOT / "books" / slug
    names = names or sorted(p.stem for p in (book / "chunks").glob("*.txt"))
    bad = cmd_check(slug, names)
    for n in names:
        f = book / "out" / f"{n}.txt"
        if not f.exists():
            continue
        prose = re.sub("﴿[^﴾]*﴾", " ﴿﴾ ", f.read_text(encoding="utf-8"))  # keep a gap token: «وَقَدْ ﴿…﴾ الرَّسُولَ» is no wasl
        errs = [f"mark on a bare alif «{m.group(0)}» (tanween goes on the letter before the alif; a dropped hamza stays unmarked)"
                for m in BARE_ALIF.finditer(prose)]
        errs += [f"sukun before hamzat al-wasl «{m.group(1)} {m.group(2)}» (give the joining vowel: مِنَ الْ، عَنِ الْ، هُمُ الْ)"
                 for m in SUKUN_WASL.finditer(prose)]
        if (book / "KEEP_MARKS").exists():
            errs += printed_marks_lost((book / "chunks" / f"{n}.txt").read_text(encoding="utf-8").splitlines(),
                                       f.read_text(encoding="utf-8").splitlines())
        if errs:
            print(n, "BAD", *errs[:8], sep="  ")
            bad += 1
    return bad


def queue():
    """[(slug, shamela id, from, to, sub)] in reading order; from/to '' = auto."""
    out = []
    for l in QUEUE.read_text(encoding="utf-8").splitlines():
        if l.strip() and not l.startswith("#"):
            out.append(tuple((l.split("\t") + [""] * 5)[:5]))
    return out


def cmd_queue():
    for slug, *_ in queue():
        book = ROOT / "books" / slug
        c = len(list((book / "chunks").glob("*.txt"))) if (book / "chunks").exists() else 0
        o = len(list((book / "out").glob("*.txt"))) if (book / "out").exists() else 0
        print(f"{slug}: {o}/{c} chunks{' + pages' if (book / 'pages').exists() else ''}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == "toc":
        cmd_toc(a[1])
    elif a[0] == "fetch":
        opts = {"--sub": "ibn-taymiyyah", "--title": None}
        pos = []
        i = 1
        while i < len(a):
            if a[i] in opts:
                opts[a[i]] = a[i + 1]
                i += 2
            else:
                pos.append(a[i])
                i += 1
        slug, bid = pos[0], pos[1]
        frm = int(pos[2]) if len(pos) > 2 and pos[2] != "auto" else None
        to = int(pos[3]) if len(pos) > 3 else None
        cmd_fetch(slug, bid, frm, to, opts["--sub"], opts["--title"])
    elif a[0] == "check":
        sys.exit(1 if cmd_lint(a[1], a[2:]) else 0)
    elif a[0] == "queue":
        cmd_queue()
    elif a[0] == "fetch-queue":                      # fetch every queued book that has no chunks yet
        for slug, bid, frm, to, sub in queue():
            if not (ROOT / "books" / slug / "chunks").exists():
                cmd_fetch(slug, bid, int(frm) if frm else None, int(to) if to else None, sub or "ibn-taymiyyah", None)
                time.sleep(3)
    else:
        sys.exit(__doc__)
