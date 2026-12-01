"""Admit only canonical APW public output before a separate step receives R2 credentials."""

import stat
import sys
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

from defusedxml.ElementTree import fromstring

from ai_provider_watch.core.io import read_json, write_json_text, write_ndjson_text
from ai_provider_watch.pipeline import live
from ai_provider_watch.pipeline.source_catalog import build_source_catalog

# The public CLI already bounds each download to 5 MB.
FILE_LIMIT = live.DEFAULT_LIMIT_BYTES
TOTAL_LIMIT = 24_000_000


def unpack(archive: Path, target: Path) -> None:
    if archive.stat().st_size > TOTAL_LIMIT:
        raise ValueError("oversized archive")
    names = set(live.LIVE_ARTIFACTS.values())
    target.mkdir(mode=0o700)
    with zipfile.ZipFile(archive) as bundle:
        members = bundle.infolist()
        if len(members) != len(names) or {m.filename for m in members} != names:
            raise ValueError("unexpected public file set")
        if sum(m.file_size for m in members) > TOTAL_LIMIT:
            raise ValueError("oversized expanded archive")
        for member in members:
            mode = stat.S_IFMT(member.external_attr >> 16)
            if mode not in (0, stat.S_IFREG) or member.file_size > FILE_LIMIT:
                raise ValueError("invalid public file")
            with bundle.open(member) as source:
                data = source.read(FILE_LIMIT + 1)
            if len(data) != member.file_size:
                raise ValueError("invalid expanded length")
            (target / member.filename).write_bytes(data)


def check(root: Path, target: Path) -> None:
    if live.validate_live_artifacts(root, target):
        raise ValueError("invalid public schema")
    events = read_json(target / "events.json")
    timestamp = events["generated_at"]
    all_items = events["items"]
    latest = all_items[:50]
    for item in all_items:
        for ref in item["evidence_refs"]:
            url = ref["url"]
            parsed = urlsplit(url)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or "\\" in url
                or any(c.isspace() for c in url)
            ):
                raise ValueError("invalid evidence URL")

    base = live.DEFAULT_LIVE_BASE_URL
    expected = {
        "events.json": write_json_text(
            live._live_feed(all_items, created_at=timestamp, feed_kind="events")
        ),
        "latest.json": write_json_text(
            live._live_feed(latest, created_at=timestamp, feed_kind="latest")
        ),
        "events.ndjson": write_ndjson_text(all_items),
        "index.html": live._index_html(latest, created_at=timestamp, base_url=base),
        "feed.json": write_json_text(live._json_feed(latest, feed_url=base + "/feed.json")),
        "rss.xml": live._rss(latest),
        "atom.xml": live._atom(latest, created_at=timestamp),
        "source-catalog.json": write_json_text(build_source_catalog(root, created_at=timestamp)),
    }
    for name in ("rss.xml", "atom.xml"):
        fromstring(expected[name])
    counts = read_json(target / "health.json")["source"]
    expected["health.json"] = write_json_text(
        live._health(
            created_at=timestamp, items=latest, artifact_summaries=summaries(expected), **counts
        )
    )
    expected["provenance.json"] = write_json_text(
        live._provenance(created_at=timestamp, artifact_summaries=summaries(expected))
    )
    for name, content in expected.items():
        if (target / name).read_bytes() != content.encode():
            raise ValueError(f"noncanonical public file: {name}")


def summaries(texts: dict[str, str]) -> list[dict]:
    return [live._artifact_summary(Path(name), texts[name]) for name in sorted(texts)]


if __name__ == "__main__":
    destination = Path(sys.argv[2])
    unpack(Path(sys.argv[1]), destination)
    check(Path.cwd(), destination)
