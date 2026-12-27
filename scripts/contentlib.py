"""Shared logic for the content pipeline. Standard library only.

Nothing here calls the network, X, git or a deploy service, and nothing
generates new facts: every published word comes from your note or a fixed template.
"""
import datetime as dt
import hashlib
import html
import json
import re
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SITE_URL = "https://mauriciobezamat.com"
CATEGORIES = {
    "markets": "Markets & Trading",
    "crypto-defi": "Crypto & DeFi",
    "guides-data": "Guides & Data",
    "log": "Log",
}
MARKET_SESSION = "09:30-11:30"
TWEET_LIMIT = 280


class ContentError(Exception):
    pass


# ---------- note parsing ----------

def parse_note(path):
    text = Path(path).read_text(encoding="utf-8-sig")
    if Path(path).suffix.lower() == ".json":
        try:
            note = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ContentError(f"invalid JSON: {exc}")
        if not isinstance(note, dict):
            raise ContentError("the JSON note must be an object")
        return note
    return parse_markdown(text)


def parse_markdown(text):
    """Front matter (date, category, title, session, sources) + two sections."""
    text = re.sub(r"<!--.*?-->", "", text.replace("\r\n", "\n"), flags=re.S)
    match = re.match(r"\s*---\n(.*?)\n---\n(.*)", text, flags=re.S)
    if not match:
        raise ContentError("the note must start with a --- front matter block")
    head, body = match.groups()

    note = {"sources": [], "takeaways": [], "lesson": ""}
    in_sources = False
    for line in head.split("\n"):
        if not line.strip():
            continue
        if in_sources and line.lstrip().startswith("- "):
            url, _, date = line.lstrip()[2:].partition("|")
            if url.strip() or date.strip():
                note["sources"].append({"url": url.strip(), "date": date.strip()})
            continue
        key, _, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        in_sources = key == "sources"
        if not in_sources:
            note[key] = value

    section, lesson = None, []
    for line in body.split("\n"):
        heading = re.match(r"##\s+(.*)", line)
        if heading:
            name = heading.group(1).strip().lower()
            section = ("takeaways" if name.startswith(("takeaway", "aprendizaje"))
                       else "lesson" if name.startswith(("lesson", "lecci", "error"))
                       else None)
        elif section == "takeaways" and line.lstrip().startswith(("- ", "* ")):
            if line.lstrip()[2:].strip():
                note["takeaways"].append(line.lstrip()[2:].strip())
        elif section == "lesson" and line.strip():
            lesson.append(line.strip())
    note["lesson"] = " ".join(lesson)
    return note


# ---------- dates and note rules ----------

def parse_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def check_date(value, label, today=None):
    today = today or dt.date.today()
    if not value:
        return [f"{label}: date is missing"]
    date = parse_date(value)
    if date is None:
        return [f"{label}: '{value}' is not a real YYYY-MM-DD date"]
    if date > today:
        return [f"{label}: {value} is in the future"]
    return []


def check_note(note):
    """Structural errors in a daily note."""
    errors = check_date(note.get("date"), "note")
    category = note.get("category")
    if category not in CATEGORIES:
        errors.append(f"category must be one of: {', '.join(CATEGORIES)}")
    if not str(note.get("title") or "").strip():
        errors.append("title is missing")

    takeaways = note.get("takeaways")
    if (not isinstance(takeaways, list) or len(takeaways) != 3
            or not all(isinstance(t, str) and t.strip() for t in takeaways)):
        errors.append("exactly 3 non-empty takeaways are required")
    if not isinstance(note.get("lesson"), str) or not note["lesson"].strip():
        errors.append("lesson / mistake is missing")

    sources = note.get("sources")
    if not isinstance(sources, list):
        return errors + ["sources must be a list"]
    if not sources and category in CATEGORIES and category != "log":
        errors.append(f"{category} notes need at least one public source")
    for i, source in enumerate(sources, 1):
        if not isinstance(source, dict):
            errors.append(f"source {i}: must have url and date")
            continue
        if not re.fullmatch(r"https?://[^\s/]+\.[^\s]+", str(source.get("url", ""))):
            errors.append(f"source {i}: broken or missing URL")
        errors += check_date(source.get("date"), f"source {i}")
    return errors


# ---------- safety scan ----------

