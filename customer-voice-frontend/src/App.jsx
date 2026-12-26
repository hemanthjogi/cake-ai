import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Cake3DStudio from "../../cake-3d-studio/frontend/Cake3DStudio.jsx";
import { weightInKg } from "../../cake-3d-studio/frontend/priceEstimator.js";
import CakeTemplateGallery from "./CakeTemplateGallery.jsx";
import { CAKE_TEMPLATES } from "./cakeTemplates.js";
import {
  confirmOrder,
  createConversation,
  createDemoPaymentAttempt,
  getRecommendations,
  sendMessage,
  simulateDemoPayment,
} from "./api.js";
import { buildCakeCustomizationPayload, formatCakeCustomizationMessage } from "./cakeCustomization.js";

const RECOMMENDATION_TEMPLATE_BY_FLAVOR = {
  "Black Forest": "birthday-choco-confetti",
  Pineapple: "special-sunshine-celebration",
};

function getRecommendationTemplate(cake) {
  return CAKE_TEMPLATES.find(
    (template) => template.defaultFlavour === cake.flavor && template.category === cake.occasion,
  )
    || CAKE_TEMPLATES.find((template) => template.defaultFlavour === cake.flavor)
    || CAKE_TEMPLATES.find((template) => template.id === RECOMMENDATION_TEMPLATE_BY_FLAVOR[cake.flavor])
    || CAKE_TEMPLATES[0];
}

function createTemplateCustomization(template) {
  const defaults = template.studioDefaults || {};
  const topper = defaults.topper || "None";
  return {
    cake_template_id: template.id,
    cake_template_name: template.cakeName,
    cake_shape: template.defaultCakeShape,
    cake_color: template.defaultFrostingColor,
    cake_weight: template.defaultWeight,
    cake_flavour: template.defaultFlavour,
    cake_layers: weightInKg(template.defaultWeight) >= 2 ? 2 : 1,
    cake_cream: defaults.cream || "Buttercream",
    cake_filling: defaults.filling || "None",
    cake_toppings: defaults.toppings || [],
    cake_decorations: defaults.decorations || [],
    cake_candles: topper.toLowerCase().includes("candle") ? topper : "None",
    cake_topper: topper,
    cake_topper_text: defaults.topperText || "",
    cake_inscription: "",
    cake_piping_style: defaults.pipingStyle || "Classic rope",
    estimated_price: 650,
    price_breakdown: null,
  };
}

const ORDER_LABELS = [
  ["customer_name", "Name"],
  ["customer_phone", "Phone"],
  ["cake_type", "Cake"],
  ["cake_flavour", "Flavour"],
  ["cake_weight", "Weight"],
  ["cake_design", "Design"],
  ["cake_message", "Cake message"],
  ["occasion", "Occasion"],
  ["pickup_or_delivery", "Pickup or delivery"],
  ["required_date", "Date"],
  ["required_time", "Time"],
  ["delivery_address", "Delivery address"],
  ["special_instructions", "Special instructions"],
];

function CakeMark() {
  return (
    <svg viewBox="0 0 42 42" aria-hidden="true">
      <path d="M8 24h26l-3 12H11L8 24Z" />
      <path d="M11 24c0-3 2-5 5-5 1-5 9-5 10 0 4 0 6 2 6 5" />
      <path d="M17 11c0-2 2-3 2-5M25 12c0-2 2-3 2-5" />
    </svg>
  );
}

