
const API_URL = "https://ufauqp5aw3.execute-api.us-east-1.amazonaws.com";

export async function createBankAccount(idToken, fullName, dob, balanceCents) {
  const response = await fetch(`${API_URL}/accounts`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${idToken}`,
    },
    body: JSON.stringify({
        fullName,
        dob,
        balanceCents
    }),
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.error || data.message || "Request failed");
  }

  return data;
}

export async function depositMoney(idToken, amountCents) {
  const response = await fetch(`${API_URL}/deposits`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${idToken}`,
    },
    body: JSON.stringify({
      amountCents,
      transactionId: crypto.randomUUID(),
    }),
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.error || data.message || "Deposit failed");
  }

  return data;
}

export async function withdrawMoney(idToken, amountCents) {
  const response = await fetch(`${API_URL}/withdrawals`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${idToken}`,
    },
    body: JSON.stringify({
      amountCents,
      transactionId: crypto.randomUUID(),
    }),
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.error || data.message || "Withdrawal failed");
  }

  return data;
}


export async function getBankAccount(idToken) {
  const response = await fetch(`${API_URL}/accounts`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${idToken}`,
    },
  });

  const data = await response.json();

  if (response.status === 404) {
    return null;
  }

  if (!response.ok) {
    throw new Error(data.error || "Could not load account");
  }

  return data;
}

export async function getSubAccounts(idToken) {
  const response = await fetch(`${API_URL}/sub-accounts`, {
    method: "GET",
    headers: { Authorization: `Bearer ${idToken}` },
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "Could not load additional accounts");
  }
  return data.subAccounts || [];
}

export async function createSubAccount(idToken, accountName, balanceCents) {
  const response = await fetch(`${API_URL}/sub-accounts`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${idToken}`,
    },
    body: JSON.stringify({ accountName, balanceCents }),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || data.message || "Could not create account");
  }
  return data;
}

export async function getScheduledTransfers(idToken) {
  const response = await fetch(`${API_URL}/scheduled-transfers`, {
    method: "GET",
    headers: { Authorization: `Bearer ${idToken}` },
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "Could not load scheduled transfers");
  }
  return data.schedules || [];
}

export async function createScheduledTransfer(idToken, payload) {
  const response = await fetch(`${API_URL}/scheduled-transfers`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${idToken}`,
    },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || data.message || "Could not create schedule");
  }
  return data;
}

export async function cancelScheduledTransfer(idToken, scheduleId) {
  const response = await fetch(`${API_URL}/scheduled-transfers/${scheduleId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${idToken}` },
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || data.message || "Could not cancel schedule");
  }
  return data;
}

export async function requestBankStatement(idToken, path = "", { body, signal } = {}) {
  const response = await fetch(`${API_URL}/bank-statements${path}`, {
    method: body ? "POST" : "GET",
    headers: {
      Authorization: `Bearer ${idToken}`,
      ...(body && { "Content-Type": "application/json" }),
    },
    body: body ? JSON.stringify(body) : undefined,
    signal,
  });
  const result = await response.json();
  if (!response.ok) {
    throw new Error(result.error || result.message || "Bank statements are unavailable.");
  }
  return result;
}
