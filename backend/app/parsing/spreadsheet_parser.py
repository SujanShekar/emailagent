import csv
import io
import logging
from typing import List, Tuple

logger = logging.getLogger(__name__)

# Security caps to prevent memory exhaustion / zip-bomb style attacks
MAX_SPREADSHEET_SIZE = 10 * 1024 * 1024  # 10 MB
MAX_SHEETS = 10
MAX_ROWS_PER_SHEET = 500
MAX_COLS_PER_ROW = 50


def _clean_cell(val) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _format_table_as_text(sheet_name: str, rows: List[List[str]]) -> str:
    lines = [f"[Sheet: {sheet_name}]"]
    for row in rows:
        if any(cell for cell in row):
            lines.append(" | ".join(row))
    return "\n".join(lines)


def extract_spreadsheet_in_memory(
    raw_bytes: bytes,
    filename: str = "",
    content_type: str = "",
) -> Tuple[List[List[List[str]]], str]:
    """
    Parse Excel (.xlsx, .xlsm, .xls) or CSV spreadsheets strictly in memory.
    Returns (tables, formatted_text) where each table is a list of rows (list of cell strings).
    Never writes unencrypted files to disk.
    """
    if not raw_bytes or len(raw_bytes) > MAX_SPREADSHEET_SIZE:
        if len(raw_bytes) > MAX_SPREADSHEET_SIZE:
            logger.warning(f"Spreadsheet attachment '{filename}' rejected: exceeds {MAX_SPREADSHEET_SIZE} bytes.")
        return [], ""

    fname = (filename or "").lower()
    ctype = (content_type or "").lower()

    if fname.endswith(".csv") or "text/csv" in ctype:
        return _parse_csv(raw_bytes, filename or "sheet.csv")
    if fname.endswith((".xlsx", ".xlsm")) or "spreadsheetml" in ctype:
        return _parse_xlsx(raw_bytes, filename or "workbook.xlsx")
    if fname.endswith(".xls") or "ms-excel" in ctype:
        return _parse_xls(raw_bytes, filename or "workbook.xls")

    return [], ""


def _parse_csv(raw_bytes: bytes, label: str) -> Tuple[List[List[List[str]]], str]:
    try:
        text = raw_bytes.decode("utf-8-sig", errors="replace")
        reader = csv.reader(io.StringIO(text))
        rows: List[List[str]] = []
        for idx, row in enumerate(reader):
            if idx >= MAX_ROWS_PER_SHEET:
                break
            cleaned = [_clean_cell(c) for c in row[:MAX_COLS_PER_ROW]]
            if any(cleaned):
                rows.append(cleaned)
        if not rows:
            return [], ""
        return [rows], _format_table_as_text(label, rows)
    except Exception as e:
        logger.warning(f"Failed to parse CSV attachment '{label}': {e}")
        return [], ""


def _parse_xlsx(raw_bytes: bytes, label: str) -> Tuple[List[List[List[str]]], str]:
    try:
        import openpyxl

        wb = openpyxl.load_workbook(
            filename=io.BytesIO(raw_bytes),
            read_only=True,
            data_only=True,
        )
        tables: List[List[List[str]]] = []
        text_blocks: List[str] = []
        try:
            for sheet_name in wb.sheetnames[:MAX_SHEETS]:
                ws = wb[sheet_name]
                rows: List[List[str]] = []
                for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
                    if r_idx >= MAX_ROWS_PER_SHEET:
                        break
                    cleaned = [_clean_cell(c) for c in row[:MAX_COLS_PER_ROW]]
                    if any(cleaned):
                        rows.append(cleaned)
                if rows:
                    tables.append(rows)
                    text_blocks.append(_format_table_as_text(sheet_name, rows))
        finally:
            wb.close()
        return tables, "\n\n".join(text_blocks)
    except Exception as e:
        logger.warning(f"Failed to parse XLSX attachment '{label}': {e}")
        return [], ""


def _parse_xls(raw_bytes: bytes, label: str) -> Tuple[List[List[List[str]]], str]:
    try:
        import xlrd

        wb = xlrd.open_workbook(file_contents=raw_bytes)
        tables: List[List[List[str]]] = []
        text_blocks: List[str] = []
        for s_idx in range(min(wb.nsheets, MAX_SHEETS)):
            sheet = wb.sheet_by_index(s_idx)
            rows: List[List[str]] = []
            max_r = min(sheet.nrows, MAX_ROWS_PER_SHEET)
            max_c = min(sheet.ncols, MAX_COLS_PER_ROW)
            for r in range(max_r):
                cleaned = [_clean_cell(sheet.cell_value(r, c)) for c in range(max_c)]
                if any(cleaned):
                    rows.append(cleaned)
            if rows:
                tables.append(rows)
                text_blocks.append(_format_table_as_text(sheet.name, rows))
        return tables, "\n\n".join(text_blocks)
    except Exception as e:
        logger.warning(f"Failed to parse XLS attachment '{label}': {e}")
        return [], ""