function OrderSummary({ order, onConfirm, busy, customization }) {
  if (!order) return null;
  const visibleFields = ORDER_LABELS.filter(([key]) => {
    if (key === "delivery_address" && order.pickup_or_delivery !== "delivery") return false;
    return Boolean(order[key]?.trim());
  });

  return (
    <section className="summary-card" aria-labelledby="summary-title">
      <div className="summary-heading">
        <div>
          <p className="eyebrow">READY FOR YOUR REVIEW</p>
          <h2 id="summary-title">Your cake order</h2>
        </div>
        <span className="summary-check" aria-hidden="true">✓</span>
      </div>
      <dl className="summary-list">
        {visibleFields.map(([key, label]) => (
          <div className="summary-row" key={key}>
            <dt>{label}</dt>
            <dd>{order[key]}</dd>
          </div>
        ))}
        <div className="summary-row">
          <dt>Template</dt>
          <dd>{customization.cake_template_name || "Custom cake"}</dd>
        </div>
        <div className="summary-row">
          <dt>3D shape</dt>
          <dd>{customization.cake_shape}</dd>
        </div>
        <div className="summary-row">
          <dt>Weight &amp; layers</dt>
          <dd>{customization.cake_weight || order.cake_weight} · {customization.cake_layers || 1}</dd>
        </div>
        <div className="summary-row">
          <dt>Flavour &amp; cream</dt>
          <dd>{customization.cake_flavour || order.cake_flavour} · {customization.cake_cream || "Buttercream"}</dd>
        </div>
        <div className="summary-row">
          <dt>Frosting color</dt>
          <dd>{customization.cake_color}</dd>
        </div>
        <div className="summary-row">
          <dt>Filling</dt>
          <dd>{customization.cake_filling || "None"}</dd>
        </div>
        <div className="summary-row">
          <dt>Toppings &amp; decorations</dt>
          <dd>
            {[...(customization.cake_toppings || []), ...(customization.cake_decorations || [])].join(", ") || "None"}
          </dd>
        </div>
        <div className="summary-row">
          <dt>Topper</dt>
          <dd>
            {customization.cake_topper || "None"}
            {customization.cake_topper_text ? `: ${customization.cake_topper_text}` : ""}
          </dd>
        </div>
        <div className="summary-row">
          <dt>Inscription</dt>
          <dd>{customization.cake_inscription || order.cake_message || "None"}</dd>
        </div>
        <div className="summary-row">
          <dt>Estimated price</dt>
          <dd className="price-pending">₹{Number(customization.estimated_price || 0).toLocaleString("en-IN")} · bakery to confirm</dd>
        </div>
      </dl>
      <p className="summary-note">Please review the details. Nothing is sent to the bakery until you confirm.</p>
      <button className="button button-confirm" onClick={onConfirm} disabled={busy}>
        {busy ? "Sending your order…" : "Confirm and send order"}
      </button>
    </section>
  );
}

const DEMO_QR_PATTERN = [
  "11111001011",
  "10001011001",
  "10101001111",
  "10001010100",
  "11111010101",
  "00000101010",
  "11010111100",
  "01101000111",
  "10111101010",
  "10010011101",
  "11101100111",
];

function DemoPaymentPage({ orderId, payment, busy, error, onStartAttempt, onSimulate }) {
  const paymentStatus = payment?.payment_status || "pending";
  const statusLabel = { pending: "Pending", paid: "Paid", failed: "Failed" }[paymentStatus];
  const amount = Number(payment?.amount);

  return (
    <section className="demo-payment-page" aria-labelledby="demo-payment-title">
      <p className="eyebrow">UPI DEMO · DEMO ONLY</p>
      <h1 id="demo-payment-title">Complete your demo payment</h1>
      <p className="demo-payment-intro">
        This is a free simulation. No UPI app, bank, or real-money transfer is involved.
      </p>
      <div className="demo-payment-card">
        <div className="demo-payment-heading">
          <div><span>Payment method</span><strong>UPI Demo</strong></div>
          <span className={`payment-badge payment-${paymentStatus}`}>{statusLabel}</span>
        </div>
        <div className="demo-payment-amount">
          <span>Demo order amount</span>
          <strong>{Number.isFinite(amount) ? `₹${amount.toLocaleString("en-IN")}` : "Calculating…"}</strong>
        </div>
        <div className="demo-qr-panel">
          <span className="demo-only-label">DEMO ONLY</span>
          <div className="demo-qr-pattern" aria-hidden="true">
            {DEMO_QR_PATTERN.flatMap((row, rowIndex) =>
              [...row].map((cell, columnIndex) => (
                <span className={cell === "1" ? "filled" : ""} key={`${rowIndex}-${columnIndex}`} />
              )),
            )}
          </div>
          <strong>Illustrative screen only</strong>
          <p>This pattern is not a scannable UPI QR code and cannot transfer money.</p>
        </div>
        {payment?.payment_reference && (
          <p className="demo-payment-reference">Demo reference: <strong>{payment.payment_reference}</strong></p>
        )}
        {error && <p className="feedback error" role="alert">{error}</p>}
        {paymentStatus === "paid" ? (
          <div className="demo-receipt" role="status">
            <p className="eyebrow">DEMO RECEIPT</p>
            <h2>Simulated payment successful</h2>
            <p>Order #{orderId} is marked paid in CakeAI. No money was collected.</p>
            <span>Reference: {payment.payment_reference}</span>
            <span>Amount: {Number.isFinite(amount) ? `₹${amount.toLocaleString("en-IN")}` : "—"}</span>
          </div>
        ) : paymentStatus === "failed" ? (
          <div className="demo-payment-actions">
            <p className="demo-payment-result" role="status">This demo attempt was marked failed. No money was transferred.</p>
            <button className="button button-primary" type="button" onClick={onStartAttempt} disabled={busy}>
              {busy ? "Starting…" : "Start another demo attempt"}
            </button>
          </div>
        ) : payment ? (
          <div className="demo-payment-actions">
            <button className="button button-primary" type="button" onClick={() => onSimulate("success")} disabled={busy}>
              {busy ? "Sending result…" : "Simulate Successful Payment"}
            </button>
            <button className="button button-secondary" type="button" onClick={() => onSimulate("failed")} disabled={busy}>
              Simulate Failed Payment
            </button>
          </div>
        ) : (
          <div className="demo-payment-actions">
            <p className="demo-payment-result">{busy ? "Preparing your demo attempt…" : "No active demo attempt."}</p>
            <button className="button button-primary" type="button" onClick={onStartAttempt} disabled={busy}>
              {busy ? "Starting…" : "Start demo payment"}
            </button>
          </div>
        )}
      </div>
      <p className="demo-order-reference">Order reference: {orderId}</p>
    </section>
  );
}

