import os
from pathlib import Path
import unittest

from app.db.connection import get_db
from app.db.schema import init_db
from app.parsing.deduplicator import check_and_handle_duplicate
from app.parsing.models import ParsedTransaction
from app.parsing.pipeline import parse_email_message, save_transaction_to_db

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class TestParsingEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()

    def test_swiggy_parser(self):
        eml_path = FIXTURES_DIR / "swiggy_sample.eml"
        with open(eml_path, "rb") as f:
            raw = f.read()

        tx = parse_email_message(raw, message_id="swiggy-test-1")
        self.assertIsNotNone(tx)
        self.assertEqual(tx.merchant_name, "Swiggy")
        self.assertEqual(tx.amount, 405.00)
        self.assertEqual(tx.currency, "INR")
        self.assertEqual(tx.reference_id, "1892837419")
        self.assertEqual(tx.category, "Food & Dining")
        self.assertEqual(tx.parser_name, "swiggy")
        self.assertGreaterEqual(tx.confidence, 0.95)

    def test_uber_parser(self):
        eml_path = FIXTURES_DIR / "uber_sample.eml"
        with open(eml_path, "rb") as f:
            raw = f.read()

        tx = parse_email_message(raw, message_id="uber-test-1")
        self.assertIsNotNone(tx)
        self.assertEqual(tx.merchant_name, "Uber")
        self.assertEqual(tx.amount, 249.50)
        self.assertEqual(tx.currency, "INR")
        self.assertEqual(tx.reference_id, "uber-trip-983172839")
        self.assertEqual(tx.category, "Transport")
        self.assertEqual(tx.parser_name, "uber")
        self.assertGreaterEqual(tx.confidence, 0.95)

    def test_spotify_parser(self):
        eml_path = FIXTURES_DIR / "spotify_sample.eml"
        with open(eml_path, "rb") as f:
            raw = f.read()

        tx = parse_email_message(raw, message_id="spotify-test-1")
        self.assertIsNotNone(tx)
        self.assertEqual(tx.merchant_name, "Spotify")
        self.assertEqual(tx.amount, 119.00)
        self.assertEqual(tx.currency, "INR")
        self.assertEqual(tx.reference_id, "spot-rec-5582910")
        self.assertEqual(tx.category, "Subscriptions")
        self.assertEqual(tx.parser_name, "spotify")
        self.assertGreaterEqual(tx.confidence, 0.95)

    def test_generic_fallback_extractor(self):
        eml_path = FIXTURES_DIR / "generic_receipt.eml"
        with open(eml_path, "rb") as f:
            raw = f.read()

        tx = parse_email_message(raw, message_id="generic-test-1")
        self.assertIsNotNone(tx)
        self.assertIn("ACT Fibernet", tx.merchant_name)
        self.assertEqual(tx.amount, 825.00)
        self.assertEqual(tx.currency, "INR")
        self.assertEqual(tx.parser_name, "generic")
        self.assertLessEqual(tx.confidence, 0.70)

    def test_deduplication_by_reference_id(self):
        with get_db() as conn:
            tx1 = ParsedTransaction(
                amount=500.0,
                currency="INR",
                direction="debit",
                merchant_name="Test Merchant",
                date="2026-10-18",
                source_message_id="msg-orig-101",
                confidence=0.98,
                reference_id="REF-UNIQUE-9999",
            )
            save_transaction_to_db(conn, tx1)

            # Attempt to insert identical reference_id
            tx2 = ParsedTransaction(
                amount=500.0,
                currency="INR",
                direction="debit",
                merchant_name="Test Merchant Bank Alert",
                date="2026-10-18",
                source_message_id="msg-dup-102",
                confidence=0.50,
                reference_id="REF-UNIQUE-9999",
            )
            is_dup, _ = check_and_handle_duplicate(conn, tx2)
            self.assertTrue(is_dup, "Duplicate with identical reference_id should be detected.")

            saved_id2 = save_transaction_to_db(conn, tx2)
            self.assertIsNone(saved_id2, "Duplicate should not be re-inserted into transactions.")

    def test_deduplication_by_amount_and_date(self):
        with get_db() as conn:
            tx1 = ParsedTransaction(
                amount=350.0,
                currency="INR",
                direction="debit",
                merchant_name="Swiggy",
                date="2026-10-18",
                source_message_id="msg-swiggy-350",
                confidence=0.98,
                reference_id=None,
            )
            save_transaction_to_db(conn, tx1)

            # Bank alert on same date for same amount & merchant
            tx2 = ParsedTransaction(
                amount=350.0,
                currency="INR",
                direction="debit",
                merchant_name="Swiggy UPI Alert",
                date="2026-10-19",  # 1 day difference
                source_message_id="msg-bank-350",
                confidence=0.50,
                reference_id=None,
            )
            is_dup, _ = check_and_handle_duplicate(conn, tx2)
            self.assertTrue(is_dup, "Duplicate by amount + date window + merchant should be detected.")

    def test_status_update_from_pending_to_completed(self):
        with get_db() as conn:
            # 1. Insert PENDING candidate email
            conn.execute(
                "INSERT OR REPLACE INTO candidate_emails (message_id, status) VALUES ('pending-msg-1', 'PENDING');"
            )
            status_before = conn.execute(
                "SELECT status FROM candidate_emails WHERE message_id = 'pending-msg-1';"
            ).fetchone()["status"]
            self.assertEqual(status_before, "PENDING")

            # 2. Update to COMPLETED
            conn.execute(
                "UPDATE candidate_emails SET status = 'COMPLETED' WHERE message_id = 'pending-msg-1';"
            )
            status_after = conn.execute(
                "SELECT status FROM candidate_emails WHERE message_id = 'pending-msg-1';"
            ).fetchone()["status"]
            self.assertEqual(status_after, "COMPLETED")

            # Clean up
            conn.execute("DELETE FROM candidate_emails WHERE message_id = 'pending-msg-1';")


if __name__ == "__main__":
    unittest.main()
