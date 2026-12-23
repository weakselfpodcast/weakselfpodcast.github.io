"""Offline checks for the feed, historical identity and the built Pages site."""

import json
import os
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from copy import deepcopy
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import generate as feed

NS = feed.NS
SITE_OUTPUT = os.getenv("PAGES_OUTPUT")


def number(item):
    return item.findtext("itunes:episode", namespaces=NS)


class FeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(feed.CATALOG.read_text(encoding="utf-8"))
        cls.rss = ET.parse(feed.OUTPUT).getroot()
        cls.channel = cls.rss.find("channel")
        cls.episodes = {number(item): item for item in cls.channel.findall("item")}

    def test_public_channel(self):
        self.assertEqual((self.rss.tag, self.rss.get("version")), ("rss", "2.0"))
        self.assertIn(
            b'xmlns:content="http://purl.org/rss/1.0/modules/content/"', feed.OUTPUT.read_bytes()
        )
        self.assertEqual(self.channel.findtext("title"), "weak self")
        self.assertEqual(self.channel.findtext("link"), "https://weakself.dev/")
        self.assertEqual(
            self.channel.find("atom:link", NS).attrib,
            {
                "href": "https://weakself.dev/podcast.xml",
                "rel": "self",
                "type": "application/rss+xml",
            },
        )
        self.assertIsNone(self.channel.find("itunes:new-feed-url", NS))
        self.assertEqual(
            self.channel.findtext("podcast:guid", namespaces=NS), self.data["show"].get("guid")
        )
        self.assertTrue(self.channel.find("itunes:image", NS).get("href").startswith("https://"))

    def test_catalog_matches_every_item(self):
        self.assertEqual(len(feed.identity(self.channel)), len(self.data["items"]))
        for row in self.data["items"]:
            item = self.episodes[row.get("episode")]
            with self.subTest(episode=row.get("episode")):
                for field in ("guid", "pubDate"):
                    self.assertEqual(item.findtext(field), row[field])
                self.assertEqual(item.find("guid").get("isPermaLink"), "false")
                for field in ("author", "explicit", "season", "episodeType", "duration"):
                    self.assertEqual(
                        item.findtext("itunes:" + field, namespaces=NS), row.get(field)
                    )
                self.assertEqual(
                    item.find("enclosure").attrib,
                    {
                        "type": "audio/mpeg",
                        "length": str(row["length"]),
                        "url": "https://op3.dev/e/" + row["url"].removeprefix("https://"),
                    },
                )
                self.assertEqual(item.find("itunes:image", NS).get("href"), row["image"])
                self.assertEqual(
                    [x.attrib for x in item.findall("podcast:transcript", NS)],
                    row.get("transcripts", []),
                )

    def test_historical_catalog_includes_zero_and_separate_trailer(self):
        self.assertTrue({str(n) for n in range(116)} <= self.episodes.keys())
        self.assertEqual(
            self.episodes[None].findtext("itunes:episodeType", namespaces=NS), "trailer"
        )
        self.assertEqual(self.episodes["115"].findtext("guid"), "substack:post:230593737")
        self.assertEqual(self.episodes["115"].findtext("pubDate"), "Wed, 23 Dec 2026 12:21:53 GMT")
        self.assertEqual(self.episodes["115"].findtext("itunes:season", namespaces=NS), "12")
        for n in ("62", "80"):
            self.assertEqual(
                self.episodes[n].findtext("itunes:explicit", namespaces=NS).lower(), "yes"
            )
        for n in ("112", "113", "114"):
            self.assertEqual(
                self.episodes[n].find("podcast:transcript", NS).get("type"), "text/vtt"
            )

    def test_portable_show_notes_and_episode_links(self):
        for n, item in self.episodes.items():
            with self.subTest(episode=n):
                if n is not None:
                    self.assertEqual(item.findtext("link"), f"https://weakself.dev/episodes/{n}")
                body = item.findtext("description")
                self.assertTrue(body.strip())
                self.assertNotRegex(
                    body,
                    r"(?i)<(?:script|iframe|embed)\b|substack-post-embed|This is a public episode\.|\{\{|\{%",
                )
                for url in re.findall(r'(?:src|href)="([^"]*)"', body):
                    self.assertIn(urlsplit(url).scheme, ("http", "https", "mailto"), url)
        notes = self.episodes["115"].findtext("description")
        self.assertEqual(len(re.findall(r"<li>\d+:", notes)), 40)
        self.assertIn('href="https://ethanhuang13.plus/foreground-session/"', notes)

    def test_substack_prose_is_ignored_even_on_reimport(self):
        root = deepcopy(self.rss)
        for item in root.findall("channel/item"):
            for field in ("title", "description", "link"):
                item.find(field).text = "UNWANTED SUBSTACK TEXT"
        root.find("channel/description").text = "UNWANTED SUBSTACK TEXT"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "snapshot.xml"
            ET.ElementTree(root).write(path, encoding="utf-8")
            data = feed.read_snapshot(path)
            self.assertNotIn("UNWANTED SUBSTACK TEXT", json.dumps(data))
            self.assertEqual(feed.render(data), feed.OUTPUT.read_bytes())
        self.assertEqual(self.episodes[None].findtext("link"), feed.SITE)
        self.assertIn("主講人", self.episodes[None].findtext("description"))

    def test_r2_plan_uses_numbered_directories(self):
        plan = feed.r2_plan(self.data)
        self.assertEqual(len(plan), len(self.episodes))
        keys = {row["guid"]: row["key"] for row in plan}
        for n, item in self.episodes.items():
            slug = n if n is not None else "trailer"
            self.assertEqual(keys[item.findtext("guid")], f"{slug}/{slug}.mp3")

    def test_only_audio_uses_op3_and_all_media_use_our_cdn(self):
        base = "https://audio.weakself.dev/"
        self.assertEqual(self.channel.find("itunes:image", NS).get("href"), base + "cover.jpg")
        for n, item in self.episodes.items():
            slug = "trailer" if n is None else n
            with self.subTest(episode=slug):
                self.assertEqual(
                    item.find("enclosure").get("url"),
                    f"https://op3.dev/e/audio.weakself.dev/{slug}/{slug}.mp3",
                )
                cover = item.find("itunes:image", NS).get("href")
                self.assertTrue(cover.startswith(base))
                if n is None or int(n) <= 115:
                    self.assertEqual(cover, base + ("87/cover.jpg" if n == "87" else "cover.jpg"))
                for t in item.findall("podcast:transcript", NS):
                    self.assertEqual(t.get("url"), f"{base}{slug}/{slug}.vtt")
                    self.assertEqual(t.get("type"), "text/vtt")

    def test_r2_sizes_including_flame_115(self):
        original = [item for n, item in self.episodes.items() if n is None or int(n) <= 115]
        self.assertEqual(
            sum(int(item.find("enclosure").get("length")) for item in original), 6_284_173_661
        )
        self.assertEqual(self.episodes["115"].find("enclosure").get("length"), "55161962")

    def test_catalog_requires_direct_url_for_matching_episode(self):
        record = next(r for r in self.data["items"] if r.get("episode") == "115")
        self.assertEqual(record["url"], "https://audio.weakself.dev/115/115.mp3")
        for url in (
            "https://audio.weakself.dev/115/114.mp3",
            "https://another.example/115/115.mp3",
            "https://op3.dev/e/audio.weakself.dev/115/115.mp3",
            "https://audio.weakself.dev/115/115.mp3?token=example",
        ):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "Wrong audio path"):
                feed.enclosure_url({**record, "url": url})

    def test_covers_and_transcripts_cannot_be_prefixed_or_off_site(self):
        data = deepcopy(self.data)
        data["show"]["image"] = "https://op3.dev/e/audio.weakself.dev/cover.jpg"
        with self.assertRaisesRegex(ValueError, "direct CDN cover"):
            feed.render(data)
        data = deepcopy(self.data)
        record = next(r for r in data["items"] if r.get("episode") == "114")
        record["transcripts"][0]["url"] = "https://elsewhere.example/114/114.vtt"
        with self.assertRaisesRegex(ValueError, "direct CDN transcript"):
            feed.render(data)

    def test_lost_episode_or_trailer_fails_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            for n in (None, "0", "115"):
                with self.subTest(episode=n):
                    root = deepcopy(self.rss)
                    channel = root.find("channel")
                    channel.remove(next(x for x in channel.findall("item") if number(x) == n))
                    snapshot = Path(tmp) / "truncated.xml"
                    ET.ElementTree(root).write(snapshot, encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "History differs"):
                        feed.read_snapshot(snapshot)

    def test_even_unique_replacement_guid_or_date_change_fails(self):
        for tag, replacement in (
            ("guid", "changed"),
            ("pubDate", "Wed, 23 Dec 2026 12:21:52 GMT"),
            ("itunes:season", "13"),
        ):
            with self.subTest(tag=tag):
                channel = deepcopy(self.channel)
                item = next(x for x in channel.findall("item") if number(x) == "115")
                item.find(tag, NS).text = replacement
                with self.assertRaisesRegex(ValueError, "History differs"):
                    feed.identity(channel)

    def test_duplicate_guid_or_enclosure_rejected(self):
        for field in ("guid", "enclosure"):
            with self.subTest(field=field):
                channel = deepcopy(self.channel)
                a, b = channel.findall("item")[:2]
                a.remove(a.find(field))
                a.append(deepcopy(b.find(field)))
                with self.assertRaisesRegex(ValueError, "(?i)duplicate"):
                    feed.identity(channel)

    def test_invalid_enclosures_rejected(self):
        for key, value in (
            ("length", "0"),
            ("length", "-2"),
            ("type", "text/html"),
            ("url", "http://example.org/ep.mp3"),
            ("url", "https://example.org/ep.mp3?X-Amz-Signature=example"),
        ):
            with self.subTest(key=key, value=value):
                channel = deepcopy(self.channel)
                channel.find("item/enclosure").set(key, value)
                with self.assertRaises(ValueError):
                    feed.identity(channel)

    def test_new_episode_and_audio_move_preserve_history(self):
        channel = deepcopy(self.channel)
        first = channel.find("item")
        first.find("enclosure").set("url", "https://example.org/moved.mp3")
        extra = deepcopy(first)
        extra.find("guid").text = "test-next-episode"
        extra.find("itunes:episode", NS).text = str(max(int(n) for n in self.episodes if n) + 1)
        extra.find("enclosure").set("url", "https://example.org/new.mp3")
        channel.insert(list(channel).index(first), extra)
        self.assertEqual(len(feed.identity(channel)), len(self.episodes) + 1)

    def test_draft_or_mismatched_post_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            post = Path(tmp) / "2026-12-23-115.md"
            for title, flag in (("115", "false"), ("114", "true")):
                post.write_text(
                    f'---\nlayout: episode\ntitle: "{title}: test"\npublished: {flag}\n---\nBody',
                    encoding="utf-8",
                )
                with self.assertRaises(ValueError):
                    feed.show_notes(post, "115")


