"""Project-specific read contracts. The project adapter supplies a disposable URL."""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from star_test import HttpClient, HttpSettings, expect_json

cases = json.loads(Path("cases.json").read_text(encoding="utf8"))["contracts"]


@pytest.mark.parametrize("case", cases, ids=[case["path"] for case in cases])
def test_http_contract(case):
    base = os.environ[case["env"]]
    assert urlsplit(base).hostname == "127.0.0.1"
    assert case["path"].startswith("/") and not case["path"].startswith("//")
    with HttpClient(HttpSettings(base)) as client:
        response = client.request("GET", case["path"])
        assert response.status_code == case["status"]
        assert case.get("contains") or case.get("fields")
        if case.get("contains"):
            assert case["contains"] in response.content.decode("utf-8")
        if case.get("fields"):
            obj = expect_json(response)
            for key, value in case["fields"].items():
                assert key in obj and obj[key] == value
