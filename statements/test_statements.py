from datetime import date, datetime, timezone
from io import BytesIO
import json
import os
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

import boto3
from moto.server import ThreadedMotoServer
from pypdf import PdfReader

import api
import worker
from data import Accounts, period


class StatementTest(TestCase):
    @classmethod
    def setUpClass(cls):
        server = ThreadedMotoServer(ip_address="127.0.0.1", port=0, verbose=False)
        server.start()
        cls.addClassCleanup(server.stop)
        host, port = server.get_host_and_port()
        endpoint = f"http://{host}:{port}"
        env = patch.dict(os.environ, {
            "AWS_ACCESS_KEY_ID": "test",
            "AWS_SECRET_ACCESS_KEY": "test",
            "AWS_DEFAULT_REGION": "us-east-1",
            "AWS_ENDPOINT_URL_S3": endpoint,
            "AWS_ENDPOINT_URL_DYNAMODB": endpoint,
            "STATEMENT_BUCKET": "test-statement-bucket",
            "STATEMENT_CLUSTER": "statement-cluster",
            "TASK_DEFINITION": "statement-task:1",
            "TASK_SUBNETS": "subnet-test",
            "TASK_SECURITY_GROUP": "sg-test",
        })
        env.start()
        cls.addClassCleanup(env.stop)
        cls.s3 = boto3.client("s3")
        cls.s3.create_bucket(Bucket=os.environ["STATEMENT_BUCKET"])
        cls.db = boto3.resource("dynamodb")
        for table, key in [("BankAccounts", "userId"), ("BankSubAccounts", "accountId"),
                           ("TransactionEvents", "transactionId")]:
            fields = [{"AttributeName": key, "AttributeType": "S"}]
            configuration = {}
            if table == "BankSubAccounts":
                fields.append({"AttributeName": "userId", "AttributeType": "S"})
                configuration["GlobalSecondaryIndexes"] = [{
                    "IndexName": "userId-index",
                    "KeySchema": [{"AttributeName": "userId", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                }]
            cls.db.create_table(
                TableName=table, KeySchema=[{"AttributeName": key, "KeyType": "HASH"}],
                AttributeDefinitions=fields, BillingMode="PAY_PER_REQUEST", **configuration,
            )
        cls.subaccount = "aaaa0000-1111-4222-8333-444444444444"
        for owner, name in [("owner-a", "A & Family"), ("owner-b", "Other Owner")]:
            cls.db.Table("BankAccounts").put_item(Item={
                "userId": owner, "fullName": name, "balanceCents": 12345,
            })
        cls.db.Table("BankSubAccounts").put_item(Item={
            "accountId": cls.subaccount, "userId": "owner-a", "accountName": "Rainy day",
            "balanceCents": 500,
        })
        for event_id, owner, timestamp, cents in [
            ("in-range", "owner-a", "2026-01-01T00:00:00+00:00", 1234),
            ("out-of-range", "owner-a", "2026-01-02T00:00:00+00:00", 987654),
            ("other-owner", "owner-b", "2026-01-01T12:00:00+00:00", 876543),
            ("invalid-date", "owner-a", "unknown", 765432),
        ]:
            cls.db.Table("TransactionEvents").put_item(Item={
                "transactionId": event_id, "userId": owner, "createdAt": timestamp,
                "transactionType": "WITHDRAWAL", "amountCents": cents,
            })

    def request(self, subject, route, body=None, job_id=None, token_use="id"):
        result = api.lambda_handler({
            "routeKey": route,
            "requestContext": {"authorizer": {"jwt": {"claims": {"sub": subject, "token_use": token_use}}}},
            "body": json.dumps(body),
            "pathParameters": {"jobId": job_id},
        }, Mock())
        return result["statusCode"], json.loads(result["body"])

    def test_ownership_and_date_validation(self):
        with self.assertRaises(ValueError):
            period("2026-01-02", "2026-01-01")
        self.assertEqual(self.request("", "GET /bank-statements/accounts")[0], 401)
        self.assertEqual(self.request("owner-a", "GET /bank-statements/accounts", token_use="access")[0], 401)
        _, result = self.request("owner-a", "GET /bank-statements/accounts")
        self.assertEqual([account["id"] for account in result["accounts"]], ["primary", self.subaccount])
        _, result = self.request("owner-b", "GET /bank-statements/accounts")
        self.assertEqual([account["id"] for account in result["accounts"]], ["primary"])
        ecs = Mock()
        client = boto3.client
        with patch.object(api.boto3, "client", side_effect=lambda service, **kwargs: (
            ecs if service == "ecs" else client(service, **kwargs)
        )):
            status, _ = self.request("owner-b", "POST /bank-statements", {
                "accountId": self.subaccount, "startDate": "2026-01-01", "endDate": "2026-01-01",
            })
            self.assertEqual(status, 404)
            ecs.run_task.assert_not_called()

    def test_generation_and_download(self):
        ecs = Mock()
        ecs.run_task.return_value = {"tasks": [{"taskArn": "task-1"}]}
        ecs.describe_tasks.return_value = {"tasks": [{"lastStatus": "RUNNING"}]}
        client = boto3.client
        with patch.object(api.boto3, "client", side_effect=lambda service, **kwargs: (
            ecs if service == "ecs" else client(service, **kwargs)
        )):
            status, result = self.request("owner-a", "POST /bank-statements", {
                "accountId": "primary", "startDate": "2026-01-01", "endDate": "2026-01-01",
            })
            self.assertEqual(status, 202)
            job_id = result["jobId"]
            status_route = "GET /bank-statements/{jobId}"
            self.assertEqual(self.request("owner-a", status_route, job_id=job_id), (200, {"status": "pending"}))
            self.assertEqual(self.request("owner-b", status_route, job_id=job_id)[0], 404)
            command = ecs.run_task.call_args.kwargs["overrides"]["containerOverrides"][0]["command"]
            worker.main(*command)
            status, result = self.request("owner-a", status_route, job_id=job_id)
        self.assertEqual(status, 200)
        self.assertEqual(result["status"], "ready")
        signature = parse_qs(urlsplit(result["downloadUrl"]).query)
        self.assertEqual(signature["X-Amz-Expires"], ["300"])
        self.assertIn("X-Amz-Signature", signature)
        with urlopen(result["downloadUrl"], timeout=5) as downloaded:
            self.assertEqual(downloaded.headers["Content-Type"], "application/pdf")
            self.assertIn("attachment", downloaded.headers["Content-Disposition"])
            text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(downloaded.read())).pages)
        for expected in ["A & Family", "$123.45", "-$12.34", "Historical opening and closing balances", "1 account event"]:
            self.assertIn(expected, text)
        for excluded in ["Other Owner", "$9,876.54", "$8,765.43", "$7,654.32"]:
            self.assertNotIn(excluded, text)

    def test_empty_and_multipage_pdf(self):
        first = last = date(2026, 1, 1)
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        accounts = Accounts(self.db)
        account = accounts.account("owner-a", self.subaccount)
        rows, omitted = accounts.history("owner-a", self.subaccount, first, last)
        empty = PdfReader(BytesIO(worker.render(account, first, last, rows, omitted, now)))
        self.assertIn("No transactions are recorded", empty.pages[0].extract_text())
        rows = [(now, str(index), "DEPOSIT", 100) for index in range(80)]
        pages = PdfReader(BytesIO(worker.render(account, first, last, rows, 0, now))).pages
        self.assertGreater(len(pages), 1)
        self.assertIn("Transaction type", pages[1].extract_text())
