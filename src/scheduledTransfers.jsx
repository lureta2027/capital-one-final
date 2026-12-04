import { useState } from "react";
import { createScheduledTransfer, cancelScheduledTransfer } from "./bankApi";

function ScheduledTransfers({
  idToken,
  accounts,
  schedules,
  onSchedulesChange,
}) {
  const today = new Date().toISOString().split("T")[0];
  const defaultTz = Intl.DateTimeFormat().resolvedOptions().timeZone || "America/New_York";

  const [fromAccount, setFromAccount] = useState(accounts[0]?.id || "PRIMARY");
  const [toAccount, setToAccount] = useState(accounts[1]?.id || "");
  const [amount, setAmount] = useState("");
  const [frequency, setFrequency] = useState("DAILY");
  const [startDate, setStartDate] = useState(today);
  const [timezone, setTimezone] = useState(defaultTz);
  const [submitting, setSubmitting] = useState(false);

  function accountLabel(id) {
    const found = accounts.find((a) => a.id === id);
    return found ? found.label : id;
  }

  async function handleCreate(e) {
    e.preventDefault();
    const amountCents = Math.round(Number(amount) * 100);

    if (fromAccount === toAccount) {
      alert("Please choose two different accounts.");
      return;
    }
    if (amount.trim() === "" || !Number.isSafeInteger(amountCents) || amountCents <= 0 || amountCents > 1000000) {
      alert("Enter a valid amount between $0.01 and $10,000.00.");
      return;
    }

    setSubmitting(true);
    try {
      const result = await createScheduledTransfer(idToken, {
        fromAccount,
        toAccount,
        amountCents,
        frequency,
        startDate,
        timezone,
      });
      setAmount("");
      await onSchedulesChange();
      alert(result.message);
    } catch (error) {
      alert(error.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleCancel(scheduleId) {
    setSubmitting(true);
    try {
      const result = await cancelScheduledTransfer(idToken, scheduleId);
      await onSchedulesChange();
      alert(result.message);
    } catch (error) {
      alert(error.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="schedule-panel">
      <h2>Schedule a Recurring Transfer</h2>

      {accounts.length < 2 ? (
        <p>
          Open a second account (such as Savings) on the Banking tab first so
          you have two accounts to transfer between.
        </p>
      ) : (
        <form onSubmit={handleCreate}>
          <div className="form-field">
            <label htmlFor="from-account">From Account</label>
            <select
              id="from-account"
              value={fromAccount}
              onChange={(e) => setFromAccount(e.target.value)}
            >
              {accounts.map((acc) => (
                <option key={acc.id} value={acc.id}>
                  {acc.label} (${(acc.balanceCents / 100).toFixed(2)})
                </option>
              ))}
            </select>
          </div>

          <div className="form-field">
            <label htmlFor="to-account">To Account</label>
            <select
              id="to-account"
              value={toAccount}
              onChange={(e) => setToAccount(e.target.value)}
            >
              {accounts.map((acc) => (
                <option key={acc.id} value={acc.id}>
                  {acc.label} (${(acc.balanceCents / 100).toFixed(2)})
                </option>
              ))}
            </select>
          </div>

          <div className="form-field">
            <label htmlFor="schedule-amount">Amount ($)</label>
            <input
              id="schedule-amount"
              type="number"
              step="0.01"
              min="0.01"
              max="10000"
              placeholder="25.00"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              required
            />
          </div>

          <div className="form-field">
            <label htmlFor="frequency">Frequency</label>
            <select
              id="frequency"
              value={frequency}
              onChange={(e) => setFrequency(e.target.value)}
            >
              <option value="DAILY">Daily (9:00 AM)</option>
              <option value="WEEKLY">Weekly (9:00 AM)</option>
              <option value="MONTHLY">Monthly (9:00 AM)</option>
            </select>
          </div>

          <div className="form-field">
            <label htmlFor="start-date">Start Date</label>
            <input
              id="start-date"
              type="date"
              min={today}
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              required
            />
          </div>

          <div className="form-field">
            <label htmlFor="timezone">Timezone</label>
            <select
              id="timezone"
              value={timezone}
              onChange={(e) => setTimezone(e.target.value)}
            >
              <option value="America/New_York">Eastern (America/New_York)</option>
              <option value="America/Chicago">Central (America/Chicago)</option>
              <option value="America/Denver">Mountain (America/Denver)</option>
              <option value="America/Los_Angeles">Pacific (America/Los_Angeles)</option>
              <option value="UTC">UTC</option>
            </select>
          </div>

          <button type="submit" disabled={submitting}>
            {submitting ? "Scheduling..." : "Create Schedule"}
          </button>
        </form>
      )}

      <hr />

      <h2>Your Scheduled Transfers</h2>
      {schedules.length === 0 ? (
        <p>No scheduled transfers yet.</p>
      ) : (
        <div className="schedule-list">
          {schedules.map((s) => (
            <div key={s.scheduleId} className="schedule-item">
              <div>
                <strong>
                  {accountLabel(s.fromAccount)} → {accountLabel(s.toAccount)}
                </strong>
                <p>
                  ${(s.amountCents / 100).toFixed(2)} · {s.frequency} · Starts{" "}
                  {s.startDate} ({s.timezone})
                </p>
              </div>
              <div className="schedule-actions">
                <span className={`status-badge status-${s.status.toLowerCase()}`}>
                  {s.status}
                </span>
                {s.status === "ACTIVE" && (
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => handleCancel(s.scheduleId)}
                  >
                    Cancel
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

export default ScheduledTransfers;