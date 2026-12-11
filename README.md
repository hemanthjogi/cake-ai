# CakeAI — AI Cake Ordering System

CakeAI is a college mini project for collecting confirmed cake orders through the Telegram chat assistant, a separate browser-based customer voice assistant, and an existing Vapi integration, then managing them in an owner-only web dashboard.

## End-to-end workflow

1. A Telegram user sends `/start` to the bot. When the customer website URL is configured, the welcome message links to the browser voice ordering site and also offers a separate **AI Chat Assistance** conversation in Telegram. The browser site can also be opened directly.
2. The voice or Telegram assistant collects 13 order details: customer name and phone, cake type, flavour, weight and design, cake message, occasion, pickup or delivery, required date and time, delivery address (for delivery), and special instructions. It reads the completed order back before asking for confirmation.
3. Only after explicit confirmation does the backend validate the order with Pydantic and save it to MongoDB. The owner dashboard reads those orders from the same database. Vapi can also submit a confirmed order through its authenticated API endpoint.
4. After confirming a website order, the customer can use the **UPI Demo** screen to simulate success or failure. The backend calculates the demo amount, validates the conversation against the order, and stores the payment state. The screen and receipt are clearly labelled demo-only; no UPI QR code, payment provider, or money transfer is involved.
5. The owner changes the order status to **Ready** in the dashboard. For a Telegram message to be sent, the customer must first be linked to the order: the owner creates an order-specific registration link, and the customer opens it in Telegram and presses **Start**. The backend then attempts the ready notification. Website ordering does not automatically register a Telegram account.

## What is included

- FastAPI backend with validated order APIs, Swagger UI, MongoDB/PyMongo persistence, owner login, and Vapi webhook authentication.
- A React/Vite owner dashboard with overview statistics, searchable orders, history, order details, and status actions.
- A free, simulated UPI Demo flow for confirmed website orders, with backend-controlled `pending`, `paid`, and `failed` states and payment status in the owner dashboard. It does not process real payments.
- A separate React/Vite customer voice website using browser speech APIs and a text fallback. The voice site and Telegram assistant share a server-side AI conversation service and the existing MongoDB `orders` collection.
- An interactive Three.js cake studio with ten template-specific starting designs, rounded layered cake forms, buttercream and ganache finishes, selectable piping, toppings, decorations, and toppers. Customers can orbit and zoom the model; confirmed customer orders store the customization for owner review, without changing pricing rules.
- Call-ID idempotency: a repeated submission for the same Vapi call is rejected with HTTP 409 instead of creating another order.
- Telegram Bot API notifications with secure, order-specific customer registration links. Tests mock all Telegram calls.
- `.env.example` files with placeholders only.

## Technology stack and layout

- **Backend:** Python, FastAPI, Pydantic, PyMongo, MongoDB, PyJWT, scikit-learn, pandas, NumPy, and the Groq SDK. Customer conversations use Groq's `openai/gpt-oss-20b` model by default; `GROQ_MODEL` can override it.
- **Owner dashboard:** React 18 and Vite; owner sessions use a bearer token held in the browser tab.
- **Customer voice site:** React 18 and Vite with browser speech recognition/synthesis where supported, plus text input.
- **Messaging/integrations:** Telegram Bot API webhooks and ready notifications; optional Vapi order submission.

```text
CakeAI/
├── backend/
│   ├── app/
│   │   ├── routes/       # Health, orders/auth, Telegram, customer voice APIs
│   │   ├── services/     # Conversation, order persistence, Telegram messages
│   │   ├── main.py       # FastAPI application
│   │   ├── models.py     # Pydantic request/response and order models
│   │   ├── config.py     # Backend environment loading
│   │   └── database.py   # MongoDB client and collections
│   ├── tests/            # Backend API/service tests
│   ├── .env.example
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/             # Owner dashboard (Vite port 5173)
├── customer-voice-frontend/ # Customer voice/text site (run on port 5174)
├── ml/                   # Synthetic order data and trained recommendation/classification models
└── README.md
```

The customer voice project has its own README with its local run instructions. `node_modules`, build output, and virtual environments are generated locally and are not source directories.

## Machine-learning features

The customer site includes an AI cake recommender. The owner dashboard can identify occasions coming up in two days, estimate reorder likelihood, and preview a generated reminder. Demo reminder sending is simulated and never contacts customers. Reminder endpoints use the existing owner bearer token; recommendation and message-classification endpoints are available to the customer website.

