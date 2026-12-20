import logging
import re
from typing import Dict, List, Optional, Tuple

from app.parsing.bank_balance_extractor import CURRENCY_MAP, parse_amount
from app.parsing.models import EmailContext, MutualFundHolding

logger = logging.getLogger(__name__)

MF_HEADER_ALIASES: Dict[str, Tuple[str, ...]] = {
    "fund_name": ("scheme name", "fund name", "scheme", "mutual fund", "fund", "holding", "security"),
    "amc_name": ("amc", "fund house", "asset manager"),
    "folio_number": ("folio number", "folio no", "folio"),
    "category": ("asset class", "sub category", "category", "fund type", "type"),
    "units": ("closing unit balance", "closing units", "unit balance", "units", "qty", "quantity"),
    "nav": ("nav as on", "nav as of", "nav", "unit price", "price"),
    "invested_value": ("invested value", "amount invested", "purchase value", "cost value", "cost", "invested"),
    "current_value": ("current value", "market value", "closing value", "valuation", "total value", "liquid value", "value"),
    "currency": ("currency", "curr", "ccy"),
}


def infer_mf_category(fund_name: str, explicit_category: str = "") -> str:
    """Classify a mutual fund holding into Liquid, Debt, Hybrid, Equity, or Other."""
    combined = f"{explicit_category} {fund_name}".lower()
    if any(k in combined for k in ("liquid", "overnight", "money market", "cash fund")):
        return "Liquid"
    if any(k in combined for k in ("debt", "bond", "gilt", "treasury", "short duration", "medium duration", "ultra short", "corporate bond", "income fund", "liquid plus")):
        return "Debt"
    if any(k in combined for k in ("hybrid", "balanced", "arbitrage", "multi asset", "advantage")):
        return "Hybrid"
    if any(k in combined for k in ("equity", "index", "nifty", "sensex", "large cap", "largecap", "mid cap", "midcap", "small cap", "smallcap", "flexi", "elss", "bluechip", "growth")):
        return "Equity"
    return explicit_category.strip().title() if explicit_category.strip() else "Other"


def _match_mf_columns(header_row: List[str]) -> Dict[str, int]:
    col_map: Dict[str, int] = {}
    normalized = [re.sub(r"[^a-z0-9 ]+", " ", c.lower()).strip() for c in header_row]
    for field, aliases in MF_HEADER_ALIASES.items():
        for alias in aliases:
            for idx, col in enumerate(normalized):
                if idx in col_map.values():
                    continue
                if col == alias or (len(alias) > 3 and alias in col) or alias in col.split():
                    col_map[field] = idx
                    break
            if field in col_map:
                break
    return col_map


def _extract_from_tables(ctx: EmailContext, tables_override: Optional[List[List[List[str]]]] = None) -> List[MutualFundHolding]:
    results: List[MutualFundHolding] = []
    source_tables = tables_override if tables_override is not None else ctx.tables
    for table in source_tables:
        header_idx: Optional[int] = None
        col_map: Dict[str, int] = {}

        for r_idx, row in enumerate(table[:15]):
            candidate_map = _match_mf_columns(row)
            has_fund_signal = "fund_name" in candidate_map
            has_val_signal = "current_value" in candidate_map or ("units" in candidate_map and "nav" in candidate_map)
            if has_fund_signal and has_val_signal:
                header_idx = r_idx
                col_map = candidate_map
                break

        if header_idx is None:
            continue

        for row in table[header_idx + 1:]:
            if not any(cell.strip() for cell in row):
                continue

            fund_name = row[col_map["fund_name"]].strip() if "fund_name" in col_map and col_map["fund_name"] < len(row) else ""
            if not fund_name or fund_name.lower().startswith(("total", "grand total", "sub total", "subtotal")):
                continue

            curr = "INR"
            current_val: Optional[float] = None
            if "current_value" in col_map and col_map["current_value"] < len(row):
                current_val, c = parse_amount(row[col_map["current_value"]])
                if c:
                    curr = c

            units_val: Optional[float] = None
            if "units" in col_map and col_map["units"] < len(row):
                units_val, _ = parse_amount(row[col_map["units"]])

            nav_val: Optional[float] = None
            if "nav" in col_map and col_map["nav"] < len(row):
                nav_val, c = parse_amount(row[col_map["nav"]])
                if c and curr == "INR":
                    curr = c

            invested_val: Optional[float] = None
            if "invested_value" in col_map and col_map["invested_value"] < len(row):
                invested_val, _ = parse_amount(row[col_map["invested_value"]])

            if current_val is None:
                if units_val is not None and nav_val is not None:
                    current_val = round(units_val * nav_val, 2)
                else:
                    continue

            if "currency" in col_map and col_map["currency"] < len(row):
                c_txt = row[col_map["currency"]].strip().lower()
                if c_txt in CURRENCY_MAP:
                    curr = CURRENCY_MAP[c_txt]

            explicit_cat = row[col_map["category"]].strip() if "category" in col_map and col_map["category"] < len(row) else ""
            amc_name = row[col_map["amc_name"]].strip() if "amc_name" in col_map and col_map["amc_name"] < len(row) else None
            folio_no = row[col_map["folio_number"]].strip() if "folio_number" in col_map and col_map["folio_number"] < len(row) else None

            results.append(
                MutualFundHolding(
                    fund_name=fund_name,
                    category=infer_mf_category(fund_name, explicit_cat),
                    current_value=current_val,
                    currency=curr,
                    amc_name=amc_name or None,
                    folio_number=folio_no or None,
                    units=units_val,
                    nav=nav_val,
                    invested_value=invested_val,
                    as_of_date=ctx.parsed_date,
                    source_message_id=ctx.message_id,
                    source_file=", ".join(ctx.attachment_names) if ctx.attachment_names else None,
                )
            )
    return results


