"""Generate weak self's podcast.xml from a local catalog and Jekyll posts.

No network access. Use --import-rss only to create a new catalog from a public RSS snapshot.
"""

import argparse
import hashlib
import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import yaml
from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "_podcast" / "catalog.json"
OUTPUT = ROOT / "podcast.xml"
SITE = "https://weakself.dev/"
MEDIA = "https://audio.weakself.dev/"
OP3 = "https://op3.dev/e/"
ITUNES = "http://www.itunes.com/dtds/podcast-1.0.dtd"
PODCAST = "https://podcastindex.org/namespace/1.0"
ATOM = "http://www.w3.org/2005/Atom"
DC = "http://purl.org/dc/elements/1.1/"
NS = {"itunes": ITUNES, "podcast": PODCAST, "atom": ATOM, "dc": DC}
for prefix, uri in NS.items():
    ET.register_namespace(prefix, uri)

# Freeze only identity, original release time, season and type for 0–115 + the trailer.
# Computed from Substack's 117-item feed on 2026-12-23, before any migration.
BASELINE = "6fa4b16649a3cf2f8e39f806f2083178fedbd65332cc2a677f22fe94dec4b135"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def https(url):
    p = urlsplit(url)
    require(
        p.scheme == "https"
        and p.hostname
        and p.username is None
        and p.password is None
        and url.isascii()
        and not p.fragment
        and not re.search(r"\s", url),
        f"Invalid public media URL: {p.hostname}",
    )
    require(
        not re.search(r"(?i)(x-amz-|signature=|token=|expires=)", p.query),
        "Do not publish expiring or signed media URLs",
    )
    return url


def identity(channel):
    rows = []
    guids, numbers, urls = set(), set(), set()
    last = None
    for item in channel.findall("item"):
        guid = item.find("guid")
        require(
            guid is not None
            and guid.get("isPermaLink") == "false"
            and guid.text
            and guid.text.strip() == guid.text
            and guid.text not in guids,
            "Missing or duplicate GUID",
        )
        guids.add(guid.text)
        num = item.findtext("itunes:episode", namespaces=NS)
        kind = item.findtext("itunes:episodeType", namespaces=NS)
        season = item.findtext("itunes:season", namespaces=NS)
        date = item.findtext("pubDate")
        timestamp = parsedate_to_datetime(date)
        require(
            timestamp.tzinfo and (last is None or timestamp <= last), f"Check pubDate for {num}"
        )
        last = timestamp
        require(kind in ("full", "bonus", "trailer"), f"Invalid episode type for {num}")
        require(
            (kind == "trailer" and num is None)
            or (kind != "trailer" and num and re.fullmatch(r"0|[1-9][0-9]*", num)),
            "Invalid episode number",
        )
        require(num not in numbers, f"Duplicate episode {num}")
        numbers.add(num)
        if num is None or int(num) <= 115:
            rows.append([num, guid.text, date, season, kind])
        require(len(item.findall("enclosure")) == 1, f"Expected one enclosure for {num}")
        media = item.find("enclosure")
        url = https(media.get("url", ""))
        require(url not in urls, f"Duplicate enclosure at {num}")
        urls.add(url)
        require(
            media.get("type") == "audio/mpeg"
            and re.fullmatch(r"[1-9][0-9]*", media.get("length", "")),
            f"Check enclosure type and size for {num}",
        )
        require(
            re.fullmatch(r"[1-9][0-9]*", item.findtext("itunes:duration", "", NS)),
            f"Missing duration for {num}",
        )
        require(
            item.findtext("itunes:explicit", "", NS).lower() in ("yes", "no", "true", "false"),
            f"Check explicit flag for {num}",
        )
    key = json.dumps(sorted(rows, key=lambda r: r[1]), separators=(",", ":"))
    require(
        hashlib.sha256(key.encode()).hexdigest() == BASELINE,
        "History differs from the original 117 items. Check GUIDs, dates, season, episode and trailer.",
    )
    return guids


