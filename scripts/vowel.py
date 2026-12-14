#!/usr/bin/env python3
"""Standalone contributor runner for vowelling book chunks via Antigravity (`agy`) or Claude Code (`claude`).

Usage:
    python3 scripts/vowel.py [slug] [options]
"""

import argparse
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

LIMIT_RE = re.compile(
    r"RESOURCE_EXHAUSTED|hit your limit|rate[\s_-]*limit|usage[\s_-]*limit|"
    r"quota|resets|overloaded|capacity|\b429\b|\b529\b",
    re.IGNORECASE,
)

LIMIT_MSG = (
    "Rate/usage limit hit — progress is saved in books/{slug}/out/. "
    "Re-run the same command after reset to continue."
)


def discover_books():
    """Return sorted list of book slugs that have a chunks/ directory."""
    books_dir = ROOT / "books"
    if not books_dir.is_dir():
        return []
    return sorted(
        d.name
        for d in books_dir.iterdir()
        if d.is_dir() and (d / "chunks").is_dir()
    )


def book_progress(slug):
    """Return (done_count, total_count, chunk_stems) for a book."""
    book_dir = ROOT / "books" / slug
    chunks = sorted(p.stem for p in (book_dir / "chunks").glob("*.txt"))
    out_dir = book_dir / "out"
    done = sum(1 for c in chunks if (out_dir / f"{c}.txt").exists())
    return done, len(chunks), chunks


def resolve_slug(slug_arg):
    """Resolve book slug, auto-selecting if exactly one book exists."""
    available = discover_books()
    if slug_arg:
        if not (ROOT / "books" / slug_arg / "chunks").is_dir():
            print(f"Error: book '{slug_arg}' not found (expected books/{slug_arg}/chunks/).", file=sys.stderr)
            if available:
                print("Available books:", file=sys.stderr)
                for s in available:
                    done, total, _ = book_progress(s)
                    print(f"  {s} ({done}/{total} chunks)", file=sys.stderr)
            sys.exit(1)
        return slug_arg

    if len(available) == 1:
        print(f"Auto-selected book: {available[0]}")
        return available[0]

    if not available:
        print("No books found in books/<slug>/chunks/.", file=sys.stderr)
        sys.exit(0)

    print("Multiple books available; please pass a <slug>:")
    for s in available:
        done, total, _ = book_progress(s)
        print(f"  {s} ({done}/{total} chunks)")
    sys.exit(0)


def filter_chunks(all_stems, spec):
    """Filter chunk stems by a spec like '000-020', '005', or '000,001,002'."""
    if not spec:
        return list(all_stems)

    selected = set()
    for part in spec.split(","):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            start_s, end_s = [x.strip() for x in token.split("-", 1)]
            if start_s.isdigit() and end_s.isdigit():
                lo, hi = int(start_s), int(end_s)
                if lo > hi:
                    lo, hi = hi, lo
                for s in all_stems:
                    if s.isdigit() and lo <= int(s) <= hi:
                        selected.add(s)
                    elif not s.isdigit() and start_s <= s <= end_s:
                        selected.add(s)
            else:
                for s in all_stems:
                    if start_s <= s <= end_s:
                        selected.add(s)
        else:
            if token in all_stems:
                selected.add(token)
            elif token.isdigit():
                val = int(token)
                for s in all_stems:
                    if s.isdigit() and int(s) == val:
                        selected.add(s)

    return [s for s in all_stems if s in selected]


def detect_cli_bin(backend, override):
    """Find the CLI executable for the chosen backend ('agy' or 'claude')."""
    if override:
        found = shutil.which(override)
        if found:
            return found
        p = Path(override).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
        return None

    found = shutil.which(backend)
    if found:
        return found
    candidate = Path.home() / ".local" / "bin" / backend
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return None


