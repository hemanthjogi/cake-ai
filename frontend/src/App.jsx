import { useCallback, useEffect, useMemo, useState } from "react";
import {
  createTelegramRegistrationLink,
  getHealth,
  getOrder,
  getOrders,
  getStats,
  getUpcomingReminders,
  login,
  retryTelegramNotification,
  sendRemindersDemo,
  updateStatus,
} from "./api.js";

const STATUS_LABELS = {
  new: "New",
  preparing: "Preparing",
  ready: "Ready",
  completed: "Completed",
  cancelled: "Cancelled",
};

const PAYMENT_STATUS_LABELS = {
  paid: "Paid",
  pending: "Pending",
  failed: "Failed",
};

const STATUS_OPTIONS = ["preparing", "ready", "completed", "cancelled"];

function CakeMark() {
  return (
    <svg viewBox="0 0 42 42" aria-hidden="true">
      <path d="M8 24h26l-3 12H11L8 24Z" />
      <path d="M11 24c0-3 2-5 5-5 1-5 9-5 10 0 4 0 6 2 6 5" />
      <path d="M17 11c0-2 2-3 2-5M25 12c0-2 2-3 2-5" />
    </svg>
  );
}

function Icon({ name }) {
  const paths = {
    overview: <><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /></>,
    orders: <><path d="M4 5h16M4 11h16M4 17h10" /><circle cx="18" cy="17" r="3" /></>,
    history: <><path d="M3 11a8 8 0 1 1 2 6" /><path d="M3 4v7h7M12 7v5l3 2" /></>,
    search: <><circle cx="10.5" cy="10.5" r="6.5" /><path d="m16 16 4 4" /></>,
    close: <><path d="m6 6 12 12M18 6 6 18" /></>,
    arrow: <><path d="M4 12h15M13 6l6 6-6 6" /></>,
  };
  return (
    <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {paths[name]}
    </svg>
  );
}

