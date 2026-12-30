"""Only run explicitly reviewed, read-only application scenarios."""

import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from star_test import HttpClient, HttpSettings
from star_test.support import authenticated


def configure(session, kind, name):
    if kind == "none":
        return
    value = os.environ.get("STAR_AUTH_VALUE", "")
    if not value or "\r" in value or "\n" in value:
        raise ValueError("Missing or invalid STAR_AUTH_VALUE")
    if kind == "bearer":
        authenticated(session, bearer=value)
    elif kind == "basic":
        if ":" not in value:
            raise ValueError("Basic requires user:password")
        session.auth = tuple(value.split(":", 1))
    elif kind in ("api-key", "cookie"):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name) or name.lower() in {
            "host",
            "content-length",
            "transfer-encoding",
            "connection",
            "cookie",
            "proxy-authorization",
        }:
            raise ValueError("Invalid auth name")
        if kind == "cookie":
            session.cookies.set(name, value)
        else:
            session.headers[name] = value
    else:
        raise ValueError("Unsupported authentication")


def validate_target(base):
    u = urlsplit(base)
    if (
        not u.hostname
        or u.username is not None
        or u.query
        or u.fragment
        or "\\" in base
        or (
            u.scheme != "https"
            and not (u.scheme == "http" and u.hostname in {"127.0.0.1", "localhost", "::1"})
        )
    ):
        raise ValueError(
            "Target must be HTTPS or local HTTP without credentials, query or fragment"
        )


# Loaded lazily so the adapter can also be tested in isolation.
def pytest_generate_tests(metafunc):
    if "case" in metafunc.fixturenames:
        config = json.loads(Path("reviewed.json").read_text(encoding="utf8"))
        metafunc.parametrize("case", config["cases"], ids=[c["id"] for c in config["cases"]])


def test_reviewed_get(case):
    cfg = json.loads(Path("reviewed.json").read_text(encoding="utf8"))
    base = os.environ[cfg["base_env"]]
    validate_target(base)
    with HttpClient(HttpSettings(base)) as client:
        configure(client.session, cfg["auth"], cfg["header"])
        response = client.request("GET", case["path"], params=case["query"], allow_redirects=False)
        assert response.status_code == case["status"]
        if case["contains"] and case["contains"] not in response.content.decode("utf8"):
            pytest.fail("Expected text not present", pytrace=False)
        if case["response_type"] in ("array", "string", "integer", "number", "boolean"):
            types = {
                "array": (list,),
                "string": (str,),
                "integer": (int,),
                "number": (float, int),
                "boolean": (bool,),
            }
            if type(response.json()) not in types[case["response_type"]]:
                pytest.fail("Response type mismatch", pytrace=False)
        if case["fields"] or case["required"] or case["response_type"] == "object":
            obj = response.json()
            if not isinstance(obj, dict) or not all(key in obj for key in case["required"]):
                pytest.fail("Required JSON fields missing", pytrace=False)
            for key, expected in case["fields"].items():
                if key not in obj or type(obj[key]) != type(expected) or obj[key] != expected:
                    pytest.fail("Business assertion failed for " + key, pytrace=False)
