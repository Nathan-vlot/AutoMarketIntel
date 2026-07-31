from __future__ import annotations

import json
import sys
from pathlib import Path

from docx import Document


def extract(path: Path) -> dict:
    document = Document(path)
    paragraphs = []
    for index, paragraph in enumerate(document.paragraphs, start=1):
        text = paragraph.text.strip()
        if text:
            paragraphs.append(
                {
                    "index": index,
                    "style": paragraph.style.name if paragraph.style else "",
                    "text": text,
                }
            )

    tables = []
    for table_index, table in enumerate(document.tables, start=1):
        rows = []
        for row in table.rows:
            rows.append([" ".join(cell.text.split()) for cell in row.cells])
        tables.append({"index": table_index, "rows": rows})

    sections = []
    for section_index, section in enumerate(document.sections, start=1):
        headers = [p.text.strip() for p in section.header.paragraphs if p.text.strip()]
        footers = [p.text.strip() for p in section.footer.paragraphs if p.text.strip()]
        sections.append(
            {
                "index": section_index,
                "header": headers,
                "footer": footers,
            }
        )

    inline_shapes = []
    for index, shape in enumerate(document.inline_shapes, start=1):
        inline_shapes.append(
            {
                "index": index,
                "width_emu": int(shape.width),
                "height_emu": int(shape.height),
            }
        )

    return {
        "path": str(path),
        "paragraphs": paragraphs,
        "tables": tables,
        "sections": sections,
        "inline_shapes": inline_shapes,
    }


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit("usage: extract_docx_review.py OUTPUT_JSON DOCX [DOCX...]")
    output = Path(sys.argv[1])
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = [extract(Path(item)) for item in sys.argv[2:]]
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
