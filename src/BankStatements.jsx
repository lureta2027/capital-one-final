import { useEffect, useRef, useState } from "react";
import { requestBankStatement } from "./bankApi";

export default function BankStatements({ idToken }) {
  const [today] = useState(() => new Date().toISOString().slice(0, 10));
  const [accounts, setAccounts] = useState([]);
  const [accountId, setAccountId] = useState("");
  const [startDate, setStartDate] = useState(today.slice(0, 8) + "01");
  const [endDate, setEndDate] = useState(today);
  const [status, setStatus] = useState("Loading accounts…");
  const [error, setError] = useState("");
  const [jobId, setJobId] = useState("");
  const [busy, setBusy] = useState(false);
  const generation = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    requestBankStatement(idToken, "/accounts", { signal: controller.signal })
      .then(({ accounts }) => {
        if (controller.signal.aborted) return;
        setAccounts(accounts);
        setAccountId(accounts[0]?.id || "");
        setStatus(accounts.length ? "" : "No statement accounts are available.");
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        setStatus("");
        setError(error.message);
      });
    return () => {
      controller.abort();
      generation.current?.abort();
    };
  }, [idToken]);

  async function generate(event) {
    event.preventDefault();
    const controller = new AbortController();
    const { signal } = controller;
    generation.current = controller;
    setBusy(true);
    setError("");
    setJobId("");
    setStatus("Generating statement…");
    try {
      const { jobId } = await requestBankStatement(idToken, "", {
        signal,
        body: { accountId, startDate, endDate },
      });
      const deadline = Date.now() + 305_000;
      while (Date.now() < deadline) {
        await new Promise((resolve) => window.setTimeout(resolve, 3000));
        if (signal.aborted) return;
        const result = await requestBankStatement(idToken, `/${jobId}`, { signal });
        if (result.status === "ready") {
          setJobId(jobId);
          setStatus("Your statement is ready.");
          return;
        }
        if (result.status === "failed") {
          throw new Error("The statement could not be generated. Please try again.");
        }
      }
      throw new Error("The statement took too long to generate. Please try again.");
    } catch (error) {
      if (!signal.aborted) {
        setStatus("");
        setError(error.message);
      }
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }

  async function download() {
    const controller = new AbortController();
    generation.current = controller;
    setError("");
    setBusy(true);
    try {
      const result = await requestBankStatement(idToken, `/${jobId}`, { signal: controller.signal });
      if (result.status !== "ready") throw new Error("Generate a new statement to download it.");
      if (!controller.signal.aborted) window.location.assign(result.downloadUrl);
    } catch (error) {
      if (!controller.signal.aborted) setError(error.message);
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <section className="bank-statements" aria-labelledby="bank-statements-title">
      <h2 id="bank-statements-title">Bank Statements</h2>
      <p>Choose an account and date range to download a PDF statement.</p>
      {accounts.length > 0 && (
        <form onSubmit={generate} onChange={() => {
          setJobId("");
          setStatus("");
          setError("");
        }}>
          <div className="form-field">
            <label htmlFor="statement-account">Account</label>
            <select id="statement-account" disabled={busy} value={accountId}
              onChange={(event) => setAccountId(event.target.value)}>
              {accounts.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
            </select>
          </div>
          <div className="statement-dates">
            <div className="form-field">
              <label htmlFor="statement-start">Start date (UTC)</label>
              <input id="statement-start" type="date" value={startDate} max={endDate || today}
                disabled={busy} required onChange={(event) => setStartDate(event.target.value)} />
            </div>
            <div className="form-field">
              <label htmlFor="statement-end">End date (UTC)</label>
              <input id="statement-end" type="date" value={endDate} min={startDate} max={today}
                disabled={busy} required onChange={(event) => setEndDate(event.target.value)} />
            </div>
          </div>
          <div className="statement-actions">
            <button type="submit" disabled={busy}>Generate PDF</button>
            {jobId && <button type="button" disabled={busy} onClick={download}>Download PDF</button>}
          </div>
        </form>
      )}
      {status && <p role="status">{status}</p>}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
