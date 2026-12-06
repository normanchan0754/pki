from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path


EXPECTED_JS_ORDER = [
    "config.js",
    "core.js",
    "summary.js",
    "machine_group.js",
    "workstation.js",
    "save.js",
    "relationships.js",
    "init.js",
]

EXPECTED_PARTIALS = [
    "_header.html",
    "_top_summary.html",
    "_op_pool.html",
    "_workspace.html",
    "_save_as_modal.html",
    "_machine_picker_modal.html",
    "_relationships_modal.html",
    "_relationships_preview_modal.html",
]

REQUIRED_DOM_IDS = {
    "btnSave",
    "btnSaveAs",
    "btnRelease",
    "btnCompact",
    "btnRelationships",
    "btnOperationFlow",
    "btnRelationshipsProcessPreview",
    "btnExcel",
    "opPoolPanel",
    "operationPool",
    "opSearch",
    "opPoolCount",
    "workAreaPanel",
    "workspace_sewing",
    "workspace_finishing",
    "machinePickerModal",
    "relationshipsEditorModal",
    "relationshipsProcessPreviewModal",
}

REQUIRED_GLOBAL_FUNCTIONS = {
    "filterOperationPool",
    "toggleCompactMode",
    "toggleWorkspace",
    "toggleAllCards",
    "toggleOpPool",
    "toggleDetail",
    "updateActionButtons",
    "refreshSummary",
    "refreshSectionSummary",
    "refreshStationMetrics",
    "refreshStationBalance",
    "refreshOpPoolCount",
    "getMachineGroupNames",
    "saveMachineGroupName",
    "rebuildMachineGroups",
    "showMachinePicker",
    "renderMachineList",
    "selectMachineModel",
    "applySelectedMachine",
    "restoreLayout",
    "createWorkstation",
    "updateStationSort",
    "saveGroupName",
    "refreshAllBalanceUI",
    "markDirty",
    "saveLayout",
    "showSaveAsModal",
    "saveAsLayout",
    "releaseLayout",
    "exportExcel",
    "openRelationshipsEditor",
    "openRelationshipsProcessPreview",
    "saveRelationshipsToDatabase",
    "clearRelationshipsCanvas",
    "relationshipsZoomOut",
    "relationshipsZoomReset",
    "relationshipsZoomIn",
}

STATIC_RE = re.compile(
    r"""\{%\s*static\s+['"]([^'"]+)['"]\s*%\}"""
)

INCLUDE_RE = re.compile(
    r"""\{%\s*include\s+['"]([^'"]+)['"]\s*%\}"""
)

ID_RE = re.compile(
    r"""\bid\s*=\s*["']([^"']+)["']""",
    re.IGNORECASE,
)

FUNCTION_DECL_RE = re.compile(
    r"""(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\("""
)

WINDOW_EXPORT_RE = re.compile(
    r"""window\.([A-Za-z_$][A-Za-z0-9_$]*)\s*="""
)

OBJECT_ASSIGN_RE = re.compile(
    r"""Object\.assign\s*\(\s*window\s*,\s*\{(?P<body>.*?)\}\s*\)""",
    re.DOTALL,
)


class Audit:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.ok: list[str] = []

    def error(self, message: str) -> None:
        self.errors.append(message)

    def warning(self, message: str) -> None:
        self.warnings.append(message)

    def success(self, message: str) -> None:
        self.ok.append(message)

    def print_report(self) -> None:
        print("\n=== BUILDER FRONTEND AUDIT ===\n")

        for message in self.ok:
            print(f"[OK] {message}")

        for message in self.warnings:
            print(f"[WARN] {message}")

        for message in self.errors:
            print(f"[ERROR] {message}")

        print("\n------------------------------")
        print(f"OK: {len(self.ok)}")
        print(f"WARN: {len(self.warnings)}")
        print(f"ERROR: {len(self.errors)}")
        print("------------------------------\n")


def read_text(path: Path, audit: Audit) -> str:
    if not path.exists():
        audit.error(f"Missing file: {path}")
        return ""

    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        audit.error(f"Cannot decode as UTF-8: {path}")
        return ""


def collect_template_tree(
    builder_path: Path,
    templates_root: Path,
    audit: Audit,
) -> dict[Path, str]:
    collected: dict[Path, str] = {}
    queue = [builder_path]

    while queue:
        path = queue.pop(0)

        if path in collected:
            continue

        text = read_text(path, audit)

        if not text:
            continue

        collected[path] = text

        for template_name in INCLUDE_RE.findall(text):
            include_path = templates_root / template_name

            if include_path not in collected:
                queue.append(include_path)

    return collected


def check_expected_partials(
    template_dir: Path,
    audit: Audit,
) -> None:
    missing = [
        name
        for name in EXPECTED_PARTIALS
        if not (template_dir / name).exists()
    ]

    if missing:
        audit.error(
            "Missing partial templates: "
            + ", ".join(missing)
        )
    else:
        audit.success("All expected partial templates exist.")


