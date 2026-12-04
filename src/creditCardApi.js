
const API_URL =
  "https://ufauqp5aw3.execute-api.us-east-1.amazonaws.com";

async function request(idToken, path, method = "GET", body) {
  const response = await fetch(`${API_URL}${path}`, {
    method,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${idToken}`,
    },
    ...(body !== undefined && {
      body: JSON.stringify(body),
    }),
  });

  const data = await response.json();

  if (method === "GET" && response.status === 404) {
    return null;
  }

  if (!response.ok) {
    throw new Error(
      data.error || data.message || "Request failed"
    );
  }

  return data;
}

export function getCreditCard(idToken, userId) {
  return request(idToken, `/credit-cards/${userId}`);
}

export function createCreditCard(idToken) {
  return request(idToken, "/credit-cards", "POST", {});
}

export function makePurchase(idToken, userId, amount) {
  return request(
    idToken,
    `/credit-cards/${userId}/purchase`,
    "POST",
    { amount }
  );
}

export function makePayment(idToken, userId, amount) {
  return request(
    idToken,
    `/credit-cards/${userId}/payment`,
    "POST",
    { amount }
  );
}

export function setCardLocked(idToken, userId, locked) {
  return request(
    idToken,
    `/credit-cards/${userId}/lock`,
    "PATCH",
    { locked }
  );
}
