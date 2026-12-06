from __future__ import annotations

import argparse
import re
from pathlib import Path


MODALS = [
    ("saveAsModal", '_save_as_modal.html'),
    ("machinePickerModal", '_machine_picker_modal.html'),
    ("relationshipsEditorModal", '_relationships_modal.html'),
    ("relationshipsProcessPreviewModal", '_relationships_preview_modal.html'),
]

INCLUDES = """{% include "lean/builder/_save_as_modal.html" %}
{% include "lean/builder/_machine_picker_modal.html" %}
{% include "lean/builder/_relationships_modal.html" %}
{% include "lean/builder/_relationships_preview_modal.html" %}

"""


def find_div_start(text: str, element_id: str) -> int:
    pattern = re.compile(
        r'<div\b(?=[^>]*\bid=["\']' + re.escape(element_id) + r'["\'])[^>]*>',
        re.IGNORECASE | re.DOTALL,
    )
    match = pattern.search(text)
    if not match:
        raise ValueError(f"Cannot find modal: {element_id}")
    return match.start()


def find_balanced_div_end(text: str, start: int) -> int:
    tag_pattern = re.compile(r'</?div\b[^>]*>', re.IGNORECASE | re.DOTALL)
    depth = 0

    for match in tag_pattern.finditer(text, start):
        tag = match.group(0)

        if tag.lower().startswith('</div'):
            depth -= 1
            if depth == 0:
                return match.end()
        else:
            depth += 1

    raise ValueError(f"Unclosed div starting at offset {start}")


def extract_modal(text: str, element_id: str) -> tuple[str, str]:
    start = find_div_start(text, element_id)
    end = find_balanced_div_end(text, start)
    return text[start:end].strip() + "\n", text[:start] + text[end:]


def remove_duplicate_assets(text: str) -> str:
    css = r'<link\s+rel=["\']stylesheet["\']\s+type=["\']text/css["\']\s+href=["\']\{%\s*static\s+["\']css/drawflow\.min\.css["\']\s*%\}["\']\s*/?>'
    js = r'<script\s+src=["\']\{%\s*static\s+["\']js/drawflow\.min\.js["\']\s*%\}["\']\s*>\s*</script>'

    def keep_last(pattern: str, value: str) -> str:
        matches = list(re.finditer(pattern, value, re.IGNORECASE | re.DOTALL))
        for match in reversed(matches[:-1]):
            value = value[:match.start()] + value[match.end():]
        return value

    text = keep_last(css, text)
    text = keep_last(js, text)
    text = re.sub(
        r'\s*\{#\s*<link[^#]*beautiful\.css[^#]*#\}\s*',
        '\n',
        text,
        flags=re.IGNORECASE,
    )
    return text


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Split BUILDER modals into Django include templates."
    )
    parser.add_argument("source", type=Path, help="Current builder.html")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("templates/lean/builder"),
    )
    args = parser.parse_args()

    source = args.source.resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    text = source.read_text(encoding="utf-8-sig")

    extracted = {}
    for element_id, filename in MODALS:
        modal, text = extract_modal(text, element_id)
        extracted[filename] = modal

    text = remove_duplicate_assets(text)

    anchor = '{{ groups_data|json_script:"saved-groups" }}'
    if anchor not in text:
        raise ValueError(f"Cannot find insertion anchor: {anchor}")

    text = text.replace(anchor, INCLUDES + anchor, 1)

    for filename, content in extracted.items():
        (output_dir / filename).write_text(
            content,
            encoding="utf-8",
            newline="\n",
        )

    builder_output = output_dir / "builder.html"
    builder_output.write_text(text, encoding="utf-8", newline="\n")

    print(f"Created: {builder_output}")
    for _, filename in MODALS:
        print(f"Created: {output_dir / filename}")


if __name__ == "__main__":
    main()
