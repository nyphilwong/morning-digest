# Runs on the Mac. AWS is faked, so nothing here signs in or reads a real secret.
import base64
import os
import xml.etree.ElementTree as ET
from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest
from botocore.stub import Stubber

# Forget any real AWS sign-in from the terminal, so an expired one cannot break the tests.
for name in ("AWS_SESSION_TOKEN", "AWS_CREDENTIAL_EXPIRATION"):
    os.environ.pop(name, None)
os.environ.update(
    AWS_DEFAULT_REGION="us-east-1",
    AWS_ACCESS_KEY_ID="fake",
    AWS_SECRET_ACCESS_KEY="fake",
    PASSWORD_PARAMETER="/test/catalog-password",
    BUCKET_NAME="test-bucket",
)

import catalog


@pytest.fixture(autouse=True)
def parameter_store():
    """A fake Parameter Store. It answers one correct request and refuses anything else."""
    catalog.correct_password.cache_clear()
    with Stubber(catalog.ssm) as fake:
        fake.add_response(
            "get_parameter",
            {"Parameter": {"Name": "/test/catalog-password", "Value": "right:password"}},
            {"Name": "/test/catalog-password", "WithDecryption": True},
        )
        yield fake


def basic(text):
    return "Basic " + base64.b64encode(text.encode()).decode()


def status(authorization=None):
    headers = {} if authorization is None else {"authorization": authorization}
    return catalog.handler({"headers": headers, "rawPath": "/"}, None)["statusCode"]


def test_reads_the_password_from_parameter_store():
    assert catalog.correct_password() == "right:password"


def test_asks_parameter_store_only_once(monkeypatch):
    monkeypatch.setattr(catalog, "digest_files", lambda: [])
    assert status(basic("pwong:right:password")) == 200
    assert status(basic("pwong:right:password")) == 200


@pytest.mark.parametrize(
    "authorization",
    [basic("pwong:wrong"), basic("someone:right:password"), basic("pwong:"), basic("pwong")],
)
def test_refuses_wrong_credentials(authorization):
    assert status(authorization) == 401


@pytest.mark.parametrize(
    "authorization", [None, "", "Basic", "Basic not-base64!", "Basic é", "Bearer abc"]
)
def test_refuses_missing_or_malformed_header(authorization):
    assert status(authorization) == 401


def get(path):
    headers = {"authorization": basic("pwong:right:password")}
    return catalog.handler({"headers": headers, "rawPath": path}, None)


@pytest.fixture
def christmas(monkeypatch):
    monkeypatch.setattr(catalog, "today", lambda: date(2026, 12, 25))


def test_temporary_link_opens_one_file_for_five_minutes():
    link = urlsplit(catalog.temporary_link("digests/2026-12-25.epub"))
    settings = parse_qs(link.query)
    assert link.scheme == "https"
    assert link.hostname.startswith("test-bucket.s3.")
    assert link.path == "/digests/2026-12-25.epub"
    assert settings["X-Amz-Expires"] == ["300"]
    assert "X-Amz-Signature" in settings


# 2026-12-11 is exactly 14 days old, so it is the oldest issue still available.
@pytest.mark.parametrize("name", ["2026-12-25.epub", "2026-12-25.png", "2026-12-11.epub"])
def test_redirects_to_a_recent_file(christmas, name):
    response = get(f"/{name}")
    assert response["statusCode"] == 302
    assert urlsplit(response["headers"]["Location"]).path == f"/digests/{name}"


@pytest.mark.parametrize(
    "path",
    [
        "/2026-12-10.epub",
        "/2026-13-45.epub",
        "/2026-12-25.txt",
        "/access-check.txt",
        "/raw/2026-12-25.epub",
        "/../raw/2026-12-25.epub",
        "/2026-12-25.epub/",
        "/2026-12-25.epub\n",
    ],
)
def test_refuses_any_other_path(christmas, path):
    response = get(path)
    assert response["statusCode"] == 404
    assert "Location" not in response["headers"]


@pytest.mark.parametrize("files", [["digests/2026-12-25.epub", "digests/2026-12-25.png"], []])
def test_lists_the_files_in_digests(files):
    # S3 leaves "Contents" out of its answer when the folder is empty.
    answer = {"Contents": [{"Key": name} for name in files]} if files else {}
    with Stubber(catalog.s3) as fake:
        fake.add_response("list_objects_v2", answer, {"Bucket": "test-bucket", "Prefix": "digests/"})
        assert list(catalog.digest_files()) == files


def listed(monkeypatch, *names):
    """Opens the list with these files in digests/. Returns each issue's title and links."""
    monkeypatch.setattr(catalog, "digest_files", lambda: [f"digests/{name}" for name in names])
    response = get("/")
    assert response["statusCode"] == 200
    assert response["headers"]["Content-Type"].startswith("application/atom+xml")
    atom = "{http://www.w3.org/2005/Atom}"
    return [
        (entry.findtext(f"{atom}title"), [link.get("href") for link in entry.iter(f"{atom}link")])
        for entry in ET.fromstring(response["body"]).iter(f"{atom}entry")
    ]


def test_list_is_newest_first_with_covers(christmas, monkeypatch):
    names = ["2026-12-24.epub", "2026-12-24.png", "2026-12-25.epub", "2026-12-25.png"]
    assert listed(monkeypatch, *names) == [
        ("Morning Digest, Dec 25, 2026", ["/2026-12-25.epub", "/2026-12-25.png"]),
        ("Morning Digest, Dec 24, 2026", ["/2026-12-24.epub", "/2026-12-24.png"]),
    ]


def test_list_hides_issues_older_than_14_days(christmas, monkeypatch):
    issues = listed(monkeypatch, "2026-12-11.epub", "2026-12-10.epub")
    assert [title for title, _ in issues] == ["Morning Digest, Dec 11, 2026"]


def test_list_shows_a_book_without_a_cover_but_not_a_cover_without_a_book(christmas, monkeypatch):
    issues = listed(monkeypatch, "2026-12-25.epub", "2026-12-24.png")
    assert issues == [("Morning Digest, Dec 25, 2026", ["/2026-12-25.epub"])]


def test_list_ignores_other_files(christmas, monkeypatch):
    assert listed(monkeypatch, "access-check.txt", "2026-13-45.epub", "old/2026-12-25.epub") == []


def test_list_can_be_empty(christmas, monkeypatch):
    assert listed(monkeypatch) == []


def test_gives_no_link_without_signing_in(christmas):
    response = catalog.handler({"headers": {}, "rawPath": "/2026-12-25.epub"}, None)
    assert response["statusCode"] == 401
    assert "Location" not in response["headers"]
