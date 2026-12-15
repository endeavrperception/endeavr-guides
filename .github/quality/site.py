"""Build only the reviewed HTML files and exercise HTTP from loopback."""

from __future__ import annotations

import argparse
import hashlib
import http.client
import shutil
import threading
from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

PAGES = ["index.html", "handbook.html"]
LIMIT = 128 * 1024
OUT = Path("site")


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.ids: set[str] = set()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        data = dict(attrs)
        identifier = data.get("id")
        if identifier:
            if identifier in self.ids:
                raise ValueError(f"Duplicate id {identifier}")
            self.ids.add(identifier)
        for key in ("href", "src"):
            link = data.get(key)
            if link:
                self.links.append(link)


def check(pages: dict[str, Page]) -> None:
    for name, doc in pages.items():
        for tag in ("html", "title", "main", "h1"):
            if doc.tags.count(tag) != 1:
                raise ValueError(f"{name} requires one {tag}")
        for link in doc.links:
            dest = urlsplit(link)
            if dest.scheme in {"http", "https", "mailto", "tel", "data"} or dest.netloc:
                continue
            target = unquote(dest.path).removeprefix("./") or name
            if dest.scheme or target not in pages:
                raise ValueError(f"Unpublished local link in {name}: {link}")
            if dest.fragment and unquote(dest.fragment) not in pages[target].ids:
                raise ValueError(f"Missing anchor in {name}: {link}")


def build() -> None:
    docs = {}
    for filename in PAGES:
        path = Path(filename)
        if path.is_symlink() or path.stat().st_size > LIMIT:
            raise ValueError(f"Link or size budget violation: {path}")
        doc = Page()
        doc.feed(path.read_text(encoding="utf-8"))
        doc.close()
        docs[path.name] = doc
    check(docs)
    OUT.mkdir(exist_ok=True)
    if {p.name for p in OUT.iterdir()} - set(docs):
        raise ValueError("Unexpected output in site/")
    for filename in PAGES:
        dest = OUT / Path(filename).name
        if dest.is_symlink():
            raise ValueError("Linked output is not allowed")
        shutil.copyfile(filename, dest)


def smoke() -> None:
    handler = partial(SimpleHTTPRequestHandler, directory=str(OUT))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for filename in PAGES:
                path = OUT / Path(filename).name
                connection = http.client.HTTPConnection(
                    "127.0.0.1", server.server_port, timeout=3
                )
                connection.request("GET", "/" + path.name)
                response = connection.getresponse()
                body = response.read()
                connection.close()
                if (
                    response.status != 200
                    or response.headers.get_content_type() != "text/html"
                ):
                    raise ValueError(f"HTTP check failed for {path}")
                if (
                    len(body) > LIMIT
                    or hashlib.sha256(body).digest()
                    != hashlib.sha256(path.read_bytes()).digest()
                ):
                    raise ValueError(f"Unexpected HTTP payload for {path}")
        finally:
            server.shutdown()
            thread.join(timeout=3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    if not parser.parse_args().smoke:
        build()
    smoke()
