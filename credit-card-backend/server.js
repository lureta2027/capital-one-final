
require("dotenv").config();

const express = require("express");
const crypto = require("crypto");
const db = require("./dynamodb");

const { CognitoJwtVerifier } = require("aws-jwt-verify");

const verifier = CognitoJwtVerifier.create({
    userPoolId: process.env.COGNITO_USER_POOL_ID,
    tokenUse: null,
    clientId: process.env.COGNITO_CLIENT_ID
});

const {
    GetCommand,
    PutCommand,
    UpdateCommand
} = require("@aws-sdk/lib-dynamodb");

const app = express();
app.use(express.json());

const TABLE = process.env.TABLE_NAME;

// Health check
app.get("/health", (req, res) => {
    res.json({ status: "running" });
});

app.use("/credit-cards", async (req, res, next) => {
    const auth = req.headers.authorization;

    if (!auth || !auth.startsWith("Bearer ")) {
        return res.status(401).json({
            error: "Authentication required"
        });
    }

    try {
        const payload = await verifier.verify(auth.slice(7));

        if (!payload.sub ||
            !["id", "access"].includes(payload.token_use)) {
            return res.status(401).json({
                error: "Invalid token"
            });
        }

        req.userId = payload.sub;
        next();
    } catch (error) {
        res.status(401).json({
            error: "Invalid or expired token"
        });
    }
});

app.use("/credit-cards/:userId", (req, res, next) => {
    if (req.params.userId !== req.userId) {
        return res.status(403).json({
            error: "Access denied"
        });
    }

    next();
});

// Apply for a credit card
app.post("/credit-cards", async (req, res) => {
    const userId = req.userId;

    if (typeof userId !== "string" || !userId.trim()) {
        return res.status(400).json({
            error: "Valid userId is required"
        });
    }

    const card = {
        userId,
        cardLastFour: crypto.randomInt(1000, 10000).toString(),
        creditLimit: 200000,
        balance: 0,
        locked: false,
        createdAt: new Date().toISOString()
    };

    try {
        await db.send(new PutCommand({
            TableName: TABLE,
            Item: card,
            ConditionExpression: "attribute_not_exists(userId)"
        }));

        res.status(201).json(card);
    } catch (error) {
        if (error.name === "ConditionalCheckFailedException") {
            return res.status(409).json({
                error: "Credit card already exists"
            });
        }

        res.status(500).json({ error: "Failed to create card" });
    }
});

// View credit card
app.get("/credit-cards/:userId", async (req, res) => {
    try {
        const result = await db.send(new GetCommand({
            TableName: TABLE,
            Key: { userId: req.params.userId }
        }));

        if (!result.Item) {
            return res.status(404).json({
                error: "Credit card not found"
            });
        }

        res.json({
            ...result.Item,
            availableCredit:
                result.Item.creditLimit - result.Item.balance
        });
    } catch (error) {
        res.status(500).json({ error: "Failed to retrieve card" });
    }
});

// Make a simulated purchase
app.post("/credit-cards/:userId/purchase", async (req, res) => {
    const { amount } = req.body;

    if (!Number.isSafeInteger(amount) || amount <= 0 || amount > 200000) {
        return res.status(400).json({ error: "Invalid amount" });
    }

    try {
        const result = await db.send(new UpdateCommand({
            TableName: TABLE,
            Key: { userId: req.params.userId },
            UpdateExpression: "SET balance = balance + :amount",
            ConditionExpression:
                "attribute_exists(userId) AND locked = :false AND balance <= :maximum",
            ExpressionAttributeValues: {
                ":amount": amount,
                ":false": false,
                ":maximum": 200000 - amount
            },
            ReturnValues: "ALL_NEW"
        }));

        res.json(result.Attributes);
    } catch (error) {
        if (error.name === "ConditionalCheckFailedException") {
            return res.status(400).json({
                error: "Card unavailable or insufficient credit"
            });
        }

        res.status(500).json({ error: "Purchase failed" });
    }
});

// Make a simulated payment
app.post("/credit-cards/:userId/payment", async (req, res) => {
    const { amount } = req.body;

    if (!Number.isSafeInteger(amount) || amount <= 0) {
        return res.status(400).json({ error: "Invalid amount" });
    }

    try {
        const result = await db.send(new UpdateCommand({
            TableName: TABLE,
            Key: { userId: req.params.userId },
            UpdateExpression: "SET balance = balance - :amount",
            ConditionExpression:
                "attribute_exists(userId) AND balance >= :amount",
            ExpressionAttributeValues: {
                ":amount": amount
            },
            ReturnValues: "ALL_NEW"
        }));

        res.json(result.Attributes);
    } catch (error) {
        if (error.name === "ConditionalCheckFailedException") {
            return res.status(400).json({
                error: "Card not found or payment exceeds balance"
            });
        }

        res.status(500).json({ error: "Payment failed" });
    }
});

// Lock or unlock credit card
app.patch("/credit-cards/:userId/lock", async (req, res) => {
    const { locked } = req.body;

    if (typeof locked !== "boolean") {
        return res.status(400).json({
            error: "locked must be a boolean"
        });
    }

    try {
        const result = await db.send(new UpdateCommand({
            TableName: TABLE,
            Key: { userId: req.params.userId },
            UpdateExpression: "SET locked = :locked",
            ConditionExpression: "attribute_exists(userId)",
            ExpressionAttributeValues: {
                ":locked": locked
            },
            ReturnValues: "ALL_NEW"
        }));

        res.json(result.Attributes);
    } catch (error) {
        if (error.name === "ConditionalCheckFailedException") {
            return res.status(404).json({
                error: "Credit card not found"
            });
        }

        res.status(500).json({ error: "Failed to update card" });
    }
});

app.listen(process.env.PORT || 3000, "127.0.0.1", () => {
    console.log("Credit card backend running on port 3000");
});
