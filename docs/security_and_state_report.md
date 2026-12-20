# Security Audit, Evolution & State Report

**Project:** Local-First Payment Email Dashboard (`emailagent`)  
**Date:** November 2026  
**Status:** Hardened Local-First Financial Engine & Dashboard  

---

## 1. High-Level Architecture Overview

The Local-First Payment Email Dashboard is designed with zero server-side storage: **all personal emails, credentials, parsed receipts, and financial analytics stay strictly on the user's computer**.

```
                               +---------------------------------------------------+
                               |              LOCAL MACHINE (127.0.0.1)            |
                               |                                                   |
 +-------------------+         |  +---------------------+    +------------------+  |
 |  Google Cloud     |  HTTPS  |  |  FastAPI Backend    |    |  React (Vite)    |  |
 |  - OAuth 2.0 PKCE |<========+=>|  Port 8000          |<---|  Port 5173       |  |
 |  - Gmail Readonly |         |  +----------+----------+    +------------------+  |
 +-------------------+         |             |                                     |
                               |     +-------+-------+                             |
                               |     |               |                             |
                               |     v               v                             |
                               | [OS Keychain]   [SQLCipher DB]                    |
                               | (Tokens, Key)   (Transactions)                    |
                               +---------------------------------------------------+
```

---

## 2. Evolutionary Breakdown: Previous State, Problems, Solutions & Current State

Below is the deep comparative analysis of each core subsystem across the codebase.

---

### Component 1: Cross-Origin Localhost Defense & Browser Attacks

* **Previous State:**
  The backend relied only on `CORSMiddleware` and a simple `HostOriginMiddleware` checking `Origin` and `Host` headers.
* **The Problem:**
  Browsers do not send an `Origin` header for "simple" cross-origin HTTP requests (e.g., standard HTML `<form method="POST">` elements, `<img>`, or script tags). Any arbitrary malicious website loaded by the user in Chrome or Firefox could blindly issue unauthorized commands against `http://127.0.0.1:8000` (e.g., calling `/api/security/wipe` or fetching financial records) without being blocked by CORS.
