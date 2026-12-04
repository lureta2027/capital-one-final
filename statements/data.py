from datetime import date, datetime, timezone
import hashlib
from uuid import UUID

from boto3.dynamodb.conditions import Attr, Key


def identifier(value):
    if not isinstance(value, str) or len(value) != 36 or str(UUID(value)) != value:
        raise ValueError("Invalid identifier")
    return value


def period(start, end):
    if not isinstance(start, str) or not isinstance(end, str):
        raise ValueError("A start date and end date are required.")
    first, last = (date.fromisoformat(value) for value in (start, end))
    if (first.isoformat() != start or last.isoformat() != end
            or not first <= last <= datetime.now(timezone.utc).date()
            or (last - first).days >= 366):
        raise ValueError("Choose a date range of up to 366 days ending today or earlier.")
    return first, last


def job_prefix(subject, job_id):
    owner = hashlib.sha256(subject.encode()).hexdigest()
    return f"statements/{owner}/{identifier(job_id)}"


class Accounts:
    def __init__(self, db):
        self.primary = db.Table("BankAccounts")
        self.subaccounts = db.Table("BankSubAccounts")
        self.events = db.Table("TransactionEvents")

    def account(self, subject, account_id):
        primary = self.primary.get_item(Key={"userId": subject}, ConsistentRead=True).get("Item")
        if primary is None:
            return None
        if account_id == "primary":
            return {**primary, "accountName": "My Bank Account"}
        item = self.subaccounts.get_item(
            Key={"accountId": identifier(account_id)}, ConsistentRead=True
        ).get("Item")
        if item is None or item.get("userId") != subject:
            return None
        return {**item, "fullName": primary["fullName"]}

    def options(self, subject):
        if self.account(subject, "primary") is None:
            return []
        accounts = [{"id": "primary", "name": "My Bank Account"}]
        query = {
            "IndexName": "userId-index",
            "KeyConditionExpression": Key("userId").eq(subject),
            "ProjectionExpression": "accountId, accountName",
        }
        while True:
            page = self.subaccounts.query(**query)
            accounts.extend({"id": row["accountId"], "name": row["accountName"]} for row in page["Items"])
            if "LastEvaluatedKey" not in page:
                return accounts
            query["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def history(self, subject, account_id, first, last):
        rows = []
        query = {
            "FilterExpression": Attr("userId").eq(subject),
            "Select": "SPECIFIC_ATTRIBUTES",
            "ProjectionExpression": "userId, transactionId, createdAt, transactionType, amountCents, accountId",
            "ConsistentRead": True,
        }
        omitted = 0
        for _ in range(20):
            page = self.events.scan(**query)
            for row in page["Items"]:
                kind = row.get("transactionType")
                recorded_account = row.get("accountId")
                if recorded_account is None and kind in ("DEPOSIT", "WITHDRAWAL"):
                    recorded_account = "primary"
                if recorded_account != account_id:
                    continue
                try:
                    occurred = datetime.fromisoformat(row["createdAt"])
                    amount = row["amountCents"]
                    if occurred.utcoffset() is None or amount != int(amount):
                        raise ValueError("Invalid event fields")
                    occurred = occurred.astimezone(timezone.utc)
                except (KeyError, TypeError, ValueError, OverflowError):
                    omitted += 1
                    continue
                if first <= occurred.date() <= last:
                    rows.append((occurred, row["transactionId"], kind or "Type unavailable", int(amount)))
                    if len(rows) > 5000:
                        raise ValueError("Too many transactions. Choose a shorter date range.")
            if "LastEvaluatedKey" not in page:
                return sorted(rows), omitted
            query["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        raise ValueError("Transaction history exceeds the statement scan limit.")
