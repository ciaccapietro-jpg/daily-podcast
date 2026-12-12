#!/usr/bin/env python3
"""Build a daily MP3 episode and RSS feed from the day's Notion briefing."""

import asyncio
import html
import os
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET

import requests
import edge_tts

NOTION_TOKEN = os.environ["NOTION_TOKEN"]
PARENT_PAGE_ID = os.getenv("NOTION_PARENT_PAGE_ID", "3ed0be32-512f-817d-acc7-fabaf54f72bc")
BASE_URL = os.getenv("PODCAST_BASE_URL", "https://ciaccapietro-jpg.github.io/daily-podcast").rstrip("/")
VOICE = os.getenv("TTS_VOICE", "it-IT-ElsaNeural")
TZ = ZoneInfo("Europe/Rome")
API = "https://api.notion.com/v1"
HEADERS = {
    "Authorization": f"Bearer {NOTION_TOKEN}",
    "Notion-Version": "2022-06-28",
    "Content-Type": "application/json",
}
MONTHS = {
    "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4,
    "maggio": 5, "giugno": 6, "luglio": 7, "agosto": 8,
    "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12,
}
ET.register_namespace("itunes", "http://www.itunes.com/dtds/podcast-1.0.dtd")


def notion_get(path, params=None):
    response = requests.get(f"{API}{path}", headers=HEADERS, params=params, timeout=30)
    response.raise_for_status()
    return response.json()


def all_children(block_id):
    results, cursor = [], None
    while True:
        params = {"page_size": 100}
        if cursor:
            params["start_cursor"] = cursor
        data = notion_get(f"/blocks/{block_id}/children", params)
        results.extend(data.get("results", []))
        if not data.get("has_more"):
            return results
        cursor = data.get("next_cursor")


def page_title(block):
    data = block.get("child_page") or block.get("child_database") or {}
    return data.get("title", "")


def parse_italian_date(title):
    match = re.fullmatch(r"(\d{1,2})\s+([a-zà]+)\s+(\d{4})", title.strip().lower())
    if not match:
        return None
    day, month_name, year = match.groups()
    month = MONTHS.get(month_name)
    if not month:
        return None
    try:
        return datetime(int(year), month, int(day), tzinfo=TZ).date()
    except ValueError:
        return None


def find_today_page():
    today = datetime.now(TZ).date()
    month_name = next(name for name, number in MONTHS.items() if number == today.month).capitalize()
    archive_title = f"{month_name} {today.year}"
    archive_id = None
    for block in all_children(PARENT_PAGE_ID):
        if block.get("type") == "child_page" and page_title(block).strip() == archive_title:
            archive_id = block["id"]
            break
    if not archive_id:
        raise RuntimeError(
            f"Archivio Notion '{archive_title}' non trovato sotto la pagina principale. "
            "Controlla che la connessione Notion abbia accesso alla pagina principale."
        )
    for block in all_children(archive_id):
        if block.get("type") == "child_page":
            title = page_title(block)
            if parse_italian_date(title) == today:
                return today, title, block["id"]
    raise RuntimeError(
        f"Nessuna pagina Notion per {today:%d/%m/%Y} trovata in '{archive_title}'. "
        "Controlla che il briefing sia stato pubblicato prima dell'esecuzione."
    )


def rich_text(block_data):
    parts = []
    for item in block_data.get("rich_text", []):
        parts.append(item.get("plain_text") or item.get("text", {}).get("content", ""))
    return "".join(parts)


def extract_block_text(block):
    kind = block.get("type", "")
    data = block.get(kind, {})
    if kind in ("paragraph", "heading_1", "heading_2", "heading_3", "quote", "callout"):
        value = rich_text(data)
        if kind.startswith("heading"):
            return "\n" + value.upper() + "\n"
        return value
    if kind in ("bulleted_list_item", "numbered_list_item", "to_do"):
        prefix = "• " if kind == "bulleted_list_item" else "– "
        if kind == "to_do":
            prefix = "☐ " if not data.get("checked") else "☑ "
        return prefix + rich_text(data)
    if kind == "divider":
        return ""
    if kind == "bookmark":
        return data.get("url", "")
    if kind == "child_page":
        return data.get("title", "")
    return rich_text(data)


def page_to_text(page_id):
    pieces = []
    def walk(blocks, depth=0):
        for block in blocks:
            value = extract_block_text(block).strip()
            if value:
                pieces.append(value)
            if block.get("has_children"):
                nested = all_children(block["id"])
                walk(nested, depth + 1)
    walk(all_children(page_id))
    text = "\n\n".join(pieces)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    if len(text) < 300:
        raise RuntimeError("Il contenuto della pagina Notion è troppo breve o non è stato letto correttamente.")
    return text


