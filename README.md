# mauriciobezamat.com

Static site (no build step) plus a human-in-the-loop content pipeline. Python 3.10+ standard library only.

**Nothing is posted to X or deployed by any script.** You do both by hand, after approving.

> This repository is public. Private notes and drafts live in `workspace/`, which git ignores.
> Never move them elsewhere in the repo, and do not upload the folder to a host by drag-and-drop.

## Commands (PowerShell, from the repository root)

Preview the site (the home page loads `data/posts.json`, so opening the file directly will not work):

```powershell
python -m http.server 8000 --bind 127.0.0.1
```

Create today's note (`markets`, `crypto-defi`, `guides-data` or `log`), then fill in the file it prints:

```powershell
python scripts/content.py new markets
```

Build the drafts from the note:

```powershell
python scripts/content.py draft workspace/inbox/YYYY-MM-DD-markets.md
```

Re-check after editing the draft's `note.json` or `x_thread.md`:

```powershell
python scripts/content.py check DRAFT-ID
```

Approve (asks you to confirm sources and type the draft id):

```powershell
python scripts/content.py approve DRAFT-ID
```

List drafts waiting for review:

```powershell
python scripts/content.py list
```

Validate before every commit:

```powershell
python scripts/validate.py
```

Run the tests:

```powershell
python -m unittest discover -s tests
```

## Daily flow

1. `new` → write 3 takeaways, 1 lesson and your public sources with their dates.
2. `draft` → in `workspace/drafts/DRAFT-ID/` you get:
   - `review.md`: blockers, things to check by hand, checklist
   - `preview.html`: the site note (unstyled from there; the styles load once published)
   - `entry.json`: the data-layer entry
   - `x_thread.md`: posts separated by `---`
   - `video_brief.md`: metrics, sources, statistical traps, chart specs
3. Edit. If you change the title, date or takeaways in `note.json`, run `draft` again on that file with `--force` (this regenerates the other files).
4. `approve` → writes `notas/DRAFT-ID.html` and one entry in `data/posts.json`.
5. `validate.py`, review `git diff`, commit, push/merge. That is your deploy approval.
6. Once the page is live, paste `x_thread.approved.md` into X.

## Labels

| Label on the site | Meaning |
|---|---|
| Borrador asistido | Text assembled by the pipeline from your note |
| Fuente verificada | You answered that you opened every source and confirmed every claim |
| (none) | Written by you directly, or a personal log entry |

## What the checks do and do not do

`approve` and `validate.py` block common secrets, wallet addresses, emails and phone numbers, coordinates and street addresses, first-person balances, signal or rumor wording, missing or future source dates, broken links, unbalanced HTML, and edits to a note page after approval.

They are **pattern matching**. They cannot tell whether a claim is true, whether a city name reveals where you are, or whether a source says what you wrote. Read every draft.

## Data layer

`data/posts.json`, described by `data/posts.schema.json`.

- `category`: `markets`, `crypto-defi`, `guides-data`, `log`
- `kind`: `article`, `book`, `thread`, `note`, `guide`, `dataset`
- Hand-written article: add an HTML file in `articulos/` and an entry with `"assisted": false, "verification": "personal"`.
- Guide or dataset: put the file in `downloads/`, add an entry with `"download": "downloads/name.ext"` and point `url` at its description page. The home card links to `url` only.

## Optional: n8n

Import `n8n/daily-note-webhook.json`. It only saves a note into `workspace/inbox/`; it cannot draft, approve, post or deploy.

Before use: set a header-auth credential on the webhook, replace `C:/CHANGE-ME`, and make sure your n8n allows writing to that folder. Keep it on your own machine or network. **This workflow has not been tested in n8n.**

Body to send (same shape as `templates/note.json`): `date`, `category`, `title`, `sources`, `takeaways`, `lesson`. Then run `draft` on the saved file.

## 7-day rollout

- [ ] **Day 1 — Audit.** Preview the site and read every card. Resolve the open items below. Confirm in Netlify which branch deploys, and turn on deploy previews.
- [ ] **Day 2 — Setup.** Open a new terminal, run `validate.py` and the tests. Merge the `content-system` branch once the preview looks right.
- [ ] **Day 3 — First note.** Write one note after the 09:30–11:30 session and run `draft`. Do not approve. Note what felt slow.
- [ ] **Day 4 — Safety drill.** Put a fake balance and a future source date in a test draft and confirm both are blocked. Delete that draft folder.
- [ ] **Day 5 — Sources.** List 5–10 public sources you trust, with their licence and revision habits.
- [ ] **Day 6 — Video brief.** Fill one `video_brief.md` completely from one public dataset. Leave empty what you cannot source.
- [ ] **Day 7 — End-to-end dry run.** `new` → `draft` → edit → `approve` → `validate.py` → commit on a branch → check the Netlify preview → paste the thread into X **without posting**. Publish only if you would be comfortable with it staying public.

## Open items

- Article "Por qué abrí este blog" is dated "Septiembre 2026" on its page but 03/01/2026 on the home card.
- Chapter 1 has no publication date.
- The X thread link uses `@mauriciobezamat`, the profile link uses `@mauribezamat`. Confirm which is current.