_AMOUNT = (r"(?:(?:US\$|\$|€|£)\s?\d[\d.,]*[kKmM]?"
           r"|\b\d[\d.,]*\s?(?:[kKmM]\s)?(?:USD|USDT|USDC|EUR|BTC|ETH|SOL|d[oó]lares|dollars|euros|pesos)\b)")
_MINE = (r"\b(?:mi|mis|tengo|gan[eé]|perd[ií]|invert[ií]|compr[eé]|vend[ií]|my|i have|i've|i hold|"
         r"i made|i lost|i bought|i sold|saldo|balance|pnl)\b")

BLOCKERS = [
    ("secret: private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:0x)?[0-9a-fA-F]{64}\b"),
    ("secret: API key or token", r"\b(?:sk-[\w-]{16,}|ghp_\w{20,}|github_pat_\w{20,}|AKIA[0-9A-Z]{16}|xox[abp]-[\w-]{10,})"),
    ("secret: credential", r"(?i)\b(?:password|contrase[ñn]a|api[_ -]?key|secret|token|seed phrase|frase semilla)\s*[:=]\s*\S+"),
    ("secret: credential in URL", r"(?i)[?&](?:token|key|apikey|api_key|secret|password|sig|auth)=[^&\s]+"),
    ("wallet address", r"\b0x[0-9a-fA-F]{40}\b|\bbc1[0-9a-z]{25,}\b|\b[13][1-9A-HJ-NP-Za-km-z]{33}\b"),
    ("personal contact data", r"[\w.+-]+@[\w-]+\.[\w.]+|\+\d[\d\s().-]{8,}\d"),
    ("private location: coordinates", r"-?\d{1,3}\.\d{4,}\s*,\s*-?\d{1,3}\.\d{4,}"),
    ("private location: address", r"(?i)\b(?:mi direcci[oó]n|my address|vivo en|i live (?:in|at|on))\b|\b(?:calle|avenida|av\.|jir[oó]n|pasaje)\s+[\w.\s]{2,30}?\s#?\d{1,5}\b|\b\d{1,5}\s+\w+\s+(?:street|avenue|road)\b"),
    ("balance or position size", rf"(?i){_MINE}[^.\n]{{0,60}}?{_AMOUNT}|{_AMOUNT}[^.\n]{{0,30}}?\b(?:en mi|in my)\b"),
    ("signal or promise language", r"(?i)\b(?:se[ñn]al de (?:compra|venta)|compra ya|buy now|garantizad[oa]s?|guaranteed|precio objetivo|price target|100x|to the moon)\b"),
    ("unverified claim", r"(?i)\b(?:rumou?r(?:es|s)?|sin confirmar|no confirmado|unconfirmed|supuestamente|allegedly|dicen que)\b"),
    ("unfinished text", r"\bTODO\b|\bTBD\b|\?\?\?|\[(?:completar|fill)[^\]]*\]"),
]
WARNINGS = [
    ("figure: confirm it appears in a listed source", rf"(?i){_AMOUNT}|\d[\d.,]*\s?%"),
    ("possible location: confirm it is not private", r"(?i)\b(?:estoy en|estuve en|mi casa|my house|my home|hotel|aeropuerto|airport)\b"),
    ("certainty wording: confirm the source says so", r"(?i)\b(?:siempre|nunca|seguro que|sin duda|will definitely|always|never)\b"),
]


def scan(text):
    """Return (blockers, warnings). Heuristic: it does not replace your review."""
    text = unicodedata.normalize("NFC", text)
    found = []
    for rules in (BLOCKERS, WARNINGS):
        hits = []
        for label, pattern in rules:
            match = re.search(pattern, text)
            if match:
                shown = match.group(0)
                if label.startswith(("secret", "wallet", "personal")):
                    shown = shown[:4] + "…"  # do not echo secrets to logs
                hits.append(f"{label} ({shown!r})")
        found.append(hits)
    return found[0], found[1]


def note_text(note):
    parts = [str(note.get("title", "")), str(note.get("lesson", ""))]
    parts += [str(t) for t in note.get("takeaways") or []]
    parts += [str(s.get("url", "")) for s in note.get("sources") or [] if isinstance(s, dict)]
    return "\n".join(parts)


# ---------- X thread ----------

