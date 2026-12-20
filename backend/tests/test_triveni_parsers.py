import io
import unittest
from email.message import EmailMessage

import openpyxl
from PIL import Image

from app.parsing.bank_balance_extractor import bank_balance_extractor, summarize_bank_balances
from app.parsing.image_parser import MAX_IMAGE_SIZE, extract_image_text_in_memory
from app.parsing.mutual_fund_extractor import mutual_fund_extractor, summarize_mutual_funds
from app.parsing.normalizer import normalize_raw_email
from app.parsing.pipeline import parse_financial_document
from app.parsing.spreadsheet_parser import MAX_SPREADSHEET_SIZE, extract_spreadsheet_in_memory


def _make_xlsx_bytes(sheet_name: str, rows: list) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_png_bytes(width: int = 80, height: int = 40) -> bytes:
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TestTriveniMultiFormatParsers(unittest.TestCase):
    def test_xlsx_multi_bank_balance_reconciliation(self):
        rows = [
            ["Bank Name", "Account Number", "Account Type", "Opening Balance", "Closing Debits", "Closing Credits", "Closing Balance"],
            ["HDFC Bank", "50200012345678", "Current", "10,00,000.00", "2,50,000.00", "4,00,000.00", "11,50,000.00"],
            ["ICICI Bank", "000205009876", "Current", "5,00,000.00", "1,20,000.00", "80,000.00", "4,60,000.00"],
            ["Total", "", "", "15,00,000.00", "3,70,000.00", "4,80,000.00", "16,10,000.00"],
        ]
        xlsx_bytes = _make_xlsx_bytes("Bank Balances", rows)

        msg = EmailMessage()
        msg["Subject"] = "Triveni Daily Bank Balance Statement"
        msg["From"] = "treasury@triveni.com"
        msg["To"] = "finance@triveni.com"
        msg["Date"] = "Fri, 20 Dec 2026 09:00:00 +0530"
        msg.set_content("Attached is today's multi-bank closing balance sheet.")
        msg.add_attachment(
            xlsx_bytes,
            maintype="application",
            subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename="triveni_bank_balances.xlsx",
        )

        result = parse_financial_document(msg.as_bytes(), message_id="msg_xlsx_bank_1")
        balances = result["bank_balances"]
        self.assertEqual(len(balances), 2)

        hdfc, icici = balances[0], balances[1]
        self.assertEqual(hdfc.bank_name, "HDFC Bank")
        self.assertEqual(hdfc.closing_balance, 1150000.0)
        self.assertEqual(hdfc.calculated_closing_balance, 1150000.0)
        self.assertTrue(hdfc.is_reconciled)

        self.assertEqual(icici.bank_name, "ICICI Bank")
        self.assertEqual(icici.closing_balance, 460000.0)
        self.assertTrue(icici.is_reconciled)

        summary = summarize_bank_balances(balances)
        self.assertEqual(summary["total_closing_balance"], 1610000.0)
        self.assertEqual(summary["total_debits"], 370000.0)
        self.assertEqual(summary["total_credits"], 480000.0)
        self.assertTrue(summary["all_reconciled"])

    def test_csv_bank_balance_detects_mismatch(self):
        csv_bytes = (
            "Bank,Account No,Opening Balance,Total Debits,Total Credits,Closing Balance\n"
            "SBI,309911223344,200000.00,50000.00,10000.00,155000.00\n"
        ).encode("utf-8")

        msg = EmailMessage()
        msg["Subject"] = "Bank Balance CSV"
        msg["From"] = "ops@triveni.com"
        msg["Date"] = "Fri, 20 Dec 2026 09:00:00 +0530"
        msg.set_content("See attached CSV.")
        msg.add_attachment(csv_bytes, maintype="text", subtype="csv", filename="balances.csv")

        ctx = normalize_raw_email(msg.as_bytes(), message_id="msg_csv_1")
        self.assertTrue(ctx.has_spreadsheet_attachment)
        self.assertTrue(ctx.spreadsheet_extracted)

        balances = bank_balance_extractor.parse(ctx)
        self.assertEqual(len(balances), 1)
        # Expected: 200000 + 10000 - 50000 = 160000, reported = 155000
        self.assertEqual(balances[0].calculated_closing_balance, 160000.0)
        self.assertEqual(balances[0].closing_balance, 155000.0)
        self.assertFalse(balances[0].is_reconciled)

    def test_text_bank_balance_multi_account_pdf_style(self):
        body = (
            "HDFC Bank Account No: XXXX1122\n"
            "Opening Balance: INR 8,00,000.00\n"
            "Closing Debits: INR 1,50,000.00\n"
            "Closing Credits: INR 50,000.00\n"
            "Closing Balance: INR 7,00,000.00\n\n"
            "Axis Bank Account No: XXXX9988\n"
            "Opening Balance: INR 3,00,000.00\n"
            "Closing Debits: INR 25,000.00\n"
            "Closing Credits: INR 75,000.00\n"
            "Closing Balance: INR 3,50,000.00\n"
        )
        msg = EmailMessage()
        msg["Subject"] = "Daily Bank Balance Summary"
        msg["From"] = "alerts@bank.example"
        msg["Date"] = "Fri, 20 Dec 2026 10:00:00 +0530"
        msg.set_content(body)

        result = parse_financial_document(msg.as_bytes(), message_id="msg_txt_bank_1")
        balances = result["bank_balances"]
        self.assertEqual(len(balances), 2)
        self.assertEqual(balances[0].bank_name, "HDFC")
        self.assertEqual(balances[0].closing_balance, 700000.0)
        self.assertTrue(balances[0].is_reconciled)
        self.assertEqual(balances[1].bank_name, "Axis")
        self.assertEqual(balances[1].closing_balance, 350000.0)
        self.assertTrue(balances[1].is_reconciled)

    def test_xlsx_mutual_fund_valuation_liquid_and_other(self):
        rows = [
            ["Scheme Name", "AMC", "Folio No", "Units", "NAV", "Current Value"],
            ["HDFC Liquid Fund Direct Growth", "HDFC MF", "1029384/11", "1000.00", "4850.50", "48,50,500.00"],
            ["ICICI Prudential Overnight Fund", "ICICI MF", "556677/22", "500.00", "1300.00", "6,50,000.00"],
            ["SBI Nifty 50 Index Fund", "SBI MF", "998877/33", "2000.00", "220.00", "4,40,000.00"],
            ["Grand Total", "", "", "", "", "59,40,500.00"],
        ]
        xlsx_bytes = _make_xlsx_bytes("Mutual Funds", rows)

        msg = EmailMessage()
        msg["Subject"] = "Triveni Mutual Fund Portfolio Valuation"
        msg["From"] = "wealth@triveni.com"
        msg["Date"] = "Fri, 20 Dec 2026 11:00:00 +0530"
        msg.set_content("Attached is our latest mutual fund valuation report.")
        msg.add_attachment(
            xlsx_bytes,
            maintype="application",
            subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename="triveni_mf_valuation.xlsx",
        )

        result = parse_financial_document(msg.as_bytes(), message_id="msg_mf_xlsx_1")
        holdings = result["mutual_funds"]
        self.assertEqual(len(holdings), 3)

        summary = summarize_mutual_funds(holdings)
        self.assertEqual(summary["total_value"], 5940500.0)
        self.assertEqual(summary["liquid_value"], 5500500.0)
        self.assertEqual(summary["non_liquid_value"], 440000.0)
        self.assertEqual(summary["by_category"]["Liquid"], 5500500.0)
        self.assertEqual(summary["by_category"]["Equity"], 440000.0)

    def test_text_mutual_fund_liquid_and_other_assets(self):
        msg = EmailMessage()
        msg["Subject"] = "Mutual Fund Holdings Summary"
        msg["From"] = "cams@camsonline.com"
        msg["Date"] = "Fri, 20 Dec 2026 11:00:00 +0530"
        msg.set_content(
            "Triveni Mutual Fund Valuation Statement\n"
            "Liquid Assets Value: ₹25,00,000.00\n"
            "Other Mutual Fund Value: ₹12,75,000.00\n"
        )
        ctx = normalize_raw_email(msg.as_bytes(), message_id="msg_mf_txt_1")
        holdings = mutual_fund_extractor.parse(ctx)
        self.assertEqual(len(holdings), 2)
        summary = summarize_mutual_funds(holdings)
        self.assertEqual(summary["liquid_value"], 2500000.0)
        self.assertEqual(summary["non_liquid_value"], 1275000.0)
        self.assertEqual(summary["total_value"], 3775000.0)

    def test_image_attachment_handled_in_memory(self):
        png_bytes = _make_png_bytes()
        msg = EmailMessage()
        msg["Subject"] = "Receipt Image"
        msg["From"] = "finance@triveni.com"
        msg.set_content("Image attached.")
        msg.add_attachment(png_bytes, maintype="image", subtype="png", filename="receipt.png")

        ctx = normalize_raw_email(msg.as_bytes(), message_id="msg_img_1")
        self.assertTrue(ctx.has_image_attachment)
        self.assertIn("receipt.png", ctx.attachment_names)
        # On machines without tesseract binary, gracefully flags requires_ocr=True
        self.assertTrue(ctx.image_text_extracted or ctx.requires_ocr)

    def test_oversized_spreadsheet_and_image_rejected(self):
        tables, txt = extract_spreadsheet_in_memory(b"x" * (MAX_SPREADSHEET_SIZE + 10), filename="huge.csv")
        self.assertEqual(tables, [])
        self.assertEqual(txt, "")

        img_txt, needs_ocr = extract_image_text_in_memory(b"x" * (MAX_IMAGE_SIZE + 10), filename="huge.png")
        self.assertEqual(img_txt, "")
        self.assertFalse(needs_ocr)


if __name__ == "__main__":
    unittest.main()
