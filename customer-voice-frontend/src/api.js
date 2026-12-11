const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || (import.meta.env.DEV ? "http://127.0.0.1:8000" : "")
).replace(/\/$/, "");

async function request(path, options = {}) {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 40000);
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        ...(window.sessionStorage.getItem("cakeai.telegramVoiceToken")
          ? { "X-Telegram-Voice-Token": window.sessionStorage.getItem("cakeai.telegramVoiceToken") }
          : {}),
        ...options.headers,
      },
    });
  } catch (error) {
    if (error.name === "AbortError") {
      throw new Error("CakeAI took too long to respond. Please check the backend and try again.");
    }
    throw new Error("Cannot reach CakeAI. Check that the backend is running and VITE_API_BASE_URL is correct.");
  } finally {
    window.clearTimeout(timeout);
  }

  let payload = {};
  try {
    payload = await response.json();
  } catch {
    if (response.ok) throw new Error("The CakeAI backend returned an unreadable response.");
  }
  if (!response.ok) {
    const detail = payload.detail;
    throw new Error(typeof detail === "string" ? detail : `CakeAI request failed (${response.status}).`);
  }
  return payload;
}

export function createConversation() {
  return request("/api/customer-voice/conversations", { method: "POST" });
}

export function sendMessage(conversationId, message) {
  return request(`/api/customer-voice/conversations/${encodeURIComponent(conversationId)}/messages`, {
    method: "POST",
    body: JSON.stringify({ message }),
  });
}

export function confirmOrder(conversationId, customization = {}) {
  return request(`/api/customer-voice/conversations/${encodeURIComponent(conversationId)}/confirm`, {
    method: "POST",
    body: JSON.stringify({ customer_confirmed: true, ...customization }),
  });
}

export function createDemoPaymentAttempt(conversationId, orderId) {
  return request(
    `/api/customer-voice/conversations/${encodeURIComponent(conversationId)}/orders/${encodeURIComponent(orderId)}/payment-attempt`,
    { method: "POST" },
  );
}

export function simulateDemoPayment(conversationId, orderId, paymentReference, outcome) {
  return request(
    `/api/customer-voice/conversations/${encodeURIComponent(conversationId)}/orders/${encodeURIComponent(orderId)}/payment-result`,
    {
      method: "POST",
      body: JSON.stringify({ payment_reference: paymentReference, outcome }),
    },
  );
}

export function getRecommendations(filters) {
  return request("/api/ml/recommend", {
    method: "POST",
    body: JSON.stringify(filters),
  });
}
