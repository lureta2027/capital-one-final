
import { useEffect, useState } from "react";
import { useAuth } from "react-oidc-context";
import {
  getCreditCard,
  createCreditCard,
  makePurchase,
  makePayment,
  setCardLocked,
} from "./creditCardApi";
import "./CreditCard.css";

function formatMoney(cents) {
  return (cents / 100).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
  });
}

export default function CreditCard() {
  const auth = useAuth();
  const idToken = auth.user?.id_token;
  const userId = auth.user?.profile.sub;

  const [card, setCard] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [purchaseAmount, setPurchaseAmount] = useState("");
  const [paymentAmount, setPaymentAmount] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  useEffect(() => {
    if (!idToken || !userId) return;

    let active = true;

    setLoading(true);
    setError("");
    setCard(null);

    getCreditCard(idToken, userId)
      .then((data) => {
        if (active) setCard(data);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [idToken, userId]);

  async function handleAction(action, message) {
    setBusy(true);
    setError("");
    setSuccess("");

    try {
      const updatedCard = await action();
      setCard(updatedCard);
      setSuccess(message);
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  function validateAmount(value) {
    const amount = Math.round(Number(value) * 100);

    if (!Number.isSafeInteger(amount) || amount <= 0) {
      setError("Please enter a valid amount.");
      setSuccess("");
      return null;
    }

    return amount;
  }

  async function handlePurchase(event) {
    event.preventDefault();

    const amount = validateAmount(purchaseAmount);
    if (amount === null) return;

    const completed = await handleAction(
      () => makePurchase(idToken, userId, amount),
      "Purchase successful!"
    );

    if (completed) setPurchaseAmount("");
  }

  async function handlePayment(event) {
    event.preventDefault();

    const amount = validateAmount(paymentAmount);
    if (amount === null) return;

    const completed = await handleAction(
      () => makePayment(idToken, userId, amount),
      "Payment successful!"
    );

    if (completed) setPaymentAmount("");
  }

  if (!idToken || !userId) return null;

  if (loading) {
    return <p>Loading credit card...</p>;
  }

  return (
    <section className="credit-card-section">
      <h2>My Credit Card</h2>

      {error && (
        <p className="cc-error" role="alert">{error}</p>
      )}

      {success && (
        <p className="cc-success" role="status">{success}</p>
      )}

      {!card ? (
        <div className="cc-application">
          <h3>Apply for a Credit Card</h3>
          <p>Get started with a simulated $2,000 credit limit.</p>

          <button
            disabled={busy}
            onClick={() =>
              handleAction(
                () => createCreditCard(idToken),
                "Credit card created successfully!"
              )
            }
          >
            {busy ? "Processing..." : "Apply Now"}
          </button>
        </div>
      ) : (
        <>
          <div className="cc-visual">
            <h3>Capital One</h3>
            <span>DEMO CREDIT CARD</span>

            <div className="cc-chip"></div>

            <div className="cc-number">
              •••• •••• •••• {card.cardLastFour}
            </div>

            <div className="cc-card-footer">
              <span>CREDIT CARD</span>
              <span>{card.locked ? "Locked" : "Active"}</span>
            </div>
          </div>

          <div className="cc-balances">
            <div>
              <p>Current Balance</p>
              <h3>{formatMoney(card.balance)}</h3>
            </div>

            <div>
              <p>Available Credit</p>
              <h3>
                {formatMoney(card.creditLimit - card.balance)}
              </h3>
            </div>

            <div>
              <p>Credit Limit</p>
              <h3>{formatMoney(card.creditLimit)}</h3>
            </div>
          </div>

          <div className="cc-utilization">
            <p>
              Credit Utilization:{" "}
              {((card.balance / card.creditLimit) * 100).toFixed(1)}%
            </p>

            <progress
              value={card.balance}
              max={card.creditLimit}
            />
          </div>

          <div className="cc-actions">
            <form onSubmit={handlePurchase}>
              <h3>Simulate Purchase</h3>

              <input
                type="number"
                min="0.01"
                step="0.01"
                placeholder="Amount ($)"
                aria-label="Purchase amount"
                value={purchaseAmount}
                onChange={(e) =>
                  setPurchaseAmount(e.target.value)
                }
                required
              />

              <button disabled={busy || card.locked}>
                Make Purchase
              </button>
            </form>

            <form onSubmit={handlePayment}>
              <h3>Make Payment</h3>

              <input
                type="number"
                min="0.01"
                step="0.01"
                placeholder="Amount ($)"
                aria-label="Payment amount"
                value={paymentAmount}
                onChange={(e) =>
                  setPaymentAmount(e.target.value)
                }
                required
              />

              <button disabled={busy || card.balance === 0}>
                Make Payment
              </button>
            </form>
          </div>

          <button
            className="cc-lock-button"
            disabled={busy}
            onClick={() =>
              handleAction(
                () =>
                  setCardLocked(idToken, userId, !card.locked),
                card.locked
                  ? "Card unlocked!"
                  : "Card locked!"
              )
            }
          >
            {card.locked ? "Unlock Credit Card" : "Lock Credit Card"}
          </button>
        </>
      )}
    </section>
  );
}

