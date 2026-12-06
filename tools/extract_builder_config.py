from __future__ import annotations

import argparse
import re
from pathlib import Path


START_PATTERN = re.compile(
    r'(?P<groups>\{\{\s*groups_data\|json_script:"saved-groups"\s*\}\})'
    r'\s*'
    r'(?P<machines>\{\{\s*machine_models_data\|json_script:"machine-models"\s*\}\})'
    r'\s*'
    r'<script>\s*'
    r'const\s+URLS\s*=\s*\{',
    re.DOTALL,
)

END_PATTERN = re.compile(
    r'let\s+relationshipsProcessPreviewData\s*=\s*\[\s*\]\s*;'
    r'\s*'
    r'window\.onbeforeunload\s*=\s*function\s*\(\s*\)\s*\{'
    r'.*?'
    r'\}\s*;',
    re.DOTALL,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description='Extract BUILDER global config to config.js.'
    )
    parser.add_argument('builder', type=Path)
    parser.add_argument(
        '--bootstrap-block',
        type=Path,
        default=Path('builder_bootstrap_block.html'),
    )
    args = parser.parse_args()

    builder_path = args.builder.resolve()
    block_path = args.bootstrap_block.resolve()

    text = builder_path.read_text(encoding='utf-8-sig')
    block = block_path.read_text(encoding='utf-8').strip()

    start_match = START_PATTERN.search(text)
    if not start_match:
        raise RuntimeError(
            'Cannot find the current BUILDER global configuration block.'
        )

    end_match = END_PATTERN.search(text, start_match.start())
    if not end_match:
        raise RuntimeError(
            'Cannot find the end of the current global state block.'
        )

    new_text = (
        text[:start_match.start()]
        + block
        + '\n\n<script>\n'
        + text[end_match.end():]
    )

    # The original closing </script> remains in place, so the inserted
    # <script> continues to contain all existing business functions.
    builder_path.write_text(
        new_text,
        encoding='utf-8',
        newline='\n',
    )

    print(f'Updated: {builder_path}')


if __name__ == '__main__':
    main()