def check_duplicate_ids(
    templates: dict[Path, str],
    audit: Audit,
) -> None:
    id_locations: dict[str, list[str]] = {}

    for path, text in templates.items():
        for dom_id in ID_RE.findall(text):
            id_locations.setdefault(dom_id, []).append(str(path))

    duplicates = {
        dom_id: locations
        for dom_id, locations in id_locations.items()
        if len(locations) > 1
    }

    if duplicates:
        for dom_id, locations in sorted(duplicates.items()):
            audit.error(
                f"Duplicate DOM id '{dom_id}' in: "
                + ", ".join(locations)
            )
    else:
        audit.success("No duplicate DOM IDs found.")

    missing = sorted(
        REQUIRED_DOM_IDS - set(id_locations)
    )

    if missing:
        audit.error(
            "Missing required DOM IDs: "
            + ", ".join(missing)
        )
    else:
        audit.success("All required DOM IDs exist.")


def check_js_order(
    builder_text: str,
    audit: Audit,
) -> None:
    matches = re.findall(
        r"""js/lean/builder/([^'"]+\.js)""",
        builder_text,
    )

    if matches == EXPECTED_JS_ORDER:
        audit.success("BUILDER JavaScript load order is correct.")
        return

    audit.error(
        "Incorrect BUILDER JavaScript order.\n"
        f"Expected: {EXPECTED_JS_ORDER}\n"
        f"Actual:   {matches}"
    )


def collect_exported_functions(
    js_files: dict[str, str],
) -> set[str]:
    exported: set[str] = set()

    for text in js_files.values():
        exported.update(WINDOW_EXPORT_RE.findall(text))

        for match in OBJECT_ASSIGN_RE.finditer(text):
            body = match.group("body")

            for item in body.split(","):
                name = item.strip().split(":")[0].strip()

                if re.fullmatch(
                    r"[A-Za-z_$][A-Za-z0-9_$]*",
                    name,
                ):
                    exported.add(name)

    return exported


def check_js_functions(
    static_builder_dir: Path,
    audit: Audit,
) -> None:
    js_files: dict[str, str] = {}

    for filename in EXPECTED_JS_ORDER:
        path = static_builder_dir / filename
        text = read_text(path, audit)

        if text:
            js_files[filename] = text

    if len(js_files) != len(EXPECTED_JS_ORDER):
        return

    audit.success("All expected BUILDER JavaScript files exist.")

    declared = Counter()

    for filename, text in js_files.items():
        for name in FUNCTION_DECL_RE.findall(text):
            declared[name] += 1

    duplicate_functions = sorted(
        name
        for name, count in declared.items()
        if count > 1
    )

    if duplicate_functions:
        audit.warning(
            "Functions declared in multiple modules: "
            + ", ".join(duplicate_functions)
        )
    else:
        audit.success("No duplicate function declarations across modules.")

    exported = collect_exported_functions(js_files)

    missing_exports = sorted(
        REQUIRED_GLOBAL_FUNCTIONS - exported
    )

    if missing_exports:
        audit.error(
            "Required global functions not exported to window: "
            + ", ".join(missing_exports)
        )
    else:
        audit.success("All required global functions are exported.")

    if "BUILDER initialized" not in js_files["init.js"]:
        audit.warning(
            "init.js does not contain the expected initialization marker."
        )


def check_static_references(
    templates: dict[Path, str],
    project_root: Path,
    audit: Audit,
) -> None:
    references: set[str] = set()

    for text in templates.values():
        references.update(STATIC_RE.findall(text))

    missing: list[str] = []

    for reference in sorted(references):
        path = project_root / "static" / reference

        if not path.exists():
            missing.append(reference)

    if missing:
        audit.error(
            "Missing referenced static files: "
            + ", ".join(missing)
        )
    else:
        audit.success("All Django static references resolve to files.")


def check_inline_business_js(
    builder_text: str,
    audit: Audit,
) -> None:
    inline_scripts = re.findall(
        r"""<script>(.*?)</script>""",
        builder_text,
        re.DOTALL | re.IGNORECASE,
    )

    business_functions = []

    for script in inline_scripts:
        business_functions.extend(
            FUNCTION_DECL_RE.findall(script)
        )

    if business_functions:
        audit.warning(
            "Inline business functions remain in builder.html: "
            + ", ".join(sorted(set(business_functions)))
        )
    else:
        audit.success(
            "No inline business function declarations remain in builder.html."
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit the modularized BUILDER frontend."
    )

    parser.add_argument(
        "--project-root",
        type=Path,
        default=Path("."),
    )

    args = parser.parse_args()

    project_root = args.project_root.resolve()

    builder_path = (
        project_root
        / "templates"
        / "lean"
        / "builder"
        / "builder.html"
    )

    template_dir = builder_path.parent

    static_builder_dir = (
        project_root
        / "static"
        / "js"
        / "lean"
        / "builder"
    )

    audit = Audit()

    builder_text = read_text(builder_path, audit)

    if not builder_text:
        audit.print_report()
        return 1

    templates = collect_template_tree(
        builder_path,
        project_root / "templates",
        audit,
    )

    check_expected_partials(template_dir, audit)
    check_duplicate_ids(templates, audit)
    check_js_order(builder_text, audit)
    check_js_functions(static_builder_dir, audit)
    check_static_references(templates, project_root, audit)
    check_inline_business_js(builder_text, audit)

    audit.print_report()

    return 1 if audit.errors else 0


if __name__ == "__main__":
    sys.exit(main())
