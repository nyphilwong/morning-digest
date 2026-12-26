import base64
import hmac
import os
from functools import cache

import boto3

USERNAME = "pwong"
PASSWORD_PARAMETER = os.environ["PASSWORD_PARAMETER"]

ssm = boto3.client("ssm", region_name="us-east-1")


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


def respond(status, body, **headers):
    return {"statusCode": status, "headers": {"Content-Type": "text/plain", **headers}, "body": body}


def handler(event, context):
    if not signed_in(event):
        return respond(401, "sign in first\n", **{"WWW-Authenticate": 'Basic realm="Morning Digest"'})
    return respond(200, "signed in\n")