function LoginScreen({ onLogin }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await onLogin(username.trim(), password);
    } catch (loginError) {
      setError(loginError.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login-shell">
      <section className="login-card">
        <div className="brand-mark"><CakeMark /></div>
        <p className="eyebrow">BAKERY ORDER MANAGEMENT</p>
        <h1>Welcome back.</h1>
        <p className="muted">Sign in to manage your CakeAI orders.</p>
        <form className="login-form" onSubmit={submit}>
          <label htmlFor="username">Owner username</label>
          <input id="username" autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} required />
          <label htmlFor="password">Password</label>
          <input id="password" type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required />
          {error && <div className="inline-error" role="alert">{error}</div>}
          <button className="button button-primary login-button" disabled={busy}>
            {busy ? <><span className="spinner" /> Signing in…</> : "Sign in"}
          </button>
        </form>
        <p className="login-footnote">Owner access only · Customer ordering is handled by phone.</p>
      </section>
      <div className="login-decoration" aria-hidden="true">
        <svg className="login-cake" viewBox="0 0 320 280" xmlns="http://www.w3.org/2000/svg">
          <ellipse cx="160" cy="228" rx="105" ry="13" fill="#6F4E37" opacity=".14" />
          <path d="M66 164h188l-10 53c-1 7-7 11-14 11H90c-7 0-13-4-14-11l-10-53Z" fill="#D9B99B" />
          <path d="M66 166c0-9 10-16 24-16h136c14 0 24 7 24 16v9c-7-2-9-10-15-10s-8 12-15 12-8-10-15-10-8 13-16 13-8-12-16-12-8 10-15 10-8-11-15-11-8 9-16 9-9-10-16-10-8 8-15 10v-10Z" fill="#FAF6F0" />
          <path d="M83 183h154M80 205h160" stroke="#B88E6D" strokeWidth="2" opacity=".5" />
          <path d="M93 132h134l-8 35c-1 6-6 9-12 9h-94c-6 0-11-3-12-9l-8-35Z" fill="#C99E79" />
          <path d="M93 134c0-8 8-14 19-14h96c11 0 19 6 19 14v8c-6-2-8-9-13-9s-7 10-12 10-7-9-12-9-7 11-13 11-7-10-13-10-7 9-13 9-7-9-13-9-7 8-12 8-7-8-12-8-6 7-11 9v-10Z" fill="#FAF6F0" />
          <path d="M108 153h104" stroke="#B88E6D" strokeWidth="2" opacity=".45" />
          <path d="M154 120h12V76h-12z" fill="#FAF6F0" stroke="#6F4E37" strokeWidth="2" />
          <path d="M160 120v-42" stroke="#D9B99B" strokeWidth="2" />
          <path className="cake-flame" d="M160 73c-10-10 2-17 1-25 12 10 14 19 5 26-2 2-4 2-6-1Z" fill="#E9A64A" />
          <path d="M161 70c-4-5 1-8 2-12 5 6 5 10 1 13-1 1-2 0-3-1Z" fill="#FAF6F0" opacity=".9" />
          <path className="cake-steam cake-steam-one" d="M144 75c-8-9 8-11 0-20s6-11 2-17" fill="none" stroke="#FAF6F0" strokeWidth="3" strokeLinecap="round" />
          <path className="cake-steam cake-steam-two" d="M177 73c8-8-7-12 0-20s-4-10-1-15" fill="none" stroke="#FAF6F0" strokeWidth="3" strokeLinecap="round" />
          <path d="M203 119c-2-10 6-17 14-17 10 0 16 8 13 17-2 8-10 12-17 10-6-1-9-5-10-10Z" fill="#9E4F43" />
          <path d="M216 103c1-8 7-11 12-12" fill="none" stroke="#6F4E37" strokeWidth="3" strokeLinecap="round" />
          <path d="M221 108c3-4 6-4 9-4" fill="none" stroke="#6F4E37" strokeWidth="2" strokeLinecap="round" />
          <circle cx="211" cy="111" r="2" fill="#F2B7A3" opacity=".85" />
          <path d="M71 220c24 5 154 5 178 0" fill="none" stroke="#6F4E37" strokeWidth="2" opacity=".2" />
          <path d="M143 133c5 3 10 3 15 0M174 134c5 3 10 3 15 0" fill="none" stroke="#D9B99B" strokeWidth="2" strokeLinecap="round" />
          <circle cx="117" cy="159" r="2" fill="#E9A64A" />
          <circle cx="196" cy="159" r="2" fill="#E9A64A" />
        </svg>
        <span>Freshly baked, thoughtfully made.</span>
      </div>
    </main>
  );
}

function StatusBadge({ status }) {
  return <span className={`status-badge status-${status}`}>{STATUS_LABELS[status] || status}</span>;
}

function PaymentBadge({ status }) {
  const paymentStatus = ["paid", "failed"].includes(status) ? status : "pending";
  return <span className={`payment-badge payment-${paymentStatus}`}>{PAYMENT_STATUS_LABELS[paymentStatus]}</span>;
}

function StatCard({ label, value, note, accent }) {
  return (
    <article className={`stat-card ${accent || ""}`}>
      <div className="stat-top"><span>{label}</span><span className="stat-dot" /></div>
      <strong>{value ?? "—"}</strong>
      <small>{note}</small>
    </article>
  );
}

