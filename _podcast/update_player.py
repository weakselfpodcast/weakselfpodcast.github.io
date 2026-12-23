"""Read the published MP3 once, storing only public duration and chapter data for Jekyll."""
import argparse
import json
import subprocess
from pathlib import Path

from generate import CATALOG, ROOT, require

PLAYERS = ROOT / "_data" / "players.json"


def player_data(probe):
    duration = round(float(probe["format"]["duration"]), 3)
    chapters = []
    for chapter in probe.get("chapters", []):
        ms = round(float(chapter["start_time"]) * 1000)
        require(0 <= ms < duration * 1000, "Chapter outside recording")
        require(not chapters or ms > chapters[-1][0], "Unordered chapter timestamps")
        chapters.append([ms, chapter.get("tags", {}).get("title", "").strip()])
    return {"duration": duration, "chapters": chapters}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("episode", type=int)
    parser.add_argument("mp3", type=Path)
    args = parser.parse_args()
    slug = str(args.episode)
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    items = {item.get("episode"): item for item in catalog["items"]}
    require(slug in items, "Add the episode to catalog.json first")
    item = items[slug]
    require(args.mp3.stat().st_size == item["length"], "MP3 size differs from catalog")
    raw = subprocess.check_output([
        "ffprobe", "-v", "error", "-of", "json", "-show_chapters",
        "-show_entries", "format=duration", str(args.mp3.resolve()),
    ])
    entry = player_data(json.loads(raw))
    require(abs(entry["duration"] - int(item["duration"])) <= 1, "Duration differs from catalog")
    players = json.loads(PLAYERS.read_text(encoding="utf-8"))
    players[slug] = entry
    lines = [f'  "{key}": ' + json.dumps(players[key], ensure_ascii=False)
             for key in sorted(players, key=int)]
    PLAYERS.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")
    print(f"Episode {slug}: {len(entry['chapters'])} chapters")


if __name__ == "__main__":
    main()