Generate the synthetic 500-order dataset and train the three serialized artifacts from the project root:

```powershell
.\backend\.venv\Scripts\python.exe .\ml\generate_data.py
.\backend\.venv\Scripts\python.exe .\ml\train_models.py
```

The CSV is written to `ml/data/cake_orders.csv`; the recommender, occasion classifier, and repeat-order predictor are saved under `ml/models/`. Training prints holdout accuracy and macro F1 for both classifiers. The generated dataset includes several anniversary dates exactly 363 days before generation, allowing the two-day reminder preview to be demonstrated immediately. With no live database orders, the owner reminder panel uses these synthetic examples; once MongoDB has orders, it uses that order history instead.

The integrated endpoints are `POST /api/ml/recommend`, `POST /api/ml/predict-occasion`, owner-authenticated `GET /api/ml/upcoming-reminders`, and owner-authenticated demo `POST /api/ml/send-reminders`. Train the artifacts before starting the backend. The backend's existing CORS configuration covers the customer site and dashboard development origins.

## Requirements

- Python 3.10 or later (Python 3.14 is supported by the dependencies in this project).
- Node.js 18 or later and npm.
- MongoDB Community Server running locally, or a MongoDB Atlas database.
- A Vapi account, an existing CakeAI assistant, and a phone number/telephony provider for live calls. Vapi and telephony availability, phone-number provisioning, and paid plan limits depend on your account/provider.
- A Telegram bot created with BotFather. The bot must be configured with a public HTTPS webhook before it can receive `/start` updates.
- A Groq API key configured only on the backend to enable live AI responses for Telegram and the voice website. No AI response is fabricated when the key is missing.

## Local startup

Run the backend and owner frontend manually in separate PowerShell terminals using the commands in sections 1 and 2 below.

- Backend health: `http://127.0.0.1:8000/api/health`
- Swagger UI: `http://127.0.0.1:8000/docs`
- Owner frontend: `http://127.0.0.1:5173`

## 1. Connect MongoDB and configure backend

Open PowerShell in this project folder:

```powershell
cd "D:\2026-CAKE-AI\MINI PROJECT (Cake-AI)\CakeAI\backend"
Copy-Item .env.example .env
```

Edit `backend\.env`:

- `MONGODB_URI`: local MongoDB is `mongodb://localhost:27017`. For Atlas, use the connection string from your cluster and URL-encode any special characters in the database password.
- `DATABASE_NAME`: defaults to `cakeai`.
- Set unique, private values for `OWNER_USERNAME`, `OWNER_PASSWORD`, `OWNER_JWT_SECRET`, and `VAPI_WEBHOOK_SECRET`. Use different random secrets of at least 32 characters for the JWT signing key and Vapi webhook credential. Do not commit `.env`.
- Set `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME`, and a separate `TELEGRAM_WEBHOOK_SECRET`. Keep the token and webhook secret only in `backend\.env`. The bot username is public; the bot token is not.
- `GROQ_API_KEY`: the private server-side key used by the shared Telegram and customer voice AI assistant. Do not place it in either frontend.
- `GROQ_MODEL`: optional; defaults to `openai/gpt-oss-20b`.
- `CUSTOMER_VOICE_FRONTEND_URL`: the public HTTPS URL opened by `/start` and the customer ordering link. Use the deployed customer voice website for normal use; a temporary public tunnel is suitable only for local live testing.
- `CORS_ORIGINS`: include the owner and customer frontend origins during development (the example includes `localhost` and `127.0.0.1` on ports 5173/5174); set the exact dashboard and customer website origins when deployed.

### Environment variable reference

