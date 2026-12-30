"""Generated site checks. No repository script or external resource is executed."""

import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from bs4 import BeautifulSoup

from star_test import HttpClient, HttpSettings

config = json.loads(Path("cases.json").read_text(encoding="utf8"))
root = Path(config["site"]).resolve()


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        name = unquote(urlsplit(self.path).path).lstrip("/") or "index.html"
        file = (root / name).resolve()
        if name not in config["files"] or not file.is_relative_to(root) or not file.is_file():
            self.send_error(404)
            return
        data = file.read_bytes()
        self.send_response(200)
        self.send_header(
            "Content-Type",
            "text/html; charset=utf-8" if name.endswith(".html") else "application/octet-stream",
        )
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture(scope="session")
def site():
    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with HttpClient(HttpSettings(f"http://127.0.0.1:{server.server_port}")) as client:
                yield client
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize("case", config["pages"], ids=lambda c: c["url"])
def test_document(site, case):
    response = site.request("GET", case["url"])
    assert response.status_code == 200
    doc = BeautifulSoup(response.content, "html.parser")
    assert doc.title and doc.title.get_text(strip=True)
    assert doc.body and doc.body.get_text(strip=True)
    assert doc.title.get_text(strip=True) == case["title"]
    for fragment in case["anchors"]:
        assert doc.find(id=fragment) or doc.find("a", attrs={"name": fragment}), fragment


# ASSET_TESTS
@pytest.mark.parametrize("case", config["assets"], ids=[c["url"] for c in config["assets"]])
def test_asset(site, case):
    response = site.request("GET", case["url"])
    assert response.status_code == 200 and response.content
    assert hashlib.sha256(response.content).hexdigest() == case["sha256"]
