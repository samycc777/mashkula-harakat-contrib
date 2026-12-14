#!/usr/bin/env python3
"""Maintainer helper for packing untouched books into this kit and importing verified out/ back.

Subcommands:
    pack <slug> [--source ~/dev/media-harakat-books] [--force]
    verify <slug>
    import <slug> --target <path-to-media-harakat-books-worktree>
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLAIMS_DIR = Path.home() / ".cache" / "harakat" / "classics-claims"


def run_turath_check(slug, names):
    """Run scripts/turath.py check on the given chunk stems."""
    if not names:
        return 0, "", ""
    all_out = []
    all_err = []
    rc = 0
    step = 200
    for i in range(0, len(names), step):
        part = names[i : i + step]
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "turath.py"), "check", slug, *part],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.stdout:
            all_out.append(proc.stdout.rstrip("\n"))
        if proc.stderr:
            all_err.append(proc.stderr.rstrip("\n"))
        if proc.returncode != 0:
            rc = proc.returncode
    return rc, "\n".join(all_out), "\n".join(all_err)


def has_bad_line(stdout):
    """Return True if turath.py output reports any BAD chunk."""
    return any("BAD" in line.split() for line in stdout.splitlines())


def read_title(book_dir, slug):
    """Read book title from meta.txt first line (fallback to chunks/000.txt or slug)."""
    meta = book_dir / "meta.txt"
    if meta.is_file():
        lines = meta.read_text(encoding="utf-8").splitlines()
        if lines and lines[0].strip():
            return lines[0].strip()
    first = min((book_dir / "chunks").glob("*.txt"), default=None)
    if first:
        lines = first.read_text(encoding="utf-8").splitlines()
        if lines and lines[0].strip():
            return lines[0].strip()
    return slug


def cmd_pack(args):
    """Pack an untouched book (meta.txt and chunks/) from source into ROOT/books/<slug>/."""
    slug = args.slug
    source = Path(args.source).expanduser().resolve()
    src_book = source / "books" / slug
    src_chunks = src_book / "chunks"

    if not src_chunks.is_dir():
        print(f"Error: source chunks directory not found: {src_chunks}", file=sys.stderr)
        return 1

    chunk_files = sorted(src_chunks.glob("*.txt"))
    if not chunk_files:
        print(f"Error: no chunk .txt files found in {src_chunks}", file=sys.stderr)
        return 1

    warnings = []
    src_out = src_book / "out"
    if src_out.is_dir():
        existing_src_out = sorted(src_out.glob("*.txt"))
        if existing_src_out:
            warnings.append(
                f"source {src_out} already has {len(existing_src_out)} .txt file(s)"
            )

    if CLAIMS_DIR.is_dir():
        claims = sorted(CLAIMS_DIR.glob(f"{slug}--*"))
        if claims:
            warnings.append(
                f"active claim(s) found in {CLAIMS_DIR}: {', '.join(c.name for c in claims[:5])}"
            )

    dst_book = ROOT / "books" / slug
    dst_out = dst_book / "out"
    if dst_out.is_dir():
        existing_dst_out = sorted(dst_out.glob("*.txt"))
        if existing_dst_out:
            warnings.append(
                f"destination {dst_out} already has {len(existing_dst_out)} .txt file(s)"
            )

    if warnings and not args.force:
        for w in warnings:
            print(f"Warning: {w}", file=sys.stderr)
        print("Aborting pack (use --force to override).", file=sys.stderr)
        return 1

    dst_chunks = dst_book / "chunks"
    dst_chunks.mkdir(parents=True, exist_ok=True)
    for stale in dst_chunks.glob("*.txt"):
        stale.unlink()
    for f in chunk_files:
        shutil.copy2(f, dst_chunks / f.name)

    src_meta = src_book / "meta.txt"
    if src_meta.is_file():
        shutil.copy2(src_meta, dst_book / "meta.txt")

    dst_out.mkdir(parents=True, exist_ok=True)
    (dst_out / ".gitkeep").touch()

    title = read_title(dst_book, slug)
    print(f"Packed {slug}: {len(chunk_files)} chunks | title: {title}")
    return 0


def cmd_verify(args):
    """Verify all existing chunks in ROOT/books/<slug>/out/ via turath.py check."""
    slug = args.slug
    book_dir = ROOT / "books" / slug
    chunks_dir = book_dir / "chunks"
    out_dir = book_dir / "out"

    if not chunks_dir.is_dir():
        print(f"Error: {chunks_dir} not found.", file=sys.stderr)
        return 1

    all_chunks = sorted(p.stem for p in chunks_dir.glob("*.txt"))
    total = len(all_chunks)
    existing = [c for c in all_chunks if (out_dir / f"{c}.txt").exists()]
    done = len(existing)

    if not existing:
        print(f"{slug}: {done}/{total} chunks in out/ (not complete — 0 checked, 0 BAD)")
        return 0

    rc, stdout, stderr = run_turath_check(slug, existing)
    if stdout:
        print(stdout)
    if stderr:
        print(stderr, file=sys.stderr)

    bad = rc != 0 or has_bad_line(stdout)
    if bad:
        print(f"{slug}: {done}/{total} chunks in out/ — FAILED (BAD chunk(s) found)")
        return 1

    if done == total:
        print(f"{slug}: {done}/{total} chunks — complete and 100% OK")
    else:
        print(f"{slug}: {done}/{total} chunks in out/ — partial, all existing 100% OK ({total - done} remaining)")
    return 0


def cmd_import(args):
    """Verify all ROOT/books/<slug>/out/*.txt and copy them into --target."""
    slug = args.slug
    if not args.target:
        print("Error: --target is required.", file=sys.stderr)
        return 1

    target_root = Path(args.target).expanduser().resolve()
    target_book = target_root / "books" / slug
    if not target_root.is_dir() or not target_book.is_dir():
        print(
            f"Error: target book directory does not exist: {target_book}",
            file=sys.stderr,
        )
        return 1

    src_book = ROOT / "books" / slug
    src_chunks = src_book / "chunks"
    src_out = src_book / "out"
    if not src_chunks.is_dir() or not src_out.is_dir():
        print(f"Error: missing chunks/ or out/ in {src_book}", file=sys.stderr)
        return 1

    out_files = sorted(p for p in src_out.glob("*.txt"))
    if not out_files:
        print(f"Error: no .txt files found in {src_out} to import.", file=sys.stderr)
        return 1

    stems = [p.stem for p in out_files]
    rc, stdout, stderr = run_turath_check(slug, stems)
    if stdout:
        print(stdout)
    if stderr:
        print(stderr, file=sys.stderr)

    if rc != 0 or has_bad_line(stdout):
        print(
            f"Error: verification failed for {slug}; aborting import (no files copied).",
            file=sys.stderr,
        )
        return 1

    dst_out = target_book / "out"
    dst_out.mkdir(parents=True, exist_ok=True)
    copied = 0
    for f in out_files:
        if f.name == ".gitkeep":
            continue
        shutil.copy2(f, dst_out / f.name)
        copied += 1

    print(f"Imported {copied} verified chunk(s) for {slug} into {dst_out}")
    print("Next steps in target repo:")
    print(f"  python3 scripts/lint_fix.py {slug}")
    print(f"  python3 scripts/plain_book.py vowelled {slug}   # or partial_book.py")
    return 0


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="Maintainer helper for packing books and importing verified out/ chunks."
    )
    sub = p.add_subparsers(dest="command", required=True)

    p_pack = sub.add_parser("pack", help="Pack an untouched book into books/<slug>/")
    p_pack.add_argument("slug", help="Book slug")
    p_pack.add_argument(
        "--source",
        default="~/dev/media-harakat-books",
        help="Path to source media-harakat-books repo (default: ~/dev/media-harakat-books)",
    )
    p_pack.add_argument(
        "--force",
        action="store_true",
        help="Override safety checks if source/dest out/ or claims exist",
    )

    p_verify = sub.add_parser("verify", help="Verify all out/*.txt chunks for <slug>")
    p_verify.add_argument("slug", help="Book slug")

    p_import = sub.add_parser("import", help="Verify and copy out/*.txt into target worktree")
    p_import.add_argument("slug", help="Book slug")
    p_import.add_argument(
        "--target",
        required=True,
        help="Path to target media-harakat-books worktree",
    )

    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.command == "pack":
        return cmd_pack(args)
    if args.command == "verify":
        return cmd_verify(args)
    if args.command == "import":
        return cmd_import(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
