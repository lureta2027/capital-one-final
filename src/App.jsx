import { useState, useEffect, useCallback } from "react";
import BankStatements from "./BankStatements";
import CreditCard from "./CreditCard";
import { useAuth } from "react-oidc-context";
import {
  createBankAccount,
  depositMoney,
  withdrawMoney,
  getBankAccount,
  getSubAccounts,
  createSubAccount,
  getScheduledTransfers,
} from "./bankApi";
import ScheduledTransfers from "./scheduledTransfers";
import "./App.css";

function App() {
  const auth = useAuth();

  const [name, setName] = useState("");
  const [dob, setDob] = useState("");
  const [startingBalance, setStartingBalance] = useState("");

  const [depositAmount, setDepositAmount] = useState("");
  const [withdrawAmount, setWithdrawAmount] = useState("");

  const [subAccountName, setSubAccountName] = useState("Savings");
  const [subAccountBalance, setSubAccountBalance] = useState("0");

  const [account, setAccount] = useState(null);
  const [subAccounts, setSubAccounts] = useState([]);
  const [schedules, setSchedules] = useState([]);
  const [schedulesError, setSchedulesError] = useState("");
  const [activeTab, setActiveTab] = useState("banking");

  const [accountLoading, setAccountLoading] = useState(true);
  const [accountError, setAccountError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadAllData = useCallback(async (idToken, signal) => {
    const primary = await getBankAccount(idToken);
    if (signal?.aborted) return;
    setAccount(primary);
    if (primary) {
      const [subs, scheds] = await Promise.allSettled([
        getSubAccounts(idToken),
        getScheduledTransfers(idToken),
      ]);
      if (signal?.aborted) return;
      if (subs.status === "fulfilled") setSubAccounts(subs.value);
      if (scheds.status === "fulfilled") setSchedules(scheds.value);
      setSchedulesError(
        subs.status === "rejected" ? subs.reason.message
          : scheds.status === "rejected" ? scheds.reason.message
          : ""
      );
    } else {
      setSubAccounts([]);
      setSchedules([]);
    }
  }, []);

  useEffect(() => {
    if (!auth.isAuthenticated || !auth.user?.id_token) {
      setAccount(null);
      setSubAccounts([]);
      setSchedules([]);
      setAccountLoading(true);
      setAccountError("");
      return;
    }

    const controller = new AbortController();
    setAccount(null);
    setAccountLoading(true);
    setAccountError("");

    loadAllData(auth.user.id_token, controller.signal)
      .catch((error) => {
        if (!controller.signal.aborted) {
          console.error(error);
          setAccountError(error.message);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setAccountLoading(false);
      });

    return () => controller.abort();
  }, [auth.isAuthenticated, auth.user?.id_token, loadAllData]);

  async function createAccount(e) {
    e.preventDefault();
    const balanceCents = Math.round(Number(startingBalance) * 100);
    if (
      startingBalance.trim() === "" ||
      !Number.isSafeInteger(balanceCents) ||
      balanceCents < 0 ||
      balanceCents > 100000000
    ) {
      alert("Enter a valid starting balance.");
      return;
    }

    setSubmitting(true);
    try {
      await createBankAccount(auth.user.id_token, name, dob, balanceCents);
      await loadAllData(auth.user.id_token);
      setName("");
      setDob("");
      setStartingBalance("");
    } catch (error) {
      alert(error.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDeposit(e) {
    e.preventDefault();
    const amountCents = Math.round(Number(depositAmount) * 100);
    if (
      depositAmount.trim() === "" ||
      !Number.isSafeInteger(amountCents) ||
      amountCents <= 0 ||
      amountCents > 1000000
    ) {
      alert("Enter a valid deposit amount.");
      return;
    }

    setSubmitting(true);
    try {
      const result = await depositMoney(auth.user.id_token, amountCents);
      setDepositAmount("");
      await loadAllData(auth.user.id_token);
      alert(result.message);
    } catch (error) {
      alert(error.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleWithdraw(e) {
    e.preventDefault();
    const amountCents = Math.round(Number(withdrawAmount) * 100);
    if (
      withdrawAmount.trim() === "" ||
      !Number.isSafeInteger(amountCents) ||
      amountCents <= 0 ||
      amountCents > 1000000
    ) {
      alert("Enter a valid withdrawal amount.");
      return;
    }

    setSubmitting(true);
    try {
      const result = await withdrawMoney(auth.user.id_token, amountCents);
      setWithdrawAmount("");
      await loadAllData(auth.user.id_token);
      alert(result.message);
    } catch (error) {
      alert(error.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleCreateSubAccount(e) {
    e.preventDefault();
    const balanceCents = Math.round(Number(subAccountBalance) * 100);
    if (
      subAccountBalance.trim() === "" ||
      !Number.isSafeInteger(balanceCents) ||
      balanceCents < 0 ||
      balanceCents > 100000000
    ) {
      alert("Enter a valid starting balance.");
      return;
    }

    setSubmitting(true);
    try {
      const result = await createSubAccount(
        auth.user.id_token,
        subAccountName,
        balanceCents
      );
      setSubAccountName("");
      setSubAccountBalance("0");
      await loadAllData(auth.user.id_token);
      alert(result.message);
    } catch (error) {
      alert(error.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleLogout() {
    const cognitoDomain =
      "https://us-east-171o99wmqj.auth.us-east-1.amazoncognito.com";
    const clientId = "12nlo0ctilrhlgg3ajjpmupvtv";
    const logoutUrl = new URL(`${cognitoDomain}/logout`);
    logoutUrl.searchParams.set("client_id", clientId);
    logoutUrl.searchParams.set("logout_uri", window.location.origin + "/");

    await auth.removeUser();
    window.location.replace(logoutUrl.toString());
  }

  if (auth.isLoading) {
    return (
      <main className="banking-app">
        <p>Checking login...</p>
      </main>
    );
  }

  if (auth.error) {
    return (
      <main className="banking-app">
        <p>Login error: {auth.error.message}</p>
      </main>
    );
  }

  if (!auth.isAuthenticated) {
    return (
      <main className="banking-app banking-app--entry">
        <header className="dashboard-header">
          <h1>Capital One Banking Demo</h1>
          <p>Welcome to your online banking experience.</p>
          <button onClick={() => auth.signinRedirect()}>Log In / Sign Up</button>
        </header>
      </main>
    );
  }

  const allAccounts = account
    ? [
        { id: "PRIMARY", label: "Checking (Primary)", balanceCents: account.balanceCents },
        ...subAccounts.map((s) => ({
          id: s.accountId,
          label: s.accountName,
          balanceCents: s.balanceCents,
        })),
      ]
    : [];

  return (
    <main className="banking-app">
      <header className="dashboard-header">
        <h1>Capital One Banking Demo</h1>
        <p>Logged in as {auth.user?.profile.email}</p>
        <button className="button-secondary" onClick={handleLogout}>Log Out</button>
      </header>

      <nav className="nav-tabs" aria-label="Dashboard sections">
        {[
          ["banking", "Banking"],
          ...(account ? [["schedules", "Scheduled Transfers"], ["statements", "Bank Statements"]] : []),
          ["credit", "Credit Card"],
        ].map(([tab, label]) => (
          <button key={tab} type="button"
            className={activeTab === tab ? "tab-active" : ""}
            aria-pressed={activeTab === tab}
            onClick={() => setActiveTab(tab)}>
            {label}
          </button>
        ))}
      </nav>

      {activeTab === "credit" ? (
        <CreditCard />
      ) : accountLoading ? (
        <p>Loading your bank account...</p>
      ) : accountError ? (
        <section className="dashboard-panel">
          <h2>Unable to load your account</h2>
          <p>{accountError}</p>
          <button onClick={() => window.location.reload()}>Try Again</button>
        </section>
      ) : !account ? (
        <section className="dashboard-panel">
          <h2>Welcome! Let's Set Up Your Bank Account</h2>
          <p>Complete your information to open your first account.</p>
          <form onSubmit={createAccount}>
            <div className="form-field">
              <label htmlFor="full-name">Full Name</label>
              <input
                id="full-name"
                type="text"
                placeholder="Full name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
              />
            </div>
            <div className="form-field">
              <label htmlFor="dob">Date of Birth</label>
              <input
                id="dob"
                type="date"
                value={dob}
                max={new Date().toISOString().split("T")[0]}
                onChange={(e) => setDob(e.target.value)}
                required
              />
            </div>
            <div className="form-field">
              <label htmlFor="starting-balance">Starting Balance ($)</label>
              <input
                id="starting-balance"
                type="number"
                step="0.01"
                min="0"
                max="1000000"
                placeholder="100.00"
                value={startingBalance}
                onChange={(e) => setStartingBalance(e.target.value)}
                required
              />
            </div>
            <button type="submit" disabled={submitting}>
              {submitting ? "Creating Account..." : "Create Account"}
            </button>
          </form>
        </section>
      ) : (
        <section className="dashboard-panel">
          {activeTab === "banking" ? (
            <>
              <h2>Welcome Back, {account.fullName}!</h2>

              <div className="account-grid">
                {allAccounts.map(({ id, label, balanceCents }) => (
                  <div key={id} className="account-card">
                    <h3>{label}</h3>
                    <p>Available Balance</p>
                    <p className="account-balance">${(balanceCents / 100).toFixed(2)}</p>
                  </div>
                ))}
              </div>

              <h2>Open Additional Account</h2>
              <form onSubmit={handleCreateSubAccount} className="transaction-form">
                <input
                  type="text"
                  placeholder="Account name (e.g. Savings)"
                  aria-label="New account name"
                  value={subAccountName}
                  onChange={(e) => setSubAccountName(e.target.value)}
                  required
                />
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  max="1000000"
                  placeholder="Starting balance ($)"
                  aria-label="New account starting balance"
                  value={subAccountBalance}
                  onChange={(e) => setSubAccountBalance(e.target.value)}
                  required
                />
                <button type="submit" disabled={submitting}>
                  Open Account
                </button>
              </form>

              <h2>Deposit Money (Primary)</h2>
              <form onSubmit={handleDeposit} className="transaction-form">
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  max="10000"
                  placeholder="Amount ($)"
                  aria-label="Deposit amount"
                  value={depositAmount}
                  onChange={(e) => setDepositAmount(e.target.value)}
                  required
                />
                <button type="submit" disabled={submitting}>
                  Deposit
                </button>
              </form>

              <h2>Withdraw Money (Primary)</h2>
              <form onSubmit={handleWithdraw} className="transaction-form">
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  max="10000"
                  placeholder="Amount ($)"
                  aria-label="Withdrawal amount"
                  value={withdrawAmount}
                  onChange={(e) => setWithdrawAmount(e.target.value)}
                  required
                />
                <button type="submit" disabled={submitting}>
                  Withdraw
                </button>
              </form>
            </>
          ) : activeTab === "schedules" ? (
            <>
              {schedulesError && <p role="alert">{schedulesError}</p>}
              <ScheduledTransfers
                idToken={auth.user.id_token}
                accounts={allAccounts}
                schedules={schedules}
                onSchedulesChange={() => loadAllData(auth.user.id_token)}
              />
            </>
          ) : (
            <BankStatements key={auth.user.id_token} idToken={auth.user.id_token} />
          )}
        </section>
      )}

    </main>
  );
}

export default App;
