#!/usr/bin/env python3
"""Shaykh Rabee al-Madkhali's books and treatises from rabee.net (the site's own text, not scans), with full harakat.

  rabee.py fetch <slug> <id>[,<id>...] [title]  post ids in reading order (a series = one book); writes books/<slug>/
                                                src/ (site text, cleaned), chunks/NNN.txt (~400 words) and notes.md
  rabee.py check <slug> [NNN ...]               out/NNN.txt must equal chunks/NNN.txt once harakat are stripped;
                                                every ﴿…﴾ must be copied verbatim from data/quran-simple.txt
  rabee.py assemble <slug>                      all chunks OK -> pages/pg-NNN.txt + meta.txt (then scripts/build.py)
  rabee.py fatawa                               cache the site's ~700 fatwas (alfatawi-api); fetch takes them as f<id> (benefits-api: b<id>)
  rabee.py status                               progress of every rabee book made this way

What the extractor changes (mechanical, the same for every book; everything else is the site's text as published):
Western digits -> Arabic-Indic; Word footnote refs [n] -> (n), footnotes after the part's text; AGA Arabesque symbol
letters (r/e -> ﷺ, I -> سبحانه وتعالى, U -> عز وجل, Y -> جل جلاله, t -> رضي الله عنه, y -> رضي الله عنهم, u -> عليه السلام)
spelled out; ornaments, Word index fields and the title block at the top dropped (the title is in meta.txt); a quoted
Qur'an verse found in the mushaf is put in ﴿ ﴾ with the mushaf's own letters and marks.
"""
import bisect, difflib, html, json, re, subprocess, sys, unicodedata
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = Path.home() / ".cache/harakat/rabee"
DIG = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
MARKS = re.compile("[ً-ْٰـۖ-ۭ]")      # harakat, dagger alif, tatweel, mushaf signs
LETTER = re.compile("[ء-غف-ي]")      # Arabic letters (no tatweel)
SUB = "تَأْلِيفُ فَضِيلَةِ الشَّيْخِ الْعَلَّامَةِ رَبِيعِ بْنِ هَادِي عُمَيْرٍ الْمَدْخَلِيِّ"
SUB_TAPE = "مُحَاضَرَةٌ مُفَرَّغَةٌ لِفَضِيلَةِ الشَّيْخِ الْعَلَّامَةِ رَبِيعِ بْنِ هَادِي عُمَيْرٍ الْمَدْخَلِيِّ"
AGA = {"r": "ﷺ", "e": "ﷺ", "I": "سبحانه وتعالى", "U": "عز وجل", "Y": "جل جلاله", "t": "رضي الله عنه",
       "y": "رضي الله عنهم", "u": "عليه السلام", "P": "«", "O": "»"}
TARGET = 400


def strip(s):
    return MARKS.sub("", s).replace("ٱ", "ا")