def _parse_line_tables(text: str) -> List[List[List[str]]]:
    """Parse pipe-separated or multi-space-separated line tables from plain text."""
    tables: List[List[List[str]]] = []
    current: List[List[str]] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or re.fullmatch(r"[\-\=\|_+\s]+", line):
            if len(current) >= 2:
                tables.append(current)
            current = []
            continue

        if "|" in line:
            cols = [c.strip() for c in line.strip("|").split("|")]
            cols = [c for c in cols if c != ""]
        else:
            cols = [c.strip() for c in re.split(r"\s{2,}", line) if c.strip()]

        if len(cols) >= 2:
            current.append(cols)
        else:
            if len(current) >= 2:
                tables.append(current)
            current = []

    if len(current) >= 2:
        tables.append(current)
    return tables


def _extract_scheme_blocks(ctx: EmailContext, text: str) -> List[MutualFundHolding]:
    """Extract per-scheme labelled blocks (e.g. Scheme: ... Folio: ... Market Value: ...)."""
    scheme_matches = list(
        re.finditer(r"^\s*(?:Scheme(?:\s*Name)?|Fund(?:\s*Name)?)\s*[:\-]\s*(.+)$", text, re.IGNORECASE | re.MULTILINE)
    )
    if not scheme_matches:
        return []

    results: List[MutualFundHolding] = []
    for i, m in enumerate(scheme_matches):
        fname = m.group(1).strip()
        if not fname or fname.lower().startswith(("total", "grand total", "sub total", "subtotal")):
            continue
        start = m.start()
        end = scheme_matches[i + 1].start() if i + 1 < len(scheme_matches) else len(text)
        block = text[start:end]

        def _find_in_block(pattern: str) -> Tuple[Optional[float], Optional[str]]:
            bm = re.search(
                rf"(?:{pattern})(?:\s+as\s+(?:on|of)\s+[^\n:]+)?\s*[:\-]?\s*((?:₹|Rs\.?|INR|USD|EUR|GBP|\$|€|£)?\s*[\d,]+(?:\.\d{{1,4}})?)",
                block,
                re.IGNORECASE,
            )
            if bm:
                return parse_amount(bm.group(1))
            return None, None

        current_val, curr = _find_in_block(r"current\s*value|market\s*value|valuation|closing\s*value")
        units_val, _ = _find_in_block(r"closing\s*unit\s*balance|closing\s*units|unit\s*balance|units?")
        nav_val, nav_curr = _find_in_block(r"nav")
        invested_val, _ = _find_in_block(r"cost\s*value|invested\s*value|amount\s*invested|purchase\s*value")

        if current_val is None:
            if units_val is not None and nav_val is not None:
                current_val = round(units_val * nav_val, 2)
            else:
                continue

        folio_m = re.search(r"Folio\s*(?:No\.?|Number)?\s*[:#\-]?\s*([A-Za-z0-9/\-]+)", block, re.IGNORECASE)
        amc_m = re.search(r"(?:AMC|Fund\s*House)\s*[:\-]\s*([^\n]+)", block, re.IGNORECASE)

        results.append(
            MutualFundHolding(
                fund_name=fname,
                category=infer_mf_category(fname),
                current_value=current_val,
                currency=curr or nav_curr or "INR",
                amc_name=amc_m.group(1).strip() if amc_m else None,
                folio_number=folio_m.group(1).strip() if folio_m else None,
                units=units_val,
                nav=nav_val,
                invested_value=invested_val,
                as_of_date=ctx.parsed_date,
                source_message_id=ctx.message_id,
                source_file=", ".join(ctx.attachment_names) if ctx.attachment_names else None,
            )
        )
    return results