@unittest.skipUnless(SITE_OUTPUT, "Set PAGES_OUTPUT to the built Jekyll site")
class PagesTests(unittest.TestCase):
    def test_every_page_advertises_the_podcast_first(self):
        class Subscriptions(HTMLParser):
            def __init__(self, path):
                super().__init__()
                self.feeds = []
                self.links = []
                self.rss_badges = []
                self.feed(path.read_text(encoding="utf-8"))
                self.close()

            def handle_starttag(self, tag, attrs):
                a = dict(attrs)
                if tag == "a":
                    if "fs-archive__rss" in a.get("class", "").split():
                        self.rss_badges.append(a.get("href"))
                    else:
                        self.links.append(a.get("href"))
                if (
                    tag == "link"
                    and "alternate" in a.get("rel", "").split()
                    and a.get("type") in ("application/rss+xml", "application/atom+xml")
                ):
                    self.feeds.append((a["type"], a["href"]))

        site = Path(SITE_OUTPUT)
        podcast = "https://weakself.dev/podcast.xml"
        self.assertTrue((site / "index.html").is_file())
        for path in site.rglob("*.html"):
            with self.subTest(page=path.relative_to(site)):
                page = Subscriptions(path)
                self.assertEqual(
                    page.feeds,
                    [
                        ("application/rss+xml", podcast),
                        ("application/rss+xml", "/feed.xml"),
                    ],
                )
                if path != site / "404.html":
                    self.assertEqual(page.links.count(podcast), 1)
                    self.assertEqual(page.rss_badges, [podcast])
                    self.assertIn("https://podcasts.apple.com/tw/podcast/weak-self/id1474108801", page.links)
                    self.assertIn("https://open.spotify.com/show/4qAJjdyhx5AgHHL4VuTauj", page.links)
                    self.assertIn(
                        "https://www.youtube.com/playlist?list=PLLkiBmcsjBynSYVEQkgjun7uMQz0m00w7",
                        page.links,
                    )
                    self.assertNotIn("https://pca.st/9Z02", page.links)

    def test_only_public_output_is_published(self):
        site = Path(SITE_OUTPUT)
        self.assertEqual((site / "podcast.xml").read_bytes(), feed.OUTPUT.read_bytes())
        self.assertFalse((site / "_podcast").exists())
        self.assertFalse((site / ".github").exists())
        articles = ET.parse(site / "feed.xml").find("channel")
        self.assertTrue(articles.findall("item"))
        self.assertFalse(articles.findall("item/enclosure"))

    def test_notes_links_match_site_in_order(self):
        class Links(HTMLParser):
            def __init__(self, html, base):
                super().__init__()
                self.links = []
                self.base = base
                self.feed(html)
                self.close()

            def handle_starttag(self, tag, attrs):
                if tag == "a":
                    a = dict(attrs)
                    if "href" in a and "data-post-link" not in a:
                        self.links.append(unquote(urljoin(self.base, a["href"])))

        site = Path(SITE_OUTPUT)
        for item in ET.parse(site / "podcast.xml").findall("channel/item"):
            if number(item) is None:
                continue
            link = item.findtext("link")
            with self.subTest(link=link):
                page = site / urlsplit(link).path.lstrip("/")
                path = page.with_suffix(".html")
                if not path.is_file():
                    path = page / "index.html"
                html = path.read_text(encoding="utf-8")
                main = re.search(r"<main\b[^>]*>(.*?)</main>", html, re.DOTALL)
                self.assertIsNotNone(main)
                self.assertEqual(
                    Links(item.findtext("description"), link).links,
                    Links(main.group(1), link).links,
                )

    def test_every_numbered_episode_has_page_and_index_entry(self):
        site = Path(SITE_OUTPUT)
        index = (site / "index.html").read_text(encoding="utf-8")
        for item in ET.parse(site / "podcast.xml").findall("channel/item"):
            if number(item) is None:
                continue
            path = urlsplit(item.findtext("link")).path
            page = site / path.lstrip("/")
            with self.subTest(path=path):
                self.assertTrue(
                    page.with_suffix(".html").is_file() or (page / "index.html").is_file()
                )
                self.assertIn(f'href="{path}"', index)


if __name__ == "__main__":
    unittest.main()