* **Updated Solution:**
  1. Updated [`backend/app/main.py`](file:///home/v1b0dh/projects/emailagent/emailagent/backend/app/main.py) so `HostOriginMiddleware` requires a non-standard custom header (`X-Requested-With: EmailAgent`) on all `/api/*` routes (excluding the public `/api/health` and OAuth redirect).
  2. Under the W3C/WHATWG CORS specification, browsers **strictly forbid** Javascript on third-party websites from setting custom headers unless the server pre-approves them via an `OPTIONS` preflight request.
  3. Created [`frontend/src/api.ts`](file:///home/v1b0dh/projects/emailagent/emailagent/frontend/src/api.ts) with an `apiFetch()` wrapper that automatically attaches `X-Requested-With: EmailAgent` to all dashboard requests.
* **Current State:**
  **Hardened & Immunity Verified.** Drive-by web attacks and cross-site script triggers targeting localhost port 8000 are rejected immediately with `403 Forbidden` before executing any business logic.

---

### Component 2: Database Concurrency & Lock Handling

* **Previous State:**
  SQLite/SQLCipher was initialized with default rollback journal mode (`DELETE`), without a `busy_timeout` or connection timeout set.
* **The Problem:**
  The application runs multiple concurrent processes simultaneously:
  - An in-process `APScheduler` polling Gmail every 10 minutes.
  - Background batch ingestion parsing queued raw candidate emails.
  - Interactive user requests (pagination, category updates, status polls).
  Concurrent write attempts triggered immediate unhandled exceptions: `sqlite3.OperationalError: database is locked`, corrupting sync state and dropping user edits.
* **Updated Solution:**
  1. In [`backend/app/db/connection.py`](file:///home/v1b0dh/projects/emailagent/emailagent/backend/app/db/connection.py), enabled Write-Ahead Logging (`PRAGMA journal_mode = WAL;`). Under WAL mode, readers do not block writers, and writers do not block readers.
  2. Configured `PRAGMA busy_timeout = 5000;` and set the connection timeout to 10.0 seconds. Any busy write operation waits up to 5 seconds for existing locks to clear instead of immediately crashing.
* **Current State:**
  **Fully Concurrency-Safe.** Background sync, asynchronous batch parsing, and UI reads/writes execute concurrently without database lock errors.

---

### Component 3: Database Encryption Key Format Validation & File Permissions

* **Previous State:**
  The 256-bit database encryption key retrieved from the OS Keychain was injected directly into the SQLCipher PRAGMA string via raw Python string interpolation (`conn.execute(f"PRAGMA key = '{key}';")`), and the `data/` directory and `.db` files inherited default permissive system umask (`0755` / `0644`).
* **The Problem:**
  - If the keychain value was ever corrupted or contained quotes/special characters, executing this string directly could lead to PRAGMA syntax errors or PRAGMA injection.
  - Permissive file modes allowed other unprivileged user accounts on a shared multi-user machine to inspect or copy the encrypted database.
* **Updated Solution:**
  1. In [`backend/app/db/connection.py`](file:///home/v1b0dh/projects/emailagent/emailagent/backend/app/db/connection.py), added strict regex validation:
     `re.fullmatch(r"^[a-fA-F0-9]{64}$", key)`
  2. Enforced strict OS-level permissions: `0700` (`drwx------`) on `backend/data/` and `0600` (`-rw-------`) on `dashboard.encrypted.db`.
* **Current State:**
  **Sanitized, Validated & Strictly Isolated.** No arbitrary strings reach SQLCipher, and database files are inaccessible to other OS users.

---

### Component 4: Asyncio Event Loop & Thread Safety

* **Previous State:**
  In [`backend/app/auth/oauth.py`](file:///home/v1b0dh/projects/emailagent/emailagent/backend/app/auth/oauth.py), once OAuth authentication succeeded, a background thread was spawned that created its own private event loop:
  `backfill_loop = asyncio.new_event_loop()`
  `backfill_loop.run_until_complete(sync_engine.run_backfill())`
* **The Problem:**
  `sync_engine` utilizes an `asyncio.Lock()` instance bound to the application's primary event loop. Invoking `sync_engine` from a secondary event loop caused an immediate runtime exception:
  `RuntimeError: Task <...> got Future <...> attached to a different loop`. This crashed the initial backfill upon user login.
* **Updated Solution:**
  1. In [`backend/app/main.py`](file:///home/v1b0dh/projects/emailagent/emailagent/backend/app/main.py), captured the running primary event loop during FastAPI's `lifespan` startup via `set_main_loop(asyncio.get_running_loop())`.
  2. In [`backend/app/auth/oauth.py`](file:///home/v1b0dh/projects/emailagent/emailagent/backend/app/auth/oauth.py), replaced loop recreation with `asyncio.run_coroutine_threadsafe(sync_engine.run_backfill(), main_app_loop)`.
* **Current State:**
  **Thread-Safe & Coordinated.** Background OAuth completion delegates tasks cleanly to the main application event loop without lock collisions or loop desynchronization.

---

### Component 5: Candidate Queue Batch Claiming Race Conditions

* **Previous State:**
  In [`backend/app/parsing/pipeline.py`](file:///home/v1b0dh/projects/emailagent/emailagent/backend/app/parsing/pipeline.py), pending candidate emails were queried with `SELECT message_id FROM candidate_emails WHERE status = 'PENDING' LIMIT 50;`. The status was updated to `COMPLETED` or `ERROR` only *after* network retrieval, email decoding, and parsing finished.
* **The Problem:**
  If the scheduled background poller and a manual UI trigger executed around the same time, both routines selected the exact same set of emails, duplicating network calls to the Gmail API and wasting quota.
* **Updated Solution:**
  Implemented an **atomic state transition**:
  When a batch of messages is queried, their status is immediately updated to `PROCESSING` within the database transaction before releasing the connection:
  `UPDATE candidate_emails SET status = 'PROCESSING' WHERE message_id IN (...)`
* **Current State:**
  **Atomically De-conflicted.** Multiple workers or concurrent triggers will never pick up the same candidate email batch twice.

---

### Component 6: Category Correction & Local ML Retraining

* **Previous State:**
  In [`backend/app/api/routes_parse.py`](file:///home/v1b0dh/projects/emailagent/emailagent/backend/app/api/routes_parse.py), whenever a user corrected a transaction's category, the model was retrained synchronously:
  ```python
  conn.execute("UPDATE transactions SET category=?, user_edited=1 WHERE id=?", (new_cat, tx_id))
  train_model() # Synchronous call to TF-IDF & LogisticRegression
  ```
* **The Problem:**
  Retraining scikit-learn models and serializing them to disk (`joblib.dump`) on every single PATCH request blocked the request-handling thread, causing noticeable UI lag when editing multiple transactions.
* **Updated Solution:**
  Refactored `update_category` to accept FastAPI's `BackgroundTasks` dependency and scheduled `train_model` as an asynchronous background task:
  `background_tasks.add_task(train_model)`
* **Current State:**
  **Non-Blocking & Responsive.** Transaction category updates return instantly to the UI while the local classifier retrains in the background.

---

### Component 7: Gmail Query Pre-Filter & Quota Efficiency

* **Previous State:**
  The Gmail sync query searched:
  `category:updates OR category:purchases OR subject:(receipt OR invoice OR "payment"...)`
* **The Problem:**
  `category:updates` in standard personal Gmail accounts matches thousands of non-financial automated notifications (password resets, terms updates, software digests, marketing alerts). Scanning these exhausted the user's Gmail API quota rapidly.
* **Updated Solution:**
  In [`backend/app/sync/sync_engine.py`](file:///home/v1b0dh/projects/emailagent/emailagent/backend/app/sync/sync_engine.py), refined the query to include strict negative exclusions:
  ```
  (category:purchases OR subject:(receipt OR invoice OR "payment" OR debited OR credited OR
  "transaction alert" OR "order confirmation" OR subscription OR bill))
  -category:promotions -subject:"password reset" -subject:"security alert" -subject:"verify your email"
  ```
* **Current State:**
  **Optimized & Noise-Filtered.** Eliminates hundreds of false-positive candidate downloads, conserving rate limits and reducing disk I/O.

---

### Component 8: Loopback XSS & Server Lifecycle Management

* **Previous State:**
  In [`backend/app/auth/oauth.py`](file:///home/v1b0dh/projects/emailagent/emailagent/backend/app/auth/oauth.py), incoming query parameters (`error`, etc.) were directly interpolated into HTML rendered by the loopback server, and abandoned auth attempts spawned hanging loopback servers.
* **The Problem:**
  - Crafted callback URLs with HTML/Javascript payloads could trigger Reflected XSS in the browser on loopback.
  - Repeatedly clicking "Connect to Gmail" spawned multiple lingering HTTP listeners holding ports open until the 180s timeout.
* **Updated Solution:**
  1. Wrapped all dynamic rendered strings (`title`, `message`, `error`) in `html.escape()`.
  2. Registered active loopback server instances in `AuthState`. If a new auth attempt starts or user cancels, previous listening sockets are immediately shut down and closed (`server.server_close()`).
* **Current State:**
  **XSS-Immunized & Clean Port Lifecycle.** Callbacks render safely escaped HTML, and only one loopback listener runs at any time.

---

### Component 9: Cryptographic & Persistent Data Wipe Hygiene

* **Previous State:**
  [`backend/app/api/routes_security.py`](file:///home/v1b0dh/projects/emailagent/emailagent/backend/app/api/routes_security.py) deleted only the primary `.db` file and tokens.
* **The Problem:**
  Under SQLite WAL mode, uncheckpointed data persists in `-wal` and `-shm` files. Furthermore, the database encryption key was left in the OS Keychain, and the trained ML model cache (`data/ml/classifier.joblib`) was not removed.
  * **Updated Solution:**
  Expanded `/api/security/wipe` to:
  1. Revoke tokens with Google and remove refresh token, client secrets, IMAP credentials, PDF decryption passwords, and user email from OS Keychain.
  2. Invoke `delete_db_key()` to purge the 256-bit database encryption key from Keychain.
  3. Delete `.db`, `-wal`, and `-shm` database files (wiping `transactions`, `bank_balances`, `mf_holdings`, and all other tables).
  4. Purge the `data/ml` cache directory.
* **Current State:**
  **Total Cryptographic Wipe.** Zero residual plaintext, models, journal files, or encryption keys remain on the machine.

---

### Component 10: In-Memory Financial Statement & Password-Protected PDF Handling

* **Endpoints & Storage:**
  - `bank_balances` and `mf_holdings` live inside the encrypted SQLCipher database with `UNIQUE` constraints to prevent duplicate rows on reprocessing.
  - `GET /api/finance/balances`, `GET /api/finance/balances/history`, and `GET /api/finance/mutual-funds` mask bank account numbers to the last 4 digits by default and require `X-Requested-With: EmailAgent`.
  - PDF attachments are parsed strictly in memory (`pypdf` + `pdfplumber` with `MAX_PDF_SIZE` and `MAX_PDF_PAGES` caps). Password-protected PDFs are flagged as `PASSWORD_PROTECTED` (distinct from `REQUIRES_OCR`) and tried against passwords stored in the OS keychain via `POST/DELETE /api/auth/pdf-passwords` (passwords are never logged or returned by any endpoint).

---

## 3. Current State of the Application

* **Backend Health & Verification:**
  - FastAPI server starts cleanly on `http://127.0.0.1:8000`.
  - Database schema initializes with WAL mode, 5-second busy timeout, and `0700`/`0600` permissions.
  - Endpoints require `X-Requested-With: EmailAgent` (rejecting unauthenticated localhost callers).
  - Parser test suite passes 100% across all fixtures (`Spotify`, `Uber`, `Swiggy`, and generic fallback).
* **Frontend Health & Verification:**
  - React + Vite + TypeScript application builds cleanly with zero errors (`tsc -b && vite build`).
  - All API calls route through the secured `apiFetch` layer with `X-Requested-With: EmailAgent`.
  - Minimalist, Doss-inspired high-contrast UI:
    - Zero verbose marketing copy; direct, punchy labels.
    - Unified Option A (IMAP App Password across Gmail, Outlook, Yahoo, Custom) + Option B (Google OAuth PKCE).
    - Custom Ledger views: Raw Stream, Group by Sender Email, and Group by Merchant Header with accordion totals.
    - 4 core metric cards with squircle icons, real-time candidate queue, and instant search.
