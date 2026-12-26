# CakeAI

CakeAI is an intelligent, full-stack voice- and chat-based ordering platform for artisanal bakeries. Customers can describe a cake order in a conversation, customize and preview it in 3D, and explicitly confirm it before it is saved. Bakery owners manage orders and fulfillment from a centralized dashboard.

## Features

- **Conversational order capture:** Groq LLMs extract a 13-field order (customer name and phone, cake type, flavour, weight, design, inscription, occasion, pickup or delivery, required date and time, delivery address, and special instructions). The backend validates assistant responses with strict Pydantic schemas; a delivery address is required only for delivery orders. Orders are stored only after explicit customer confirmation.
- **Voice and text ordering:** The customer React app uses the browser's W3C Web Speech API where supported, with text input as a fallback.
- **Cake Atelier and template gallery:** Browse the signature cake collection by occasion, open a design in the 3D designer, or continue directly to the voice and chat assistant.
- **Interactive 3D Cake Studio:** Three.js/WebGL customizer with ten starting templates, Round, Square, and Heart shapes, up to three layers, adjustable weight and flavour, frosting, fillings, toppings, decorations, piping, candles, toppers, and inscriptions. Customers can rotate the cake, review a live INR estimate, and send the full customization with their confirmed MongoDB order.
- **Demo payment:** An explicitly non-scannable QR-style illustration accompanies simulated UPI payment outcomes. No bank or real-money transfer is involved.
- **Live INR estimate:** A rule-based pricing engine estimates a base price from flavour and weight, with shape and custom-design add-ons. The estimate is shown for guidance; the bakery confirms final pricing.
- **Telegram messaging:** The Telegram bot handles chat-based order conversations and can link a customer's chat to an order. The Bot API sends order-ready updates and `sendPhoto` cake previews with an order summary. The backend health endpoint reports Telegram notification and webhook configuration; the Owner Dashboard displays configuration alerts.
- **Owner Dashboard:** A React dashboard backed by FastAPI and MongoDB for order tracking, customer registration status, notification results, and fulfillment status updates.

## Architecture and technology

```text
Customer Voice App (React, port 5174)
  └── Three.js Cake Studio (shared component and helpers)
        └── FastAPI backend (port 8000) ── MongoDB
              ├── Groq conversation extraction and validation
              └── Telegram Bot API notifications and previews

Owner Dashboard (React, port 5173) ── FastAPI backend ── MongoDB
```

- **Backend:** Python, FastAPI, Uvicorn, Pydantic, PyMongo/MongoDB.
- **Frontend:** React, Vite, Three.js/WebGL, W3C Web Speech API.
- **AI and messaging:** Groq LLM API and Telegram Bot API.
- **Styling:** The current apps use project CSS stylesheets. Tailwind CSS is not currently installed or configured.
- **3D Studio:** `cake-3d-studio/frontend/` contains the reusable renderer and pricing helpers; `cake-3d-studio/backend/` contains the pricing and Telegram preview helpers used by the backend integration.

## Run locally

The local development setup uses three terminals. You will need Python 3.10+, Node.js, a running MongoDB instance, and a Groq API key. Telegram credentials are optional for local ordering, but required to exercise Telegram messaging. Run commands below in PowerShell from the CakeAI repository root.

### 1. Backend API — port 8000

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env` and set at least:

```dotenv
MONGODB_URI=mongodb://localhost:27017
DATABASE_NAME=cakeai
GROQ_API_KEY=your-groq-api-key
```

For Telegram notifications, also configure `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME`, and `TELEGRAM_WEBHOOK_SECRET`. Set `CUSTOMER_VOICE_FRONTEND_URL` to the public HTTPS URL of the customer app to enable signed Telegram `/start` links; a plain local browser visit does not require that link.

Start the API:

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The API health check is at `http://127.0.0.1:8000/api/health`; interactive API documentation is at `http://127.0.0.1:8000/docs`.

### 2. Owner Dashboard — port 5173

In a second terminal:

```powershell
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173`.

### 3. Customer Voice App and 3D Studio — port 5174

In a third terminal:

```powershell
cd customer-voice-frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5174
```

Open `http://127.0.0.1:5174`. The 3D Studio is imported directly from `cake-3d-studio/frontend/`; it does not need a separate server or install step. The customer app uses `http://localhost:8000` as its development API by default. For a deployed frontend, set `VITE_API_BASE_URL` to the backend's public base URL at build time.

Run the customer frontend tests and production build from `customer-voice-frontend`:

```powershell
npm test
npm run build
```

## Order and pricing notes

The conversational assistant collects and validates order details but does not quote prices. The separate Cake Studio estimator calculates an INR estimate from flavor, weight, shape, and design; its current rules add ₹100 for Square or Heart shapes and ₹150 for designs matching drip, fondant, custom, or theme. Bakery owners should verify estimates and confirm the final price.