def resolve_model_and_effort(backend, model_arg, effort_arg):
    """Return (model, effort_or_none) according to backend defaults."""
    if backend == "agy":
        model = model_arg or "gemini-4-neon-high"
        return model, effort_arg
    model = model_arg or "opus"
    effort = effort_arg or "high"
    return model, effort


def build_cli_cmd(backend, cli_bin, prompt, model, effort):
    """Build the subprocess command for agy or claude."""
    if backend == "agy":
        cmd = [
            cli_bin,
            "-p", prompt,
            "--model", model,
            "--dangerously-skip-permissions",
            "--disable-slash-commands",
            "--output-format", "json",
        ]
        if effort is not None:
            cmd.extend(["--effort", effort])
        return cmd

    return [
        cli_bin,
        "-p", prompt,
        "--model", model,
        "--effort", effort,
        "--permission-mode", "bypassPermissions",
        "--output-format", "json",
        "--strict-mcp-config",
        "--tools", "Read,Write,Edit,Bash",
    ]


def load_title(slug):
    """Read book title from books/<slug>/meta.txt first line (fallback to chunks/000.txt or slug)."""
    meta = ROOT / "books" / slug / "meta.txt"
    if meta.is_file():
        lines = meta.read_text(encoding="utf-8").splitlines()
        if lines and lines[0].strip():
            return lines[0].strip()
    chunks_dir = ROOT / "books" / slug / "chunks"
    first_chunk = min(chunks_dir.glob("*.txt"), default=None)
    if first_chunk:
        lines = first_chunk.read_text(encoding="utf-8").splitlines()
        if lines and lines[0].strip():
            return lines[0].strip()
    return slug


def build_prompt(brief_text, slug, title, batch):
    """Format the exact contributor prompt matching local_worker.py."""
    chunks_dir = ROOT / "books" / slug / "chunks"
    blocks = []
    for c in batch:
        chunk_text = (chunks_dir / f"{c}.txt").read_text(encoding="utf-8").rstrip("\n")
        blocks.append(f'<chunk name="{c}">\n{chunk_text}\n</chunk>')
    texts = "\n\n".join(blocks)
    names = ", ".join(batch)
    return (
        "This is docs/harakat-brief.md, complete:\n"
        "<brief>\n"
        f"{brief_text.strip()}\n"
        "</brief>\n\n"
        f"Book: books/{slug} («{title}»). You are run by a driver script: do not run git. "
        f"Vowel these chunks, in order: {names}. Their input texts are below, complete: "
        "no need to Read chunks/<name>.txt. Proofread from your own Write; no need to Read the output back.\n\n"
        f"{texts}\n"
    )


def parse_cli_json(stdout, stderr="", returncode=0):
    """Parse JSON from agy or claude stdout, handling trailing JSON objects cleanly."""
    dec = json.JSONDecoder()
    parsed = None
    try:
        obj = json.loads(stdout)
        if isinstance(obj, dict):
            parsed = obj
    except Exception:
        pos = 0
        while (idx := stdout.find("{", pos)) != -1:
            try:
                obj, end = dec.raw_decode(stdout, idx)
                if isinstance(obj, dict) and (
                    "status" in obj or "result" in obj or "response" in obj or "is_error" in obj
                ):
                    parsed = obj
                pos = end
            except Exception:
                pos = idx + 1

    if isinstance(parsed, dict):
        if "status" in parsed or "response" in parsed:
            res = parsed.get("response") or parsed.get("error") or ""
            if not isinstance(res, str):
                res = json.dumps(res, ensure_ascii=False)
            is_err = (
                (parsed.get("status") != "SUCCESS" if "status" in parsed else returncode != 0)
                or bool(parsed.get("is_error"))
            )
            return res, is_err

        res = parsed.get("result") or parsed.get("error") or ""
        if not isinstance(res, str):
            res = json.dumps(res, ensure_ascii=False)
        return res, bool(parsed.get("is_error")) or (returncode != 0)

    fallback = (stdout or stderr or "")[-1000:]
    return fallback, True


