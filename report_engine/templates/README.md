# Report templates

Templates are defined in code (`report_engine/content.py`):

* `TEMPLATES` holds the available templates: `full` (reference-style equity valuation report) and `capm_annexure`.
* `SECTIONS` holds the ordered, selectable sections. The Report builder lets the user include or exclude each one.
* `DEFAULT_NARRATIVES` holds the configurable limitation and independence wording, which is marked
  `[REVIEW REQUIRED]` until the valuer edits and approves it.

The same content model renders to the editable DOCX (`docx_renderer.py`) and to PDF (`pdf_renderer.py`), and
`xlsx_workbook.py` builds the formula-based working papers. To add a template, add its key to `TEMPLATES` and a
section list in `build_report()`. Section order and terminology should be checked against the actual reference
report before it is used for a real engagement.
