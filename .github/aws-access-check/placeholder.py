# Stands in until the real catalog code is written.
def handler(event, context):
    return {
        "statusCode": 503,
        "headers": {"Content-Type": "text/plain"},
        "body": "not deployed yet\n",
    }
