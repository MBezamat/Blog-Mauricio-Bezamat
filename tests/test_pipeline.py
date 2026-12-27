"""python -m unittest discover -s tests

Everything runs in a temporary copy of the site; the sample note is obviously fake.
"""
import contextlib
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import content  # noqa: E402
import contentlib as lib  # noqa: E402
import validate  # noqa: E402

NOTE = """---
date: 2026-01-05
category: markets
title: Prueba interna del flujo
sources:
  - https://example.com/report | 2026-01-05
---
<!-- comment with - a bullet is ignored -->
## Takeaways
- Primer apunte de prueba
- Segundo apunte de prueba
- Tercer apunte <script>alert(1)</script>

## Lesson
Revisar el plan antes de la apertura.
"""


class Pipeline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "site"
        shutil.copytree(REPO, self.root, ignore=shutil.ignore_patterns(".git", "workspace", "__pycache__"))
        self.note = self.root / "note.md"
        self.note.write_text(NOTE, encoding="utf-8")
        self.pid = "2026-01-05-prueba-interna-del-flujo"
        self.draft = self.root / "workspace" / "drafts" / self.pid
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def approve(self, *answers, interactive=True):
        replies = iter(answers)
        content.cmd_approve(self.root, self.pid, ask=lambda _: next(replies), interactive=interactive)

    def published(self):
        return [p["id"] for p in lib.load_posts(self.root)["posts"]]

    def test_current_site_is_valid(self):
        self.assertEqual(validate.validate(self.root), [])

    def test_draft_publishes_nothing(self):
        before = (self.root / "data" / "posts.json").read_bytes()
        self.assertEqual(content.cmd_draft(self.root, self.note), 0)
        for name in ("entry.json", "x_thread.md", "video_brief.md", "preview.html", "review.md"):
            self.assertTrue((self.draft / name).is_file(), name)
        self.assertEqual(before, (self.root / "data" / "posts.json").read_bytes())
        self.assertFalse((self.root / "notas").exists())

    def test_gate_needs_a_person_and_explicit_answers(self):
        content.cmd_draft(self.root, self.note)
        for answers, interactive in ((("yes", self.pid), False), (("no",), True), (("yes", "ok"), True)):
            with self.assertRaises(lib.ContentError):
                self.approve(*answers, interactive=interactive)
        self.assertNotIn(self.pid, self.published())

    def test_approved_note_is_escaped_linked_and_valid(self):
        content.cmd_draft(self.root, self.note)
        self.approve("yes", self.pid)
        page = self.root / "notas" / f"{self.pid}.html"
        self.assertNotIn("<script>alert", page.read_text(encoding="utf-8"))
        self.assertIn(self.pid, self.published())
        self.assertEqual(validate.validate(self.root), [])
        page.write_text(page.read_text(encoding="utf-8") + "<!-- edit -->", encoding="utf-8")
        self.assertTrue(any("changed after approval" in e for e in validate.validate(self.root)))

    def test_edited_thread_is_rechecked_at_approval(self):
        content.cmd_draft(self.root, self.note)
        thread = self.draft / "x_thread.md"
        thread.write_text("Tengo 2 BTC\n\n---\n\n" + thread.read_text(encoding="utf-8"), encoding="utf-8")
        with self.assertRaises(lib.ContentError):
            self.approve("yes", self.pid)

    def test_bad_dates_and_sources(self):
        note = lib.parse_markdown(NOTE)
        for bad in ("", "2026-02-30", "2999-01-01", "ayer"):
            note["sources"][0]["date"] = bad
            self.assertTrue(lib.check_note(note), bad)
        note["sources"] = []
        self.assertTrue(lib.check_note(note))

    def test_empty_template_is_rejected(self):
        template = (REPO / "templates" / "note.md").read_text(encoding="utf-8")
        note = lib.parse_markdown(template.replace("{{date}}", "2026-01-05").replace("{{category}}", "log"))
        self.assertEqual(note["takeaways"], [])
        self.assertEqual(note["sources"], [])
        self.assertTrue(lib.check_note(note))

    def test_safety_scan(self):
        for text in ("Mi saldo es $5,000", "Tengo 0.5 BTC", "password: hunter2", "0x" + "a" * 40,
                     "escríbeme a alguien@example.com", "vivo en Lima", "Calle Falsa 123",
                     "-12.04637, -77.04279", "hay un rumor de listado", "señal de compra"):
            self.assertTrue(lib.scan(text)[0], text)
        blockers, warnings = lib.scan("El reporte indica que el volumen subió 3%")
        self.assertEqual(blockers, [])
        self.assertTrue(warnings)

    def test_thread_fits_limit(self):
        note = lib.parse_markdown(NOTE)
        self.assertEqual(lib.check_thread(lib.build_thread(note, self.pid)), [])
        note["takeaways"] = ["x" * 300] * 3
        self.assertTrue(lib.check_thread(lib.build_thread(note, self.pid)))


if __name__ == "__main__":
    unittest.main()
