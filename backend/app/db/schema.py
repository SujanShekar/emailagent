import logging
from app.db.connection import get_db

logger = logging.getLogger(__name__)

CREATE_TABLES_SQL = """
-- 1. Merchants Table
CREATE TABLE IF NOT EXISTS merchants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    normalized_name TEXT NOT NULL UNIQUE,
    aliases TEXT,
    default_category TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 2. Transactions Table
CREATE TABLE IF NOT EXISTS transactions (
    id TEXT PRIMARY KEY,
    amount REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    direction TEXT NOT NULL CHECK (direction IN ('debit', 'credit')),
    merchant_id INTEGER REFERENCES merchants(id) ON DELETE SET NULL,
    category TEXT,
    date TEXT NOT NULL,
    payment_method TEXT,
    reference_id TEXT,
    source_message_id TEXT UNIQUE,
    sender_email TEXT,
    subject TEXT,
    confidence REAL DEFAULT 1.0,
    verified INTEGER DEFAULT 1,
    user_edited INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 3. Recurring Payments & Subscriptions Table
CREATE TABLE IF NOT EXISTS recurring (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id INTEGER NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
    period TEXT NOT NULL,
    typical_amount REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    next_expected TEXT,
    status TEXT DEFAULT 'active' CHECK (status IN ('active', 'paused', 'cancelled')),
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 4. User Corrections Table
CREATE TABLE IF NOT EXISTS corrections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id TEXT NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    field TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 5. Budgets Table
CREATE TABLE IF NOT EXISTS budgets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL UNIQUE,
    monthly_limit REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 6. Sync State Table (Single-row tracking)
CREATE TABLE IF NOT EXISTS sync_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    history_id TEXT,
    last_synced_at TEXT,
    backfill_status TEXT DEFAULT 'not_started' CHECK (backfill_status IN ('not_started', 'running', 'completed', 'failed')),
    candidate_count INTEGER DEFAULT 0,
    processed_count INTEGER DEFAULT 0,
    last_error TEXT,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 7. Audit Log (No PII)
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT DEFAULT CURRENT_TIMESTAMP,
    event_type TEXT NOT NULL,
    details TEXT
);

-- 8. Candidate Emails Ingestion Table
CREATE TABLE IF NOT EXISTS candidate_emails (
    message_id TEXT PRIMARY KEY,
    thread_id TEXT,
    internal_date TEXT,
    status TEXT DEFAULT 'PENDING',
    snippet TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 9. Bank Balances Table
CREATE TABLE IF NOT EXISTS bank_balances (
    id TEXT PRIMARY KEY,
    bank_name TEXT NOT NULL,
    account_number TEXT NOT NULL,
    account_type TEXT,
    opening_balance REAL,
    total_debits REAL,
    total_credits REAL,
    closing_balance REAL NOT NULL,
    calculated_closing_balance REAL,
    is_reconciled INTEGER,
    currency TEXT NOT NULL DEFAULT 'INR',
    as_of_date TEXT NOT NULL DEFAULT '',
    source_message_id TEXT NOT NULL,
    source_file TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (bank_name, account_number, as_of_date, source_message_id)
);

-- 10. Mutual Fund Holdings Table
CREATE TABLE IF NOT EXISTS mf_holdings (
    id TEXT PRIMARY KEY,
    fund_name TEXT NOT NULL,
    amc_name TEXT,
    folio_number TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'Other',
    units REAL,
    nav REAL,
    invested_value REAL,
    current_value REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'INR',
    as_of_date TEXT NOT NULL DEFAULT '',
    source_message_id TEXT NOT NULL,
    source_file TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (fund_name, folio_number, as_of_date, source_message_id)
);

-- Helpful indices
CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions(date);
CREATE INDEX IF NOT EXISTS idx_transactions_merchant ON transactions(merchant_id);
CREATE INDEX IF NOT EXISTS idx_transactions_category ON transactions(category);
CREATE INDEX IF NOT EXISTS idx_candidate_emails_status ON candidate_emails(status);
CREATE INDEX IF NOT EXISTS idx_bank_balances_account ON bank_balances(bank_name, account_number);
CREATE INDEX IF NOT EXISTS idx_bank_balances_date ON bank_balances(as_of_date);
CREATE INDEX IF NOT EXISTS idx_mf_holdings_fund ON mf_holdings(fund_name, folio_number);
CREATE INDEX IF NOT EXISTS idx_mf_holdings_date ON mf_holdings(as_of_date);
"""


def init_db() -> None:
    """Initialize database tables and default state if not already initialized."""
    with get_db() as conn:
        conn.executescript(CREATE_TABLES_SQL)

        # Ensure sender_email and subject columns exist in transactions
        cols = [r[1] for r in conn.execute("PRAGMA table_info(transactions);").fetchall()]
        if "sender_email" not in cols:
            conn.execute("ALTER TABLE transactions ADD COLUMN sender_email TEXT;")
        if "subject" not in cols:
            conn.execute("ALTER TABLE transactions ADD COLUMN subject TEXT;")

        # Migrate candidate_emails schema if it still has old CHECK constraint
        try:
            conn.execute("INSERT OR REPLACE INTO candidate_emails (message_id, status) VALUES ('__temp_constraint_test__', 'COMPLETED');")
            conn.execute("DELETE FROM candidate_emails WHERE message_id = '__temp_constraint_test__';")
        except Exception:
            logger.info("Migrating candidate_emails schema to support PENDING / COMPLETED statuses...")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS candidate_emails_new (
                    message_id TEXT PRIMARY KEY,
                    thread_id TEXT,
                    internal_date TEXT,
                    status TEXT DEFAULT 'PENDING',
                    snippet TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
            """)
            conn.execute("INSERT OR IGNORE INTO candidate_emails_new SELECT message_id, thread_id, internal_date, UPPER(status), snippet, created_at FROM candidate_emails;")
            conn.execute("DROP TABLE candidate_emails;")
            conn.execute("ALTER TABLE candidate_emails_new RENAME TO candidate_emails;")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_candidate_emails_status ON candidate_emails(status);")

        # Seed initial single-row sync_state if empty
        row = conn.execute("SELECT id FROM sync_state WHERE id = 1;").fetchone()
        if not row:
            conn.execute(
                """
                INSERT INTO sync_state (id, backfill_status, candidate_count, processed_count)
                VALUES (1, 'not_started', 0, 0);
                """
            )

        # Record initialization in audit log
        conn.execute(
            """
            INSERT INTO audit_log (event_type, details)
            VALUES ('init', 'Encrypted database unlocked and schema initialized');
            """
        )

    logger.info("Encrypted SQLCipher database schema initialized successfully.")


def record_audit(event_type: str, details: str = "") -> None:
    """Write an entry to the audit log without PII."""
    try:
        with get_db() as conn:
            conn.execute(
                "INSERT INTO audit_log (event_type, details) VALUES (?, ?);",
                (event_type, details),
            )
    except Exception as e:
        logger.warning(f"Failed to record audit log: {e}")