def read_snapshot(path):
    channel = ET.parse(path).find("channel")
    require(channel is not None and channel.findtext("title") == "weak self", "Unexpected show")
    identity(channel)
    show = {
        "title": channel.findtext("title"),
        "language": channel.findtext("language"),
        "copyright": channel.findtext("copyright"),
        "author": channel.findtext("itunes:author", namespaces=NS),
        "email": channel.findtext("itunes:owner/itunes:email", namespaces=NS),
        "type": channel.findtext("itunes:type", namespaces=NS),
        "explicit": channel.findtext("itunes:explicit", namespaces=NS),
        "categories": {
            t.get("text"): [x.get("text") for x in t]
            for t in channel.findall("itunes:category", NS)
        },
        "image": channel.find("itunes:image", NS).get("href"),
    }
    if guid := channel.findtext("podcast:guid", namespaces=NS):
        show["guid"] = guid
    records = []
    for item in channel.findall("item"):
        media = item.find("enclosure")
        rec = {key: item.findtext(key) for key in ("guid", "pubDate")}
        for key in ("episode", "season", "episodeType", "author", "explicit", "duration"):
            value = item.findtext("itunes:" + key, namespaces=NS)
            if value is not None:
                rec[key] = value
        url = media.get("url")
        # Keep the direct source in the catalog even when importing our own feed.
        if url.startswith(OP3 + MEDIA.removeprefix("https://")):
            url = "https://" + url.removeprefix(OP3)
        rec["url"] = url
        rec["length"] = int(media.get("length"))
        rec["image"] = item.find("itunes:image", NS).get("href")
        if transcripts := item.findall("podcast:transcript", NS):
            rec["transcripts"] = [x.attrib for x in transcripts]
        records.append(rec)
    return {"show": show, "items": records}


def show_notes(post, number):
    """Use the website's Markdown as the only source of episode titles and notes."""
    head, body = post.read_text(encoding="utf-8").split("---", 2)[1:]
    fields = yaml.safe_load(head)
    require(fields.get("published") is not False, f"Not a public episode: {post.name}")
    if number is None:
        require(fields.get("layout") == "trailer", "Expected trailer notes")
        link = SITE
    else:
        require(fields.get("layout") == "episode", f"Not an episode: {post.name}")
        require(re.match(rf"^0*{number}\s*[:：]", fields["title"]), f"Check title: {post.name}")
        link = f"{SITE}episodes/{number}"
    body = re.sub(r'(?is)<div\s+class="substack-post-embed"[^>]*>.*?</div>\s*', "", body)
    body = re.sub(r"(?is)<(iframe|script)\b[^>]*>.*?</\1>", "", body).strip()
    require(body and not re.search(r"(?i)<(?:script|iframe|embed)\b|\{\{|\{%", body), post.name)
    md = MarkdownIt("commonmark", {"html": False})
    tokens = md.parse(body)
    for block in tokens:
        for token in block.children or []:
            if token.type in ("link_open", "image"):
                attr = "href" if token.type == "link_open" else "src"
                token.attrSet(attr, urljoin(link, token.attrGet(attr)))
    rendered = md.renderer.render(tokens, md.options, {}).strip()
    return fields["title"], link, re.sub(r"(?m)^[ \t]+$", "", rendered)


def r2_key(record):
    slug = "trailer" if record["episodeType"] == "trailer" else record["episode"]
    require(slug == "trailer" or re.fullmatch(r"0|[1-9][0-9]*", slug), "Invalid episode slug")
    return f"{slug}/{slug}.mp3"


def enclosure_url(record):
    """Apply the OP3 prefix exactly once, and only to the matching R2 MP3."""
    expected = MEDIA + r2_key(record)
    require(record["url"] == expected, f"Wrong audio path, expected {expected}")
    return OP3 + expected.removeprefix("https://")


def cover_url(url, number=None):
    folders = {MEDIA}
    if number is not None:
        folders.add(f"{MEDIA}{number}/")
    require(
        any(url == folder + "cover." + ext for folder in folders for ext in ("jpg", "png", "jpeg")),
        f"Expected a direct CDN cover for {number or 'show'}",
    )
    return url


def r2_plan(data):
    """List current audio sources and destination keys. No credentials or uploads."""
    rows = [
        {"key": r2_key(r), "guid": r["guid"], "source": r["url"], "source_bytes": r["length"]}
        for r in data["items"]
    ]
    require(len({r["key"] for r in rows}) == len(rows), "Duplicate R2 key")
    return rows


def add(parent, tag, value=None, **attrs):
    if ":" in tag:
        prefix, key = tag.split(":", 1)
        tag = "{" + NS[prefix] + "}" + key
    node = ET.SubElement(parent, tag, attrs)
    if value is not None:
        node.text = str(value)
    return node