def norm_letters(s):
    """letters only, spelling variants folded: for finding a verse in the mushaf."""
    s = strip(s)
    s = re.sub("[أإآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "").replace("ئ", "").replace("ء", "")
    return "".join(LETTER.findall(s))


# ------------------------------------------------------------------ mushaf
class Mushaf:
    def __init__(self):
        self.ayat = []                                   # (sura, aya, marked text)
        for l in (ROOT / "data/quran-simple.txt").read_text(encoding="utf-8").splitlines():
            if l.count("|") >= 2 and l[0].isdigit():
                s, a, t = l.split("|", 2)
                self.ayat.append((int(s), int(a), t))
        # one long string of marked text (ayat joined with a space) + letters-only index into it
        self.text = " ".join(t for _, _, t in self.ayat)
        self.canon = canon(self.text)
        letters, pos = [], []
        for i, ch in enumerate(self.text):
            n = norm_letters(ch)
            if n:
                letters.append(n)
                pos.append(i)
        self.letters, self.pos = "".join(letters), pos
        # loose index: spelling variants of other editions (السموات/السماوات، امرأة/امرأت، داود/داوود)
        lp = [(loose(c), p) for c, p in zip(self.letters, self.pos)]
        self.lletters, self.lpos = "".join(c for c, _ in lp if c), [p for c, p in lp if c]

    def find(self, src, start=0, minlen=8, window=None, strict=False):
        """marked mushaf text for the verse words quoted in src (whole words), or None.
        window: only a match starting within that many letters after start (short pieces).
        strict: a loose match (long vowels dropped) must also match word by word: «لا حاكم إلا الله» and «الحكم إلا
        لله» are the same loose letters (used for words in ( ) « » " ", which may be no verse at all)."""
        key = norm_letters(src)
        if len(key) < minlen:
            return None, start
        end = start + window + len(key) if window else None
        i = self.letters.find(key, start, end)
        k = i                                    # prefer a hit that starts a word: «هو الذي خلق…» is al-Hadid 4, not inside Hud 7's «وهو»
        while k >= 0 and self.pos[k] > 0 and self.text[self.pos[k] - 1] != " ":
            k = self.letters.find(key, k + 1, end)
        if k >= 0:
            i = k
        loose_hit = i < 0
        if i >= 0:
            a, b = self.pos[i], self.pos[i + len(key) - 1]
        else:
            lkey = loose(key)
            lstart = bisect.bisect_left(self.lpos, self.pos[start]) if start < len(self.pos) else len(self.lpos)
            j = self.lletters.find(lkey, lstart, lstart + window + len(lkey) if window else None) \
                if len(lkey) >= min(minlen, 8) else -1
            if j < 0:
                return None, start
            a, b = self.lpos[j], self.lpos[j + len(lkey) - 1]
            i = bisect.bisect_left(self.pos, b) - len(key) + 1
        while a > 0 and self.text[a - 1] != " ":
            a -= 1
        while b + 1 < len(self.text) and self.text[b + 1] != " ":
            b += 1
        mid_word = not loose_hit and self.pos[i] > 0 and self.text[self.pos[i] - 1] != " "
        if strict and (loose_hit or mid_word) and not same_words(self.text[a:b + 1], src):
            return None, start
        return self.text[a:b + 1], i + len(key)

    def contains(self, marked):
        return canon(marked.strip()) in self.canon


def lwords(s, wf=False):
    """each word's loose letters: «اتبع ما أنزل إليك» is not «اتبعوا ما أنزل إليكم», «لا حاكم إلا الله» not «الحكم إلا لله».
    wf: keep a leading و/ف, which loose() drops («واقتلوهم» is not «اقتلوهم»)."""
    lw = lambda w: (w[0] if wf and w[0] in "وف" else "") + loose(w)
    return [lw(norm_letters(w)) for w in s.split() if norm_letters(w)]


def same_words(found, src):
    """a short quote (under 5 words) word for word, its و/ف too («اقتلوهم حيث وجدتموهم» is a hadith, not an-Nisa 89's
    «واقتلوهم…»); a longer one: as many words, which may differ in the first and last one («ومن يعمل…» / «فمن يعمل…»)."""
    x, y = lwords(found), lwords(src)
    if len(x) != len(y):
        return False
    return lwords(found, True) == lwords(src, True) if len(x) < 5 else x[1:-1] == y[1:-1]


def loose(s):
    """letters with long vowels dropped and ت/ة/ه folded: matches the same words in another spelling."""
    return "".join("ه" if c in "تةه" else c for c in s if c not in "اويى")


def canon(s):
    """Same marks in any order -> one order (helpers often type shadda after the vowel)."""
    return re.sub("[\u064b-\u0652\u0670]{2,}", lambda m: "".join(sorted(m.group(0))), s)


_M = None


def mushaf():
    global _M
    if _M is None:
        _M = Mushaf()
    return _M


SEP = re.compile(r"(\s*(?:\.\.\.+|…+|\(\s*[٠-٩]+\s*\)|۝|•|\*)\s*)")


def sep_norm(x):
    x = x.strip()
    return "…" if re.fullmatch(r"\.\.\.+|…+", x) else re.sub(r"\s+", "", x)


def verse(src, strict=False):
    """src = the words between brackets -> marked mushaf text (the site's … gaps and aya numbers kept), or None.
    strict: see Mushaf.find."""
    m = mushaf()
    parts = SEP.split(src.strip())
    out, pos, found_any = [], 0, False
    for k, piece in enumerate(parts):
        if k % 2:
            out.append(sep_norm(piece))
            continue
        if not piece.strip():
            continue
        if len(piece.split()) < 2 and len(norm_letters(piece)) < 8:
            if not found_any:                            # a short piece right after a found one (﴿الم • ذلك…﴾):
                found, pos2 = None, pos                  # look ahead in the next pieces first
                rest = [p for j, p in enumerate(parts[k + 1:]) if j % 2 == 1 and p.strip()]
                if rest:                                 # the piece standing right before the next one («الم (١) غلبت الروم»:
                    key, nkey = norm_letters(piece), norm_letters(rest[0])   # not the «الم» of «المحسنين» some letters earlier)
                    j = m.letters.find(nkey) if len(nkey) >= 8 else -1
                    while j >= 0 and m.letters[max(0, j - len(key)):j] != key:
                        j = m.letters.find(nkey, j + 1)
                    if j >= len(key):
                        found, pos2 = m.find(piece, j - len(key), minlen=2, window=0, strict=strict)
                if rest and found is None:
                    nxt, npos = m.find(rest[0], 0, strict=strict)
                    if nxt is not None:
                        back = max(0, npos - len(norm_letters(rest[0])) - 40)
                        found, pos2 = m.find(piece, back, minlen=2, window=40, strict=strict)
            else:
                found, pos2 = m.find(piece, pos, minlen=2, window=20, strict=strict)
            if found is None:
                return None
            out.append(found)
            found_any = True
            pos = pos2
            continue
        found, pos2 = m.find(piece, pos, strict=strict)
        if found is None:
            found, pos2 = m.find(piece, 0, strict=strict)
        if found is None:
            return None
        out.append(found)
        found_any = True
        pos = pos2
    return " ".join(out) if found_any else None


# ------------------------------------------------------------------ html -> lines
BLOCK = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "tr", "td", "th", "table", "ul", "ol", "hr"}
SKIP_CLASS = ("sharedaddy", "jp-relatedposts", "wrap-maisra", "sd-")


class Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paras = []          # dicts: text runs, tag, center, color, big
        self.notes = []          # Word footnotes (div id=ftnN)
        self.stack = []          # (tag, attrs dict, flags)
        self.cur = None
        self.skip = 0
        self.in_note = 0

    def flags(self):
        f = {"bold": False, "aga": False, "sym": False}
        for _, _, fl in self.stack:
            for k in f:
                f[k] = f[k] or fl.get(k, False)
        return f

    def start_block(self, tag, attrs):
        self.end_block()
        st = attrs.get("style", "") or ""
        self.cur = {"runs": [], "tag": tag, "center": "center" in st or attrs.get("align") == "center",
                    "color": bool(re.search(r"color:\s*#(?!000000)", st))}

    def end_block(self):
        if self.cur is not None and self.cur["runs"]:
            (self.notes if self.in_note else self.paras).append(self.cur)
        self.cur = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class", "") or ""
        if tag in ("script", "style") or any(c in cls for c in SKIP_CLASS):
            if tag not in ("br", "img", "hr"):
                self.skip += 1
                self.stack.append((tag, a, {"skipping": True}))
            return
        if self.skip:
            if tag not in ("br", "img", "hr", "meta", "link", "input"):
                self.stack.append((tag, a, {}))
            return
        if tag == "br" or tag == "hr":
            if self.cur is not None:
                tag_ = self.cur["tag"]
                center, color = self.cur["center"], self.cur["color"]
                self.end_block()
                self.cur = {"runs": [], "tag": tag_, "center": center, "color": color}
            return
        if tag in ("img", "meta", "link", "input", "wbr"):
            return
        st = a.get("style", "") or ""
        fl = {}
        if tag in ("b", "strong") or "font-weight: bold" in st or "font-weight:bold" in st:
            fl["bold"] = True
        ff = re.search(r"font-family:\s*([^;]+)", st)
        if ff and "arabesque" in ff.group(1).lower():
            fl["aga"] = True
        if ff and ff.group(1).strip().strip("'\"").lower() in ("symbol", "wingdings", "zapfdingbats bt", "webdings"):
            fl["sym"] = True
        if tag == "div" and re.match(r"ftn\d+", a.get("id", "") or ""):
            self.end_block()
            self.in_note += 1
            fl["note"] = True
        if (st and re.search(r"color:\s*#(?!000000)", st)) and self.cur is not None and not self.cur["runs"]:
            self.cur["color"] = True
        self.stack.append((tag, a, fl))
        if tag in BLOCK:
            self.start_block(tag, a)

    def handle_endtag(self, tag):
        # pop to the matching tag
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                for t, a, fl in self.stack[i:]:
                    if fl.get("skipping"):
                        self.skip -= 1
                    if fl.get("note"):
                        self.end_block()
                        self.in_note -= 1
                del self.stack[i:]
                break
        if tag in BLOCK and not self.skip:
            self.end_block()

    def handle_data(self, data):
        if self.skip or not data:
            return
        f = self.flags()
        if f["aga"]:
            data = "".join(f" {AGA[c]} " if c in AGA and c not in "PO" else (AGA.get(c, "")) for c in data)
        elif f["sym"]:
            data = re.sub(r"[^\s؀-ۿ()\[\]«»]", "", data)
        if self.cur is None:
            if not data.strip():
                return
            self.cur = {"runs": [], "tag": "p", "center": False, "color": False}
        self.cur["runs"].append((data, f["bold"]))


def unsmiley(s):
    """WordPress turned ':(' and ':)' into emoji: put the colon and bracket back."""
    s = s.replace("ﭽ", "﴿").replace("ﭼ", "﴾")                  # KFGQPC font brackets
    s = re.sub(r"\s*\U0001F641\s*", ": (", s)
    return re.sub(r"\s*\U0001F642\s*", ": )", s)


