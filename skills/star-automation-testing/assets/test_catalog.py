"""Self-contained example. No database, credentials or third-party service."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from star_test import HttpClient, HttpSettings, expect_json


class CatalogHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        found = self.path == "/v1/books/7"
        body = {"title": "Test Design", "available": True} if found else {"reason": "missing"}
        self.send_response(200 if found else 404)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())


@pytest.fixture(scope="module")
def catalog():
    with ThreadingHTTPServer(("127.0.0.1", 0), CatalogHandler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with HttpClient(HttpSettings(f"http://127.0.0.1:{server.server_port}/v1")) as client:
                yield client
        finally:
            server.shutdown()
            thread.join()


def test_book(catalog):
    book = expect_json(catalog.request("GET", "/books/7"), fields={"title": str, "available": bool})
    assert book["available"] is True


def test_unknown_book(catalog):
    error = expect_json(catalog.request("GET", "/books/8"), status=404, fields={"reason": str})
    assert error["reason"] == "missing"
