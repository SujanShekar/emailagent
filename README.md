# Local-First Payment Email Dashboard

A privacy-first, local-only dashboard that extracts payment details, receipts, and subscriptions from Gmail and provides financial insights.

## Security Constraints
- **100% Localhost:** Backend binds strictly to `127.0.0.1:8000`. No cloud servers or third-party telemetry.
- **Minimal Scope:** Requests strictly `https://www.googleapis.com/auth/gmail.readonly` (read-only; cannot send, modify, or delete mail).
- **OS Keychain Secrets:** Tokens are never saved in plain text or `.env` files. Refresh tokens are secured in the OS Keychain (Windows Credential Locker / macOS Keychain) via Python's `keyring` library. Short-lived access tokens exist only in process memory.
- **PKCE Loopback Flow:** OAuth 2.0 for Desktop/Installed apps (RFC 7636 & RFC 8252) using a dynamic loopback redirect (`http://127.0.0.1:<random-port>`).

---

## Project Structure

```text
├── backend/
│   ├── app/
│   │   ├── auth/          # Loopback OAuth 2.0, PKCE, OS keychain storage
│   │   ├── sync/          # Gmail API client, incremental sync, scheduler
│   │   ├── parsing/       # Normalizer, sender templates, generic extractor
│   │   ├── ml/            # Local classifier & feedback loop
│   │   ├── insights/      # Subscriptions, anomaly detection, forecasting
│   │   ├── db/            # SQLite with SQLCipher encryption
│   │   ├── api/           # FastAPI routes & middleware
│   │   ├── config.py      # App settings & CORS configuration
│   │   └── main.py        # FastAPI entry point
│   ├── tests/             # PKCE and API unit test suites
│   ├── requirements.in    # Abstract dependencies
│   ├── requirements.txt   # Pinned dependencies (pip-tools)
│   └── .venv/             # Python 3.11+ virtual environment
├── frontend/
│   ├── src/               # React + Tailwind CSS UI
│   ├── package.json
│   └── vite.config.ts     # Vite config with Tailwind v4 & API proxy
├── scripts/               # Takeout imports, labelling tools
├── docs/                  # Threat model & privacy documentation
└── payment-dashboard-plan.md
```

---

## Quickstart

### Prerequisites
- **Linux (Debian/Ubuntu/Pop!_OS):**
  ```bash
  sudo apt update && sudo apt install -y python3-venv python3-pip libsqlcipher-dev build-essential libsecret-1-dev nodejs npm
  ```
- **macOS:**
  ```bash
  brew install sqlcipher node
  ```
- **Windows:** Python 3.11+ and Node.js 18+.

---

### 1. Start the Backend

From the workspace root (`emailagent/`):

#### On Linux / macOS:
```bash
cd backend

# Create virtual environment (first time only)
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Start FastAPI server
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

#### On Windows (PowerShell):
```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

The backend API will start at:
- **API Base:** `http://127.0.0.1:8000`
- **Health Check:** `http://127.0.0.1:8000/api/health`
- **Interactive Swagger Docs:** `http://127.0.0.1:8000/docs`

---

### 2. Start the Frontend

In a separate terminal, navigate to the frontend directory:

```bash
cd frontend

# Install Node dependencies (first time only)
npm install

# Start Vite dev server
npm run dev
```

Visit **[http://localhost:5173](http://localhost:5173)** in your browser. (All `/api` requests are automatically proxied to the backend on `127.0.0.1:8000`).

---

## Google Cloud OAuth Setup

1. Open [Google Cloud Console](https://console.cloud.google.com/).
2. Enable the **Gmail API** in your project.
3. Configure the **OAuth Consent Screen** (User Type: External) and add the scope:
   `https://www.googleapis.com/auth/gmail.readonly`
4. Go to **Credentials** > **Create Credentials** > **OAuth client ID**.
5. Select application type: **Desktop app**.
6. Download the credentials JSON and place it as `credentials.json` in `backend/` or the project root. Alternatively, you can paste the **Client ID** and **Client Secret** into the dashboard UI to store them directly into the OS keychain.
7. Click **"Connect to Gmail"** in the dashboard.

---

## Bank Balances, Mutual Funds & Password-Protected PDFs

### Database Tables (SQLCipher)
- `bank_balances`: Stores multi-bank account snapshots (`opening_balance`, `total_debits`, `total_credits`, `closing_balance`, `calculated_closing_balance`, `is_reconciled`, `as_of_date`, `source_file`) with a `UNIQUE (bank_name, account_number, as_of_date, source_message_id)` constraint.
- `mf_holdings`: Stores mutual fund valuations (`fund_name`, `amc_name`, `folio_number`, `category`, `units`, `nav`, `invested_value`, `current_value`, `as_of_date`, `source_file`) with a `UNIQUE (fund_name, folio_number, as_of_date, source_message_id)` constraint.

### Finance & PDF Password Endpoints
All `/api/*` endpoints require the `X-Requested-With: EmailAgent` header (attached automatically by `apiFetch` in the frontend):
- `GET /api/finance/balances`: Latest snapshot per `(bank_name, account_number)` with masked account numbers (last 4 digits), per-bank totals, grand total, `all_reconciled`, and `unreconciled_accounts`.
- `GET /api/finance/balances/history?account=...`: Historical balance snapshots for an account.
- `GET /api/finance/mutual-funds`: Latest holding per `(fund_name, folio_number)` with `liquid_value`, `other_value`, `total_value`, and `by_category`.
- `POST /api/auth/pdf-passwords`: Stores a PDF decryption password in the OS keychain (never logged or returned) and resets `PASSWORD_PROTECTED` candidates to `PENDING` for reprocessing.
- `DELETE /api/auth/pdf-passwords`: Removes a specific PDF password (`?password=...`) or clears all stored PDF passwords.

### Local Document Validation Script
Validate `.eml`, `.pdf`, `.xlsx`, and `.csv` statements locally in memory without touching the database:
```bash
python scripts/test_finance_docs.py backend/tests/fixtures/finance
```
Real sample files can be placed in `backend/tests/fixtures/real/` (gitignored).
