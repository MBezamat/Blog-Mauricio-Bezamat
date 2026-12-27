"""Daily note -> draft -> human approval.

    python scripts/content.py new markets     create today's note
    python scripts/content.py draft NOTE      build drafts (publishes nothing)
    python scripts/content.py check ID        re-check a draft after editing
    python scripts/content.py approve ID      interactive approval gate
    python scripts/content.py list            drafts waiting for review
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import contentlib as lib


def inbox(root):
    return root / "workspace" / "inbox"


def drafts(root):
    return root / "workspace" / "drafts"


def cmd_new(root, category):
    today = dt.date.today().isoformat()
    path = inbox(root) / f"{today}-{category}.md"
    if path.exists():
        raise lib.ContentError(f"{path} already exists")
    template = (lib.REPO / "templates" / "note.md").read_text(encoding="utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(template.replace("{{date}}", today).replace("{{category}}", category),
                    encoding="utf-8")
    print(f"Created {path}\nFill it in, then run: python scripts/content.py draft \"{path}\"")


def review_sheet(pid, blockers, warnings, errors):
    def block(title, items):
        return f"## {title}\n" + ("\n".join(f"- {i}" for i in items) or "- none") + "\n\n"

    return (f"# Review: {pid}\n\n"
            + block("Must fix before approval", errors + blockers)
            + block("Check by hand", warnings)
            + "## Your checklist\n"
            "- [ ] I opened every source and it supports each claim and figure\n"
            "- [ ] No balances, position sizes, credentials or wallet addresses\n"
            "- [ ] No private location (home, hotel, live whereabouts) and no third party's private data\n"
            "- [ ] Nothing reads as a signal or financial advice\n"
            "- [ ] I read the X thread aloud and it sounds like me\n\n"
            f"Approve with: `python scripts/content.py approve {pid}`\n")


def evaluate(folder):
    """Return (note, tweets, errors, blockers, warnings) from the draft files."""
    note = lib.parse_note(folder / "note.json")
    tweets = lib.read_thread((folder / "x_thread.md").read_text(encoding="utf-8-sig"))
    errors = lib.check_note(note) + lib.check_thread(tweets)
    blockers, warnings = lib.scan(lib.note_text(note) + "\n\n" + "\n\n".join(tweets))
    return note, tweets, errors, blockers, warnings


def cmd_draft(root, note_path, force=False):
    note = lib.parse_note(note_path)
    errors = lib.check_note(note)
    if errors:
        raise lib.ContentError("the note is incomplete:\n  - " + "\n  - ".join(errors))
    pid = lib.post_id(note)
    folder = drafts(root) / pid
    if folder.exists() and not force:
        raise lib.ContentError(f"draft {pid} already exists (--force overwrites your edits)")
    folder.mkdir(parents=True, exist_ok=True)

    tweets = lib.build_thread(note, pid)
    (folder / "note.json").write_text(json.dumps(note, ensure_ascii=False, indent=2) + "\n",
                                      encoding="utf-8")
    (folder / "x_thread.md").write_text(lib.format_thread(tweets), encoding="utf-8")
    (folder / "video_brief.md").write_text(lib.build_brief(note), encoding="utf-8")
    (folder / "preview.html").write_text(lib.build_page(note, "unverified"), encoding="utf-8")
    entry = lib.build_entry(note, pid, "unverified")
    (folder / "entry.json").write_text(json.dumps(entry, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8")
    return report(root, pid)


def report(root, pid):
    folder = drafts(root) / pid
    note, tweets, errors, blockers, warnings = evaluate(folder)
    (folder / "review.md").write_text(review_sheet(pid, blockers, warnings, errors), encoding="utf-8")
    print(f"Draft (NOT published): {folder}")
    for item in errors + blockers:
        print(f"  BLOCKED  {item}")
    for item in warnings:
        print(f"  CHECK    {item}")
    print("Edit note.json / x_thread.md, then: "
          f"python scripts/content.py check {pid}")
    return 1 if errors or blockers else 0


def cmd_approve(root, pid, ask=input, interactive=None):
    """The only code path that writes to the site. Requires a person at a terminal."""
    if interactive is None:
        interactive = sys.stdin.isatty()
    if not interactive:
        raise lib.ContentError("approval must be run by you in an interactive terminal")
    folder = drafts(root) / pid
    if not (folder / "note.json").is_file():
        raise lib.ContentError(f"no draft called {pid}")

    note, tweets, errors, blockers, warnings = evaluate(folder)
    if errors or blockers:
        raise lib.ContentError("cannot approve:\n  - " + "\n  - ".join(errors + blockers))
    if lib.post_id(note) != pid:
        raise lib.ContentError("title or date changed: run draft again on the edited note.json")
    link = lib.note_url(pid)
    if link not in tweets[-1]:
        raise lib.ContentError(f"the last post of x_thread.md must contain {link}")
    data = lib.load_posts(root)
    page = root / "notas" / f"{pid}.html"
    if any(p["id"] == pid for p in data["posts"]) or page.exists():
        raise lib.ContentError(f"{pid} is already published")

    print("\n===== SITE NOTE =====")
    print(note["title"], f"({note['date']}, {note['category']})")
    for takeaway in note["takeaways"]:
        print(" -", takeaway)
    print("Lesson:", note["lesson"])
    for source in note["sources"]:
        print("Source:", source["url"], source["date"])
    print("\n===== X THREAD =====\n" + lib.format_thread(tweets))
    for item in warnings:
        print("CHECK:", item)

    if note["sources"]:
        answer = ask("Did you open every source and confirm every claim? (yes/no): ")
        if answer.strip().lower() not in ("yes", "si", "sí"):
            raise lib.ContentError("not approved: unverified claims are never published")
        verification = "verified"
    else:
        verification = "personal"
    if ask(f"Type the draft id to approve ({pid}): ").strip() != pid:
        raise lib.ContentError("not approved: the id did not match")

    entry = lib.build_entry(note, pid, verification)
    entry["approved_at"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    html = lib.build_page(note, verification)
    entry["content_hash"] = lib.content_hash(html)

    page.parent.mkdir(exist_ok=True)
    page.write_text(html, encoding="utf-8")
    data["posts"].append(entry)
    lib.save_posts(root, data)
    final = folder / "x_thread.approved.md"
    final.write_text(lib.format_thread(tweets), encoding="utf-8")

    print(f"\nApproved. Written locally: notas/{pid}.html and data/posts.json")
    print("Nothing was deployed or posted. Next, by hand:")
    print("  1. python scripts/validate.py")
    print("  2. review `git diff`, commit, then merge/push to deploy")
    print(f"  3. once the page is live, copy the posts from {final} into X")


def cmd_list(root):
    published = {p["id"] for p in lib.load_posts(root)["posts"]}
    pending = [d.name for d in sorted(drafts(root).glob("*")) if d.is_dir() and d.name not in published]
    print("\n".join(pending) if pending else "No drafts waiting for review.")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=lib.REPO, help="site folder (for dry runs)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("new").add_argument("category", choices=lib.CATEGORIES)
    draft = sub.add_parser("draft")
    draft.add_argument("note", type=Path)
    draft.add_argument("--force", action="store_true")
    sub.add_parser("check").add_argument("id")
    sub.add_parser("approve").add_argument("id")
    sub.add_parser("list")
    args = parser.parse_args(argv)
    root = args.root.resolve()

    try:
        if args.command == "new":
            cmd_new(root, args.category)
        elif args.command == "draft":
            return cmd_draft(root, args.note, args.force)
        elif args.command == "check":
            if not (drafts(root) / args.id / "note.json").is_file():
                raise lib.ContentError(f"no draft called {args.id}")
            return report(root, args.id)
        elif args.command == "approve":
            cmd_approve(root, args.id)
        else:
            cmd_list(root)
    except (lib.ContentError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nERROR: not approved", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
