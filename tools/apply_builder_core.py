from __future__ import annotations

import argparse
import re
from pathlib import Path


CORE_FUNCTIONS = (
    "filterOperationPool",
    "toggleCompactMode",
    "toggleWorkspace",
    "toggleAllCards",
    "toggleOpPool",
    "toggleDetail",
    "renderSectionSummary",
)


def find_function_start(
    text: str,
    function_name: str,
    start: int = 0,
) -> int:
    pattern = re.compile(
        rf"(?:async\s+)?function\s+"
        rf"{re.escape(function_name)}\s*\("
    )

    match = pattern.search(
        text,
        start,
    )

    if not match:
        raise RuntimeError(
            f"Cannot find function: {function_name}"
        )

    return match.start()


def find_function_end(
    text: str,
    function_name: str,
    start: int = 0,
) -> int:
    function_start = find_function_start(
        text,
        function_name,
        start,
    )

    open_brace = text.find(
        "{",
        function_start,
    )

    if open_brace < 0:
        raise RuntimeError(
            f"Cannot find opening brace: {function_name}"
        )

    depth = 0
    index = open_brace
    quote = None
    escaped = False
    line_comment = False
    block_comment = False

    while index < len(text):
        char = text[index]
        next_char = (
            text[index + 1]
            if index + 1 < len(text)
            else ""
        )

        if line_comment:
            if char == "\n":
                line_comment = False

        elif block_comment:
            if char == "*" and next_char == "/":
                block_comment = False
                index += 1

        elif quote is not None:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None

        else:
            if char == "/" and next_char == "/":
                line_comment = True
                index += 1

            elif char == "/" and next_char == "*":
                block_comment = True
                index += 1

            elif char in ("'", '"', "`"):
                quote = char

            elif char == "{":
                depth += 1

            elif char == "}":
                depth -= 1

                if depth == 0:
                    return index + 1

        index += 1

    raise RuntimeError(
        f"Cannot find closing brace: {function_name}"
    )


def remove_function(
    text: str,
    function_name: str,
) -> str:
    start = find_function_start(
        text,
        function_name,
    )

    end = find_function_end(
        text,
        function_name,
        start,
    )

    return (
        text[:start]
        + "\n\n"
        + text[end:]
    )


def add_core_include(text: str) -> str:
    if (
        "js/lean/builder/core.js"
        in text
    ):
        return text

    config_pattern = re.compile(
        r"<script\s+src=[\"']"
        r"\{%\s*static\s+[\"']"
        r"js/lean/builder/config\.js"
        r"[\"']\s*%\}[\"']\s*>"
        r"\s*</script>",
        re.IGNORECASE,
    )

    match = config_pattern.search(text)

    if not match:
        raise RuntimeError(
            "Cannot find config.js include."
        )

    include = (
        '<script src="{% static '
        "'js/lean/builder/core.js'"
        ' %}"></script>'
    )

    return (
        text[:match.end()]
        + "\n    "
        + include
        + text[match.end():]
    )


def remove_empty_inline_scripts(
    text: str,
) -> str:
    pattern = re.compile(
        r"\s*<script>\s*</script>\s*",
        re.IGNORECASE,
    )

    return pattern.sub(
        "\n",
        text,
    )


def remove_duplicate_save_url(
    text: str,
) -> str:
    matches = list(
        re.finditer(
            r"""
            saveLayout:
            \s*
            "\{%\s*url\s+'pkiapp:save_layout'\s*%\}"
            \s*,
            """,
            text,
            re.VERBOSE,
        )
    )

    if len(matches) <= 1:
        return text

    for match in reversed(matches[1:]):
        text = (
            text[:match.start()]
            + text[match.end():]
        )

    return text


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Move remaining BUILDER UI functions "
            "from builder.html to core.js."
        )
    )

    parser.add_argument(
        "builder",
        type=Path,
    )

    parser.add_argument(
        "--backup",
        action="store_true",
    )

    args = parser.parse_args()

    builder_path = args.builder.resolve()

    text = builder_path.read_text(
        encoding="utf-8-sig"
    )

    original_text = text

    for function_name in CORE_FUNCTIONS:
        text = remove_function(
            text,
            function_name,
        )

    text = remove_duplicate_save_url(
        text
    )

    text = add_core_include(
        text
    )

    text = remove_empty_inline_scripts(
        text
    )

    text = re.sub(
        r"\n{4,}",
        "\n\n\n",
        text,
    )

    if args.backup:
        backup_path = (
            builder_path.with_suffix(
                builder_path.suffix +
                ".core.bak"
            )
        )

        backup_path.write_text(
            original_text,
            encoding="utf-8",
            newline="\n",
        )

        print(
            "Backup:",
            backup_path,
        )

    builder_path.write_text(
        text,
        encoding="utf-8",
        newline="\n",
    )

    print(
        "Removed functions:",
        ", ".join(CORE_FUNCTIONS),
    )

    print(
        "Updated:",
        builder_path,
    )


if __name__ == "__main__":
    main()