AGA_PUA = {"\uf049": "سُبْحَانَهُ وَتَعَالَى", "\uf055": "عَزَّ وَجَلَّ", "\uf072": "ﷺ", "\uf074": "رَضِيَ اللهُ عَنْهُ",
       "\uf075": "عَلَيْهِ السَّلَامُ", "\uf079": "رَضِيَ اللهُ عَنْهُمْ", "\uf060": ""}   # AGA Arabesque glyphs (font checked)


def aga_pua(s):
    """Private-use glyphs of the AGA Arabesque font → the formula they draw; spaces round them evened out."""
    s = re.sub("[ \t]*([\uf049\uf055\uf072\uf074\uf075\uf079])([ \t]*)([،؛:.؟)\\]﴾»]?)",
               lambda m: " " + AGA_PUA[m.group(1)] + (m.group(3) or " "), s)
    s = re.sub(" *\uf060 *", " ", s)
    return re.sub("[\ue000-\uf8ff]", "", s)


def clean(s, warn):
    s = s.replace("\xa0", " ").replace("­", "")
    s = unsmiley(s)
    s = re.sub("[​‎‏‪-‮⁦-⁩﻿]", "", s)
    s = re.sub(r'\b(?:XE|TC)\s+"[^"]*"(?:\s*\\[a-z]\s*"?[^"\s]*"?)*', " ", s)       # Word index fields
    s = re.sub(r"\(\s*\[\s*(\d+)\s*\]\s*\)|\[\s*(\d+)\s*\]", lambda m: f"({m.group(1) or m.group(2)})", s)
    # AGA letters that lost their font: a lone Latin letter between Arabic words
    def aga(m):
        c = m.group(2)
        if c in "op`":
            return m.group(1) + " "
        if c in AGA and c not in "PO":
            warn.append(f"lone «{c}» read as {AGA[c]}")
            return m.group(1) + " " + AGA[c] + " "
        return m.group(0)
    s = re.sub(r"(^|(?<=[\s؀-ۿ()،.:؛\-–ـ]))([A-Za-z`])(?=$|[\s؀-ۿ()،.:؛\-–ـ])", aga, s)
    s = re.sub(r"P([^PO]{1,60})O", r"«\1»", s)
    s = s.translate(DIG)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\(\s+(?=[٠-٩]+\))", "(", s)
    return s


BRACKETS = [(re.compile(r"﴿([^﴾]+)﴾"), True), (re.compile(r"\{([^{}]+)\}"), True), (re.compile(r"\(\(?((?:[^()]|\([٠-٩]+\))+)\)?\)"), False),
            (re.compile(r"«([^«»]+)»"), False), (re.compile(r"\)([^()]+)\("), False), (re.compile(r"[\"“”]([^\"“”]+)[\"“”]"), False)]


KALIMAH = {norm_letters(k) for k in ("لا إله إلا الله", "لا إله إلا الله محمد رسول الله", "محمد رسول الله",
                                       "بسم الله الرحمن الرحيم")}   # formulae, quoted as words (the Hudaybiyyah treaty), not as verses


def mark_verses(s, warn, brackets=None):
    """quoted verses -> ﴿mushaf text﴾; returns the line. Words already inside ﴿ ﴾ are left alone (else the turned
    bracket «) … (» took the verse between two aya numbers «(٩٣) … (٩٤)» for a verse of its own)."""
    out = s
    for rx, sure in brackets or BRACKETS:
        def rep(m):
            inner = m.group(1)
            if "﴿" in inner or "﴾" in inner:
                return m.group(0)
            words = len(inner.split())
            if not sure and (words < 3 or len(norm_letters(inner)) < 12):
                return m.group(0)
            if not sure and norm_letters(inner) in KALIMAH:
                return m.group(0)                      # «(لا إله إلا الله)»: the word of tawhid, not a quoted verse
            if sure and re.search(r"[٠-٩]", inner) and not re.search(r"\([٠-٩]+\)", inner):
                return m.group(0)                      # {آل عمران: ١٠٣}: a reference, not a verse
            v = verse(inner, strict=not sure)
            if v:
                return "﴿" + v + "﴾"
            if sure:
                warn.append(f"verse not found in the mushaf: ﴿{inner[:60]}﴾")
                return "﴿" + inner.strip() + "﴾"
            return m.group(0)
        if rx.pattern.startswith("﴿"):                # the ﴿ ﴾ pattern itself works on the ﴿ ﴾ spans (skipping them
            out = rx.sub(rep, out)                     # left every Shamela-marked verse unmatched -> « »)
        else:
            out = "".join(p if k % 2 else rx.sub(rep, p) for k, p in enumerate(re.split(r"(﴿[^﴾]*﴾)", out)))
    return out


FN_LINE = re.compile(r"^\(([٠-٩]+)\)\s*(.*)$")
FN_START = re.compile(r"^[–\-ـ]?\s*[(\[]\s*([٠-٩]+)\s*[)\]]\s*[–\-ـ:]?\s*")


def fn_norm(t):
    m = FN_START.match(t)
    return f"({m.group(1)}) {t[m.end():]}".strip() if m else t


def footnote_start(lines):
    """index where the trailing footnotes begin (len(lines) if none): a line starting with marker (١) (or the first
    marker used in the text) in the second half, whose marker appeared inline earlier, followed by more marker lines."""
    n = len(lines)
    for c in range(n // 3, n):
        m = FN_START.match(lines[c])
        if not m:
            continue
        k = m.group(1)
        before = " ".join(lines[:c])
        if not re.search(r"\S\s?\(\s*" + k + r"\s*\)", before):
            continue
        if k != "١" and re.search(r"\S\s?\(\s*١\s*\)", before) and not any(FN_START.match(l) and FN_START.match(l).group(1) == "١" for l in lines[c:]):
            pass
        later = sum(1 for l in lines[c + 1:] if FN_START.match(l))
        inline = len(set(re.findall(r"\S\s?\(\s*([٠-٩]+)\s*\)", before)))
        if later + 1 >= min(2, inline) and (later + 1) * 2 >= min(inline, 6):
            return c
    return n
AUTHOR = re.compile("^[(«“\"]?\\s*(للشيخ|لفضيلة|فضيلة الشيخ|الشيخ العلامة|بقلم|كتبه|ربيع بن هادي|حفظه الله|رحمه الله|أ\\.?\\s?د|الدكتور\\s*$|محاضرة مفرغة|\\(?بمقدمة جديدة|[“\"(]?\\s*الحلقة)|ربيع بن هادي|المدخلي")
START = re.compile(r"^(بسم الله|الحمد لله|إن الحمد|إنّ الحمد|إنَّ الحمد|السؤال|أما بعد|أمّا بعد|س:|فضيلة الشيخ|سماحة)")


def convert(post, warn):
    """API post -> (body lines, footnote lines)."""
    p = Parser()
    p.feed(post["content"]["rendered"])
    p.end_block()
    paras = []
    allbold = sum(len(t) for q in p.paras for t, b in q["runs"] if b) > 0.6 * max(1, sum(len(t) for q in p.paras for t, _ in q["runs"]))
    for q in p.paras:
        text = clean("".join(t for t, _ in q["runs"]), warn)
        if not text or not re.search("[ء-ي]", text):
            continue
        bold_txt = clean("".join(t for t, b in q["runs"] if b), [])
        q.update(text=text, bold=bold_txt)
        paras.append(q)
    # the title block at the top (title, author, honorifics) is dropped: meta.txt carries the title
    tkey = norm_letters(html.unescape(post["title"]["rendered"]))
    i = 0
    while i < len(paras) and i < 10 and len(paras[i]["text"].split()) <= 16 and not START.match(paras[i]["text"]):
        k = norm_letters(paras[i]["text"])
        if not (k and (k in tkey or (len(k) > 10 and tkey[:len(k)] == k) or tkey in k or AUTHOR.search(paras[i]["text"]))):
            break
        i += 1
    dropped = [q["text"] for q in paras[:i]]
    body, notes = [], []
    rest = paras[i:]
    fs = footnote_start([q["text"] for q in rest])
    for q in rest[fs:]:
        notes.append(fn_norm(q["text"]))
    for q in rest[:fs]:
        t = q["text"]
        words = len(t.split())
        if t.startswith("بسم الله الرحمن الرحيم") and words <= 5:
            body.append("## " + t)
            continue
        is_bold = bool(q["bold"]) and q["bold"] == t
        sig = AUTHOR.search(t) or re.match(r"^(كتبه|أملاه|تأليف|وكتب|كتب)", t) or re.search(r"[٠-٩]+\s*/\s*[٠-٩]+\s*/\s*[٠-٩]+|[٠-٩]\s*هـ", t)
        if not sig and words <= 14 and q["tag"] in ("h1", "h2", "h3", "h4", "h5", "h6") or not sig and (
                words <= 12 and not re.search(r"[.،,؛:]$", t) and not FN_LINE.match(t)
                and (q["color"] or (is_bold and not allbold) or (q["center"] and is_bold))):
            body.append("## " + t)
            continue
        if not allbold and q["bold"] and t.startswith(q["bold"]) and q["bold"] != t and len(q["bold"].split()) <= 5 \
                and q["bold"].rstrip().endswith(":"):
            t = f"**{q['bold'].strip()}** " + t[len(q['bold']):].strip()
        body.append(t)
    for q in p.notes:
        t = clean("".join(t for t, _ in q["runs"]), warn)
        if not t:
            continue
        t = re.sub(r"^\(\s*\(([٠-٩]+)\)\s*\)", r"(\1)", t)
        if notes and not FN_LINE.match(t):
            notes[-1] += " " + t
        else:
            notes.append(t)
    body = [mark_verses(b, warn) for b in body]
    notes = [mark_verses(n, warn) for n in notes]
    return dropped, body, notes


def fetch_post(pid):
    if str(pid).startswith("f"):     # a fatwa (alfatawi-api), cached by `rabee.py fatawa`
        return json.loads((CACHE.parent / "rabee-fatawa" / "one" / f"{str(pid)[1:]}.json").read_text())
    if str(pid).startswith("b"):     # a benefit (benefits-api)
        f = CACHE.parent / "rabee-benefits" / f"{str(pid)[1:]}.json"
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            r = subprocess.run(["curl", "-s", "-m", "90", "-A", "Mozilla/5.0",
                                f"https://rabee.net/wp-json/wp/v2/benefits-api/{str(pid)[1:]}?_fields=id,date,link,title,content"],
                               capture_output=True, text=True, check=True)
            d = json.loads(r.stdout)
            d["categories"] = []
            f.write_text(json.dumps(d, ensure_ascii=False))
        return json.loads(f.read_text())
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{pid}.json"
    if not f.exists():
        r = subprocess.run(["curl", "-s", "-m", "90", "-A", "Mozilla/5.0",
                            f"https://rabee.net/wp-json/wp/v2/posts/{pid}?_fields=id,date,link,title,content,categories"],
                           capture_output=True, text=True, check=True)
        d = json.loads(r.stdout)
        if "content" not in d:
            sys.exit(f"post {pid}: {r.stdout[:200]}")
        f.write_text(json.dumps(d, ensure_ascii=False))
    return json.loads(f.read_text())


def cmd_fatawa():
    """cache every fatwa of rabee.net's alfatawi-api (~700) and its categories as rabee-fatawa/one/<id>.json."""
    d = CACHE.parent / "rabee-fatawa"
    (d / "one").mkdir(parents=True, exist_ok=True)
    def get(url):
        return json.loads(subprocess.run(["curl", "-s", "-m", "90", "-A", "Mozilla/5.0", url],
                                         capture_output=True, text=True, check=True).stdout)
    (d / "cats.json").write_text(json.dumps(get("https://rabee.net/wp-json/wp/v2/alfatawi_category_api?per_page=100"), ensure_ascii=False))
    page, n = 1, 0
    while True:
        batch = get(f"https://rabee.net/wp-json/wp/v2/alfatawi-api?per_page=100&page={page}&_fields=id,date,link,title,content,alfatawi_category_api")
        if not isinstance(batch, list) or not batch:
            break
        for f in batch:
            f["categories"] = []
            (d / "one" / f"{f['id']}.json").write_text(json.dumps(f, ensure_ascii=False))
        n += len(batch)
        page += 1
    print(n, "fatwas cached in", d / "one")


def split_long(line, limit=600):
    """a paragraph over `limit` words -> pieces cut after a sentence end near TARGET words."""
    words = line.split(" ")
    if len(words) <= limit:
        return [line]
    out, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= TARGET and re.search(r"[.؟!:]$", w) and not w.endswith("..."):
            out.append(" ".join(cur))
            cur = []
        elif len(cur) >= 2 * TARGET:
            out.append(" ".join(cur))
            cur = []
    if cur:
        if out and len(cur) < 60:
            out[-1] += " " + " ".join(cur)
        else:
            out.append(" ".join(cur))
    return out


def chunk(lines, notes):
    """body lines -> chunks of ~TARGET words (never across a heading's start); then the footnotes."""
    chunks, cur, n = [], [], 0
    for line in lines:
        pieces = split_long(line)
        for k, piece in enumerate(pieces):
            w = len(piece.split())
            if cur and (n + w > TARGET * 1.25 or (piece.startswith("## ") and n > TARGET * 0.6)):
                chunks.append(cur)
                cur, n = [], 0
            if k > 0 and not cur:
                cur.append("@cont")
            elif k > 0:
                cur[-1] += " " + piece       # same chunk: keep the paragraph whole
                n += w
                continue
            cur.append(piece)
            n += w
    if cur:
        chunks.append(cur)
    # a heading never ends a chunk
    for i in range(len(chunks) - 1):
        while chunks[i] and chunks[i][-1].startswith("## ") and len(chunks[i]) > 1:
            chunks[i + 1].insert(0, chunks[i].pop())
    cur, n = [], 0
    for fn in notes:
        w = len(fn.split())
        if cur and n + w > TARGET * 1.25:
            chunks.append(["@blank", "---"] + cur)
            cur, n = [], 0
        cur.append(fn)
        n += w
    if cur:
        chunks.append(["@blank", "---"] + cur)
    return chunks


def cmd_fetch(slug, ids, title=None):
    book = ROOT / "books" / slug
    if (book / "out").exists() and any((book / "out").iterdir()):
        sys.exit(f"{slug}: out/ already has work; not re-fetching")
    ids = [x if x[0] in "fb" else int(x) for x in ids.split(",")]
    (book / "src").mkdir(parents=True, exist_ok=True)
    for d in ("chunks",):
        if (book / d).exists():
            for f in (book / d).glob("*.txt"):
                f.unlink()
        (book / d).mkdir(exist_ok=True)
    all_chunks, sources, report, tape = [], [], [], False
    posts = [fetch_post(i) for i in ids]
    merge = all(str(i)[0] in "fb" for i in ids)   # fatwas are short: chunk the whole set together
    mbody, mnotes = [], []
    for k, post in enumerate(posts):
        warn = []
        ptitle = html.unescape(post["title"]["rendered"]).strip()
        tape = tape or 3 in post.get("categories", [])
        dropped, body, notes = convert(post, warn)
        (book / "src" / f"{post['id']}.txt").write_text("\n".join(body) + ("\n---\n" + "\n".join(notes) if notes else "") + "\n", encoding="utf-8")
        sources.append(f"{post['id']}\t{post['date'][:10]}\t{post['link']}\t{ptitle}")
        if len(posts) > 1:
            body = ["## " + clean(ptitle, [])] + body
        if merge:
            mbody += body
            mnotes += notes
            cs = []
        else:
            cs = chunk(body, notes)
        all_chunks += cs
        words = sum(len(l.split()) for l in body) + sum(len(l.split()) for l in notes)
        report.append(f"- post {post['id']} «{ptitle[:70]}»: {words} words, {len(cs)} chunks, {len(notes)} footnotes; "
                      f"dropped top lines: {' | '.join(dropped) or 'none'}")
        for w in sorted(set(warn)):
            report.append(f"  - {w}" + (f" (x{warn.count(w)})" if warn.count(w) > 1 else ""))
        undef = [n for n in set(re.findall(r"\(([٠-٩]{1,2})\)", " ".join(body))) if not any(x.startswith(f"({n})") for x in notes)]
        if notes and undef:
            report.append(f"  - footnote markers without a footnote: {sorted(undef)[:10]}")
        if not notes and re.search(r"\(\d+\)|\([٠-٩]+\)", " ".join(body)) and re.search(r"[^\]]\(([٠-٩]{1,2})\)\s", " ".join(body)):
            report.append("  - text has (n) markers but no footnotes were found")
    if merge:
        all_chunks = chunk(mbody, mnotes)
    t = clean(title or html.unescape(posts[0]["title"]["rendered"]), []).rstrip(".")
    (book / "chunks" / "000.txt").write_text(t + "\n", encoding="utf-8")
    for i, c in enumerate(all_chunks, 1):
        (book / "chunks" / f"{i:03d}.txt").write_text("\n".join(c) + "\n", encoding="utf-8")
    (book / "src" / "sources.tsv").write_text("\n".join(sources) + "\n", encoding="utf-8")
    (book / "src" / "subtitle.txt").write_text((SUB_TAPE if tape else SUB) + "\n", encoding="utf-8")
    (book / "src" / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    total = sum(len(l.split()) for c in all_chunks for l in c)
    print(f"{slug}: {len(all_chunks)} chunks, {total} words")
    print("\n".join(report))


# ------------------------------------------------------------------ check
QSPAN = re.compile(r"﴿([^﴾]*)﴾")


def cmd_check(slug, names):
    book = ROOT / "books" / slug
    names = names or sorted(p.stem for p in (book / "chunks").glob("*.txt"))
    bad = 0
    for n in names:
        a = (book / "chunks" / f"{n}.txt").read_text(encoding="utf-8").splitlines()
        f = book / "out" / f"{n}.txt"
        if not f.exists():
            print(n, "MISSING")
            bad += 1
            continue
        b = f.read_text(encoding="utf-8").splitlines()
        errs, notes = [], []
        if len(a) != len(b):
            errs.append(f"{len(a)} lines in chunk, {len(b)} in out (keep one line per paragraph, no blank lines)")
        for i, (x, y) in enumerate(zip(a, b), 1):
            xm, ym = QSPAN.sub("﴿﴾", x), QSPAN.sub("﴿﴾", y)
            if strip(xm) != strip(ym):
                xs, ys = strip(xm).split(), strip(ym).split()
                j = next((j for j, (p, q) in enumerate(zip(xs, ys)) if p != q), min(len(xs), len(ys)))
                errs.append(f"line {i} word {j + 1}: chunk «{' '.join(xs[j:j + 4])}» out «{' '.join(ys[j:j + 4])}»")
                continue
            qa, qb = QSPAN.findall(x), QSPAN.findall(y)
            for va, vb in zip(qa, qb):
                if canon(va) == canon(vb) and mushaf_ok(vb):
                    continue
                if not mushaf_ok(vb) and strip(va) == strip(vb) and not mushaf_ok(va):
                    notes.append(f"line {i}: ﴿{strip(va)[:40]}…﴾ is not in the mushaf as the site writes it (kept)")
                    continue
                if not mushaf_ok(vb):
                    errs.append(f"line {i}: ﴿{vb[:50]}…﴾ is not copied verbatim from data/quran-simple.txt")
                elif difflib.SequenceMatcher(None, norm_letters(va), norm_letters(vb)).ratio() < 0.8:
                    errs.append(f"line {i}: verse ﴿{vb[:40]}…﴾ is not the verse the site quotes ﴿{va[:40]}…﴾")
        text = " ".join(QSPAN.sub("", l) for l in b)
        letters = len(LETTER.findall(text))
        marked = len(re.findall("[ء-غف-ي][ً-ْ]", text))
        pct = marked * 100 // max(letters, 1)
        if letters > 30 and pct < 55:
            errs.append(f"only {pct}% of letters carry a mark: vowel every word fully")
        print(n, "OK" if not errs else "BAD", f"marks on {pct}% of letters", *errs[:6], *notes[:3], sep="  ")
        bad += bool(errs)
    return bad


def mushaf_ok(v):
    pieces = [p for k, p in enumerate(SEP.split(v)) if k % 2 == 0 and p.strip()]
    return bool(pieces) and all(mushaf().contains(p) for p in pieces)


def cmd_assemble(slug):
    book = ROOT / "books" / slug
    if cmd_check(slug, None):
        sys.exit("not all chunks check OK: nothing assembled")
    (book / "pages").mkdir(exist_ok=True)
    for f in (book / "pages").glob("pg-*.txt"):
        f.unlink()
    outs = sorted((book / "out").glob("*.txt"))
    z = outs[0].stem if outs and not outs[0].stem.strip("0") else "000"   # title chunk: 000 or 0000
    for f in outs:
        if f.stem != z:
            t = f.read_text(encoding="utf-8")
            if slug.startswith("rabee-"):                          # rabee.net font quirks only
                t = re.sub("ﷺ(?=[\u0621-\u064a])", "ﷺ ", aga_pua(unsmiley(t)))
                t = re.sub(r"(?<=\s)ج(?=\s*[،؟.]|\s+[^\s٠-٩])", "ﷺ", t)   # symbol-font ج = ﷺ (not ج ١ = volume)   # site glued ﷺ to the next word
            (book / "pages" / f"pg-{f.stem}.txt").write_text(t, encoding="utf-8")
    title = (book / "out" / f"{z}.txt").read_text(encoding="utf-8").strip()
    tab = strip((book / "chunks" / f"{z}.txt").read_text(encoding="utf-8").strip())
    tab = re.sub(r"[/\\:*?\"<>|]", "-", tab)
    if len(tab) > 90:
        tab = tab[:90].rsplit(" ", 1)[0]
    tab = tab.strip(" ،,.:؛-–")
    sub = (book / "src" / "subtitle.txt").read_text(encoding="utf-8").strip()
    (book / "meta.txt").write_text(f"{title}\n{sub}\n{tab}\n", encoding="utf-8")
    print(f"{slug}: {len(outs) - 1} pages; meta tab title «{tab}»")


def cmd_status():
    for book in sorted((ROOT / "books").glob("rabee-*")):
        if not (book / "chunks").exists():
            continue
        c = len(list((book / "chunks").glob("*.txt")))
        o = len(list((book / "out").glob("*.txt"))) if (book / "out").exists() else 0
        print(f"{book.name}: {o}/{c} chunks{' + pages' if (book / 'pages').exists() else ''}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == "fetch":
        cmd_fetch(a[1], a[2], a[3] if len(a) > 3 else None)
    elif a[0] == "check":
        sys.exit(1 if cmd_check(a[1], a[2:]) else 0)
    elif a[0] == "assemble":
        cmd_assemble(a[1])
    elif a[0] == "fatawa":
        cmd_fatawa()
    elif a[0] == "status":
        cmd_status()
    else:
        sys.exit(__doc__)