function OrdersTable({ orders, loading, onSelect, isHistory }) {
  if (loading) {
    return <div className="table-state"><span className="spinner spinner-dark" /> Loading orders…</div>;
  }
  if (!orders.length) {
    return (
      <div className="empty-state">
        <div className="empty-illustration"><CakeMark /></div>
        <h3>{isHistory ? "No order history yet" : "No orders found"}</h3>
        <p>{isHistory ? "Completed and cancelled cakes will appear here." : "New phone orders will appear here after the customer confirms."}</p>
      </div>
    );
  }
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr><th>Customer</th><th>Cake</th><th>Due</th><th>Fulfilment</th><th>Status</th><th>Payment</th><th>Telegram</th><th><span className="sr-only">Details</span></th></tr>
        </thead>
        <tbody>
          {orders.map((order) => (
            <tr key={order.id} onClick={() => onSelect(order)} tabIndex="0" onKeyDown={(event) => event.key === "Enter" && onSelect(order)}>
              <td><div className="customer-cell"><span className="avatar">{order.customer_name.slice(0, 1).toUpperCase()}</span><div><strong>{order.customer_name}</strong><small>{order.customer_phone}</small></div></div></td>
              <td><strong>{order.cake_type}</strong><small>{order.cake_flavour} · {order.cake_weight}</small></td>
              <td><strong>{formatDate(order.required_date)}</strong><small>{formatTime(order.required_time)}</small></td>
              <td><span className="fulfilment">{order.pickup_or_delivery === "pickup" ? "Pickup" : "Delivery"}</span></td>
              <td><StatusBadge status={order.order_status} /></td>
              <td><PaymentBadge status={order.payment_status} /></td>
              <td><div className="telegram-cell"><span className={`telegram-registration ${order.telegram_registration_status || "not_registered"}`}>{order.telegram_registration_status === "registered" ? "Registered" : "Not registered"}</span><small>{order.telegram_notification_status || "not_sent"}</small></div></td>
              <td><button className="row-arrow" aria-label={`View ${order.customer_name}'s order`} onClick={(event) => { event.stopPropagation(); onSelect(order); }}><Icon name="arrow" /></button></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function OrderDetails({
  order,
  onClose,
  onStatusChange,
  onCreateRegistrationLink,
  onRetryNotification,
  onRefreshOrder,
  onCopyRegistrationLink,
  registrationLink,
  busy,
  registrationBusy,
  retryBusy,
}) {
  if (!order) return null;
  const customization = order.cake_customization;
  const customizationList = (values) => values?.length ? values.join(", ") : "None";
  const fields = [
    ["Cake", `${order.cake_type} · ${order.cake_flavour}`],
    ["Weight", order.cake_weight],
    ["Design", order.cake_design],
    ["Cake message", customization?.cake_inscription || order.cake_message || "No message"],
    ["Occasion", order.occasion],
    ["Collection / delivery", order.pickup_or_delivery === "pickup" ? "Pickup" : "Delivery"],
    ["Required", `${formatDate(order.required_date)} at ${formatTime(order.required_time)}`],
    ...(order.pickup_or_delivery === "delivery" ? [["Delivery address", order.delivery_address]] : []),
    ["Special instructions", order.special_instructions || "None"],
    ["Call reference", order.call_id],
    ["Price", order.total_price == null ? "Pending owner verification" : formatPrice(order.total_price)],
    ["Payment status", PAYMENT_STATUS_LABELS[order.payment_status] || "Pending"],
    ...(order.payment_reference ? [["Demo payment reference", order.payment_reference]] : []),
    ["Estimated 3D price", order.estimated_price == null ? "Not provided" : formatPrice(order.estimated_price)],
    ...(customization
      ? [
        ["Template", customization.cake_template_name || "Custom cake"],
        ["Template ID", customization.cake_template_id || "Custom design"],
        ["Cake shape", customization.cake_shape || order.cake_shape || "Not customized"],
        ["Cake layers", customization.cake_layers == null ? "Not provided" : String(customization.cake_layers)],
        ["Cream / frosting", customization.cake_cream || "Not provided"],
        ["Frosting color", customization.cake_color || order.cake_color || "Not customized"],
        ["Filling", customization.cake_filling || "None"],
        ["Toppings", customizationList(customization.cake_toppings)],
        ["Decorations", customizationList(customization.cake_decorations)],
        ["Candles", customization.cake_candles || "None"],
        ["Topper", customization.cake_topper || "None"],
        ["Topper text", customization.cake_topper_text || "None"],
      ]
      : [
        ["Cake shape", order.cake_shape ? `${order.cake_shape.charAt(0).toUpperCase()}${order.cake_shape.slice(1)}` : "Not customized"],
        ["Frosting color", order.cake_color || "Not customized"],
      ]),
    ["3D preview", order.cake_preview_metadata?.status || "Not provided"],
  ];

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <section className="order-modal" role="dialog" aria-modal="true" aria-labelledby="order-modal-title">
        <div className="modal-heading">
          <div><p className="eyebrow">ORDER DETAILS</p><h2 id="order-modal-title">{order.customer_name}</h2><p className="muted">{order.customer_phone}</p></div>
          <button className="icon-button" onClick={onClose} aria-label="Close order details"><Icon name="close" /></button>
        </div>
        <div className="modal-status"><StatusBadge status={order.order_status} /><span>Received {formatDateTime(order.created_at)}</span></div>
        <div className="detail-grid">
          {fields.map(([label, value]) => <div className="detail-item" key={label}><span>{label}</span><strong>{value}</strong></div>)}
        </div>
        {order.telegram_notification_status && order.telegram_notification_status !== "not_sent" && (
          <div className={`notification-result notification-${order.telegram_notification_status}`}>
            <strong>Telegram notification: {order.telegram_notification_status}</strong>
            <span>{order.telegram_notification_message || order.telegram_notification_error || "No notification has been confirmed."}</span>
          </div>
        )}
        <section className="telegram-panel">
          <div className="telegram-panel-heading">
            <div>
              <p className="eyebrow">TELEGRAM CUSTOMER UPDATES</p>
              <strong className={`telegram-registration ${order.telegram_registration_status || "not_registered"}`}>
                {order.telegram_registration_status === "registered" ? "Customer registered" : "Customer not registered"}
              </strong>
            </div>
            <button className="text-button" onClick={() => onRefreshOrder(order.id)}>Refresh status</button>
          </div>
          {order.telegram_registration_status !== "registered" ? (
            <>
              <p className="telegram-help">No Telegram message can be sent until the customer opens their personal link and presses <strong>Start</strong> in the CakeAI bot. A phone number alone cannot register them.</p>
              <button className="status-action" disabled={registrationBusy} onClick={() => onCreateRegistrationLink(order)}>
                {registrationBusy ? "Creating link…" : "Create customer registration link"}
              </button>
              {registrationLink?.order_id === order.id && registrationLink.registration_url && (
                <div className="registration-link">
                  <a href={registrationLink.registration_url} target="_blank" rel="noreferrer">{registrationLink.registration_url}</a>
                  <button className="status-action" onClick={() => onCopyRegistrationLink(registrationLink.registration_url)}>Copy link</button>
                  <small>Share this private link with this customer only. It expires in 7 days and can be used once.</small>
                </div>
              )}
            </>
          ) : (
            <p className="telegram-help">Telegram is linked to this customer. Chat IDs are stored and used only by the backend.</p>
          )}
          {order.order_status === "ready"
            && order.telegram_registration_status === "registered"
            && ["failed", "unregistered", "disabled", "not_sent"].includes(order.telegram_notification_status)
            && (
              <button className="status-action status-action-ready" disabled={retryBusy} onClick={() => onRetryNotification(order)}>
                {retryBusy ? "Retrying…" : "Retry Telegram notification"}
              </button>
            )}
          {order.telegram_notification_status === "sent" && order.telegram_notification_sent_at && (
            <p className="telegram-help">Telegram accepted the notification at {formatDateTime(order.telegram_notification_sent_at)}.</p>
          )}
          {order.telegram_notification_error && <p className="telegram-error">Provider error: {order.telegram_notification_error}</p>}
        </section>
        <div className="modal-actions">
          <label>Update order status</label>
          <div className="status-actions">
            {(order.order_status === "new"
              ? ["preparing", "ready", "cancelled"]
              : order.order_status === "preparing"
                ? ["ready", "cancelled"]
                : order.order_status === "ready"
                  ? ["completed", "cancelled"]
                  : []).map((status) => (
              <button
                className={`status-action status-action-${status}`}
                disabled={busy || order.order_status === status}
                key={status}
                onClick={() => onStatusChange(order, status)}
              >
                {status === "ready" ? "Order Ready" : `Mark ${STATUS_LABELS[status]}`}
              </button>
            ))}
            {busy && <span className="spinner spinner-dark" />}
          </div>
          <p>Changing an order to Ready saves the status first, then attempts a Telegram notification if the customer registered.</p>
        </div>
      </section>
    </div>
  );
}

function formatDate(value) {
  if (!value) return "—";
  const parsed = new Date(`${value}T00:00:00`);
  return Number.isNaN(parsed.getTime()) ? value : new Intl.DateTimeFormat("en", { day: "numeric", month: "short", year: "numeric" }).format(parsed);
}

function formatTime(value) {
  if (!value) return "—";
  const [hour, minute] = value.split(":");
  const parsed = new Date();
  parsed.setHours(Number(hour), Number(minute), 0, 0);
  return new Intl.DateTimeFormat("en", { hour: "numeric", minute: "2-digit" }).format(parsed);
}

function formatDateTime(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "—" : new Intl.DateTimeFormat("en", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(parsed);
}

function formatPrice(value) {
  const amount = Number(value);
  return Number.isFinite(amount) ? new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 }).format(amount) : "Pending owner verification";
}

export default function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem("cakeai_owner_token") || "");
  const [view, setView] = useState("overview");
  const [stats, setStats] = useState(null);
  const [orders, setOrders] = useState([]);
  const [listTotal, setListTotal] = useState(0);
  const [health, setHealth] = useState(null);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("");
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [actionBusy, setActionBusy] = useState(false);
  const [registrationBusy, setRegistrationBusy] = useState(false);
  const [retryBusy, setRetryBusy] = useState(false);
  const [registrationLink, setRegistrationLink] = useState(null);
  const [pageError, setPageError] = useState("");
  const [toast, setToast] = useState("");
  const [selectedOrder, setSelectedOrder] = useState(null);
  const [reminders, setReminders] = useState([]);
  const [remindersBusy, setRemindersBusy] = useState(false);
  const [sendingReminders, setSendingReminders] = useState(false);
  const [reminderError, setReminderError] = useState("");

  const activeOrders = useMemo(
    () => orders.filter((order) => !["completed", "cancelled"].includes(order.order_status)),
    [orders],
  );
  const shownOrders = useMemo(() => {
    if (view === "overview") return orders.slice(0, 6);
    if (view === "orders" && !["completed", "cancelled"].includes(filter)) return activeOrders;
    if (view === "history" && !filter) return orders.filter((order) => ["completed", "cancelled"].includes(order.order_status));
    return orders;
  }, [activeOrders, filter, orders, view]);

  const refresh = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setPageError("");
    const status = view === "overview"
      ? []
      : filter
        ? [filter]
        : view === "history"
          ? ["completed", "cancelled"]
          : ["new", "preparing", "ready"];
    const pageSize = view === "overview" ? 6 : 50;
    const [statsResult, ordersResult, healthResult] = await Promise.allSettled([
      getStats(token),
      getOrders(token, {
        search: view === "overview" ? "" : search,
        status,
        limit: pageSize,
        skip: view === "overview" ? 0 : (page - 1) * pageSize,
      }),
      getHealth(),
    ]);
    if (statsResult.status === "fulfilled") setStats(statsResult.value);
    else setPageError(statsResult.reason.message);
    if (ordersResult.status === "fulfilled") {
      setOrders(ordersResult.value.items);
      setListTotal(ordersResult.value.total);
    }
    else setPageError((current) => current || ordersResult.reason.message);
    if (healthResult.status === "fulfilled") setHealth(healthResult.value);
    else setHealth({ status: "unavailable", database: "unavailable", error: healthResult.reason.message });
    setLoading(false);
  }, [filter, page, search, token, view]);

  useEffect(() => {
    if (!token) return undefined;
    const timer = window.setTimeout(refresh, view === "overview" ? 0 : 250);
    return () => window.clearTimeout(timer);
  }, [refresh, token, view]);

  useEffect(() => {
    if (!toast) return undefined;
    const timer = window.setTimeout(() => setToast(""), 6000);
    return () => window.clearTimeout(timer);
  }, [toast]);

  async function handleLogin(username, password) {
    const result = await login(username, password);
    sessionStorage.setItem("cakeai_owner_token", result.access_token);
    setToken(result.access_token);
  }

  function signOut() {
    sessionStorage.removeItem("cakeai_owner_token");
    setToken("");
    setStats(null);
    setOrders([]);
    setListTotal(0);
    setSelectedOrder(null);
  }

  async function changeStatus(order, nextStatus) {
    if (nextStatus === order.order_status) return;
    const confirmation = nextStatus === "cancelled"
      ? `Cancel the order for ${order.customer_name}?`
      : `Mark ${order.customer_name}'s order as ${STATUS_LABELS[nextStatus].toLowerCase()}?`;
    if (!window.confirm(confirmation)) return;
    setActionBusy(true);
    setPageError("");
    try {
      const result = await updateStatus(token, order.id, nextStatus);
      setSelectedOrder(result.order);
      if (nextStatus === "ready") {
        setToast(`Order updated to Ready. Telegram ${result.notification.status}: ${result.notification.message}`);
      } else {
        setToast(`Order status updated to ${STATUS_LABELS[nextStatus]}.`);
      }
      await refresh();
    } catch (error) {
      setPageError(error.message);
      setToast(error.message);
    } finally {
      setActionBusy(false);
    }
  }

  async function createRegistrationLink(order) {
    setRegistrationBusy(true);
    setPageError("");
    setRegistrationLink(null);
    try {
      const result = await createTelegramRegistrationLink(token, order.id);
      setRegistrationLink({ ...result, order_id: order.id });
      if (result.telegram_registration_status === "registered") {
        const latest = await getOrder(token, order.id);
        setSelectedOrder(latest);
        setToast(result.message);
      }
    } catch (error) {
      setPageError(error.message);
      setToast(error.message);
    } finally {
      setRegistrationBusy(false);
    }
  }

  async function copyRegistrationLink(url) {
    try {
      await navigator.clipboard.writeText(url);
      setToast("Private Telegram registration link copied.");
    } catch {
      setPageError("Could not copy the registration link. Select and copy the link manually.");
    }
  }

  async function refreshOrder(orderId) {
    try {
      const latest = await getOrder(token, orderId);
      setSelectedOrder(latest);
      setRegistrationLink(null);
      await refresh();
    } catch (error) {
      setPageError(error.message);
      setToast(error.message);
    }
  }

  async function retryNotification(order) {
    setRetryBusy(true);
    setPageError("");
    try {
      const result = await retryTelegramNotification(token, order.id);
      setSelectedOrder(result.order);
      setToast(`Telegram ${result.notification.status}: ${result.notification.message}`);
      await refresh();
    } catch (error) {
      setPageError(error.message);
      setToast(error.message);
    } finally {
      setRetryBusy(false);
    }
  }

  async function runReminderCheck() {
    setRemindersBusy(true);
    setReminderError("");
    try {
      const result = await getUpcomingReminders(token);
      setReminders(result.reminders);
    } catch (error) {
      setReminderError(error.message);
    } finally {
      setRemindersBusy(false);
    }
  }

  async function sendReminderDemo() {
    setSendingReminders(true);
    setReminderError("");
    try {
      const result = await sendRemindersDemo(token);
      setToast(result.message);
    } catch (error) {
      setReminderError(error.message);
    } finally {
      setSendingReminders(false);
    }
  }

  if (!token) return <LoginScreen onLogin={handleLogin} />;

  const pageTitle = view === "overview" ? "Good morning" : view === "history" ? "Order history" : "All orders";
  const pageDescription = view === "overview"
    ? "Here's what's happening in your bakery today."
    : view === "history" ? "A record of completed and cancelled cake orders." : "Keep every cake order moving smoothly.";

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#" onClick={(event) => { event.preventDefault(); setView("overview"); }}>
          <span className="brand-mark"><CakeMark /></span>
          <span><strong>CakeAI</strong><small>BAKERY STUDIO</small></span>
        </a>
        <div className="sidebar-label">WORKSPACE</div>
        <nav className="side-nav" aria-label="Main navigation">
          {[["overview", "Overview"], ["orders", "Orders"], ["history", "Order history"]].map(([key, label]) => (
            <button key={key} className={view === key ? "nav-item active" : "nav-item"} onClick={() => { setView(key); setSearch(""); setFilter(""); setPage(1); }}>
              <Icon name={key} /><span>{label}</span>
              {key === "orders" && stats?.new_orders > 0 && <span className="nav-count">{stats.new_orders}</span>}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="side-note"><span className="live-dot" /> Phone orders active<small>Customers order with CakeAI by phone</small></div>
          <button className="profile-button" onClick={signOut}>
            <span className="profile-avatar">O</span><span><strong>Bakery owner</strong><small>Sign out</small></span><Icon name="arrow" />
          </button>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar"><div className="breadcrumb">Bakery <span>/</span> <strong>{view === "overview" ? "Overview" : view === "history" ? "Order history" : "Orders"}</strong></div><div className="topbar-right"><span className={`connection-dot ${health?.database === "connected" ? "" : "offline"}`} />{health?.database === "connected" ? "MongoDB connected" : "Database unavailable"}</div></header>
        <div className="page-content">
          <section className="page-heading">
            <div><p className="eyebrow">{new Intl.DateTimeFormat("en", { weekday: "long", month: "long", day: "numeric" }).format(new Date()).toUpperCase()}</p><h1>{pageTitle}{view === "overview" && <span className="heading-period">.</span>}</h1><p className="muted">{pageDescription}</p></div>
            <div className="heading-status"><span className="live-dot" /> Accepting phone orders</div>
          </section>

          {health?.notifications && (!health.notifications.configured || !health.notifications.webhook_configured) && (
            <div className="info-banner"><span className="banner-icon">!</span><span>Telegram notifications are not fully configured. Set TELEGRAM_BOT_TOKEN, TELEGRAM_BOT_USERNAME, and TELEGRAM_WEBHOOK_SECRET in backend/.env.</span></div>
          )}
          {pageError && <div className="error-banner" role="alert"><span>{pageError}</span><button onClick={() => setPageError("")} aria-label="Dismiss error"><Icon name="close" /></button></div>}

          {view === "overview" && (
            <section className="stats-grid" aria-label="Order statistics">
              <StatCard label="Total orders" value={stats?.total_orders} note="All-time orders" accent="stat-total" />
              <StatCard label="New orders" value={stats?.new_orders} note="Awaiting preparation" accent="stat-new" />
              <StatCard label="Confirmed" value={stats?.confirmed_orders} note="Customer approved" accent="stat-confirmed" />
              <StatCard label="Ready for pickup" value={stats?.ready_orders} note="Ready to hand over" accent="stat-ready" />
              <StatCard label="Completed" value={stats?.completed_orders} note="Successfully fulfilled" accent="stat-completed" />
            </section>
          )}

          {view === "overview" && (
            <section className="ml-reminders-panel" aria-labelledby="ml-reminders-title">
              <div className="ml-reminders-heading">
                <div>
                  <p className="eyebrow">CUSTOMER RETENTION</p>
                  <h2 id="ml-reminders-title">Smart Occasion &amp; Re-Order Reminders</h2>
                  <p>AI checks for customer occasions coming up in the next two days.</p>
                </div>
                <div className="ml-reminder-actions">
                  <button className="button button-primary" onClick={runReminderCheck} disabled={remindersBusy}>
                    {remindersBusy ? <><span className="spinner" /> Checking…</> : "Run 2-Day Reminder Check"}
                  </button>
                  <button className="button button-secondary" onClick={sendReminderDemo} disabled={sendingReminders || reminders.length === 0}>
                    {sendingReminders ? "Sending…" : "Send Reminders"}
                  </button>
                </div>
              </div>
              {reminderError && <div className="inline-error" role="alert">{reminderError}</div>}
              {reminders.length === 0 ? (
                <div className="ml-reminders-empty">
                  {remindersBusy ? "Checking order history…" : "Run the check to see upcoming customer reminders."}
                </div>
              ) : (
                <div className="table-scroll ml-reminders-table">
                  <table>
                    <thead>
                      <tr><th>Customer Name</th><th>Past Cake Message</th><th>ML-Detected Occasion</th><th>Re-Order Probability</th><th>Top Recommended Cake</th><th>Auto-Generated Reminder Message</th></tr>
                    </thead>
                    <tbody>
                      {reminders.map((reminder) => (
                        <tr key={`${reminder.customer_id}-${reminder.order_date}`}>
                          <td>{reminder.customer_name}<small>{reminder.reminder_date}{reminder.data_source === "demo" ? " · demo" : ""}</small></td>
                          <td className="ml-message-cell">{reminder.past_cake_message || "—"}</td>
                          <td>{reminder.predicted_occasion}<small>{Math.round(reminder.occasion_confidence * 100)}% confidence</small></td>
                          <td><strong>{Math.round(reminder.reorder_probability * 100)}%</strong></td>
                          <td>{reminder.top_recommended_cake?.cake_name || "No match"}<small>{reminder.top_recommended_cake ? `₹${Number(reminder.top_recommended_cake.price_inr).toLocaleString("en-IN")}` : ""}</small></td>
                          <td className="ml-message-cell">{reminder.reminder_message}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <p className="ml-reminder-note">Demo sending is simulated; no SMS, WhatsApp, or other external message is sent.</p>
            </section>
          )}

          <section className="orders-panel">
            <div className="panel-heading">
              <div><h2>{view === "overview" ? "Recent orders" : view === "history" ? "Past orders" : "Cake orders"} <span className="result-count">{view === "overview" ? stats?.total_orders ?? "" : orders.length}</span></h2><p>{view === "overview" ? "Your latest customer requests" : view === "history" ? "Completed and cancelled orders" : "Search and manage your incoming orders"}</p></div>
              {view === "overview" && <button className="text-button" onClick={() => { setView("orders"); setFilter(""); setPage(1); }}>View all orders <Icon name="arrow" /></button>}
            </div>
            {view !== "overview" && (
              <div className="table-toolbar">
                <label className="search-field"><Icon name="search" /><input value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); }} placeholder="Search customer, phone or cake…" aria-label="Search orders" /></label>
                <label className="filter-field"><span>Status</span><select value={filter} onChange={(event) => { setFilter(event.target.value); setPage(1); }}><option value="">All statuses</option>{Object.entries(STATUS_LABELS).map(([status, label]) => <option value={status} key={status}>{label}</option>)}</select></label>
              </div>
            )}
            <OrdersTable orders={shownOrders} loading={loading} onSelect={setSelectedOrder} isHistory={view === "history"} />
            {view !== "overview" && listTotal > 50 && (
              <div className="pagination">
                <span>Showing {(page - 1) * 50 + 1}–{Math.min(page * 50, listTotal)} of {listTotal}</span>
                <div>
                  <button disabled={page === 1 || loading} onClick={() => setPage((current) => current - 1)}>Previous</button>
                  <span>Page {page} of {Math.ceil(listTotal / 50)}</span>
                  <button disabled={page >= Math.ceil(listTotal / 50) || loading} onClick={() => setPage((current) => current + 1)}>Next</button>
                </div>
              </div>
            )}
          </section>
          <footer className="page-footer"><span>CAKEAI · OWNER WORKSPACE</span><span>Made for the little moments worth celebrating.</span></footer>
        </div>
      </main>
      <OrderDetails
        order={selectedOrder}
        onClose={() => setSelectedOrder(null)}
        onStatusChange={changeStatus}
        onCreateRegistrationLink={createRegistrationLink}
        onRetryNotification={retryNotification}
        onRefreshOrder={refreshOrder}
        onCopyRegistrationLink={copyRegistrationLink}
        registrationLink={registrationLink}
        busy={actionBusy}
        registrationBusy={registrationBusy}
        retryBusy={retryBusy}
      />
      {toast && <div className="toast" role="status">{toast}<button onClick={() => setToast("")} aria-label="Dismiss notification"><Icon name="close" /></button></div>}
    </div>
  );
}
