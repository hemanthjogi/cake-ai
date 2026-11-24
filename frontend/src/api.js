const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || (import.meta.env.DEV ? "http://localhost:8000" : "")
).replace(/\/$/, "");

async function request(path, { token, ...options } = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...options, headers });
  } catch {
    throw new Error("Cannot reach the CakeAI backend. Check that it is running and the API URL is correct.");
  }
  let payload = {};
  try {
    payload = await response.json();
  } catch {
    if (response.ok) {
      throw new Error("The backend returned an unreadable response.");
    }
  }
  if (!response.ok) {
    const detail = payload.detail;
    const message = typeof detail === "string" ? detail : detail?.message;
    throw new Error(message || `Request failed (${response.status}).`);
  }
  return payload;
}

export function login(username, password) {
  return request("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export function getHealth() {
  return request("/api/health");
}

export function getStats(token) {
  return request("/api/stats", { token });
}

export function getOrders(token, { search = "", status = [], limit = 50, skip = 0 } = {}) {
  const params = new URLSearchParams({ limit: String(limit), skip: String(skip) });
  if (search.trim()) params.set("search", search.trim());
  for (const value of Array.isArray(status) ? status : status ? [status] : []) {
    params.append("order_status", value);
  }
  return request(`/api/orders?${params}`, { token });
}

export function updateStatus(token, orderId, orderStatus) {
  return request(`/api/orders/${encodeURIComponent(orderId)}/status`, {
    method: "PATCH",
    token,
    body: JSON.stringify({ order_status: orderStatus }),
  });
}

export function getOrder(token, orderId) {
  return request(`/api/orders/${encodeURIComponent(orderId)}`, { token });
}

export function createTelegramRegistrationLink(token, orderId) {
  return request(`/api/orders/${encodeURIComponent(orderId)}/telegram-registration-link`, {
    method: "POST",
    token,
  });
}

export function retryTelegramNotification(token, orderId) {
  return request(`/api/orders/${encodeURIComponent(orderId)}/telegram-notification/retry`, {
    method: "POST",
    token,
  });
}

export function getUpcomingReminders(token) {
  return request("/api/ml/upcoming-reminders", { token });
}

export function sendRemindersDemo(token) {
  return request("/api/ml/send-reminders", { method: "POST", token });
}
