import base64
import hmac
import os
import re
from datetime import UTC, date, datetime
from functools import cache

import boto3
from botocore.config import Config

USERNAME = "pwong"
PASSWORD_PARAMETER = os.environ["PASSWORD_PARAMETER"]
BUCKET = os.environ["BUCKET_NAME"]
KEEP_DAYS = 14
LINK_SECONDS = 300
ISSUE_PATH = re.compile(r"/([0-9]{4}-[0-9]{2}-[0-9]{2})\.(epub|png)")

ssm = boto3.client("ssm", region_name="us-east-1")
s3 = boto3.client("s3", region_name="us-east-1", config=Config(signature_version="s3v4"))


@cache  # Remembers the answer, so each running copy of the Lambda asks AWS only once.
def correct_password():
    return ssm.get_parameter(Name = PASSWORD_PARAMETER, WithDecryption = True)["Parameter"]["Value"]


def signed_in(event):
    # The Kindle sends "Basic " followed by base64 of "username:password".
    scheme, _, encoded = event["headers"].get("authorization", "").partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        given = base64.b64decode(encoded, validate=True)
    except ValueError:
        return False
    expected = f"{USERNAME}:{correct_password()}".encode()
    # Takes the same time however much of the password is right, so timing gives no hints.
    return hmac.compare_digest(given, expected)


def today():
    return datetime.now(UTC).date()


def is_recent(day):
    try:
        return (today() - date.fromisoformat(day)).days <= KEEP_DAYS
    except ValueError:
        return False


def temporary_link(key):
    params = {"Bucket": BUCKET, "Key": key}
    return s3.generate_presigned_url("get_object", Params = params, ExpiresIn = LINK_SECONDS)


def respond(status, body, **headers):
    return {"statusCode": status, "headers": {"Content-Type": "text/plain", **headers}, "body": body}


def handler(event, context):
    if not signed_in(event):
        return respond(401, "sign in first\n", **{"WWW-Authenticate": 'Basic realm="Morning Digest"'})

    path = event["rawPath"]
    if path == "/":
        return respond(200, "signed in\n")

    issue = ISSUE_PATH.fullmatch(path)
    if issue and is_recent(issue[1]):
        return respond(302, "", Location=temporary_link("digests" + path))
    return respond(404, "not found\n")