def tweet_length(text):
    """X weighted length: links count 23, most emoji and CJK count 2."""
    urls = re.findall(r"https?://\S+", text)
    rest = re.sub(r"https?://\S+", "", text)
    light = ((0, 4351), (8192, 8205), (8208, 8223), (8242, 8247))
    weight = sum(1 if any(a <= ord(c) <= b for a, b in light) else 2
                 for c in unicodedata.normalize("NFC", rest))
    return weight + 23 * len(urls)


def slugify(text):
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")[:60].strip("-")


def post_id(note):
    slug = slugify(note["title"])
    if not slug:
        raise ContentError("the title needs at least one letter or number")
    return f"{note['date']}-{slug}"


def note_url(pid):
    return f"{SITE_URL}/notas/{pid}.html"


def human_date(iso):
    return "/".join(reversed(iso.split("-")))


def build_thread(note, pid):
    closing = f"Nota completa: {note_url(pid)}\n\nRedacción asistida · No es consejo financiero."
    takeaways = "\n".join(f"• {t}" for t in note["takeaways"])
    single = f"{note['title']}\n\n{takeaways}\n\n{closing}"
    if tweet_length(single) <= TWEET_LIMIT:
        return [single]
    tweets = [f"{note['title']}\n\nNotas del {human_date(note['date'])}. Hilo corto:"]
    tweets += [f"{i}/ {t}" for i, t in enumerate(note["takeaways"], 1)]
    tweets.append(f"Lo que aprendí: {note['lesson']}")
    tweets.append(closing)
    return tweets


def format_thread(tweets):
    return "\n\n---\n\n".join(tweets) + "\n"


def read_thread(text):
    return [t.strip() for t in re.split(r"(?m)^---\s*$", text.replace("\r\n", "\n")) if t.strip()]


def check_thread(tweets):
    errors = [f"post {i} is {tweet_length(t)} characters (limit {TWEET_LIMIT})"
              for i, t in enumerate(tweets, 1) if tweet_length(t) > TWEET_LIMIT]
    return errors or ([] if tweets else ["the X thread is empty"])


# ---------- video brief, note page, data layer ----------

def fill_template(name, values):
    text = (REPO / "templates" / name).read_text(encoding="utf-8")
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], text)


def build_brief(note):
    sources = "\n".join(f"- {s['url']} (dated {s['date']})" for s in note["sources"]) \
        or "- none listed: add a public source before using any figure"
    return fill_template("video_brief.md", {
        "title": note["title"],
        "date": note["date"],
        "category": CATEGORIES[note["category"]],
        "takeaways": "\n".join(f"- {t}" for t in note["takeaways"]),
        "lesson": note["lesson"],
        "sources": sources,
    })


def build_entry(note, pid, verification):
    return {
        "id": pid,
        "kind": "note",
        "category": note["category"],
        "date": note["date"],
        "title": note["title"].strip(),
        "summary": note["takeaways"][0].strip(),
        "url": f"notas/{pid}.html",
        "assisted": True,
        "verification": verification,
        "sources": [{"url": s["url"], "date": s["date"]} for s in note["sources"]],
    }


def build_page(note, verification):
    e = html.escape
    meta = [human_date(note["date"]), CATEGORIES[note["category"]]]
    if note["category"] == "markets":
        meta.append(f"Apertura {note.get('session') or MARKET_SESSION}")
    labels = ['<span class="label">Borrador asistido</span>']
    if verification == "verified":
        labels.append('<span class="label ok">Fuente verificada</span>')
    sources = "".join(
        f'<li><a href="{e(s["url"])}" rel="noopener" target="_blank">{e(s["url"])}</a>'
        f' <span>({human_date(s["date"])})</span></li>' for s in note["sources"])
    return fill_template("note_page.html", {
        "title": e(note["title"]),
        "description": e(note["takeaways"][0]),
        "meta": e(" · ".join(meta)),
        "labels": "".join(labels),
        "takeaways": "".join(f"<li>{e(t)}</li>" for t in note["takeaways"]),
        "lesson": e(note["lesson"]),
        "sources": f'<h2>Fuentes</h2><ul class="sources">{sources}</ul>' if sources else "",
    })


def load_posts(root):
    return json.loads((Path(root) / "data" / "posts.json").read_text(encoding="utf-8-sig"))


def save_posts(root, data):
    target = Path(root) / "data" / "posts.json"
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(target)


def content_hash(*parts):
    return hashlib.sha256("\x00".join(parts).encode("utf-8")).hexdigest()[:16]
