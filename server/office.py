"""Word documents as HTML and workbooks as plain rows, for the viewers."""
MAX_ROWS, MAX_COLS = 2000, 100


def docx_html(path):
    import mammoth
    with open(path, "rb") as f:
        return mammoth.convert_to_html(f).value         # the client sanitises before showing it


def _cell(v):
    if v is None:
        return ""
    if hasattr(v, "isoformat"):
        return v.isoformat(sep=" ") if hasattr(v, "hour") and hasattr(v, "year") else v.isoformat()
    if isinstance(v, float):
        return f"{v:.10g}"
    return str(v)


def workbook(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        out = []
        for ws in wb.worksheets:
            rows = [[_cell(c) for c in r] for r in
                    ws.iter_rows(max_row=MAX_ROWS, max_col=MAX_COLS, values_only=True)]
            while rows and not any(rows[-1]):
                rows.pop()
            out.append({"name": ws.title, "rows": rows, "total": ws.max_row or len(rows)})
        return out
    finally:
        wb.close()