def render(data, root=ROOT):
    posts = {}
    for path in (root / "_posts").glob("*.md"):
        match = re.fullmatch(r"\d{4}-\d\d-\d\d-(\d+)", path.stem)
        if match:
            number = str(int(match[1]))
            require(number not in posts, "Duplicate post: " + number)
            posts[number] = path
    rss = ET.Element(
        "rss", {"version": "2.0", "xmlns:content": "http://purl.org/rss/1.0/modules/content/"}
    )
    channel = add(rss, "channel")
    show = data["show"]
    site_config = yaml.safe_load((root / "_config.yml").read_text(encoding="utf-8"))
    add(channel, "title", show["title"])
    add(channel, "description", site_config["description"].strip())
    for key in ("language", "copyright"):
        add(channel, key, show[key])
    add(channel, "link", SITE)
    add(
        channel,
        "atom:link",
        href=site_config["podcast_feed_url"],
        rel="self",
        type="application/rss+xml",
    )
    if show.get("guid"):
        add(channel, "podcast:guid", show["guid"])
    for key in ("author", "type", "explicit"):
        add(channel, "itunes:" + key, show[key])
    owner = add(channel, "itunes:owner")
    add(owner, "itunes:name", show["author"])
    add(owner, "itunes:email", show["email"])
    for category, children in show["categories"].items():
        parent = add(channel, "itunes:category", text=category)
        for child in children:
            add(parent, "itunes:category", text=child)
    add(channel, "itunes:image", href=cover_url(show["image"]))
    for record in data["items"]:
        item = add(channel, "item")
        require(record["author"].strip(), "Missing author")
        num = record.get("episode")
        if record["episodeType"] == "trailer":
            require(num is None, "Trailer must not take episode 0's place")
            post = root / "_podcast" / "trailer.md"
        else:
            require(num in posts, f"No matching post for episode {num}")
            require(int(record["season"]) > 0, "Invalid season")
            post = posts.pop(num)
        title, link, description = show_notes(post, num)
        add(item, "title", title)
        add(item, "link", link)
        add(item, "guid", record["guid"], isPermaLink="false")
        add(item, "pubDate", record["pubDate"])
        add(item, "description", description)
        add(
            item,
            "enclosure",
            url=enclosure_url(record),
            length=str(record["length"]),
            type="audio/mpeg",
        )
        add(item, "dc:creator", record["author"])
        for key in ("author", "explicit", "duration", "season", "episode", "episodeType"):
            if key in record:
                add(item, "itunes:" + key, record[key])
        add(item, "itunes:image", href=cover_url(record["image"], num or "trailer"))
        for transcript in record.get("transcripts", []):
            expected = MEDIA + r2_key(record).removesuffix(".mp3") + ".vtt"
            require(
                transcript["url"] == expected and transcript["type"] == "text/vtt",
                f"Expected a direct CDN transcript at {expected}",
            )
            add(item, "podcast:transcript", **transcript)
    for path in posts.values():
        fields = yaml.safe_load(path.read_text(encoding="utf-8").split("---", 2)[1])
        require(
            fields.get("published") is False or fields.get("layout") != "episode",
            f"Missing catalog entry for {path.name}",
        )
    identity(channel)
    ET.indent(rss, space="  ")
    result = ET.tostring(rss, encoding="UTF-8", xml_declaration=True) + b"\n"
    ET.fromstring(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--import-rss",
        type=Path,
        help="Initialize a new catalog. Never overwrite an existing catalog.",
    )
    modes.add_argument(
        "--check", action="store_true", help="Check committed XML against a clean offline render"
    )
    modes.add_argument(
        "--r2-plan",
        action="store_true",
        help="Print a JSON audio migration plan without writing or uploading files",
    )
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    args = parser.parse_args()
    if args.import_rss:
        data = read_snapshot(args.import_rss)
        with args.catalog.open("x", encoding="utf-8") as out:
            json.dump(data, out, ensure_ascii=False, indent=2)
            out.write("\n")
        print("Imported", len(data["items"]), "items into", args.catalog)
        return
    data = json.loads(args.catalog.read_text(encoding="utf-8"))
    if args.r2_plan:
        print(json.dumps(r2_plan(data), ensure_ascii=False, indent=2))
        return
    xml = render(data)
    if args.check:
        require(OUTPUT.read_bytes() == xml, "podcast.xml out of date. Run _podcast/generate.py")
    else:
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            path = Path(tmp) / "podcast.xml"
            path.write_bytes(xml)
            os.replace(path, OUTPUT)
    print(
        "Checked" if args.check else "Wrote",
        OUTPUT.name,
        len(data["items"]),
        "items",
        len(xml),
        "bytes",
    )


if __name__ == "__main__":
    main()