def _extract_from_text(ctx: EmailContext) -> List[MutualFundHolding]:
    """Fallback parser for digital PDFs and plain-text mutual fund statements."""
    text = ctx.text_content
    if not text:
        return []

    lower = f"{ctx.subject} {text}".lower()
    if not any(
        k in lower
        for k in (
            "mutual fund",
            "liquid asset",
            "liquid fund",
            "overnight fund",
            "money market",
            "folio",
            "nav",
            "portfolio valuation",
            "market value",
            "total portfolio value",
            "closing unit balance",
        )
    ):
        return []

    # 1. Prefer per-scheme line-based tables (pipe or multi-space delimited) and skip Total lines
    line_tables = _parse_line_tables(text)
    if line_tables:
        table_results = _extract_from_tables(ctx, tables_override=line_tables)
        if table_results:
            return table_results

    # 2. Prefer per-scheme labelled blocks (skipping any Total lines)
    scheme_results = _extract_scheme_blocks(ctx, text)
    if scheme_results:
        return scheme_results

    results: List[MutualFundHolding] = []

    def _find_value(label_pattern: str) -> Tuple[Optional[float], Optional[str]]:
        m = re.search(
            rf"(?:{label_pattern})\s*[:\-]?\s*((?:₹|Rs\.?|INR|USD|EUR|GBP|\$|€|£)?\s*[\d,]+(?:\.\d{{1,2}})?)",
            text,
            re.IGNORECASE,
        )
        if m:
            return parse_amount(m.group(1))
        return None, None

    # 3. Summary lines: Liquid / Overnight / Money Market & Other
    liquid_val, lcurr = _find_value(
        r"liquid\s*(?:assets?|funds?)\s*(?:value)?|overnight\s*funds?\s*(?:value)?|money\s*market\s*(?:funds?|assets?)?\s*(?:value)?"
    )
    if liquid_val is not None:
        results.append(
            MutualFundHolding(
                fund_name="Liquid Assets",
                category="Liquid",
                current_value=liquid_val,
                currency=lcurr or "INR",
                as_of_date=ctx.parsed_date,
                source_message_id=ctx.message_id,
                source_file=", ".join(ctx.attachment_names) if ctx.attachment_names else None,
            )
        )

    other_val, ocurr = _find_value(r"other\s*(?:mutual\s*fund|funds?|assets?)\s*(?:value)?|non[\-\s]*liquid\s*(?:assets?|funds?|value)")
    if other_val is not None:
        results.append(
            MutualFundHolding(
                fund_name="Other Mutual Funds",
                category="Other",
                current_value=other_val,
                currency=ocurr or "INR",
                as_of_date=ctx.parsed_date,
                source_message_id=ctx.message_id,
                source_file=", ".join(ctx.attachment_names) if ctx.attachment_names else None,
            )
        )

    # 4. If no liquid/other breakdown found, fall back to total portfolio/market value
    if not results:
        total_val, tcurr = _find_value(r"(?:total\s*)?(?:current|market|portfolio|mutual\s*fund)\s*value|valuation")
        if total_val is not None:
            scheme_m = re.search(r"(?:Scheme|Fund)\s*(?:Name)?\s*[:\-]\s*([^\n]+)", text, re.IGNORECASE)
            fname = scheme_m.group(1).strip() if scheme_m else "Mutual Fund Portfolio"
            folio_m = re.search(r"Folio\s*(?:No\.?|Number)?\s*[:#\-]?\s*([A-Za-z0-9/\-]+)", text, re.IGNORECASE)
            units_val, _ = _find_value(r"closing\s*unit\s*balance|units?")
            nav_val, _ = _find_value(r"nav")
            results.append(
                MutualFundHolding(
                    fund_name=fname,
                    category=infer_mf_category(fname),
                    current_value=total_val,
                    currency=tcurr or "INR",
                    folio_number=folio_m.group(1).strip() if folio_m else None,
                    units=units_val,
                    nav=nav_val,
                    as_of_date=ctx.parsed_date,
                    source_message_id=ctx.message_id,
                    source_file=", ".join(ctx.attachment_names) if ctx.attachment_names else None,
                )
            )

    return results


class MutualFundExtractor:
    """Extracts mutual fund holdings and liquid/other asset values from Excel, CSV, PDF, or text."""

    def can_handle(self, ctx: EmailContext) -> bool:
        haystack = f"{ctx.subject} {ctx.text_content}".lower()
        return any(
            kw in haystack
            for kw in (
                "mutual fund",
                "liquid asset",
                "liquid fund",
                "overnight fund",
                "money market",
                "folio",
                "nav",
                "scheme name",
                "portfolio valuation",
                "market value",
                "total portfolio value",
                "closing unit balance",
            )
        )

    def parse(self, ctx: EmailContext) -> List[MutualFundHolding]:
        if ctx.tables:
            table_results = _extract_from_tables(ctx)
            if table_results:
                return table_results
        if self.can_handle(ctx):
            return _extract_from_text(ctx)
        return []


def summarize_mutual_funds(holdings: List[MutualFundHolding]) -> Dict[str, object]:
    """Summarize total valuation, liquid assets value, and category breakdown."""
    total_value = round(sum(h.current_value for h in holdings), 2)
    liquid_value = round(sum(h.current_value for h in holdings if h.category == "Liquid"), 2)
    by_category: Dict[str, float] = {}
    for h in holdings:
        by_category[h.category] = round(by_category.get(h.category, 0.0) + h.current_value, 2)
    return {
        "holding_count": len(holdings),
        "total_value": total_value,
        "liquid_value": liquid_value,
        "non_liquid_value": round(total_value - liquid_value, 2),
        "by_category": by_category,
    }


mutual_fund_extractor = MutualFundExtractor()
