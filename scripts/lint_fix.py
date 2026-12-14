#!/usr/bin/env python3
"""Fix two mistakes the vowelling helpers make, in books/<slug>/out/ and pages/ (outside ﴿ ﴾ verses):
  1. مِنَ before a hamzat-al-wasl word that is not the article (مِنَ اتِّبَاعِ -> مِنِ اتِّبَاعِ; fatha only before ال).
  2. Written-out formulae left bare (صلى الله عليه وسلم، رضي الله عنه، رحمه الله، عليه السلام، عز وجل) -> vowelled,
     with the book's own spelling of the Name (اللهُ or اللَّهُ).
  3. Bare lam of the article before a hamza-less alif: الاجْتِهَادِ -> الِاجْتِهَادِ (wasl: اCْCِ / اCِّ),
     الالْحَادَ -> الْالْحَادَ (print dropped the hamza of إِفْعَال: اCْCَا / اCَا); الْاجْتِهَادِ -> الِاجْتِهَادِ. Other shapes are left alone.
Only marks change. Usage: lint_fix.py [--dry] [slug ...]   (no slug = every book)"""
import re, sys, glob, collections
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
A = r"ء-يً-ْٰ"          # Arabic letters + marks
NB = rf"(?<![{A}])"                               # word start
NE = rf"(?![{A}])"                                # word end

MIN = re.compile(NB + r"مِنَ (?=ا(?!ل)[ء-ي]|الْتِ)")     # wasl word not starting with the article (+ الْتِزَام، الْتِقَاء)


ART = re.compile(NB + r"((?:[وف]َ)?(?:[بك][َِ]|لِ)?(?:ال|لِل))(ْ?)(?=ا)")
WASL = re.compile(r"ا[ء-ي](?:ْ[ء-ي]ِ|ِّ|ّ)")
QAT = re.compile(r"ا[ء-ي](?:ْ[ء-ي])?َا")


def bare_lam(s):
    n = 0
    def r(m):
        nonlocal n
        rest = s[m.end():m.end() + 6]
        if WASL.match(rest):
            n += 1; return m.group(1) + "ِ"
        if QAT.match(rest) and not m.group(2):
            n += 1; return m.group(1) + "ْ"
        return m.group(0)
    return ART.sub(r, s), n


def formulae(name):                               # name = "اللَّه" or "الله" stem without the case vowel
    g = lambda v: name + v
    return [
        (r"صلى الله عليه وعلى آله وسلم", f"صَلَّى {g('ُ')} عَلَيْهِ وَعَلَى آلِهِ وَسَلَّمَ"),
        (r"صلى الله عليه وآله وسلم", f"صَلَّى {g('ُ')} عَلَيْهِ وَآلِهِ وَسَلَّمَ"),
        (r"صلى الله عليه و ?سلم", None),          # handled below (keeps an odd space)
        (r"صلى الله عليه", f"صَلَّى {g('ُ')} عَلَيْهِ"),
        (r"رضي الله عنهما", f"رَضِيَ {g('ُ')} عَنْهُمَا"),
        (r"رضي الله عنهم", f"رَضِيَ {g('ُ')} عَنْهُمْ"),
        (r"رضي الله عنها", f"رَضِيَ {g('ُ')} عَنْهَا"),
        (r"رضي الله عنه", f"رَضِيَ {g('ُ')} عَنْهُ"),
        (r"رضي الله", f"رَضِيَ {g('ُ')}"),
        (r"رحمهم الله", f"رَحِمَهُمُ {g('ُ')}"),
        (r"رحمه الله", f"رَحِمَهُ {g('ُ')}"),
        (r"عليهم السلام", "عَلَيْهِمُ السَّلَامُ"),
        (r"عليه السلام", "عَلَيْهِ السَّلَامُ"),
        (r"عز وجل", "عَزَّ وَجَلَّ"),
        (r"وسلم", "وَسَلَّمَ"),                    # tail split off by punctuation: «عليه-وسلم»
    ]


def fix_text(t, name):
    n = collections.Counter()
    parts = re.split(r"(﴿[^﴾]*﴾)", t)
    for i in range(0, len(parts), 2):
        s = parts[i]
        s, k = MIN.subn("مِنِ ", s); n["مِنِ"] += k
        s, k = bare_lam(s); n["ال"] += k
        for pat, rep in formulae(name):
            rx = re.compile(NB + pat + NE)
            if rep is None:
                def r(m):
                    sp = " " if "و سلم" in m.group() else ""
                    return f"صَلَّى {name}ُ عَلَيْهِ وَ{sp}سَلَّمَ"
                s, k = rx.subn(r, s)
            elif pat == "وسلم":                # only right after a vowelled «عَلَيْهِ» and punctuation
                s, k = re.subn(rf"(عَلَيْهِ[^{A}\s]?\s?[-–ـ]?\s?)وسلم{NE}", rf"\1{rep}", s)
            else:
                s, k = rx.subn(rep, s)
            n["formula"] += k
        parts[i] = s
    return "".join(parts), n


def book_name(d):
    t = " ".join(p.read_text() for p in list(d.glob("pages/*.txt"))[:40] + list(d.glob("out/*.txt"))[:40])
    fs, sf = "الل\u064e\u0651ه", "الل\u0651\u064eه"     # fatha+shadda or shadda+fatha (Shamela's order)
    n_fs = t.count(fs + "ِ") + t.count(fs + "ُ")
    n_sf = t.count(sf + "ِ") + t.count(sf + "ُ")
    if n_fs + n_sf > t.count("اللهِ") + t.count("اللهُ"):
        return sf if n_sf > n_fs else fs                  # keep the book's own mark order
    return "الله"


def main():
    args = [a for a in sys.argv[1:] if a != "--dry"]
    dry = "--dry" in sys.argv
    books = [ROOT / "books" / s for s in args] if args else sorted(p for p in (ROOT / "books").iterdir() if p.is_dir())
    total = collections.Counter()
    for d in books:
        name = book_name(d)
        bn = collections.Counter()
        for f in sorted(d.glob("out/*.txt")) + sorted(d.glob("pages/*.txt")):
            t = f.read_text()
            t2, n = fix_text(t, name)
            if t2 != t:
                bn += n
                if not dry:
                    f.write_text(t2)
        if bn:
            print(f"{d.name}: {dict(bn)}")
            total += bn
    print("total", dict(total))


if __name__ == "__main__":
    main()