| Variable | Used by | Description |
|---|---|---|
| `MONGODB_URI` | Backend | MongoDB connection URI. |
| `DATABASE_NAME` | Backend | MongoDB database name. |
| `OWNER_USERNAME` | Backend | Owner dashboard login name. |
| `OWNER_PASSWORD` | Backend | Owner dashboard login password. |
| `OWNER_JWT_SECRET` | Backend | Secret used to sign owner session tokens. |
| `VAPI_WEBHOOK_SECRET` | Backend | Credential expected in the `X-Vapi-Secret` header for `POST /api/orders`. |
| `TELEGRAM_BOT_TOKEN` | Backend | Private Telegram Bot API credential. |
| `TELEGRAM_BOT_USERNAME` | Backend | Public bot username used to build Telegram links. |
| `TELEGRAM_WEBHOOK_SECRET` | Backend | Validates Telegram webhook requests. |
| `GROQ_API_KEY` | Backend | Private key for Groq-powered assistant responses. |
| `GROQ_MODEL` | Backend | Optional Groq model selection; defaults to `openai/gpt-oss-20b`. |
| `CUSTOMER_VOICE_FRONTEND_URL` | Backend | Public HTTPS customer website linked from Telegram `/start`. |
| `CORS_ORIGINS` | Backend | Comma-separated browser origins permitted by the API. |
| `VITE_API_BASE_URL` | Both frontends | Public API base URL used by the browser app; never put credentials here. |

Create and activate a virtual environment, then install dependencies:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

If PowerShell blocks activation, allow it for the current terminal with `Set-ExecutionPolicy -Scope Process Bypass`, then activate again. Start MongoDB separately before using the API. For MongoDB Community Server, confirm its Windows service is running; for Atlas, allow the backend's network address in the Atlas network access list.

