"""
Phase 9 CSV & Excel (.xlsx via openpyxl) Export Service.

Security:
  - Formula-injection sanitization on all string cells starting with `=`, `+`, `-`, `@`, `\t`, or `\r`
    by prefixing a single quote `'`, preventing spreadsheet formula execution.
  - Numeric ints/floats remain genuine numeric values (NaN/Inf converted to empty string).
"""
from __future__ import annotations

import csv
import io
import math
from typing import Any, Sequence, Tuple

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_spreadsheet_cell(value: Any) -> Any:
    """
    Sanitize a single cell value against CSV/Excel formula injection.
    Genuine numeric types (int/float) are preserved (with NaN/Inf -> ""),
    while strings starting with `=`, `+`, `-`, `@`, `\\t`, or `\\r` are prefixed with `'`.
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return ""
        return value
    s = str(value)
    if s and (s[0] in _FORMULA_PREFIXES or s.lstrip().startswith(_FORMULA_PREFIXES)):
        return "'" + s
    return s


def build_csv_bytes(
    sheets: Sequence[Tuple[str, Sequence[str], Sequence[Sequence[Any]]]],
    disclaimer: str = "",
) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    for idx, (sheet_name, headers, rows) in enumerate(sheets):
        if idx > 0:
            writer.writerow([])
        if len(sheets) > 1:
            writer.writerow([sanitize_spreadsheet_cell(f"--- {sheet_name} ---")])
        writer.writerow([sanitize_spreadsheet_cell(h) for h in headers])
        for row in rows:
            writer.writerow([sanitize_spreadsheet_cell(cell) for cell in row])
    if disclaimer:
        writer.writerow([])
        writer.writerow([sanitize_spreadsheet_cell(disclaimer)])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def build_xlsx_bytes(
    sheets: Sequence[Tuple[str, Sequence[str], Sequence[Sequence[Any]]]],
    disclaimer: str = "",
) -> bytes:
    wb = Workbook()
    # Remove default sheet after creating named sheets
    default_ws = wb.active

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")

    for sheet_name, headers, rows in sheets:
        safe_name = (sheet_name or "Sheet")[:31].replace("/", "-").replace("\\", "-")
        ws = wb.create_sheet(title=safe_name)
        ws.freeze_panes = "A2"

        ws.append([sanitize_spreadsheet_cell(h) for h in headers])
        for cell in ws[1]:
            cell.font = header_font
            cell.fill = header_fill

        for row in rows:
            ws.append([sanitize_spreadsheet_cell(c) for c in row])

        if disclaimer:
            ws.append([])
            ws.append([sanitize_spreadsheet_cell(disclaimer)])

        # Auto-size columns cleanly (capped at 45 chars)
        for col_cells in ws.columns:
            max_len = 10
            col_letter = col_cells[0].column_letter
            for c in col_cells[:200]:
                val_str = str(c.value or "")
                if len(val_str) > max_len:
                    max_len = len(val_str)
            ws.column_dimensions[col_letter].width = min(45, max_len + 3)

    if len(wb.sheetnames) > 1 and default_ws is not None:
        wb.remove(default_ws)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
