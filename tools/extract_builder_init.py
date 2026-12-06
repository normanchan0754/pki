from __future__ import annotations

import argparse
import re
from pathlib import Path


PATTERNS = [
    re.compile(
        r"""document\.getElementById\(\s*['"]opSearch['"]\s*\)
            \.addEventListener\(\s*['"]input['"]\s*,\s*
            filterOperationPool\s*\)\s*;""",
        re.VERBOSE | re.DOTALL,
    ),
    re.compile(
        r"""document\.addEventListener\(\s*
            ['"]DOMContentLoaded['"]\s*,\s*
            function\s*\(\s*\)\s*\{\s*
            restoreLayout\(\s*\)\s*;\s*
            \}\s*\)\s*;""",
        re.VERBOSE | re.DOTALL,
    ),
    re.compile(
        r"""\$\(\s*function\s*\(\s*\)\s*\{
            .*?
            updateActionButtons\(\s*\)\s*;
            .*?
            localStorage\.getItem\(\s*
            ['"]builderCompactMode['"]\s*\)
            .*?
            toggleCompactMode\(\s*\)\s*;
            .*?
            \}\s*\)\s*;""",
        re.VERBOSE | re.DOTALL,
    ),
    re.compile(
        r"""document\.addEventListener\(\s*
            ['"]input['"]\s*,\s*
            function\s*\(\s*event\s*\)\s*\{
            \s*if\s*\(\s*
            event\.target\.id\s*!==\s*
            ['"]relationshipsProcessSearch['"]
            \s*\)\s*\{\s*return\s*;\s*\}
            \s*renderRelationshipsProcessList\(
            \s*event\.target\.value\s*
            \)\s*;\s*
            \}\s*\)\s*;""",
        re.VERBOSE | re.DOTALL,
    ),
]


SORTABLE_BLOCK = re.compile(
    r"""
    new\s+Sortable\(\s*operationPool\s*,\s*\{.*?\}\s*\)\s*;
    \s*
    new\s+Sortable\(
        \s*document\.getElementById\(\s*['"]workspace_sewing['"]\s*\)
        \s*,\s*\{.*?\}\s*
    \)\s*;
    \s*
    new\s+Sortable\(
        \s*document\.getElementById\(\s*['"]workspace_finishing['"]\s*\)
        \s*,\s*\{.*?\}\s*
    \)\s*;
    """,
    re.VERBOSE | re.DOTALL,
)


INIT_TAG = (
    '\n'
    '<script src="{% static '
    '\'js/lean/builder/init.js\' %}"></script>\n'
)


def remove_once(
    text: str,
    pattern: re.Pattern[str],
    description: str,
) -> str:
    new_text, count = pattern.subn('', text, count=1)

    if count != 1:
        raise RuntimeError(
            f'Expected one {description} block, found {count}.'
        )

    return new_text


def main() -> None:
    parser = argparse.ArgumentParser(
        description='Extract BUILDER initialization to init.js.'
    )
    parser.add_argument(
        'builder',
        type=Path,
    )
    args = parser.parse_args()

    builder_path = args.builder.resolve()
    text = builder_path.read_text(
        encoding='utf-8-sig'
    )

    descriptions = [
        'OP search binding',
        'DOMContentLoaded restore',
        'jQuery ready initialization',
        'Relationships search binding',
    ]

    for pattern, description in zip(
        PATTERNS,
        descriptions,
    ):
        text = remove_once(
            text,
            pattern,
            description,
        )

    text = remove_once(
        text,
        SORTABLE_BLOCK,
        'top-level Sortable initialization',
    )

    if (
        "js/lean/builder/init.js"
        not in text
    ):
        end_block = re.search(
            r'\{%\s*endblock\s*%\}',
            text,
            re.IGNORECASE,
        )

        if not end_block:
            raise RuntimeError(
                'Cannot find {% endblock %}.'
            )

        text = (
            text[:end_block.start()]
            + INIT_TAG
            + text[end_block.start():]
        )

    builder_path.write_text(
        text,
        encoding='utf-8',
        newline='\n',
    )

    print(f'Updated: {builder_path}')


if __name__ == '__main__':
    main()
