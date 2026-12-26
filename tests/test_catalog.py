# Runs on the Mac. AWS is faked, so nothing here signs in or reads a real secret.
import base64
import os

import pytest
from botocore.stub import Stubber

os.environ.update(
    AWS_DEFAULT_REGION="us-east-1",
    AWS_ACCESS_KEY_ID="fake",
    AWS_SECRET_ACCESS_KEY="fake",
    PASSWORD_PARAMETER="/test/catalog-password",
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


def test_asks_parameter_store_only_once():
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