def run_turath_check(slug, names):
    """Run scripts/turath.py check on given chunk names in batches to avoid arg limits."""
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
    """Return True if turath.py output contains a BAD status line."""
    return any("BAD" in line.split() for line in stdout.splitlines())


def cmd_check(slug, selected_chunks, total_chunks):
    """Verify all existing out/*.txt files with turath.py check."""
    out_dir = ROOT / "books" / slug / "out"
    existing = [c for c in selected_chunks if (out_dir / f"{c}.txt").exists()]
    done = len(existing)
    if not existing:
        print(f"{slug}: {done}/{total_chunks} chunks in out/ (0 checked, 0 BAD)")
        return 0

    rc, stdout, stderr = run_turath_check(slug, existing)
    if stdout:
        print(stdout)
    if stderr:
        print(stderr, file=sys.stderr)

    bad = rc != 0 or has_bad_line(stdout)
    status = "BAD found" if bad else "all OK"
    print(f"{slug}: {done}/{total_chunks} chunks in out/ ({len(existing)} checked, {status})")
    return 1 if bad else 0


def git_commit_batch(slug, verified, git_lock):
    """Commit ONLY verified books/<slug>/out/<c>.txt files (never git push)."""
    paths = [f"books/{slug}/out/{c}.txt" for c in verified]
    msg = f"{slug}: harakat on chunks {' '.join(verified)}"
    with git_lock:
        add_proc = subprocess.run(
            ["git", "add", "--", *paths],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        if add_proc.returncode != 0:
            print(f"[git] add failed: {add_proc.stderr.strip()}", file=sys.stderr)
            return
        diff_proc = subprocess.run(
            ["git", "diff", "--cached", "--quiet", "--", *paths],
            cwd=ROOT,
        )
        if diff_proc.returncode == 0:
            return
        commit_proc = subprocess.run(
            ["git", "commit", "--only", "-m", msg, "--", *paths],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        if commit_proc.returncode == 0:
            print(f"[git] committed: {msg}")
        else:
            print(f"[git] commit failed: {commit_proc.stderr.strip() or commit_proc.stdout.strip()}", file=sys.stderr)


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="Vowel plain book chunks into books/<slug>/out/ using agy or claude."
    )
    p.add_argument("slug", nargs="?", help="Book slug under books/ (auto-selected if only one exists)")
    p.add_argument(
        "--backend",
        choices=["agy", "claude"],
        default="agy",
        help="CLI backend to run (default: agy)",
    )
    p.add_argument(
        "--model",
        default=None,
        help="Model name (default: gemini-4-neon-high for agy, opus for claude)",
    )
    p.add_argument(
        "--effort",
        default=None,
        help="Reasoning effort (default: omitted for agy unless specified, high for claude)",
    )
    p.add_argument("--batch", type=int, default=3, help="Chunks per CLI call (default: 3)")
    p.add_argument("--workers", type=int, default=1, help="Parallel worker threads (default: 1)")
    p.add_argument(
        "--chunks",
        default=None,
        help="Subset of chunks, e.g. '000-020', '005', or '000,001,002'",
    )
    p.add_argument("--limit", type=int, default=None, help="Max chunks to process in this run")
    p.add_argument(
        "--retries",
        type=int,
        default=2,
        help="Max failed attempts per chunk before skipping (default: 2)",
    )
    p.add_argument("--timeout", type=int, default=3600, help="Seconds per CLI call (default: 3600)")
    p.add_argument(
        "--commit",
        action="store_true",
        help="After each verified batch, commit only verified out/<c>.txt files (never pushes)",
    )
    p.add_argument(
        "--check",
        action="store_true",
        help="Verify existing out/*.txt files with turath.py check without running the model",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Print progress and next batch without calling the model",
    )
    p.add_argument(
        "--bin",
        "--cli-bin",
        "--claude-bin",
        dest="cli_bin",
        default=None,
        help="Optional path to agy or claude executable",
    )
    args = p.parse_args(argv)
    if args.batch < 1:
        p.error("--batch must be >= 1")
    if args.workers < 1:
        p.error("--workers must be >= 1")
    if args.retries < 0:
        p.error("--retries must be >= 0")
    if args.timeout < 1:
        p.error("--timeout must be >= 1")
    if args.limit is not None and args.limit < 0:
        p.error("--limit must be >= 0")
    return args


def main(argv=None):
    args = parse_args(argv)
    slug = resolve_slug(args.slug)
    done_all, total_all, all_chunks = book_progress(slug)
    selected_chunks = filter_chunks(all_chunks, args.chunks)

    if args.chunks and not selected_chunks:
        print(f"Error: --chunks '{args.chunks}' matched no chunks in books/{slug}/chunks/.", file=sys.stderr)
        return 1

    if args.check:
        return cmd_check(slug, selected_chunks, total_all)

    out_dir = ROOT / "books" / slug / "out"
    remaining = [c for c in selected_chunks if not (out_dir / f"{c}.txt").exists()]
    if args.limit is not None:
        todo = remaining[: args.limit]
    else:
        todo = remaining

    model, effort = resolve_model_and_effort(args.backend, args.model, args.effort)

    if args.dry_run:
        next_batch = todo[: args.batch]
        print(f"Book: {slug} ({done_all}/{total_all} chunks done)")
        print(f"Backend: {args.backend} | Model: {model}" + (f" | Effort: {effort}" if effort else ""))
        print(f"Remaining (in selection): {len(remaining)}" + (f" | Limit: {args.limit}" if args.limit is not None else ""))
        if next_batch:
            print(f"Next batch ({len(next_batch)}): {', '.join(next_batch)}")
        else:
            print("Next batch: none (all selected chunks are already in out/)")
        return 0

    if not todo:
        print(f"{slug}: nothing to do ({done_all}/{total_all} chunks in out/).")
        return 0

    brief_path = ROOT / "docs" / "harakat-brief.md"
    if not brief_path.is_file():
        print(f"Error: missing {brief_path} (required for prompting).", file=sys.stderr)
        return 1
    brief_text = brief_path.read_text(encoding="utf-8")

    cli_bin = detect_cli_bin(args.backend, args.cli_bin)
    if not cli_bin:
        hint = "agy" if args.backend == "agy" else "claude"
        print(
            f"Error: could not find '{hint}' executable (checked PATH and ~/.local/bin/{hint}). "
            "Install it or pass --bin /path/to/binary.",
            file=sys.stderr,
        )
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    title = load_title(slug)

    queue = deque(todo)
    attempts = {}
    failed_chunks = []
    verified_total = []
    in_flight = 0
    cond = threading.Condition()
    print_lock = threading.Lock()
    git_lock = threading.Lock()
    stop_event = threading.Event()
    limit_announced = False

    def log(msg, err=False):
        with print_lock:
            print(msg, file=sys.stderr if err else sys.stdout, flush=True)

    def pop_batch():
        nonlocal in_flight
        with cond:
            while not stop_event.is_set() and not queue and in_flight > 0:
                cond.wait(timeout=0.5)
            if stop_event.is_set() or not queue:
                return None
            batch = []
            while queue and len(batch) < args.batch:
                batch.append(queue.popleft())
            in_flight += len(batch)
            return batch

    def finish_batch(batch, retry_list):
        nonlocal in_flight
        with cond:
            in_flight -= len(batch)
            for c in retry_list:
                if not stop_event.is_set():
                    queue.append(c)
            cond.notify_all()

    def worker(worker_id):
        nonlocal limit_announced
        while not stop_event.is_set():
            batch = pop_batch()
            if not batch:
                return

            retry_list = []
            try:
                log(f"[w{worker_id}] Running {args.backend} ({model}) on {slug}: {', '.join(batch)}")
                prompt = build_prompt(brief_text, slug, title, batch)
                cmd = build_cli_cmd(args.backend, cli_bin, prompt, model, effort)

                timed_out = False
                res = ""
                stderr = ""
                returncode = 0
                is_error = False

                try:
                    proc = subprocess.run(
                        cmd,
                        cwd=ROOT,
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=args.timeout,
                    )
                    returncode = proc.returncode
                    stderr = proc.stderr or ""
                    res, is_error = parse_cli_json(proc.stdout or "", stderr, returncode)
                except subprocess.TimeoutExpired:
                    timed_out = True
                    is_error = True
                    res = f"timed out after {args.timeout}s"
                    log(f"[w{worker_id}] Timeout on {', '.join(batch)} after {args.timeout}s", err=True)

                combined_diag = f"{res}\n{stderr}"
                limit_hit = (not timed_out) and bool(LIMIT_RE.search(combined_diag)) and (
                    is_error or returncode != 0 or any(not (out_dir / f"{c}.txt").exists() for c in batch)
                )

                verified_batch = []
                for c in batch:
                    out_file = out_dir / f"{c}.txt"
                    if out_file.exists():
                        chk_rc, chk_out, chk_err = run_turath_check(slug, [c])
                        if chk_rc == 0 and not has_bad_line(chk_out):
                            log(f"[OK] {slug}/{c}")
                            verified_batch.append(c)
                            with cond:
                                verified_total.append(c)
                            continue
                        detail = (chk_out or chk_err or f"turath.py check exited {chk_rc}").strip()
                        log(f"[BAD] {slug}/{c}: {detail}", err=True)
                        out_file.unlink(missing_ok=True)
                    else:
                        if not limit_hit:
                            log(f"[MISS] {slug}/{c}: output file not written", err=True)

                    if limit_hit:
                        continue

                    attempts[c] = attempts.get(c, 0) + 1
                    if attempts[c] < args.retries:
                        retry_list.append(c)
                    else:
                        log(f"[FAIL] {slug}/{c} (max failed attempts {args.retries} reached)", err=True)
                        with cond:
                            failed_chunks.append(c)

                if verified_batch and args.commit:
                    git_commit_batch(slug, verified_batch, git_lock)

                if limit_hit:
                    with cond:
                        if not limit_announced:
                            limit_announced = True
                            log(LIMIT_MSG.format(slug=slug), err=True)
                        stop_event.set()
                        cond.notify_all()
                elif is_error and not verified_batch and not timed_out:
                    snippet = res.strip().splitlines()[-1][:200] if res.strip() else stderr.strip()[:200]
                    if snippet:
                        log(f"[w{worker_id}] CLI note: {snippet}", err=True)
                    time.sleep(2)
            finally:
                finish_batch(batch, retry_list)

    executor = concurrent.futures.ThreadPoolExecutor(max_workers=args.workers)
    interrupted = False
    try:
        futures = [executor.submit(worker, i + 1) for i in range(args.workers)]
        while any(not f.done() for f in futures):
            time.sleep(0.25)
        for f in futures:
            f.result()
    except KeyboardInterrupt:
        interrupted = True
        stop_event.set()
        with cond:
            cond.notify_all()
        executor.shutdown(wait=False, cancel_futures=True)
        print(
            f"\nInterrupted — progress is saved in books/{slug}/out/. "
            "Re-run the same command to continue.",
            file=sys.stderr,
        )
        return 130
    finally:
        if not interrupted:
            executor.shutdown(wait=True)

    done_now, total_now, _ = book_progress(slug)
    print(
        f"Summary for {slug}: +{len(verified_total)} verified this run, "
        f"{len(failed_chunks)} failed, {done_now}/{total_now} total in out/."
    )
    if limit_announced:
        return 2
    return 1 if failed_chunks else 0


if __name__ == "__main__":
    sys.exit(main())