Start the backend from `backend`:

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Visit [http://localhost:8000/docs](http://localhost:8000/docs) for Swagger UI. `GET /api/health` checks MongoDB and reports non-secret Telegram configuration status and whether the customer website URL is configured; it does not return credentials or the URL. The backend imports and starts without connecting to MongoDB, but health checks and order APIs require a reachable database.

## 2. Run the owner dashboard

In another PowerShell terminal:

```powershell
cd "D:\2026-CAKE-AI\MINI PROJECT (Cake-AI)\CakeAI\frontend"
Copy-Item .env.example .env
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173) and sign in with `OWNER_USERNAME` and `OWNER_PASSWORD` from `backend\.env`. The short-lived owner JWT stays in that browser tab's `sessionStorage`; it is not embedded in the frontend bundle. `VITE_API_BASE_URL` is only a backend URL and must never contain a secret.

The dashboard offers:

- Overview counts for total, new, confirmed, ready, and completed orders.
- Search by customer, phone, or cake; status filtering; active orders and completed/cancelled history.
- Customer/order details, pickup or delivery details, and an owner-verification label when no menu price has been verified.
- Confirmed status actions for preparing, ready, completed, and cancelled.
- Telegram registration state and notification result for each order. “Sent” is shown only when Telegram returns `ok: true`; provider rejection is recorded as failed. Unregistered customers are clearly identified and are never messaged.

The browser can use localhost for development. Use HTTPS for deployed customer websites and live Vapi calls.

## 3. Run the separate customer voice website

In another PowerShell terminal:

```powershell
cd "D:\2026-CAKE-AI\MINI PROJECT (Cake-AI)\CakeAI\customer-voice-frontend"
Copy-Item .env.example .env
npm install
npm run dev -- --host 127.0.0.1 --port 5174
```

Open [http://127.0.0.1:5174](http://127.0.0.1:5174). Vite does not set port 5174 in this project's configuration, so the explicit `--port` argument is needed to run it alongside the owner dashboard. The frontend only needs the public `VITE_API_BASE_URL` backend address. For a deployed website, set `VITE_API_BASE_URL` to the public HTTPS backend base URL at build time; if frontend and backend share an origin, configure the web server to proxy `/api` to the backend. Add the customer website origin to backend `CORS_ORIGINS` when the origins differ. Speech recognition requires browser support and microphone permission; HTTPS is required in production. When speech recognition is unavailable or permission is denied, customers can continue with the text input. Speech synthesis uses the browser.

The AI assistant collects and reads back the order details. The customer must press **Confirm and send order** before the backend validates and stores the order. Customers can open and use this ordering page without owner registration or Telegram mobile-number registration. The Groq API key remains in `backend\.env`. For website orders, the existing server-side cake pricing rules calculate the amount used by the demo payment; this amount is a simulation only and is not a real-money charge. Orders submitted from either customer surface appear in the existing owner dashboard. Telegram registration is a separate, optional step for order-ready messages.

## 4. Vapi configuration

The existing Vapi assistant is not provisioned or changed by this repository. In the Vapi dashboard, add an **API Request** tool to the existing assistant:

1. **Tool name:** `save_cake_order`
2. **Method:** `POST`
3. **Request URL:** `https://<your-deployed-backend-host>/api/orders` — replace this with your real deployed HTTPS backend URL. Do not use localhost; Vapi's cloud cannot access your computer's localhost.
4. **Header:** `X-Vapi-Secret: <the VAPI_WEBHOOK_SECRET value from backend .env>`. Configure it as a protected tool credential/header in Vapi; do not put it in the assistant's spoken prompt, frontend, or a public repository.
5. **Content-Type:** `application/json`.
6. Configure a JSON request body using the structured fields gathered during the conversation. Use Vapi's actual variable picker/structured values to map each field; merely defining structured output does **not** make an HTTP request.

The request schema is:

```json
{
  "customer_name": "string",
  "customer_phone": "string",
  "cake_type": "string",
  "cake_flavour": "string",
  "cake_weight": "string",
  "cake_design": "string",
  "cake_message": "string",
  "occasion": "string",
  "pickup_or_delivery": "pickup",
  "required_date": "2027-02-14",
  "required_time": "15:30",
  "delivery_address": "",
  "special_instructions": "",
  "total_price": null,
  "customer_confirmed": true,
  "call_id": "<stable Vapi call ID>"
}
```

All listed keys are accepted by the backend. `cake_message`, `delivery_address`, and `special_instructions` may be empty when not applicable; `total_price` is optional and is always ignored by the backend. Dates use `YYYY-MM-DD`; times use 24-hour `HH:MM[:SS]`. `pickup_or_delivery` must be `pickup` or `delivery`; delivery requires an address. `call_id` must be stable across retries for the same call. The backend sets the order status and timestamps itself.

Map Vapi's collected values to the matching keys above, and map the platform's call identifier (for example its call ID value selected from the request builder) to `call_id`. Normalize the phone number into a country-code number. Set `customer_confirmed` to `true` only after the caller has heard a read-back of the cake, fulfilment, date/time, and address where applicable and explicitly confirmed. The assistant should not call the tool for a tentative, declined, or unconfirmed order. Treat a successful response as saved; a repeated submission for that call returns `409` and the existing order ID.

Suggested assistant workflow/instruction:

> Collect the customer's name, phone number, cake type, flavour, weight, design, cake message, occasion, pickup or delivery choice, required date and time, and delivery address when needed. Ask about special instructions. Read the order back naturally, including fulfilment and timing, and ask the customer to confirm. If any required detail is missing or the customer does not explicitly confirm, do not submit. After confirmation, call `save_cake_order` once with the mapped JSON fields and stable call ID. Never quote a price as confirmed; the bakery owner verifies pricing.

This project cannot configure Vapi assistant prompts, API Request tools, provider phone numbers, or paid account settings automatically. Confirm your Vapi tool supports securely configured custom headers and JSON body variable mapping for your account/version.

### Test `POST /api/orders` in Swagger

1. Make sure MongoDB is running and the backend has loaded `backend\.env`. The settings file is resolved from the backend package location, not the current working directory. Restart Uvicorn after editing `.env` so the process reloads its environment.
2. Open `http://localhost:8000/docs`, expand **POST `/api/orders`**, and click **Try it out**.
3. Enter a complete valid request body matching the JSON schema above. Use a new `call_id` for a new test order; replaying the same call ID correctly returns HTTP 409.
4. In the **X-Vapi-Secret** header field shown for the endpoint, enter the exact `VAPI_WEBHOOK_SECRET` value from `backend\.env`. It is an HTTP header, not a JSON body field and not the owner Bearer token. Do not paste it into a screenshot, shared terminal, or frontend.
5. Click **Execute**. A valid secret and valid confirmed order return HTTP 201. Missing or non-matching header returns HTTP 401; missing/short backend configuration returns HTTP 503; invalid/unconfirmed order data returns HTTP 422.

The backend compares the header and configured secret with a constant-time comparison and does not log the secret. If Swagger returns 401, restart the backend after any `.env` edit and check that Swagger's **X-Vapi-Secret** header contains the same value configured in that backend process. A process-level `VAPI_WEBHOOK_SECRET` environment variable takes precedence over `.env` under python-dotenv's normal behavior; remove or update a stale process variable if one was set before launching Uvicorn.

## Local API and end-to-end testing

With MongoDB and the backend running, use Swagger UI or PowerShell. Set `VAPI_WEBHOOK_SECRET` in `.env`, then use the same value in the header:

```powershell
$headers = @{ "X-Vapi-Secret" = "your-configured-secret-at-least-32-characters" }
$body = @{
    customer_name = "Test Customer"
    customer_phone = "+15551234567"
    cake_type = "Birthday cake"
    cake_flavour = "Chocolate"
    cake_weight = "1 kg"
    cake_design = "Buttercream flowers"
    cake_message = "Happy birthday"
    occasion = "Birthday"
    pickup_or_delivery = "pickup"
    required_date = "2027-02-14"
    required_time = "15:30"
    delivery_address = ""
    special_instructions = ""
    total_price = $null
    customer_confirmed = $true
    call_id = "local-test-call-001"
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/orders" -Headers $headers -ContentType "application/json" -Body $body
```

To test Vapi against a local backend, expose the backend with a temporary HTTPS tunnel such as a properly secured Cloudflare Tunnel or ngrok tunnel, or deploy it to a trusted HTTPS host. Restrict access, protect the Vapi header secret, and do not leave a development tunnel or credentials exposed. A real Vapi call additionally requires an active assistant and telephony number/provider.

## 5. Create and configure the Telegram bot

1. In Telegram, open **@BotFather**, send `/newbot`, choose a display name and a unique bot username ending in `bot`. BotFather returns a bot token. Keep it private.
2. Set `TELEGRAM_BOT_TOKEN` to that token and `TELEGRAM_BOT_USERNAME` to the username without `@` in `backend\.env`.
3. Generate a long random `TELEGRAM_WEBHOOK_SECRET` (letters, digits, `_` and `-`); it must be different from the bot token. Restart the backend.
4. Deploy the backend to a public HTTPS address. Telegram's cloud cannot access localhost or a private development address. This project uses webhooks only; it does not start a polling worker or register the webhook automatically. Configure Telegram's `setWebhook` Bot API method after each backend URL/secret change with:
   - `url`: `https://<your-backend-host>/api/telegram/webhook`
   - `secret_token`: the exact `TELEGRAM_WEBHOOK_SECRET` value
   Telegram sends this value as `X-Telegram-Bot-Api-Secret-Token`. Use Telegram's official Bot API `setWebhook` method from a secure administration environment; avoid placing the bot token in source code, frontend settings, screenshots, or shared shell history. Only accept webhook traffic over HTTPS.
5. In BotFather, optionally set the bot's description and `/start` command. `/start` sends a welcome message with the configured customer website URL and a **Start your cake order** button; it also offers AI Chat Assistance. Telegram chat messages use the shared AI assistant. Existing `/start <one-time-token>` customer notification registration continues to work independently of website ordering.

### Local live testing with Cloudflare Tunnel

For a temporary end-to-end test, run the backend and both frontends locally, then expose the backend and customer website from two additional terminals. Cloudflare Tunnel prints a public HTTPS URL for each process.

Backend tunnel, in one terminal:

```powershell
cloudflared tunnel --url http://127.0.0.1:8000
```

Customer website tunnel, in another terminal:

```powershell
cloudflared tunnel --url http://127.0.0.1:5174
```

The two tunnel URLs are different: set backend `CUSTOMER_VOICE_FRONTEND_URL` to the customer website tunnel URL, and include that same website origin in `CORS_ORIGINS`. Set customer `VITE_API_BASE_URL` to the backend tunnel URL. Use only the URL value (for example, `VITE_API_BASE_URL=https://<BACKEND_TUNNEL>`); do not repeat the variable name inside the value. After changing either `.env`, restart the corresponding backend or Vite process—neither process reloads `.env` values automatically. Vite remains bound to `127.0.0.1`; its config permits Cloudflare quick-tunnel hostnames without exposing the dev server on the local network.

Configure Telegram's webhook URL as `https://<BACKEND_TUNNEL>/api/telegram/webhook` and its `secret_token` as the configured `TELEGRAM_WEBHOOK_SECRET`. For example, the Bot API request shape is:

```text
POST https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/setWebhook
url=https://<BACKEND_TUNNEL>/api/telegram/webhook
secret_token=<TELEGRAM_WEBHOOK_SECRET>
```

Use the real values only in a trusted local secret store or secure administration environment; do not paste them into this README, source code, frontend settings, or shared shell history. Temporary tunnel URLs change, so update the frontend/backend settings and call `setWebhook` again whenever the URLs change. A successful `setWebhook` configures message delivery; it does not configure MongoDB or Groq.

The backend validates the Telegram webhook secret, processes private `/start` menu and `/start <one-time-token>` messages, and accepts only registration tokens created for a real order by an authenticated owner. It stores a SHA-256 token hash (not the raw registration token), expires links after seven days, and associates a Telegram chat ID only after the customer opens their specific order link. A phone number by itself is never treated as proof of Telegram identity. Chat IDs are stored in MongoDB and never accepted from the React client. The `/api/health` response includes a boolean `customer_voice.frontend_url_configured`; it never returns the URL or any secret.

### Test the customer entry flow

1. Deploy the customer voice website and backend at public HTTPS addresses. Set backend `CUSTOMER_VOICE_FRONTEND_URL` to the website URL; set the frontend build's `VITE_API_BASE_URL` to the backend URL (or proxy `/api` on the same origin), and allow the website origin in `CORS_ORIGINS`.
2. Verify `GET https://<your-backend-host>/api/health` reports `customer_voice.frontend_url_configured: true` and Telegram `configured` and `webhook_configured` as `true`.
3. Configure `setWebhook` to `https://<your-backend-host>/api/telegram/webhook` with the same `TELEGRAM_WEBHOOK_SECRET` as the backend. Check Telegram's `getWebhookInfo` in a secure admin environment; never put the bot token in a frontend or shared logs.
4. In Telegram, open the bot identified by `TELEGRAM_BOT_USERNAME` and press **Start**. Confirm that the welcome reply includes the configured website URL and that **Start your cake order** opens the voice assistant. Start speaking (or use text), confirm the completed order, then sign in to the owner dashboard and verify it appears. This ordering flow does not use a customer registration link.
5. The local development URL (`127.0.0.1:5174`) is only reachable on the development computer. It is not a valid customer link for Telegram users outside that computer.

### Register a customer and test “Order Ready”

1. Create a confirmed test order through the Vapi tool or local API. Sign in to the dashboard and open that order's details.
2. If the panel says **Customer not registered**, select **Create customer registration link**. Share that private `https://t.me/<bot>?start=...` link with that customer through a channel you control. The link is order-specific, expires in seven days, and can be used once; do not post it publicly.
3. The customer opens the link in Telegram and explicitly presses **Start**. They must start the bot before Telegram permits the bot to message them. The backend webhook securely links the private chat ID to that customer's order record and replies: “CakeAI notifications activated successfully! You will receive your cake order updates here.” Repeating `/start` with the same used link and chat is safe. Use **Refresh status** in the dashboard to confirm registration.
4. Click **Order Ready** and confirm the status change. The backend first updates the order to `ready`, checks for a registered chat, then calls Telegram `sendMessage`. The dashboard reports Telegram's actual result and timestamp. If no bot start occurred, no message is sent and the dashboard says why.
5. If delivery fails, the provider error is recorded. After resolving the issue, use **Retry Telegram notification** on the Ready order. Already accepted messages cannot be retried, and the backend rejects concurrent/repeated successful notification attempts.

Telegram does not provide a delivery receipt through `sendMessage`: a `sent` state means the Bot API returned `ok: true` and accepted the message, not that the person read it. Telegram token, username, and webhook secret are backend-only; the frontend receives neither the token nor arbitrary chat IDs.

## API summary

Owner endpoints require `Authorization: Bearer <owner-session-token>`. Obtain a token by posting the configured username and password to `/api/auth/login`. Vapi submission uses `X-Vapi-Secret`, not the owner token.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Backend, MongoDB, and non-secret notification configuration status |
| `POST` | `/api/auth/login` | Owner login; returns a 12-hour bearer token |
| `POST` | `/api/orders` | Save a confirmed Vapi order; duplicate `call_id` returns HTTP 409 |
| `POST` | `/api/customer-voice/conversations` | Create an anonymous voice conversation session |
| `POST` | `/api/customer-voice/conversations/{conversation_id}/messages` | Get a real AI response and validated order draft |
| `POST` | `/api/customer-voice/conversations/{conversation_id}/orders` | Save the explicitly confirmed voice order idempotently |
| `POST` | `/api/customer-voice/conversations/{conversation_id}/orders/{order_id}/payment-attempt` | Start or resume a website order's demo payment attempt |
| `POST` | `/api/customer-voice/conversations/{conversation_id}/orders/{order_id}/payment-result` | Simulate success or failure for the active demo attempt |
| `GET` | `/api/orders` | Owner list with search, repeated `order_status` filters, limit, and skip |
| `GET` | `/api/orders/{order_id}` | Owner order details |
| `PATCH` | `/api/orders/{order_id}/status` | Owner status update; transition to Ready attempts Telegram once |
| `POST` | `/api/orders/{order_id}/telegram-registration-link` | Owner generates a private, expiring Telegram `/start` link |
| `POST` | `/api/orders/{order_id}/telegram-notification/retry` | Owner retries an eligible failed notification |
| `POST` | `/api/telegram/webhook` | Telegram updates; requires `X-Telegram-Bot-Api-Secret-Token` |
| `GET` | `/api/stats` | Owner dashboard order counts |
| `POST` | `/api/ml/recommend` | Recommend up to three cakes using occasion, flavor, budget, and optional customer history |
| `POST` | `/api/ml/predict-occasion` | Predict an occasion and confidence from a cake message |
| `GET` | `/api/ml/upcoming-reminders` | Owner-only two-day annual occasion reminder preview |
| `POST` | `/api/ml/send-reminders` | Owner-only simulated reminder dispatch; sends no external messages |

MongoDB creates unique indexes on `call_id` and active demo payment references. MongoDB ObjectIds are validated before lookup. Demo payment endpoints require the order ID to match the server-side conversation's call ID, and payment results must match the active reference and pending state. Orders store no payment card data, passwords, OTPs, or call recordings. The backend never trusts a frontend-supplied amount or the Vapi-supplied price. Conversation state is stored separately from orders and does not create a duplicate order collection.

## Tests and production notes

From `backend` with the development dependencies installed:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m compileall app
```

The tests use an in-memory MongoDB mock and mocked Telegram API responses; no MongoDB service, Vapi call, bot token, or real customer notification is needed for them.

Before deployment, use strong unique secrets, HTTPS, a managed MongoDB account with least-privilege credentials and network restrictions, restrictive CORS origins, and a protected secrets manager/environment. Keep Telegram credentials backend-only. Back up MongoDB and review backend/provider logs. The UPI Demo feature is only a local simulation: it uses no payment gateway, API keys, KYC, or real-money transactions and must not be presented as a real payment system.

## Troubleshooting

- **Health returns 503:** verify MongoDB is running, the URI/database are correct, and Atlas permits the backend's IP.
- **Dashboard cannot connect:** confirm Uvicorn is on port 8000, Vite's `VITE_API_BASE_URL` matches, and `CORS_ORIGINS` includes the dashboard origin; restart after changing `.env`.
- **Owner login fails:** verify the username/password and `OWNER_JWT_SECRET` in `backend\.env`; restart the backend after edits.
- **Vapi gets 401/503:** set the same `VAPI_WEBHOOK_SECRET` in the backend and Vapi's protected `X-Vapi-Secret` header; confirm the deployed URL is HTTPS and reachable from Vapi.
- **Vapi receives 422:** compare its JSON keys/types to the request schema; confirm `customer_confirmed` is true, the date/time format is valid, delivery has an address, and phone is valid.
- **Vapi gets 409:** that `call_id` already has an order; inspect the dashboard instead of retrying with a different ID.
- **Telegram webhook is not receiving updates:** verify the backend is public over HTTPS, Telegram `setWebhook` points to `/api/telegram/webhook`, and `secret_token` exactly matches `TELEGRAM_WEBHOOK_SECRET`. This application does not poll Telegram.
- **Telegram `/start` has no customer link:** verify `/api/health` reports `customer_voice.frontend_url_configured: true`; set `CUSTOMER_VOICE_FRONTEND_URL` to the public website URL and restart/redeploy the backend.
- **Customer website cannot reach the backend:** set `VITE_API_BASE_URL` to the public backend URL in the customer frontend's production build, or proxy `/api` to the backend on the same origin. Check `CORS_ORIGINS` if they are separate origins.
- **Customer is not registered:** generate the order-specific link, ensure the customer opens it in a private chat, and ask them to press **Start**. A phone number alone cannot register them.
- **No ready message:** inspect the order's Telegram status/error, confirm the customer is registered and bot token/username are configured, and check Telegram's webhook/API status.
