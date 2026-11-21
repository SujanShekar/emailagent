import io
import unittest
from email.message import EmailMessage
from pypdf import PdfWriter

from app.parsing.normalizer import normalize_raw_email, extract_pdf_text_in_memory, MAX_PDF_SIZE
from app.parsing.pipeline import parse_email_message


def _create_minimal_text_pdf(text: str) -> bytes:
    """Create a minimal valid PDF with a single text string strictly in memory."""
    stream_content = f"BT /F1 12 Tf 100 700 Td ({text}) Tj ET"
    stream_len = len(stream_content)
    pdf_str = f"""%PDF-1.4
1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj
2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj
3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj
4 0 obj << /Length {stream_len} >> stream
{stream_content}
endstream endobj
5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj
xref
0 6
0000000000 65535 f 
0000000009 00000 n 
0000000058 00000 n 
0000000115 00000 n 
0000000244 00000 n 
0000000350 00000 n 
trailer << /Size 6 /Root 1 0 R >>
startxref
426
%%EOF"""
    return pdf_str.encode("latin1")


class TestPdfExtraction(unittest.TestCase):
    def test_extract_text_from_valid_pdf_stream(self):
        pdf_bytes = _create_minimal_text_pdf("Invoice Total: USD 250.00 Ref: INV-9901")
        extracted = extract_pdf_text_in_memory(pdf_bytes)
        self.assertIn("Invoice Total: USD 250.00", extracted)
        self.assertIn("INV-9901", extracted)

    def test_oversized_pdf_rejected_for_safety(self):
        # 10MB + 1 byte
        fake_huge_bytes = b"%PDF-1.4 " + b"0" * (MAX_PDF_SIZE + 10)
        extracted = extract_pdf_text_in_memory(fake_huge_bytes)
        self.assertEqual(extracted, "")

    def test_email_with_pdf_attachment_end_to_end(self):
        pdf_bytes = _create_minimal_text_pdf("Total Amount Due: INR 4,500.00 Reference ID: REF-PDF-7721")

        msg = EmailMessage()
        msg["Subject"] = "Your Monthly Invoice"
        msg["From"] = "billing@digitalocean.com"
        msg["To"] = "client@example.com"
        msg["Date"] = "Wed, 20 Nov 2026 12:00:00 +0000"
        msg.set_content("Please find your monthly invoice attached.")
        msg.add_attachment(pdf_bytes, maintype="application", subtype="pdf", filename="invoice.pdf")

        raw_email = msg.as_bytes()

        # 1. Normalize in memory
        ctx = normalize_raw_email(raw_email, message_id="msg_pdf_01")
        self.assertTrue(ctx.has_pdf_attachment)
        self.assertTrue(ctx.pdf_text_extracted)
        self.assertFalse(ctx.requires_ocr)
        self.assertIn("invoice.pdf", ctx.attachment_names)
        self.assertIn("Total Amount Due: INR 4,500.00", ctx.text_content)

        # 2. Parse into transaction
        tx = parse_email_message(ctx, message_id="msg_pdf_01")
        self.assertIsNotNone(tx)
        self.assertEqual(tx.amount, 4500.0)
        self.assertEqual(tx.currency, "INR")
        self.assertEqual(tx.merchant_name.lower(), "digitalocean")
        self.assertEqual(tx.reference_id, "REF-PDF-7721")

    def test_scanned_image_pdf_flags_requires_ocr(self):
        # A blank PDF has no selectable text layer (represents a scanned paper invoice)
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        buf = io.BytesIO()
        writer.write(buf)
        blank_pdf_bytes = buf.getvalue()

        msg = EmailMessage()
        msg["Subject"] = "Scanned Receipt"
        msg["From"] = "scanner@office.local"
        msg["To"] = "client@example.com"
        msg.set_content("Scan from multifunction printer.")
        msg.add_attachment(blank_pdf_bytes, maintype="application", subtype="pdf", filename="scan_receipt.pdf")

        ctx = normalize_raw_email(msg.as_bytes(), message_id="msg_scan_01")
        self.assertTrue(ctx.has_pdf_attachment)
        self.assertFalse(ctx.pdf_text_extracted)
        self.assertTrue(ctx.requires_ocr)


if __name__ == "__main__":
    unittest.main()
