import json
import os

from dotenv import load_dotenv

from lambda_function import lambda_handler
from datetime import datetime, timezone


### Context object for local testing ###
class Context:
    def __init__(self):
        self.function_name = "FunctionName"
        self.function_version = "1"
        self.memory_limit_in_mb = 128
        self.log_stream_name = "log_stream_name"
        self.aws_request_id = "aws_request_id"
        self.get_remaining_time_in_millis = lambda: 1000


# Setup the local env vars
load_dotenv()
x_api_key = os.environ.get("X_API_KEY")
nasa_api_key = os.environ.get("NASA_API_KEY", "DEMO_KEY")
date_param_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")


# Construct events
event = {
    "version": "2.0",
    "routeKey": "$default",
    "rawPath": "/path/to/resource",
    "rawQueryString": "parameter1=value1&parameter1=value2&parameter2=value",
    "cookies": ["cookie1", "cookie2"],
    "headers": {
        "Header1": "value1",
        "Header2": "value1,value2",
        "X-Source": "APIGateway",
        "x-api-key": x_api_key,
    },
    "queryStringParameters": {
        "someDate": date_param_str,
    },
    "requestContext": {
        "accountId": "123456789012",
        "apiId": "api-id",
        "authentication": {
            "clientCert": {
                "clientCertPem": "CERT_CONTENT",
                "subjectDN": "www.example.com",
                "issuerDN": "Example issuer",
                "serialNumber": "a1:a1:a1:a1:a1:a1:a1:a1:a1:a1:a1:a1:a1:a1:a1:a1",
                "validity": {
                    "notBefore": "May 28 12:30:02 2019 GMT",
                    "notAfter": "Aug  5 09:36:04 2021 GMT",
                },
            }
        },
        "domainName": "id.execute-api.us-east-1.amazonaws.com",
        "domainPrefix": "id",
        "http": {
            "method": "POST",
            "path": "/path/to/resource",
            "protocol": "HTTP/1.1",
            "sourceIp": "192.168.0.1/32",
            "userAgent": "agent",
        },
        "requestId": "id",
        "routeKey": "$default",
        "stage": "$default",
        "time": "12/Mar/2020:19:03:58 +0000",
        "timeEpoch": 1583348638390,
    },
    "body": {
        "key1": "value1",
        "key2": "value2",
        "key3": "value3",
    },
    "pathParameters": {"parameter1": "value1"},
    "isBase64Encoded": True,
    "stageVariables": {"stageVariable1": "value1", "stageVariable2": "value2"},
}


# For debugging
context = Context()
print(f"event: {event}")

try:
    resp = lambda_handler(event, context)
    print("##################### DEBUG LAMBDA #####################")

    for k in resp:
        if k == "body":
            body = json.loads(resp[k])
            print(f"{k}: {json.dumps(body, indent=2)}")
        else:
            print(f"{k}: {resp[k]}")
except Exception as e:
    print("##################### ERROR #####################")
    print(f"Error type: {type(e).__name__}")
    print(f"Error message: {e!s}")
    import traceback

    print(traceback.format_exc())

