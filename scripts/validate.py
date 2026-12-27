"""Pre-deploy check: data schema, source dates, safety scan, links, HTML lint.

    python scripts/validate.py          exit code 0 = safe to commit
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

import contentlib as lib

SKIP_DIRS = {"workspace", "templates", ".git", "n8n", "tests", "scripts"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
PLACEHOLDERS = ["Título del artículo", "Fecha · ", "Resumen corto", "Idea / Hilo en X",
                "duplica una tarjeta", "· Categoría", 'href="#">', 'href="https://x.com/"']
TYPES = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool, "null": type(None)}


def check_schema(value, schema, where="posts.json"):
    """The subset of JSON Schema that data/posts.schema.json uses."""
    expected = schema.get("type")
    if expected:
        names = expected if isinstance(expected, list) else [expected]
        if not any(type(value) is TYPES[n] for n in names):
            return [f"{where}: expected {' or '.join(names)}"]
    errors = []
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{where}: {value!r} is not one of {schema['enum']}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            errors.append(f"{where}: must not be empty")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{where}: {value!r} has the wrong format")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        errors += [f"{where}: missing '{k}'" for k in schema.get("required", []) if k not in value]
        for key, item in value.items():
            if key in props:
                errors += check_schema(item, props[key], f"{where}.{key}")
            elif schema.get("additionalProperties") is False:
                errors.append(f"{where}: unknown field '{key}'")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            errors += check_schema(item, schema["items"], f"{where}[{i}]")
    return errors


def exists_exact(root, relative):
    """Case-sensitive existence check, so Windows does not hide broken links."""
    current = root
    for part in Path(relative).parts:
        if part == "..":
            current = current.parent
            continue
        if not current.is_dir() or part not in {p.name for p in current.iterdir()}:
            return False
        current = current / part
    return current.is_file()


def check_data(root):
    try:
        data = lib.load_posts(root)
    except (OSError, ValueError) as exc:
        return [f"data/posts.json: {exc}"]
    schema = json.loads((lib.REPO / "data" / "posts.schema.json").read_text(encoding="utf-8"))
    errors = check_schema(data, schema)
    if errors:
        return errors

    seen = set()
    for post in data["posts"]:
        pid = post["id"]
        if pid in seen:
            errors.append(f"{pid}: duplicate id")
        seen.add(pid)
        if post["date"] is not None:
            errors += lib.check_date(post["date"], pid)
        elif post["assisted"]:
            errors.append(f"{pid}: assisted entries need a date")
        for i, source in enumerate(post["sources"], 1):
            errors += lib.check_date(source["date"], f"{pid} source {i}")
        if post["verification"] == "verified" and not post["sources"]:
            errors.append(f"{pid}: 'verified' without any source")
        if post["assisted"]:
            if post["verification"] == "unverified":
                errors.append(f"{pid}: unverified entries must not be published")
            if post["category"] != "log" and not post["sources"]:
                errors.append(f"{pid}: {post['category']} needs a source")
            if not post.get("approved_at"):
                errors.append(f"{pid}: assisted entry was never approved")
        for field in ("url", "download"):
            target = post.get(field, "")
            if target and not target.startswith("https://") and not exists_exact(root, target):
                errors.append(f"{pid}: {field} points to a missing file: {target}")
        blockers, _ = lib.scan(f"{post['title']}\n{post['summary']}")
        errors += [f"{pid}: {b}" for b in blockers]
        page = root / post["url"]
        if post["assisted"] and post["url"].startswith("notas/") and page.is_file():
            if lib.content_hash(page.read_text(encoding="utf-8")) != post.get("content_hash"):
                errors.append(f"{pid}: page changed after approval ({post['url']})")
    return errors


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.errors, self.links, self.ids, self.tags = [], [], [], set(), set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.add(tag)
        if tag == "meta" and attrs.get("name") == "viewport":
            self.tags.add("viewport")
        if tag == "html" and attrs.get("lang"):
            self.tags.add("lang")
        if attrs.get("id"):
            if attrs["id"] in self.ids:
                self.errors.append(f"duplicate id '{attrs['id']}'")
            self.ids.add(attrs["id"])
        self.links += [attrs[k] for k in ("href", "src") if attrs.get(k) is not None]
        if tag not in VOID:
            self.stack.append((tag, self.getpos()[0]))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.stack.pop()

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if self.stack and self.stack[-1][0] == tag:
            self.stack.pop()
        else:
            self.errors.append(f"line {self.getpos()[0]}: unexpected </{tag}>")


def check_html(root):
    errors = []
    pages = {}
    for path in sorted(root.rglob("*.html")):
        if SKIP_DIRS.intersection(path.relative_to(root).parts):
            continue
        text = path.read_text(encoding="utf-8-sig")
        page = Page()
        page.feed(text)
        pages[path] = (page, text)

    for path, (page, text) in pages.items():
        name = path.relative_to(root).as_posix()
        errors += [f"{name}: {e}" for e in page.errors]
        errors += [f"{name}: line {line}: <{tag}> is never closed" for tag, line in page.stack]
        errors += [f"{name}: missing {t}" for t in ("title", "lang", "viewport") if t not in page.tags]
        errors += [f"{name}: placeholder text {p!r}" for p in PLACEHOLDERS if p in text]
        for link in page.links:
            parts = urlsplit(link)
            if parts.scheme or parts.netloc:
                continue
            target = path
            if parts.path:
                relative = unquote(parts.path)
                base = root if relative.startswith("/") else path.parent
                relative = relative.lstrip("/") or "index.html"
                # "/logo.png" is served as Logo.png by the current host, but not everywhere.
                if not exists_exact(base, relative):
                    errors.append(f"{name}: broken link or wrong letter case: {link}")
                    continue
                target = (base / relative).resolve()
            if parts.fragment and target in pages and parts.fragment not in pages[target][0].ids:
                errors.append(f"{name}: missing anchor #{parts.fragment} in {link}")
    return errors


def check_private_files(root):
    git = shutil.which("git")
    if not git or not (root / ".git").exists():
        print("note: git not available here, skipped the tracked-private-files check")
        return []
    out = subprocess.run([git, "-C", str(root), "ls-files", "workspace", ".env"],
                         capture_output=True, text=True).stdout.split()
    return [f"private file is tracked by git: {f}" for f in out]


def validate(root):
    return check_data(root) + check_html(root) + check_private_files(root)


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=lib.REPO)
    errors = validate(parser.parse_args(argv).root.resolve())
    for error in errors:
        print("FAIL", error)
    print(f"{len(errors)} problem(s)" if errors else "OK: data, links, HTML and safety checks passed")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
