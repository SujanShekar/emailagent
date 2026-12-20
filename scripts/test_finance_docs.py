"""
Local validation script for Triveni bank balance and mutual fund documents.

Usage:
    python scripts/test_finance_docs.py <directory>

Runs normalize_raw_email plus bank_balance_extractor and mutual_fund_extractor
on every .eml, .pdf, .xlsx, and .csv file in <directory> strictly in memory
and prints per-account and per-fund results, reconciliation status, and totals.
"""

from email.message import EmailMessage
import mimetypes
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.parsing.bank_balance_extractor import bank_balance_extractor, summarize_bank_balances
from app.parsing.mutual_fund_extractor import mutual_fund_extractor, summarize_mutual_funds
from app.parsing.normalizer import normalize_raw_email

SUPPORTED_EXTENSIONS = {".eml", ".pdf", ".xlsx", ".xlsm", ".xls", ".csv"}


def _mask_acct(acct: str) -> str:
    s = (acct or "").strip()
    if len(s) <= 4 or s.upper() == "N/A":
        return s
    return f"****{s[-4:]}"


def _to_eml_bytes(file_path: Path) -> bytes:
    raw = file_path.read_bytes()
    if file_path.suffix.lower() == ".eml":
        return raw

    msg = EmailMessage()
    msg["Subject"] = f"Finance Document: {file_path.name}"
    msg["From"] = "finance@local.test"
    msg["To"] = "treasury@local.test"
    msg.set_content(f"Attached document: {file_path.name}")

    ctype, _ = mimetypes.guess_type(file_path.name)
    if ctype and "/" in ctype:
        maintype, subtype = ctype.split("/", 1)
    elif file_path.suffix.lower() == ".pdf":
        maintype, subtype = "application", "pdf"
    elif file_path.suffix.lower() == ".csv":
        maintype, subtype = "text", "csv"
    else:
        maintype, subtype = "application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    msg.add_attachment(raw, maintype=maintype, subtype=subtype, filename=file_path.name)
    return msg.as_bytes()


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python scripts/test_finance_docs.py <directory>")
        return 1

    target_dir = Path(sys.argv[1]).resolve()
    if not target_dir.is_dir():
        print(f"Error: Directory not found: {target_dir}")
        return 1

    files = sorted(
        p for p in target_dir.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )
    if not files:
        print(f"No supported files ({', '.join(sorted(SUPPORTED_EXTENSIONS))}) found in {target_dir}")
        return 0

    for file_path in files:
        print("=" * 72)
        print(f"File: {file_path.name}")
        raw_eml = _to_eml_bytes(file_path)
        ctx = normalize_raw_email(raw_eml, message_id=f"cli_{file_path.name}")
        del raw_eml

        if ctx.has_password_protected_pdf:
            print("  Status: PASSWORD_PROTECTED (add password to OS keychain to unlock)")
        elif ctx.requires_ocr and not ctx.pdf_text_extracted:
            print("  Status: REQUIRES_OCR (scanned PDF with no text layer)")

        balances = bank_balance_extractor.parse(ctx)
        holdings = mutual_fund_extractor.parse(ctx)

        if balances:
            print(f"  Bank Accounts ({len(balances)}):")
            for b in balances:
                rec_label = (
                    "RECONCILED" if b.is_reconciled is True
                    else ("MISMATCH" if b.is_reconciled is False else "REPORTED")
                )
                print(
                    f"    - {b.bank_name} ({_mask_acct(b.account_number)}): "
                    f"Opening={b.opening_balance} Debits={b.total_debits} Credits={b.total_credits} "
                    f"Closing={b.closing_balance:.2f} {b.currency} [{rec_label}]"
                )
                if b.is_reconciled is False:
                    print(f"      -> Calculated Closing: {b.calculated_closing_balance:.2f}")
            summary = summarize_bank_balances(balances)
            print(
                f"  Bank Summary: Total={summary['total_closing_balance']:.2f}, "
                f"Debits={summary['total_debits']:.2f}, Credits={summary['total_credits']:.2f}, "
                f"All Reconciled={summary['all_reconciled']}"
            )

        if holdings:
            print(f"  Mutual Fund Holdings ({len(holdings)}):")
            for h in holdings:
                print(
                    f"    - {h.fund_name} [{h.category}] (Folio: {h.folio_number or 'N/A'}): "
                    f"Value={h.current_value:.2f} {h.currency}"
                )
            mf_summary = summarize_mutual_funds(holdings)
            print(
                f"  MF Summary: Liquid={mf_summary['liquid_value']:.2f}, "
                f"Other={mf_summary['non_liquid_value']:.2f}, "
                f"Total={mf_summary['total_value']:.2f}"
            )

        if not balances and not holdings and not ctx.has_password_protected_pdf and not ctx.requires_ocr:
            print("  No bank balances or mutual fund holdings extracted.")

        del ctx

    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
