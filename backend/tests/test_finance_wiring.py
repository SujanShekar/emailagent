import asyncio
import base64
from email.message import EmailMessage
import io
import unittest
from unittest.mock import AsyncMock, patch

import openpyxl
from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
from starlette.testclient import TestClient

from app.db.connection import get_db
from app.db.schema import init_db
from app.main import app
from app.parsing.models import BankAccountBalance, MutualFundHolding
from app.parsing.mutual_fund_extractor import mutual_fund_extractor, summarize_mutual_funds
from app.parsing.normalizer import extract_pdf_details_in_memory, normalize_raw_email
from app.parsing.pipeline import (
    process_queued_candidate_emails,
    save_bank_balance_to_db,
    save_mf_holding_to_db,
)
from app.sync.imap_client import FINANCIAL_SEARCH_KEYWORDS
from app.sync.sync_engine import DEFAULT_PAYMENT_CANDIDATE_QUERY


def _make_ruled_pdf(rows: list, title: str = "Statement") -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(letter))
    styles = getSampleStyleSheet()
    t = Table(rows)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 1, colors.black)]))
    doc.build([Paragraph(title, styles["Heading2"]), t])
    return buf.getvalue()


def _make_unruled_spaced_pdf(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=landscape(letter))
    c.setFont("Courier", 9)
    y = 550
    for line in lines:
        c.drawString(30, y, line)
        y -= 16
    c.save()
    return buf.getvalue()


def _encrypt_pdf(pdf_bytes: bytes, password: str) -> bytes:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter()
    writer.append_pages_from_reader(reader)
    writer.encrypt(password)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


class TestFinanceWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.client = TestClient(app, headers={"X-Requested-With": "EmailAgent"})
        self._cleanup_test_rows()

    def tearDown(self):
        self._cleanup_test_rows()

    def _cleanup_test_rows(self):
        with get_db() as conn:
            conn.execute("DELETE FROM bank_balances WHERE source_message_id LIKE 'test_fin_%';")
            conn.execute("DELETE FROM mf_holdings WHERE source_message_id LIKE 'test_fin_%';")
            conn.execute("DELETE FROM candidate_emails WHERE message_id LIKE 'test_fin_%';")

    def test_tables_exist_and_unique_constraints_deduplicate(self):
        with get_db() as conn:
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()]
            self.assertIn("bank_balances", tables)
            self.assertIn("mf_holdings", tables)

            bal = BankAccountBalance(
                bank_name="HDFC Bank",
                account_number="50200012345678",
                account_type="Current",
                opening_balance=100000.0,
                total_debits=20000.0,
                total_credits=50000.0,
                closing_balance=130000.0,
                calculated_closing_balance=130000.0,
                is_reconciled=True,
                currency="INR",
                as_of_date="2026-12-20",
                source_message_id="test_fin_dup_1",
                source_file="balances.xlsx",
            )
            first_id = save_bank_balance_to_db(conn, bal)
            second_id = save_bank_balance_to_db(conn, bal)
            self.assertIsNotNone(first_id)
            self.assertIsNone(second_id)

            mf = MutualFundHolding(
                fund_name="HDFC Liquid Fund",
                amc_name="HDFC MF",
                folio_number="12345/01",
                category="Liquid",
                units=100.0,
                nav=4000.0,
                invested_value=380000.0,
                current_value=400000.0,
                currency="INR",
                as_of_date="2026-12-20",
                source_message_id="test_fin_dup_1",
                source_file="mf.xlsx",
            )
            mf_first = save_mf_holding_to_db(conn, mf)
            mf_second = save_mf_holding_to_db(conn, mf)
            self.assertIsNotNone(mf_first)
            self.assertIsNone(mf_second)

    def test_finance_api_latest_snapshot_masking_and_history(self):
        with get_db() as conn:
            # Older snapshot for HDFC 5678
            save_bank_balance_to_db(
                conn,
                BankAccountBalance(
                    bank_name="HDFC Bank",
                    account_number="50200012345678",
                    opening_balance=100000.0,
                    total_debits=10000.0,
                    total_credits=20000.0,
                    closing_balance=110000.0,
                    calculated_closing_balance=110000.0,
                    is_reconciled=True,
                    as_of_date="2026-12-19",
                    source_message_id="test_fin_hist_1",
                    source_file="day1.xlsx",
                ),
            )
            # Newer snapshot for HDFC 5678
            save_bank_balance_to_db(
                conn,
                BankAccountBalance(
                    bank_name="HDFC Bank",
                    account_number="50200012345678",
                    opening_balance=110000.0,
                    total_debits=5000.0,
                    total_credits=15000.0,
                    closing_balance=120000.0,
                    calculated_closing_balance=120000.0,
                    is_reconciled=True,
                    as_of_date="2026-12-20",
                    source_message_id="test_fin_hist_2",
                    source_file="day2.xlsx",
                ),
            )
            # Unreconciled SBI account
            save_bank_balance_to_db(
                conn,
                BankAccountBalance(
                    bank_name="SBI",
                    account_number="309911223344",
                    opening_balance=50000.0,
                    total_debits=10000.0,
                    total_credits=5000.0,
                    closing_balance=40000.0,
                    calculated_closing_balance=45000.0,
                    is_reconciled=False,
                    as_of_date="2026-12-20",
                    source_message_id="test_fin_hist_2",
                    source_file="day2.xlsx",
                ),
            )
            # Mutual funds (older + newer)
            save_mf_holding_to_db(
                conn,
                MutualFundHolding(
                    fund_name="HDFC Liquid Fund",
                    folio_number="111/22",
                    category="Liquid",
                    current_value=500000.0,
                    as_of_date="2026-12-19",
                    source_message_id="test_fin_mf_1",
                    source_file="mf1.xlsx",
                ),
            )
            save_mf_holding_to_db(
                conn,
                MutualFundHolding(
                    fund_name="HDFC Liquid Fund",
                    folio_number="111/22",
                    category="Liquid",
                    current_value=550000.0,
                    as_of_date="2026-12-20",
                    source_message_id="test_fin_mf_2",
                    source_file="mf2.xlsx",
                ),
            )
            save_mf_holding_to_db(
                conn,
                MutualFundHolding(
                    fund_name="SBI Nifty 50 Index Fund",
                    folio_number="333/44",
                    category="Equity",
                    current_value=200000.0,
                    as_of_date="2026-12-20",
                    source_message_id="test_fin_mf_2",
                    source_file="mf2.xlsx",
                ),
            )

        # Requires X-Requested-With header
        unauth = TestClient(app).get("/api/finance/balances")
        self.assertEqual(unauth.status_code, 403)

        res = self.client.get("/api/finance/balances")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        # Latest snapshot only: 120000 + 40000 = 160000 (not 110000 + 120000 + 40000)
        self.assertEqual(data["summary"]["total_closing_balance"], 160000.0)
        self.assertFalse(data["summary"]["all_reconciled"])
        self.assertEqual(len(data["summary"]["unreconciled_accounts"]), 1)
        for item in data["items"]:
            self.assertTrue(item["account_number"].startswith("****"))
            self.assertEqual(len(item["account_number"]), 8)

        hist = self.client.get("/api/finance/balances/history?account=5678")
        self.assertEqual(hist.status_code, 200)
        self.assertEqual(hist.json()["count"], 2)

        mf_res = self.client.get("/api/finance/mutual-funds")
        self.assertEqual(mf_res.status_code, 200)
        mf_data = mf_res.json()
        self.assertEqual(mf_data["summary"]["liquid_value"], 550000.0)
        self.assertEqual(mf_data["summary"]["other_value"], 200000.0)
        self.assertEqual(mf_data["summary"]["total_value"], 750000.0)

    def test_pdfplumber_ruled_and_unruled_tables(self):
        # 1. Ruled multi-bank PDF
        ruled_pdf = _make_ruled_pdf(
            [
                ["Bank Name", "Account No", "Opening Balance", "Closing Debits", "Closing Credits", "Closing Balance"],
                ["HDFC Bank", "50200012345678", "10,00,000.00", "2,50,000.00", "4,00,000.00", "11,50,000.00"],
                ["ICICI Bank", "000205009876", "5,00,000.00", "1,20,000.00", "80,000.00", "4,60,000.00"],
            ]
        )
        msg = EmailMessage()
        msg["Subject"] = "Ruled Bank Statement PDF"
        msg["From"] = "treasury@triveni.com"
        msg["Date"] = "Fri, 20 Dec 2026 09:00:00 +0530"
        msg.set_content("See attached.")
        msg.add_attachment(ruled_pdf, maintype="application", subtype="pdf", filename="ruled_banks.pdf")

        ctx = normalize_raw_email(msg.as_bytes(), message_id="test_fin_pdf_ruled")
        self.assertTrue(ctx.tables)
        from app.parsing.bank_balance_extractor import bank_balance_extractor
        bals = bank_balance_extractor.parse(ctx)
        self.assertEqual(len(bals), 2)
        self.assertEqual(bals[0].closing_balance, 1150000.0)
        self.assertEqual(bals[1].closing_balance, 460000.0)

        # 2. Unruled PDF where headers are on one line and values on following lines (2+ spaces)
        unruled_pdf = _make_unruled_spaced_pdf(
            [
                "Bank Name     Account No        Opening Balance   Closing Debits   Closing Credits   Closing Balance",
                "HDFC Bank     50200012345678    10,00,000.00      2,50,000.00      4,00,000.00       11,50,000.00",
                "Axis Bank     91102000998877     3,00,000.00        25,000.00        75,000.00        3,50,000.00",
            ]
        )
        msg2 = EmailMessage()
        msg2["Subject"] = "Unruled Bank Statement PDF"
        msg2["From"] = "treasury@triveni.com"
        msg2["Date"] = "Fri, 20 Dec 2026 09:00:00 +0530"
        msg2.set_content("See attached.")
        msg2.add_attachment(unruled_pdf, maintype="application", subtype="pdf", filename="unruled_banks.pdf")

        ctx2 = normalize_raw_email(msg2.as_bytes(), message_id="test_fin_pdf_unruled")
        self.assertTrue(ctx2.tables)
        bals2 = bank_balance_extractor.parse(ctx2)
        self.assertEqual(len(bals2), 2)
        self.assertTrue(all(b.is_reconciled for b in bals2))

    def test_encrypted_pdf_outcomes_and_password_endpoints(self):
        plain_pdf = _make_ruled_pdf(
            [
                ["Bank Name", "Account No", "Closing Balance"],
                ["HDFC Bank", "50200012345678", "11,50,000.00"],
            ]
        )
        enc_pdf = _encrypt_pdf(plain_pdf, "secret-123")

        # No password -> password_protected
        txt, status, tables = extract_pdf_details_in_memory(enc_pdf, passwords=[])
        self.assertEqual(status, "password_protected")
        self.assertEqual(txt, "")
        self.assertEqual(tables, [])

        # Wrong password -> password_protected
        txt, status, tables = extract_pdf_details_in_memory(enc_pdf, passwords=["wrong-pass"])
        self.assertEqual(status, "password_protected")

        # Right password -> ok + extracted tables
        txt, status, tables = extract_pdf_details_in_memory(enc_pdf, passwords=["wrong-pass", "secret-123"])
        self.assertEqual(status, "ok")
        self.assertTrue(len(tables) >= 1)

        # Normalize with no stored password -> has_password_protected_pdf=True, requires_ocr=False
        msg = EmailMessage()
        msg["Subject"] = "Encrypted Statement"
        msg["From"] = "bank@example.com"
        msg.set_content("Encrypted PDF attached.")
        msg.add_attachment(enc_pdf, maintype="application", subtype="pdf", filename="locked.pdf")
        with patch("app.parsing.normalizer.get_pdf_passwords", return_value=[]):
            ctx = normalize_raw_email(msg.as_bytes(), message_id="test_fin_enc_1")
        self.assertTrue(ctx.has_password_protected_pdf)
        self.assertFalse(ctx.requires_ocr)

        # Test POST/DELETE /api/auth/pdf-passwords requeues PASSWORD_PROTECTED and never returns password
        with get_db() as conn:
            conn.execute(
                "INSERT INTO candidate_emails (message_id, status, snippet) VALUES (?, 'PASSWORD_PROTECTED', 'locked');",
                ("test_fin_enc_cand",),
            )
        with patch("app.api.routes_auth.add_pdf_password", return_value=1), \
             patch("app.api.routes_auth.delete_pdf_password", return_value=0):
            post_res = self.client.post("/api/auth/pdf-passwords", json={"password": "secret-123"})
            self.assertEqual(post_res.status_code, 200)
            body = post_res.json()
            self.assertNotIn("secret-123", str(body))
            self.assertGreaterEqual(body["requeued"], 1)

            with get_db() as conn:
                row = conn.execute(
                    "SELECT status FROM candidate_emails WHERE message_id = 'test_fin_enc_cand';"
                ).fetchone()
                self.assertEqual(row["status"], "PENDING")

            del_res = self.client.delete("/api/auth/pdf-passwords")
            self.assertEqual(del_res.status_code, 200)
            self.assertEqual(del_res.json()["count"], 0)

    def test_sync_queries_include_finance_and_attachment_terms(self):
        q = DEFAULT_PAYMENT_CANDIDATE_QUERY.lower()
        for term in (
            "balance",
            '"closing balance"',
            '"bank balance"',
            "statement",
            '"mutual fund"',
            "valuation",
            "portfolio",
            "liquid",
            "filename:pdf",
            "filename:xls",
            "filename:xlsx",
            "filename:csv",
            "-category:promotions",
        ):
            self.assertIn(term, q, f"Missing '{term}' in DEFAULT_PAYMENT_CANDIDATE_QUERY")

        kw_lower = [k.lower() for k in FINANCIAL_SEARCH_KEYWORDS]
        for term in ("balance", "closing balance", "bank balance", "statement", "mutual fund", "valuation", "portfolio", "liquid"):
            self.assertIn(term, kw_lower, f"Missing '{term}' in FINANCIAL_SEARCH_KEYWORDS")

    def test_mutual_fund_text_fallback_multiple_layouts(self):
        # Layout 1: Pipe-separated table with Total line (must NOT double-count Total)
        msg1 = EmailMessage()
        msg1["Subject"] = "MF Portfolio Valuation"
        msg1.set_content(
            "Scheme | Folio | Closing Unit Balance | NAV as on | Market Value\n"
            "HDFC Liquid Fund | 101/11 | 100.00 | 4000.00 | Rs. 4,00,000.00\n"
            "ICICI Equity Fund | 202/22 | 500.00 | 100.00 | Rs. 50,000.00\n"
            "Total | | | | Rs. 4,50,000.00\n"
        )
        h1 = mutual_fund_extractor.parse(normalize_raw_email(msg1.as_bytes(), "test_fin_mf_l1"))
        self.assertEqual(len(h1), 2)
        self.assertEqual(summarize_mutual_funds(h1)["total_value"], 450000.0)

        # Layout 2: Multi-space separated rows with Cost Value and Market Value
        msg2 = EmailMessage()
        msg2["Subject"] = "Mutual Fund Statement"
        msg2.set_content(
            "Scheme Name                  Folio        Cost Value      Market Value\n"
            "SBI Overnight Fund           5566/01      2,00,000.00     2,10,000.00\n"
            "Axis Bluechip Fund           7788/02      1,00,000.00     1,25,000.00\n"
            "Total Portfolio Value                     3,00,000.00     3,35,000.00\n"
        )
        h2 = mutual_fund_extractor.parse(normalize_raw_email(msg2.as_bytes(), "test_fin_mf_l2"))
        self.assertEqual(len(h2), 2)
        s2 = summarize_mutual_funds(h2)
        self.assertEqual(s2["liquid_value"], 210000.0)
        self.assertEqual(s2["non_liquid_value"], 125000.0)
        self.assertEqual(s2["total_value"], 335000.0)

        # Layout 3: Summary wordings ("Liquid Fund Value" / "Total Portfolio Value" without double-counting)
        msg3 = EmailMessage()
        msg3["Subject"] = "Mutual Fund Valuation"
        msg3.set_content(
            "Liquid Fund Value: INR 15,00,000.00\n"
            "Non-Liquid Value: INR 5,00,000.00\n"
            "Total Portfolio Value: INR 20,00,000.00\n"
        )
        h3 = mutual_fund_extractor.parse(normalize_raw_email(msg3.as_bytes(), "test_fin_mf_l3"))
        self.assertEqual(len(h3), 2)
        self.assertEqual(summarize_mutual_funds(h3)["total_value"], 2000000.0)

    def test_process_queued_candidate_emails_wires_extractors(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Bank Name", "Account Number", "Opening Balance", "Closing Debits", "Closing Credits", "Closing Balance"])
        ws.append(["HDFC Bank", "50200099998888", "100000.00", "10000.00", "20000.00", "110000.00"])
        buf = io.BytesIO()
        wb.save(buf)

        msg = EmailMessage()
        msg["Subject"] = "Daily Bank Balance"
        msg["From"] = "treasury@triveni.com"
        msg["Date"] = "Fri, 20 Dec 2026 09:00:00 +0530"
        msg.set_content("Attached.")
        msg.add_attachment(
            buf.getvalue(),
            maintype="application",
            subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename="bank.xlsx",
        )
        raw_b64 = base64.urlsafe_b64encode(msg.as_bytes()).decode("ASCII")

        with get_db() as conn:
            conn.execute(
                "INSERT INTO candidate_emails (message_id, status) VALUES ('test_fin_queue_1', 'PENDING');"
            )

        with patch("app.parsing.pipeline.GmailClient._execute_request", new=AsyncMock(return_value={"raw": raw_b64})):
            stats = asyncio.run(process_queued_candidate_emails(batch_size=10))

        self.assertEqual(stats["bank_balances"], 1)
        self.assertEqual(stats["mf_holdings"], 0)
        with get_db() as conn:
            row = conn.execute(
                "SELECT status, snippet FROM candidate_emails WHERE message_id = 'test_fin_queue_1';"
            ).fetchone()
            self.assertEqual(row["status"], "COMPLETED")
            self.assertIn("1 bank account", row["snippet"])


if __name__ == "__main__":
    unittest.main()
