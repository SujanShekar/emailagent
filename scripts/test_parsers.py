#!/usr/bin/env python3
"""
Test script for verifying receipt email parsers against local .eml files.
Usage:
    python scripts/test_parsers.py [path_to_directory_with_eml_files]
"""

import os
import sys
from pathlib import Path

# Add backend directory to sys.path
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
BACKEND_DIR = PROJECT_ROOT / "backend"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.parsing.pipeline import parse_email_message


def run_test_on_directory(target_dir: Path):
    if not target_dir.exists():
        print(f"\n[ERROR] Directory does not exist: {target_dir}")
        sys.exit(1)

    eml_files = list(target_dir.rglob("*.eml"))
    if not eml_files:
        print(f"\n[WARNING] No .eml files found in: {target_dir}")
        print("Place .eml files in this folder or pass a directory path as argument.")
        return

    print("=" * 80)
    print(f" TESTING PAYMENT PARSERS ON: {target_dir}")
    print(f" Found {len(eml_files)} .eml file(s)")
    print("=" * 80)

    total_scanned = 0
    extracted_count = 0
    ignored_count = 0
    merchant_totals = {}

    for idx, eml_path in enumerate(eml_files, 1):
        total_scanned += 1
        try:
            with open(eml_path, "rb") as f:
                raw_bytes = f.read()

            tx = parse_email_message(raw_bytes, message_id=eml_path.name)

            print(f"\n[{idx}/{len(eml_files)}] File: {eml_path.name}")

            if tx:
                extracted_count += 1
                parser_tag = f"[TEMPLATE: {tx.parser_name.upper()}]" if tx.parser_name != "generic" else "[GENERIC FALLBACK]"
                conf_pct = f"{int(tx.confidence * 100)}%"
                verif_tag = "VERIFIED" if tx.verified == 1 else "UNVERIFIED"

                print(f"  Status:       SUCCESS {parser_tag}")
                print(f"  Merchant:     {tx.merchant_name}")
                print(f"  Amount:       {tx.currency} {tx.amount:,.2f}")
                print(f"  Category:     {tx.category or 'General'}")
                print(f"  Date:         {tx.date or 'Unknown'}")
                print(f"  Reference ID: {tx.reference_id or 'None'}")
                print(f"  Payment Mtd:  {tx.payment_method or 'None'}")
                print(f"  Confidence:   {conf_pct} ({verif_tag})")

                # Track totals
                key = f"{tx.merchant_name} ({tx.currency})"
                merchant_totals[key] = merchant_totals.get(key, 0.0) + tx.amount

            else:
                ignored_count += 1
                print("  Status:       IGNORED (No transaction / non-payment email)")

        except Exception as e:
            print(f"  Status:       FAILED with error: {e}")

    # Summary report
    print("\n" + "=" * 80)
    print(" PARSER TEST SUMMARY")
    print("=" * 80)
    print(f" Total Files Scanned:       {total_scanned}")
    print(f" Transactions Extracted:    {extracted_count}")
    print(f" Non-Payment / Ignored:     {ignored_count}")
    print("-" * 80)
    print(" Breakdown by Merchant:")
    for merch, amt in sorted(merchant_totals.items()):
        print(f"   - {merch:<30} Total: {amt:,.2f}")
    print("=" * 80 + "\n")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        target_path = Path(sys.argv[1]).resolve()
    else:
        # Default to backend fixtures folder
        default_fixtures = BACKEND_DIR / "tests" / "fixtures"
        print(f"No directory specified. Defaulting to fixtures: {default_fixtures}")
        target_path = default_fixtures

    run_test_on_directory(target_path)