export default function App() {
  const [conversationId, setConversationId] = useState("");
  const [active, setActive] = useState(false);
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [muted, setMuted] = useState(false);
  const [message, setMessage] = useState("");
  const [transcript, setTranscript] = useState([]);
  const [order, setOrder] = useState(null);
  const [cakeCustomization, setCakeCustomization] = useState({
    cake_shape: "round",
    cake_color: "#fff5e4",
    cake_weight: "1 kg",
    cake_flavour: "",
    cake_layers: 1,
    cake_cream: "Buttercream",
    cake_filling: "None",
    cake_toppings: [],
    cake_decorations: [],
    cake_candles: "None",
    cake_topper: "None",
    cake_topper_text: "",
    cake_inscription: "",
    cake_piping_style: "Classic rope",
    estimated_price: 650,
    price_breakdown: null,
  });
  const [activeLibraryOption, setActiveLibraryOption] = useState("Layers");
  const [readyToConfirm, setReadyToConfirm] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [paymentOrderId, setPaymentOrderId] = useState("");
  const [paymentAttempt, setPaymentAttempt] = useState(null);
  const [paymentBusy, setPaymentBusy] = useState(false);
  const [paymentError, setPaymentError] = useState("");
  const [recommendationFlavor, setRecommendationFlavor] = useState("");
  const [recommendationOccasion, setRecommendationOccasion] = useState("");
  const [recommendationBudget, setRecommendationBudget] = useState("");
  const [recommendations, setRecommendations] = useState([]);
  const [recommendationError, setRecommendationError] = useState("");
  const [recommendationBusy, setRecommendationBusy] = useState(false);
  const [selectedTemplate, setSelectedTemplate] = useState(null);
  const [customerView, setCustomerView] = useState("home");
  const recognitionRef = useRef(null);
  const shouldListenRef = useRef(false);
  const busyRef = useRef(false);
  const mutedRef = useRef(muted);
  const sendMessageRef = useRef(null);
  const requestGenerationRef = useRef(0);
  const cakeStudioRef = useRef(null);
  const cakeStudioSectionRef = useRef(null);
  const speechSupported = useMemo(
    () => typeof window !== "undefined" && ("SpeechRecognition" in window || "webkitSpeechRecognition" in window),
    [],
  );

  const handleCustomizationChange = useCallback((customization) => {
    setCakeCustomization(customization);
  }, []);

  const handleCustomizeTemplate = (template) => {
    setSelectedTemplate(template);
    setCakeCustomization(createTemplateCustomization(template));
    setActiveLibraryOption("Layers");
    setCustomerView("designer");
  };

  const handleCustomizeRecommendation = (cake) => {
    const template = getRecommendationTemplate(cake);
    const selectedTemplateForCake = {
      ...template,
      recommendationCakeId: cake.cake_id,
      recommendationCakeName: cake.cake_name,
      defaultFlavour: cake.flavor,
      defaultWeight: `${Number(cake.weight_kg).toLocaleString("en-IN")} kg`,
    };
    setSelectedTemplate(selectedTemplateForCake);
    setCakeCustomization(createTemplateCustomization(selectedTemplateForCake));
    setActiveLibraryOption("Layers");
    setCustomerView("designer");
  };

  const openGallery = () => setCustomerView("gallery");
  const openAssistant = () => setCustomerView("assistant");
  const returnHome = () => setCustomerView("home");

  const continueOrdering = () => {
    setCustomerView("assistant");
    void handleSendMessage(formatCakeCustomizationMessage(cakeCustomization));
  };

  const studioOrder = selectedTemplate
    ? {
      ...(order || {}),
      cake_id: selectedTemplate.recommendationCakeId || null,
      cake_type: selectedTemplate.recommendationCakeName || selectedTemplate.cakeName,
      cake_flavour: cakeCustomization.cake_flavour || selectedTemplate.defaultFlavour,
      cake_weight: cakeCustomization.cake_weight || selectedTemplate.defaultWeight,
      cake_design: Object.values(selectedTemplate.defaultDecorationSettings || {}).join(", "),
      cake_message: cakeCustomization.cake_inscription || order?.cake_message || "",
    }
    : order;

  useEffect(() => {
    if (customerView === "designer" && cakeStudioSectionRef.current) {
      cakeStudioSectionRef.current.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [customerView, selectedTemplate]);

  useEffect(() => {
    const url = new URL(window.location.href);
    const telegramToken = url.searchParams.get("tg_token");
    if (!telegramToken) return;

    window.sessionStorage.setItem("cakeai.telegramVoiceToken", telegramToken);
    url.searchParams.delete("tg_token");
    window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
  }, []);

  useEffect(() => {
    mutedRef.current = muted;
  }, [muted]);

  const startListening = useCallback(() => {
    const recognition = recognitionRef.current;
    if (!recognition || busyRef.current || !shouldListenRef.current) return;
    try {
      recognition.start();
      setListening(true);
      setError("");
    } catch (startError) {
      if (startError.name !== "InvalidStateError") {
        setError("Microphone could not start. Check browser microphone permission and try again.");
      }
      setListening(false);
    }
  }, []);

  const speak = useCallback((text) => {
    if (!window.speechSynthesis || mutedRef.current) {
      setSpeaking(false);
      if (shouldListenRef.current) startListening();
      return;
    }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.onstart = () => setSpeaking(true);
    utterance.onend = () => {
      setSpeaking(false);
      if (shouldListenRef.current) startListening();
    };
    utterance.onerror = () => {
      setSpeaking(false);
      if (shouldListenRef.current) startListening();
    };
    window.speechSynthesis.speak(utterance);
  }, [startListening]);

  const handleSendMessage = useCallback(async (text) => {
    const cleanText = text.trim();
    if (!cleanText || busyRef.current) return;
    const requestGeneration = requestGenerationRef.current;
    const resumeVoice = shouldListenRef.current;
    setError("");
    setSuccess("");
    setTranscript((items) => [...items, { role: "customer", text: cleanText }]);
    setMessage("");
    setBusy(true);
    busyRef.current = true;
    shouldListenRef.current = false;
    try {
      let currentId = conversationId;
      if (!currentId) {
        const created = await createConversation();
        if (requestGeneration !== requestGenerationRef.current) return;
        currentId = created.conversation_id;
        setConversationId(currentId);
        setActive(true);
      }
      const response = await sendMessage(currentId, cleanText);
      if (requestGeneration !== requestGenerationRef.current) return;
      setTranscript((items) => [...items, { role: "assistant", text: response.assistant_text }]);
      setOrder(response.order_fields);
      setReadyToConfirm(response.ready_to_confirm);
      if (speechSupported && resumeVoice) {
        shouldListenRef.current = true;
      }
      speak(response.assistant_text);
    } catch (sendError) {
      if (requestGeneration !== requestGenerationRef.current) return;
      setError(sendError.message);
    } finally {
      if (requestGeneration === requestGenerationRef.current) {
        setBusy(false);
        busyRef.current = false;
      }
    }
  }, [conversationId, speak, speechSupported]);

  sendMessageRef.current = handleSendMessage;

  useEffect(() => {
    if (!speechSupported) return undefined;
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const recognition = new Recognition();
    recognition.lang = navigator.language || "en-US";
    recognition.continuous = false;
    recognition.interimResults = false;
    recognition.onresult = (event) => {
      const result = event.results[event.results.length - 1];
      if (result?.isFinal) void sendMessageRef.current?.(result[0].transcript);
    };
    recognition.onerror = (event) => {
      setListening(false);
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        shouldListenRef.current = false;
        setError("Microphone permission was denied. Allow microphone access in your browser settings or use the text box below.");
      } else if (event.error !== "no-speech" && event.error !== "aborted") {
        setError("Speech recognition is unavailable right now. You can continue by typing below.");
      }
    };
    recognition.onend = () => {
      setListening(false);
    };
    recognitionRef.current = recognition;
    return () => {
      shouldListenRef.current = false;
      recognition.abort();
      recognitionRef.current = null;
    };
  }, [speechSupported, startListening]);

  const beginConversation = async () => {
    setError("");
    setSuccess("");
    try {
      const created = await createConversation();
      setConversationId(created.conversation_id);
      setActive(true);
      setTranscript([]);
      setOrder(null);
      setReadyToConfirm(false);
      if (speechSupported) {
        shouldListenRef.current = true;
        startListening();
      } else {
        setError("Speech recognition is not supported in this browser. You can still chat using the text box below.");
      }
    } catch (startError) {
      setError(startError.message);
    }
  };

  const toggleMicrophone = async () => {
    if (!active) {
      await beginConversation();
      return;
    }
    if (!speechSupported) {
      setError("Speech recognition is not supported in this browser. Please use the text box below.");
      return;
    }
    if (listening) {
      shouldListenRef.current = false;
      recognitionRef.current?.stop();
      setListening(false);
    } else {
      shouldListenRef.current = true;
      startListening();
    }
  };

  const endConversation = () => {
    requestGenerationRef.current += 1;
    shouldListenRef.current = false;
    recognitionRef.current?.abort();
    window.speechSynthesis?.cancel();
    setListening(false);
    setSpeaking(false);
    setActive(false);
    setBusy(false);
    setConversationId("");
    setOrder(null);
    setReadyToConfirm(false);
    setTranscript([]);
    setMessage("");
    setError("");
    setSuccess("");
    busyRef.current = false;
  };

  const submitText = async (event) => {
    event.preventDefault();
    await handleSendMessage(message);
  };

  const startDemoPaymentAttempt = async (orderId = paymentOrderId) => {
    if (!conversationId || !orderId || paymentBusy) return;
    setPaymentBusy(true);
    setPaymentError("");
    try {
      const attempt = await createDemoPaymentAttempt(conversationId, orderId);
      setPaymentAttempt(attempt);
    } catch (attemptError) {
      setPaymentError(attemptError.message);
    } finally {
      setPaymentBusy(false);
    }
  };

  const handleDemoPaymentResult = async (outcome) => {
    if (!paymentOrderId || !paymentAttempt?.payment_reference || paymentBusy) return;
    setPaymentBusy(true);
    setPaymentError("");
    try {
      const result = await simulateDemoPayment(
        conversationId,
        paymentOrderId,
        paymentAttempt.payment_reference,
        outcome,
      );
      setPaymentAttempt(result);
    } catch (resultError) {
      setPaymentError(resultError.message);
    } finally {
      setPaymentBusy(false);
    }
  };

  const submitOrder = async () => {
    if (!conversationId || !readyToConfirm || confirming) return;
    setConfirming(true);
    setError("");
    try {
      let cakePreview = null;
      try {
        cakePreview = cakeStudioRef.current?.getSnapshot() || null;
      } catch {
        cakePreview = null;
      }
      const confirmedOrder = await confirmOrder(conversationId, {
        cake_shape: cakeCustomization.cake_shape,
        cake_color: cakeCustomization.cake_color,
        estimated_price: cakeCustomization.estimated_price,
        cake_preview_png: cakePreview,
        cake_customization: buildCakeCustomizationPayload(cakeCustomization, order),
      });
      setPaymentOrderId(confirmedOrder.id);
      setPaymentAttempt(null);
      setPaymentError("");
      setCustomerView("payment");
      setSuccess("Your order is confirmed. The payment screen is DEMO ONLY.");
      setReadyToConfirm(false);
      shouldListenRef.current = false;
      recognitionRef.current?.stop();
      window.speechSynthesis?.cancel();
      setSpeaking(false);
      setListening(false);
      await startDemoPaymentAttempt(confirmedOrder.id);
    } catch (confirmError) {
      setError(confirmError.message);
    } finally {
      setConfirming(false);
    }
  };

  const toggleMute = () => {
    setMuted((current) => {
      if (!current) window.speechSynthesis?.cancel();
      return !current;
    });
  };

  const loadRecommendations = async (event) => {
    event.preventDefault();
    setRecommendationBusy(true);
    setRecommendationError("");
    try {
      const result = await getRecommendations({
        flavor: recommendationFlavor || null,
        occasion: recommendationOccasion || null,
        max_budget: recommendationBudget ? Number(recommendationBudget) : null,
      });
      setRecommendations(result.recommendations);
    } catch (recommendError) {
      setRecommendationError(recommendError.message);
    } finally {
      setRecommendationBusy(false);
    }
  };

  return (
    <main className="page-shell">
      <header className="site-header">
        <button className="brand brand-button" onClick={returnHome} aria-label="CakeAI – Cake Atelier home" type="button">
          <span className="brand-mark"><CakeMark /></span>
          <span><strong>CakeAI</strong><small>CAKE ATELIER</small></span>
        </button>
        <nav className="atelier-nav" aria-label="Primary customer navigation">
          {customerView !== "home" && <button type="button" onClick={returnHome}>Home</button>}
          <button type="button" onClick={openAssistant}>AI Assistant</button>
          <button type="button" onClick={openGallery}>Cake Designs</button>
        </nav>
        <div className="secure-label"><span className="online-dot" /> BOUTIQUE ORDERING</div>
      </header>

      {customerView === "home" && (
        <section className="atelier-home" aria-labelledby="atelier-title">
          <div className="atelier-hero">
            <img src="/atelier/hero.jpg" alt="Elegant celebration cake in a premium bakery setting" />
            <div className="atelier-hero-overlay" />
            <div className="atelier-hero-copy">
              <p className="eyebrow">CAKEAI – CAKE ATELIER</p>
              <h1 id="atelier-title">Imagine it.<br />Design it.<br /><em>Taste the magic.</em></h1>
              <p>Commission a celebration cake, explore signature designs, or let our AI assistant guide your order.</p>
            </div>
            <div className="atelier-home-actions">
              <button className="atelier-primary-action" type="button" onClick={openAssistant}>
                <span>AI Cake Assistant</span>
                <small>Text, voice &amp; recommendations</small>
              </button>
              <button className="atelier-secondary-action" type="button" onClick={openGallery}>
                <span>Choose a Cake Design</span>
                <small>Explore the signature collection</small>
              </button>
            </div>
          </div>
          <div className="atelier-home-notes">
            <span>Made for your moment</span>
            <span>Three-dimensional preview</span>
            <span>Bakery-confirmed pricing</span>
          </div>
        </section>
      )}

      {customerView === "gallery" && (
        <CakeTemplateGallery
          onCustomize={handleCustomizeTemplate}
          onBack={returnHome}
          onOpenAssistant={openAssistant}
        />
      )}

      {customerView === "assistant" && (
        <>
      <div className="content-grid">
        <section className="assistant-panel" aria-labelledby="welcome-title">
          <div className="panel-copy">
            <p className="eyebrow">YOUR CAKE, YOUR WAY</p>
            <h1 id="welcome-title">Welcome to CakeAI Voice Assistant!</h1>
            <p className="intro">Tell me about the cake you want to order. I’ll help gather the details, then read everything back for your approval.</p>
          </div>

          <div className={`assistant-orb ${listening ? "is-listening" : ""} ${speaking ? "is-speaking" : ""}`} aria-live="polite">
            <span className="orb-ring ring-one" />
            <span className="orb-ring ring-two" />
            <span className="orb-core"><CakeMark /></span>
          </div>
          <p className="voice-status">
            {listening ? "Listening… speak when you’re ready" : speaking ? "CakeAI is speaking…" : busy ? "Thinking…" : active ? "Ready when you are" : "Start a conversation to begin"}
          </p>

          <button
            className={`microphone-button ${listening ? "active" : ""}`}
            onClick={toggleMicrophone}
            aria-label={listening ? "Stop microphone" : "Start microphone"}
            disabled={busy || confirming || Boolean(success)}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <rect x="9" y="2.5" width="6" height="12" rx="3" />
              <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3.5M9 21.5h6" />
            </svg>
          </button>
          <span className="mic-caption">{active ? (listening ? "Tap to pause listening" : "Tap to speak") : "Tap to start"}</span>

          <div className="voice-controls">
            {!active ? (
              <button className="button button-primary" onClick={beginConversation} disabled={busy}>
                Start conversation
              </button>
            ) : (
              <button className="button button-secondary" onClick={endConversation}>
                End conversation
              </button>
            )}
            <button className="voice-toggle" onClick={toggleMute} aria-pressed={muted}>
              <span aria-hidden="true">{muted ? "◌" : "♫"}</span>
              {muted ? "Voice muted" : "Voice on"}
            </button>
          </div>
          {!speechSupported && <p className="support-note">This browser does not support speech recognition. Text chat is available below.</p>}
        </section>

        <section className="conversation-panel" aria-labelledby="conversation-title">
          <div className="conversation-heading">
            <div>
              <p className="eyebrow">CAKEAI ASSISTANT</p>
              <h2 id="conversation-title">Your conversation</h2>
            </div>
            <span className={`assistant-state ${speaking ? "speaking" : ""}`}>
              <span className="online-dot" /> {speaking ? "Speaking" : "Here to help"}
            </span>
          </div>

          <div className="transcript" aria-live="polite" aria-relevant="additions text">
            {transcript.length === 0 ? (
              <div className="conversation-empty">
                <span className="mini-mark"><CakeMark /></span>
                <p>Your conversation will appear here when you speak or send a message.</p>
              </div>
            ) : transcript.map((item, index) => (
              <div className={`message-row ${item.role}`} key={`${item.role}-${index}`}>
                {item.role === "assistant" && <span className="mini-mark"><CakeMark /></span>}
                <p className="message-bubble">{item.text}</p>
              </div>
            ))}
            {busy && <div className="message-row assistant"><span className="mini-mark"><CakeMark /></span><p className="message-bubble thinking-dots"><i /><i /><i /><span className="sr-only">CakeAI is thinking</span></p></div>}
          </div>

          <form className="text-entry" onSubmit={submitText}>
            <label className="sr-only" htmlFor="customer-message">Type your message</label>
            <input
              id="customer-message"
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              placeholder="Type your message here…"
              maxLength={2000}
              disabled={busy || confirming || Boolean(success)}
            />
            <button type="submit" disabled={!message.trim() || busy || confirming || Boolean(success)} aria-label="Send message">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m3 11 18-8-7 18-3-7-8-3Z" /><path d="m11 14 5-5" /></svg>
            </button>
          </form>
          <p className="text-hint">You can speak or type at any time. No price is confirmed until the bakery reviews your order.</p>

          {error && <p className="feedback error" role="alert">{error}</p>}
          {success && <p className="feedback success" role="status">{success}</p>}
          <OrderSummary
            order={readyToConfirm ? order : null}
            onConfirm={submitOrder}
            busy={confirming}
            customization={cakeCustomization}
          />
        </section>
      </div>
      <Cake3DStudio
        ref={cakeStudioRef}
        order={studioOrder}
        template={selectedTemplate}
        activeLibraryOption={activeLibraryOption}
        initialCustomization={selectedTemplate ? cakeCustomization : null}
        onCustomizationChange={handleCustomizationChange}
      />
      <section className="recommendation-section" aria-labelledby="recommendations-title">
        <div className="recommendation-heading">
          <div>
            <p className="eyebrow">A LITTLE HELP FROM AI</p>
            <h2 id="recommendations-title">Recommended For You (AI)</h2>
            <p>Choose a celebration, flavour, or budget to discover your next favorite cake.</p>
          </div>
        </div>
        <form className="recommendation-filters" onSubmit={loadRecommendations}>
          <label>
            Occasion
            <select value={recommendationOccasion} onChange={(event) => setRecommendationOccasion(event.target.value)}>
              <option value="">Any occasion</option>
              {["Birthday", "Anniversary", "Wedding", "Graduation", "Congratulations"].map((item) => <option key={item}>{item}</option>)}
            </select>
          </label>
          <label>
            Flavor
            <select value={recommendationFlavor} onChange={(event) => setRecommendationFlavor(event.target.value)}>
              <option value="">Any flavor</option>
              {["Chocolate", "Red Velvet", "Vanilla", "Butterscotch", "Black Forest", "Strawberry", "Pineapple"].map((item) => <option key={item}>{item}</option>)}
            </select>
          </label>
          <label>
            Maximum budget
            <select value={recommendationBudget} onChange={(event) => setRecommendationBudget(event.target.value)}>
              <option value="">Any budget</option>
              <option value="800">Up to ₹800</option>
              <option value="1200">Up to ₹1,200</option>
              <option value="2000">Up to ₹2,000</option>
              <option value="3000">Up to ₹3,000</option>
            </select>
          </label>
          <button className="button button-primary" type="submit" disabled={recommendationBusy}>
            {recommendationBusy ? "Finding cakes…" : "Find my cakes"}
          </button>
        </form>
        {recommendationError && <p className="recommendation-error" role="alert">{recommendationError}</p>}
        {recommendations.length > 0 && (
          <div className="recommendation-cards" aria-live="polite">
            {recommendations.map((cake) => (
              <article className="recommendation-card" key={cake.cake_id}>
                <div className="recommendation-image-wrap">
                  <img
                    alt={`${cake.cake_name} cake design`}
                    className="recommendation-image"
                    height="220"
                    loading="lazy"
                    src={getRecommendationTemplate(cake).previewImage}
                    width="320"
                  />
                  <span className="recommendation-icon" aria-hidden="true">✦</span>
                </div>
                <div className="recommendation-card-content">
                  <p className="eyebrow">{cake.flavor} · {cake.occasion}</p>
                  <h3>{cake.cake_name}</h3>
                  <p>{cake.weight_kg} kg · Rated {cake.rating.toFixed(1)} / 5</p>
                  <div className="recommendation-card-footer">
                    <strong>₹{Number(cake.price_inr).toLocaleString("en-IN")}</strong>
                    <small>AI match {Math.round(cake.similarity_score * 100)}%</small>
                  </div>
                  <button className="button button-secondary" type="button" onClick={() => handleCustomizeRecommendation(cake)}>
                    Customize in 3D
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
        {recommendations.length === 0 && !recommendationBusy && !recommendationError && (
          <p className="recommendation-empty">Your AI-picked cakes will appear here.</p>
        )}
      </section>
        </>
      )}

      {customerView === "designer" && selectedTemplate && (
        <section className="atelier-designer" aria-labelledby="atelier-designer-title">
          <nav className="atelier-breadcrumb atelier-designer-breadcrumb" aria-label="Designer navigation">
            <button type="button" onClick={openGallery}>Gallery</button>
            <span aria-hidden="true">/</span>
            <strong>{selectedTemplate.recommendationCakeName || selectedTemplate.cakeName}</strong>
          </nav>
          <header className="atelier-designer-header">
            <div>
              <p className="eyebrow">3D CAKE DESIGNER</p>
              <h2 id="atelier-designer-title">{selectedTemplate.recommendationCakeName || selectedTemplate.cakeName}</h2>
            </div>
            <button className="atelier-back-button" type="button" onClick={openGallery}>Back to gallery</button>
          </header>
          <div className="atelier-designer-layout">
            <aside className="atelier-component-library">
              <p className="atelier-panel-label">Component library</p>
              {["Layers", "Cream & frosting", "Fillings", "Toppings", "Decorations", "Candles & toppers"].map((item) => (
                <button
                  type="button"
                  className={activeLibraryOption === item ? "active" : ""}
                  aria-pressed={activeLibraryOption === item}
                  onClick={() => setActiveLibraryOption(item)}
                  key={item}
                >
                  <span>{item}</span>
                  <small>Available</small>
                </button>
              ))}
            </aside>
            <div className="cake-studio-anchor" ref={cakeStudioSectionRef}>
              <Cake3DStudio
                ref={cakeStudioRef}
                order={studioOrder}
                template={selectedTemplate}
                activeLibraryOption={activeLibraryOption}
                initialCustomization={cakeCustomization}
                onCustomizationChange={handleCustomizationChange}
              />
            </div>
            <aside className="atelier-designer-summary">
              <p className="atelier-panel-label">Atelier summary</p>
              <dl>
                <div><dt>Template</dt><dd>{cakeCustomization.cake_template_name}</dd></div>
                <div><dt>Shape</dt><dd>{cakeCustomization.cake_shape}</dd></div>
                <div><dt>Weight</dt><dd>{cakeCustomization.cake_weight}</dd></div>
                <div><dt>Flavour</dt><dd>{cakeCustomization.cake_flavour}</dd></div>
                <div><dt>Layers</dt><dd>{cakeCustomization.cake_layers}</dd></div>
                <div><dt>Cream</dt><dd>{cakeCustomization.cake_cream}</dd></div>
                <div><dt>Filling</dt><dd>{cakeCustomization.cake_filling}</dd></div>
                <div><dt>Frosting</dt><dd>{cakeCustomization.cake_color}</dd></div>
                <div><dt>Toppings</dt><dd>{cakeCustomization.cake_toppings?.join(", ") || "None"}</dd></div>
                <div><dt>Decorations</dt><dd>{cakeCustomization.cake_decorations?.join(", ") || "None"}</dd></div>
                <div>
                  <dt>Topper</dt>
                  <dd>
                    {cakeCustomization.cake_topper}
                    {cakeCustomization.cake_topper_text ? `: ${cakeCustomization.cake_topper_text}` : ""}
                  </dd>
                </div>
                <div><dt>Inscription</dt><dd>{cakeCustomization.cake_inscription || "None"}</dd></div>
                <div><dt>Estimated price</dt><dd>₹{Number(cakeCustomization.estimated_price || 0).toLocaleString("en-IN")}</dd></div>
              </dl>
              <button className="atelier-primary-action atelier-continue" type="button" onClick={continueOrdering}>
                <span>Continue ordering</span>
                <small>Use the AI Cake Assistant</small>
              </button>
            </aside>
          </div>
        </section>
      )}

      {customerView === "payment" && (
        <DemoPaymentPage
          orderId={paymentOrderId}
          payment={paymentAttempt}
          busy={paymentBusy}
          error={paymentError}
          onStartAttempt={() => startDemoPaymentAttempt()}
          onSimulate={handleDemoPaymentResult}
        />
      )}
      <footer className="site-footer"><span>Thoughtfully baked by your local CakeAI bakery</span><span>No payment details requested</span></footer>
    </main>
  );
}
