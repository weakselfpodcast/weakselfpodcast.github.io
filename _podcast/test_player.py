"""Verify the offline player data against the RSS and every built episode."""
import json
import os
import re
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

from generate import NS, OUTPUT
from update_player import PLAYERS, player_data

PAGES = os.getenv("PAGES_OUTPUT")


def episodes():
    return {item.findtext("itunes:episode", namespaces=NS): item
            for item in ET.parse(OUTPUT).findall("channel/item") if item.find("itunes:episode", NS) is not None}


class PlayerTests(unittest.TestCase):
    def test_player_data_matches_rss_and_history(self):
        items = episodes()
        players = json.loads(PLAYERS.read_text(encoding="utf-8"))
        self.assertEqual(players.keys(), items.keys())
        history = {n: players[str(n)]["chapters"] for n in range(116)}
        self.assertEqual(sum(map(len, history.values())), 937)
        self.assertEqual([n for n, rows in history.items() if not rows],
                         [20, 21, 39, 40, 41, 42, 43, 44, 45, 46, 51, 52, 53])
        for n, item in items.items():
            with self.subTest(episode=n):
                data = players[n]
                duration = int(item.findtext("itunes:duration", namespaces=NS))
                self.assertLessEqual(abs(data["duration"] - duration), 1)
                previous = -1
                for ms, title in data["chapters"]:
                    self.assertIsInstance(ms, int)
                    self.assertGreater(ms, previous)
                    self.assertLess(ms, data["duration"] * 1000)
                    self.assertIsInstance(title, str)
                    previous = ms
                notes = re.findall(r"<li>((?:\d+:)?\d+:\d\d) ", item.findtext("description"))
                note_times = [sum(int(v) * 60 ** j for j, v in enumerate(reversed(t.split(":"))))
                              for t in notes]
                if n in {"114", "115"}:
                    self.assertEqual(len(note_times), 26 if n == "114" else 40)
                self.assertTrue(set(note_times) <= {t // 1000 for t, _ in data["chapters"]})

    def test_extract_markers_including_unlabelled_subseconds_and_no_chapters(self):
        probe = {"format": {"duration": "90.25"}}
        self.assertEqual(player_data(probe)["chapters"], [])
        probe["chapters"] = [{"start_time": "1.115"}, {"start_time": "70", "tags": {"title": "終章"}}]
        self.assertEqual(player_data(probe)["chapters"], [[1115, ""], [70000, "終章"]])
        probe["chapters"].reverse()
        with self.assertRaises(ValueError):
            player_data(probe)

    @unittest.skipUnless(PAGES, "Set PAGES_OUTPUT to the built Jekyll site")
    def test_every_built_player(self):
        class Nodes(HTMLParser):
            def handle_starttag(self, tag, attrs):
                self.tags.append((tag, dict(attrs)))

        site = Path(PAGES)
        players = json.loads(PLAYERS.read_text(encoding="utf-8"))
        for filename in ("shikwasa/shikwasa.es.js", "shikwasa/style.css", "player.js", "player.css",
                         "apple-podcasts.svg", "spotify.svg", "youtube.svg", "badge-frame.svg",
                         "badges.css", "copy-rss.js"):
            self.assertTrue((site / "assets/podcast" / filename).is_file(), filename)
        for n, item in episodes().items():
            with self.subTest(episode=n):
                page = site / "episodes" / n
                path = page.with_suffix(".html")
                if not path.exists():
                    path = page / "index.html"
                html = path.read_text(encoding="utf-8")
                self.assertNotRegex(html, r'(?i)<iframe|substack-post-embed|substack.com/embedjs')
                nodes = Nodes()
                nodes.tags = []
                nodes.feed(html)
                nodes.close()
                roots = [a for tag, a in nodes.tags if a.get("id") == "listen"]
                self.assertEqual(len(roots), 1)
                url = item.find("enclosure").get("url")
                self.assertEqual(roots[0]["data-src"], url)
                self.assertEqual(roots[0]["data-title"], item.findtext("title"))
                self.assertEqual(float(roots[0]["data-duration"]), players[n]["duration"])
                self.assertEqual(json.loads(roots[0]["data-chapters"]), players[n]["chapters"])
                self.assertEqual([(a.get("src"), a.get("preload")) for t, a in nodes.tags if t == "audio"],
                                 [(url, "none")])
                scripts = [a.get("src") for t, a in nodes.tags if t == "script" and a.get("type") == "module"]
                self.assertEqual(scripts, ["/assets/podcast/player.js"])
