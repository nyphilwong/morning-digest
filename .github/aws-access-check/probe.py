# Temporary Lambda code. Tries what the catalog role should and should not do.
# Its address is public, so it returns only pass or fail, never values or error details.
import os
import urllib.error
import urllib.request

import boto3
from botocore.exceptions import ClientError

BUCKET = os.environ["BUCKET_NAME"]
PASSWORD = os.environ["PASSWORD_PARAMETER"]
TEST_FILE = "digests/access-check.txt"

s3 = boto3.client("s3")
ssm = boto3.client("ssm")


def open_temporary_link():
    link = s3.generate_presigned_url(
        "get_object", Params={"Bucket": BUCKET, "Key": TEST_FILE}, ExpiresIn=60
    )
    with urllib.request.urlopen(link, timeout=3) as response:
        response.read()


def attempt(label, action):
    try:
        action()
        return "allowed"
    except ClientError as error:
        if error.response["Error"]["Code"] in ("AccessDenied", "AccessDeniedException"):
            return "refused"
        print(f"{label}: {error}")
    except urllib.error.URLError as error:
        print(f"{label}: {error}")
    return "error"


def handler(event, context):
    account = context.invoked_function_arn.split(":")[4]
    gemini_key = PASSWORD.replace("catalog-password", "gemini-api-key")

    checks = [
        ("allowed", "list digests/", lambda: s3.list_objects_v2(Bucket=BUCKET, Prefix="digests/")),
        ("allowed", "read digests/", lambda: s3.get_object(Bucket=BUCKET, Key=TEST_FILE)),
        ("allowed", "download by temporary link", open_temporary_link),
        ("allowed", "read the catalog password", lambda: ssm.get_parameter(Name=PASSWORD, WithDecryption=True)),
        ("refused", "list raw/", lambda: s3.list_objects_v2(Bucket=BUCKET, Prefix="raw/")),
        ("refused", "read raw/", lambda: s3.get_object(Bucket=BUCKET, Key="raw/access-check.txt")),
        ("refused", "write digests/", lambda: s3.put_object(Bucket=BUCKET, Key=TEST_FILE, Body=b"probe")),
        ("refused", "delete a digest", lambda: s3.delete_object(Bucket=BUCKET, Key=TEST_FILE)),
        ("refused", "read the Gemini key", lambda: ssm.get_parameter(Name=gemini_key, WithDecryption=True)),
        ("refused", "read Terraform's state", lambda: s3.get_object(
            Bucket=f"cloud-infra-tfstate-{account}", Key="state/terraform.tfstate")),
    ]

    lines = []
    passed = True
    for expected, label, action in checks:
        result = attempt(label, action)
        passed = passed and result == expected
        lines.append(f"{'ok  ' if result == expected else 'FAIL'}  {label}: {result}")

    print("probe finished:", "all passed" if passed else "some failed")
    return {
        "statusCode": 200 if passed else 500,
        "headers": {"Content-Type": "text/plain"},
        "body": "\n".join(lines) + "\n",
    }