def split_text(text, limit=2600):
    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    chunks, current = [], ""
    for paragraph in paragraphs:
        while len(paragraph) > limit:
            if current:
                chunks.append(current)
                current = ""
            cut = paragraph.rfind(" ", 0, limit)
            if cut < 500:
                cut = limit
            chunks.append(paragraph[:cut].strip())
            paragraph = paragraph[cut:].strip()
        candidate = (current + "\n\n" + paragraph).strip()
        if len(candidate) > limit and current:
            chunks.append(current)
            current = paragraph
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


async def synthesize(text, output_path):
    with tempfile.TemporaryDirectory() as tmp:
        parts = []
        for index, chunk in enumerate(split_text(text), start=1):
            part = Path(tmp) / f"part-{index:03d}.mp3"
            await edge_tts.Communicate(chunk, VOICE).save(str(part))
            parts.append(part)
        concat_file = Path(tmp) / "concat.txt"
        concat_file.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-c:a", "libmp3lame", "-b:a", "96k",
            "-metadata", "title=Daily World & Economics Tutor",
            "-metadata", "artist=Daily World & Economics Tutor",
            "-metadata", "album=Daily World & Economics Tutor",
            "-id3v2_version", "3", str(output_path),
        ], check=True)


def build_feed(episodes_dir, feed_path):
    items = sorted(episodes_dir.glob("*.mp3"), reverse=True)[:100]
    rss = ET.Element("rss", {"version": "2.0", "xmlns:itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd"})
    channel = ET.SubElement(rss, "channel")
    def tag(parent, name, value):
        ET.SubElement(parent, name).text = value
    tag(channel, "title", "Daily World & Economics Tutor")
    tag(channel, "link", BASE_URL)
    tag(channel, "description", "Rassegna quotidiana in italiano: Italia, mondo, economia quando rilevante, Formula 1 e arrampicata.")
    tag(channel, "language", "it-IT")
    tag(channel, "itunes:author", "Daily World & Economics Tutor")
    tag(channel, "itunes:summary", "Il briefing quotidiano di Notion trasformato in podcast.")
    tag(channel, "itunes:explicit", "false")
    category = ET.SubElement(channel, "itunes:category", {"text": "News"})
    ET.SubElement(category, "itunes:category", {"text": "Daily News"})
    for audio in items:
        date_str = audio.stem
        day = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=TZ)
        item = ET.SubElement(channel, "item")
        tag(item, "title", f"Daily World & Economics Tutor — {day:%d/%m/%Y}")
        tag(item, "description", f"Briefing quotidiano del {day:%d/%m/%Y}.")
        tag(item, "guid", f"{BASE_URL}/episodes/{audio.name}")
        tag(item, "pubDate", day.strftime("%a, %d %b %Y 08:30:00 %z"))
        ET.SubElement(item, "enclosure", {
            "url": f"{BASE_URL}/episodes/{audio.name}",
            "length": str(audio.stat().st_size),
            "type": "audio/mpeg",
        })
        tag(item, "itunes:duration", "0")
    ET.indent(rss, space="  ")
    feed_path.write_bytes(ET.tostring(rss, encoding="utf-8", xml_declaration=True))


def main():
    today, title, page_id = find_today_page()
    briefing = page_to_text(page_id)
    public = Path("public")
    episodes = public / "episodes"
    episodes.mkdir(parents=True, exist_ok=True)
    audio_path = episodes / f"{today.isoformat()}.mp3"
    asyncio.run(synthesize(briefing, audio_path))
    build_feed(episodes, public / "feed.xml")
    (public / "index.html").write_text(f"""<!doctype html>
<html lang="it"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Daily World &amp; Economics Tutor</title>
<style>body{{font:17px system-ui;max-width:680px;margin:4rem auto;padding:0 1rem;line-height:1.6}}a{{color:#1769aa}}</style>
<h1>Daily World &amp; Economics Tutor</h1>
<p>Il briefing quotidiano, in formato podcast.</p>
<p><a href="feed.xml">Apri il feed RSS</a> da copiare nella tua app podcast.</p>
<p>Ultimo episodio: <a href="episodes/{today.isoformat()}.mp3">{title}</a></p>
</html>""", encoding="utf-8")
    print(f"Creato episodio: {audio_path} ({audio_path.stat().st_size} byte)")


if __name__ == "__main__":
    main()
