# Local-First Payment Email Dashboard: Full Plan

**Goal:** A dashboard app that runs entirely on the user's own computer, reads payment emails from Gmail, extracts the details, and turns them into an aesthetic dashboard that helps with organizing money and making better financial decisions.

**Hard constraints**
- Local only: no hosting, no cloud backend, no server that ever sees email data
- Gmail only (for now)
- No external AI models or AI APIs. All intelligence is rules, statistics, and small local ML
- Security first

> "Unbreakable" does not exist. The realistic goal is a minimal attack surface, defense in depth, and storing as little sensitive data as possible. Local-only already removes the biggest risk class (a central server holding everyone's data).

---

## 1. Architecture

```
                 +-----------------------------------------+
                 |        User's computer (localhost)       |
                 |                                         |
  Google  <----> |  Sync worker  -->  Parser pipeline      |
  Gmail API      |  (OAuth+poll)      (rules + local ML)   |
  (HTTPS only)   |        |                  |             |
                 |        v                  v             |
                 |   OS keychain       Encrypted SQLite    |
                 |   (tokens, DB key)  (extracted fields)  |
                 |                           |             |
                 |                     Local API (FastAPI) |
                 |                     bound to 127.0.0.1  |
                 |                           |             |
                 |                     Dashboard UI        |
                 +-----------------------------------------+
```

The only outbound traffic is to Google (OAuth and Gmail API). Nothing else leaves the machine.

### Recommended stack

| Layer | Choice | Why |
|---|---|---|
| Backend | Python 3.11+ and FastAPI | Great for parsing, ML, scheduling |
| Scheduler | APScheduler (in-process) | No Redis or Celery needed locally |
| Database | SQLite with SQLCipher (encrypted) | Zero setup, file-based, encrypted at rest |
| Secrets | OS keychain via the `keyring` library | Windows Credential Manager, macOS Keychain, Linux Secret Service |
| ML | scikit-learn (TF-IDF + logistic regression) | Tiny, CPU-only, explainable |
| Frontend | React (Vite), Tailwind, ECharts or Recharts | Polished charts |
| Packaging | Tauri (small, secure) or Electron, or just a local web app | See section 11 |

---

## 2. Gmail access

### Method: OAuth 2.0 for installed apps
- Authorization Code flow with **PKCE** and a **loopback redirect** (`http://127.0.0.1:<random-port>`), which is Google's recommended pattern for desktop apps
- Scope: `https://www.googleapis.com/auth/gmail.readonly` only (read-only, no send or delete)
- Request offline access to receive a refresh token
- Store the refresh token in the OS keychain. Keep access tokens in memory only
- Use the system browser for consent (never an embedded webview)

### Google Cloud setup (one time)
1. Create a Google Cloud project and enable the Gmail API
2. Configure the OAuth consent screen (External) and add the `gmail.readonly` scope
3. Create an **OAuth client ID of type "Desktop app"**

### Important gotcha: the 7-day refresh token expiry
If the consent screen is left in **Testing** status, refresh tokens for sensitive or restricted scopes expire after about 7 days, forcing re-login. Options:
- **Personal use:** publish the app to "In production" without verification. Google shows an "unverified app" warning that you click through, and there's a user cap (about 100). Tokens then do not hit the 7-day limit
- **Distribute to others later:** each user creates their own Google Cloud project and client ID (more friction, no verification needed), *or* you go through Google's verification process for the restricted scope (which may include a security assessment)
- Verify the current rules in Google's OAuth docs before relying on this, since policies change

### Handling disconnects
- On `invalid_grant` (revoked or expired), prompt the user to reconnect
- "Disconnect" button: call Google's revoke endpoint, delete the keychain entry, optionally wipe local data

---

## 3. How often does it check for new emails?

Gmail cannot call your app (filters cannot trigger webhooks), and push notifications via Pub/Sub need public infrastructure or extra cloud setup. For a local app, **polling is the right answer.**

**Sync design**
1. **First run:** a backfill query, for example the last 12 months of candidate emails (see section 4, Stage A), processed in batches with rate-limit backoff
2. **Incremental sync:** every **10 minutes** while the app is running, call `users.history.list(startHistoryId=...)`. This is cheap and returns only changes. Fetch full messages only for new message IDs
3. **On app start / wake from sleep:** run a catch-up sync immediately
4. **If `historyId` is too old** (HTTP 404): fall back to a date-bounded search and resync
5. **Manual refresh button** in the UI
6. **Optional:** run the backend at login as a background service or tray app so it keeps syncing when the dashboard window is closed
7. Use exponential backoff on 429 or 5xx errors, and keep a `last_synced_at` indicator in the UI

**A browser extension is not needed** for ingestion. It would only work while Gmail is open, would break when Gmail's page changes, and adds security review burden. The Gmail API is more reliable.

---

## 4. Detecting payment emails (no external AI)

A layered pipeline, cheapest and most accurate first.

**Stage A: Gmail query pre-filter (server-side)**
Examples:
- `category:updates OR category:purchases`
- `subject:(receipt OR invoice OR "payment" OR debited OR credited OR "transaction alert" OR "order confirmation" OR subscription OR bill)`
- `from:(...)` for a registry of known banks, payment apps, merchants, and utilities

**Stage B: Sender and template parsers (the workhorse)**
Payment emails are machine-generated and highly templated. Maintain a registry of parsers, one per sender or template, each extracting fields with anchored regex or HTML selectors. This covers most volume at near-100% precision.

**Stage C: Local ML classifier (fallback for unknown senders)**
- Features: TF-IDF on subject and body, sender domain, currency symbols, amount-like tokens, keywords
- Model: logistic regression or a linear SVM
- Training data: your own labelled emails (Google Takeout export plus in-app labelling). The "Not a payment" button in the UI feeds corrections back, and the model retrains locally
- Only consider a small local transformer later if the linear model proves insufficient

**Stage D: Generic extractor**
For unknown formats: regex for amount plus currency (₹, Rs., INR, $, and so on), dates, transaction or reference IDs, card last-4, and merchant (sender name or "paid to / at" patterns). Output a **confidence score** per record. Low confidence goes to a "Needs review" queue.

**Authenticity check**
Parse the `Authentication-Results` header (SPF, DKIM, DMARC). Mark failures as "unverified" and exclude them from totals by default, because fake "payment received" emails are a common scam.

**Deduplication**
One purchase can produce a bank alert, a merchant receipt, and a statement line. Merge on reference ID, or on amount plus date window plus merchant similarity.

---

## 5. Data model (store extracted fields, not raw emails)

| Table | Key fields |
|---|---|
| `transactions` | id, amount, currency, direction (debit/credit), merchant_id, category, date, payment_method, reference_id, source_message_id, confidence, verified, user_edited |
| `merchants` | normalized_name, aliases, default_category |
| `recurring` | merchant_id, period, typical_amount, next_expected, status |
| `corrections` | transaction_id, field, old_value, new_value (feeds classifier and category rules) |
| `budgets` | category, monthly_limit |
| `sync_state` | history_id, last_synced_at, backfill_status |
| `audit_log` | timestamp, event type (sync, connect, disconnect, export, delete). No PII |

Raw email bodies are parsed in memory and discarded. Only the Gmail message ID is kept (so the user can click through to the original).

---

## 6. Dashboard features

**Core views**
- Overview: income vs spend this month, net cash flow, savings rate
- Category breakdown (donut or bar), top merchants
- Trends: month-over-month, daily spend heatmap
- Transactions table: search, filter, edit category, mark "not a payment"
- Needs Review queue (low-confidence or unverified)

**Planning views**
- **Subscriptions:** every detected recurring charge, total monthly commitment, "price increased" flags
- **Upcoming bills** with due-date reminders
- **Budgets** with progress bars per category
- **Forecast:** end-of-month projection from moving averages and seasonality

**Design direction:** dark and light themes, card layout, a single accent color, large readable numbers, subtle motion, consistent spacing, and charts with tooltips.

---

## 7. Decision-support engine (all local, rule-based and statistical)

- **Recurring detection:** group by merchant, look for regular intervals with similar amounts
- **Anomaly detection:** z-score or IQR per merchant and per category. Flags unusual large charges, duplicate charges, and new unknown merchants
- **Insight templates** over computed numbers, for example "Food delivery is 31% of discretionary spend, up from 22% last month" or "6 active subscriptions cost X per month"
- **Budget guidance:** category limits, optional 50/30/20-style benchmarks, overspend warnings
- **Cash-flow forecast:** projected balance of fixed bills versus typical spend
- Every insight shows the underlying transactions, so the user can verify it

> The dashboard gives information and patterns, not professional financial advice. Say so in the UI.

---

## 8. Security design

**Network and process**
- Backend binds to `127.0.0.1` only, never `0.0.0.0`
- Random per-session API token (or a unix socket) so other local apps and websites cannot call the API
- Strict CORS, strict CSP, and no remote scripts, fonts, or analytics. Bundle every asset locally
- Verify the `Host` and `Origin` headers to defeat DNS rebinding and malicious web pages hitting localhost
- Outbound network allow-list: only Google endpoints. No telemetry

**Secrets and storage**
- OAuth refresh token in the OS keychain, never in plain files or env vars
- SQLite encrypted with SQLCipher. The key is generated randomly, stored in the keychain, and optionally protected by a user passphrase (Argon2id key derivation)
- Optional app lock (passphrase or OS biometric) with auto-lock after inactivity
- Exports (CSV) are explicit user actions with a warning that the file is unencrypted
- Secure delete: "Wipe all data" removes the DB, the keychain entries, and revokes Google access

**Untrusted input handling (emails are hostile)**
- Never render email HTML. Extract text only
- Size caps on messages, time limits on regexes, and no catastrophic-backtracking patterns (ReDoS). Fuzz the parsers
- No `eval`, no dynamic code from email content, and parameterized SQL only

**Supply chain and hygiene**
- Pin dependencies with hashes (`pip-tools` or `uv` lockfiles), run `pip-audit` and `npm audit` in CI
- Minimal dependencies, and sign release builds
- Never log tokens, bodies, or amounts. Logs contain event types and counts only
- Least privilege: read-only Gmail scope, and the app never sends or deletes mail

**Threat model checklist**
Stolen laptop or disk, malware on the same machine, malicious website probing localhost, malicious email content, compromised dependency, token theft, and a phishing clone of the consent screen. Document a mitigation for each.

**Honest limit:** if malware already runs as the same OS user, it can often reach the keychain and the running process. Disk encryption (BitLocker, FileVault, LUKS) and a locked screen remain the user's first line of defense.

---

## 9. Testing and evaluation

- **Parser tests:** anonymized sample emails per sender stored as fixtures, and a regression test for every bug
- **Classifier metrics:** precision and recall on a held-out labelled set. Aim for precision above 95% before totals are trusted
- **Monitoring:** track the share of candidate emails that go unparsed, which signals template drift
- **Security tests:** localhost-API access without a token, Origin and Host spoofing, malformed and oversized emails, regex fuzzing, and token and DB-key storage checks
- **Dashboard correctness:** compare totals against a manual spreadsheet for a sample month

---

## 10. Build phases

| Phase | Deliverable |
|---|---|
| 0. Setup | Google Cloud project, consent screen, Desktop OAuth client, repo, CI with lint and audit |
| 1. Auth | Loopback PKCE flow, keychain token storage, connect and disconnect, revoke |
| 2. Sync | Candidate query, backfill, `history.list` incremental polling, scheduler, 404 fallback |
| 3. Parsing v1 | Normalizer (MIME to text), generic extractor, 5 to 10 sender templates, dedupe, authenticity check |
| 4. Storage | Encrypted SQLite, schema, migrations |
| 5. Dashboard v1 | Overview, categories, transactions table, correction UI, review queue |
| 6. Intelligence | Local classifier plus feedback loop, recurring detection, anomalies, budgets, forecast, insights |
| 7. Hardening | Localhost API protections, app lock, fuzzing, threat-model review, secure wipe |
| 8. Packaging | Tauri or Electron build, auto-start option, signed installer, user docs |

---

## 11. Packaging options

| Option | Pros | Cons |
|---|---|---|
| **Local web app** (run script, open `localhost` in a browser) | Fastest to build | Less polished, more attack surface from the browser |
| **Tauri desktop app** (Rust shell, web UI, Python sidecar) | Small, secure defaults, native feel | Python sidecar packaging takes effort |
| **Electron** | Easy, well documented | Heavy, larger attack surface |

Suggested path: build as a local web app first, then wrap in Tauri once the core works.

---

## 12. Suggested project structure

```
payment-dashboard/
  backend/
    app/
      auth/          # OAuth, keychain
      sync/          # Gmail client, history sync, scheduler
      parsing/       # normalizer, templates/, generic extractor
      ml/            # classifier, training, feedback
      insights/      # recurring, anomalies, forecast
      db/            # models, migrations, encryption
      api/           # FastAPI routes, auth middleware
    tests/           # fixtures/, parser and security tests
  frontend/
    src/             # pages, charts, components
  scripts/           # takeout import, labelling tools
  docs/              # threat model, privacy statement
```

---

## 13. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Wrong totals erode trust | Confidence scores, review queue, easy edits, show source email link |
| Bank or merchant template changes | Fixture tests, unparsed-rate monitoring, generic fallback |
| Refresh token expiry (Testing mode) | Publish as in-production unverified for personal use, or each user supplies their own client ID |
| Emails cover only part of someone's finances | State this in the UI. Later add CSV or statement import |
| Laptop theft or malware | Encrypted DB, keychain, app lock, recommend full-disk encryption |
| Scope creep | Ship Gmail plus 5 to 10 senders first, then expand |

---

## 14. Open decisions

1. Local web app first, or go straight to a Tauri desktop app?
2. Which senders (banks, payment apps, merchants) matter most for the first parsers?
3. Single user (just you) or something you will share? This affects the Google OAuth approach
4. Currency and region coverage for the first version
5. Do you want app-lock with a passphrase from day one?
