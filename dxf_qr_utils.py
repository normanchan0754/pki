
import os
import re
import copy
import tempfile
import time
from collections import Counter

from pathlib import Path

import ezdxf

from ezdxf.enums import TextEntityAlignment
from ezdxf.math import Matrix44, Vec3

# =========================================================
# 統一座標規則：讀入 DXF 後，模板左下角正規化為 (0, 0)
# SN_CENTER_X / SN_CENTER_Y 是原 123.dxf 換算後的模板內相對座標。
# 新模板如需不同 SN 位置，只需調整這兩個相對座標。
# =========================================================
SN_CENTER_X = 55.950
SN_CENTER_Y = 56.257
SN_TEXT_HEIGHT = 6.0 * 2

SN_LAYER = "SN_TEXT"

MAX_DXF_SIZE = 20 * 1024 * 1024

def remove_none_dxf_attributes(doc):
    """移除 DXF Entity 中值為 None 的屬性。"""
    removed = 0

    for entity in doc.entitydb.values():
        if entity is None:
            continue

        dxf = getattr(entity, "dxf", None)
        if dxf is None:
            continue

        try:
            attributes = dxf.all_existing_dxf_attribs()

            for name, value in list(attributes.items()):
                if value is None:
                    dxf.discard(name)
                    removed += 1

        except Exception:
            continue

    return removed
def next_sn(start_sn, index):
    """
    支援：
    000001 -> 000002
    ABC0001 -> ABC0002
    """

    match = re.match(r"^(.*?)(\d+)$", start_sn)

    if not match:
        raise ValueError(
            "SN 必須以數字結尾，例如 000001 或 ABC0001。"
        )

    prefix, number = match.groups()

    value = int(number) + index

    return prefix + str(value).zfill(len(number))


def ensure_layer(doc, name):
    if name not in doc.layers:
        doc.layers.new(name)


def get_template_bounds(source_entities):
    """取得模板向量/圖形實際邊界，回傳 min_x, min_y, width, height。"""
    from ezdxf import bbox

    extents = bbox.extents(source_entities, fast=False)
    if not extents.has_data:
        raise ValueError("無法取得 DXF 模板邊界，請檢查模板是否包含可辨識圖形。")

    min_x = float(extents.extmin.x)
    min_y = float(extents.extmin.y)
    max_x = float(extents.extmax.x)
    max_y = float(extents.extmax.y)
    width = max_x - min_x
    height = max_y - min_y

    if width <= 0 or height <= 0:
        raise ValueError("DXF 模板寬度或高度為 0，無法排列。")

    return min_x, min_y, width, height


def normalize_template_origin(source_entities, min_x, min_y):
    """將模板所有實體平移，使模板左下邊界成為 (0, 0)。"""
    matrix = Matrix44.translate(-min_x, -min_y, 0)

    for entity in source_entities:
        try:
            entity.transform(matrix)
        except Exception:
            # ezdxf 的 IMAGE 實體不一定支援 transform，改平移插入點。
            if entity.dxftype() == "IMAGE":
                entity.dxf.insert = Vec3(entity.dxf.insert) + Vec3(-min_x, -min_y, 0)
            else:
                raise ValueError(
                    f"DXF 圖形 {entity.dxftype()} 無法正規化至原點。"
                )


def add_sn_text(msp, sn, offset_x=0, offset_y=0):
    text = msp.add_text(
        str(sn),
        dxfattribs={
            "layer": "0",
            "height": SN_TEXT_HEIGHT,
            "rotation": 90,
            "color": 1,
        }
    )

    text.set_placement(
        (
            SN_CENTER_X + offset_x,
            SN_CENTER_Y + offset_y
        ),
        align=TextEntityAlignment.MIDDLE_CENTER
    )
def clone_template_entities(doc, source_entities, dx, dy):

    msp = doc.modelspace()

    matrix = Matrix44.translate(dx, dy, 0)

    for entity in source_entities:

        cloned = entity.copy()

        try:
            cloned.transform(matrix)

        except Exception:

            # IMAGE 使用插入點平移
            if cloned.dxftype() == "IMAGE":

                cloned.dxf.insert = (
                    Vec3(cloned.dxf.insert)
                    + Vec3(dx, dy, 0)
                )

            else:

                raise ValueError(
                    f"DXF 圖形 {entity.dxftype()} "
                    "無法複製及平移。"
                )

        msp.add_entity(cloned)

def generate_dxf(
    template_path,
    output_path,
    start_sn,
    count,
    rows,
    cols,
    gap_x,
    gap_y,
    key
):

    if count < 1 or rows < 1 or cols < 1:
        raise ValueError("生成數量、行數及列數必須大於 0。")

    if count > rows * cols:
        raise ValueError("生成數量不能大於行數 × 列數。")

    if gap_x < 0 or gap_y < 0:
        raise ValueError("標籤間距不能小於 0。")

    if not re.match(r"^.*\d+$", start_sn):
        raise ValueError("SN 必須以數字結尾。")

    # 讀取 DXF
    doc = ezdxf.readfile(template_path)

    msp = doc.modelspace()

    # 先取得模板原始邊界，再把左下角平移至 (0, 0)。
    source_entities = list(msp)
    if not source_entities:
        raise ValueError("DXF 模板沒有圖形。")

    min_x, min_y, width, height = get_template_bounds(source_entities)
    normalize_template_origin(source_entities, min_x, min_y)

    ensure_layer(doc, SN_LAYER)

    # 模板座標按 mm 使用；不縮放原始圖形
    doc.header["$INSUNITS"] = 4
    doc.header["$MEASUREMENT"] = 1

    for index in range(count):

        row, col = divmod(index, cols)

        offset_x = col * (width + gap_x)

        offset_y = -row * (height + gap_y)

        sn = next_sn(start_sn, index)

        # 第一個標籤使用原始圖形
        # 其他標籤複製並平移原始圖形
        if index > 0:

            clone_template_entities(
                doc,
                source_entities,
                offset_x,
                offset_y
            )

        # 加入 SN
        add_sn_text(msp, sn, offset_x, offset_y)

    doc.saveas(output_path)

    return output_path


# =========================================================
# RDWorks 專用 DXF：使用 digit0.dxf ～ digit9.dxf 原始向量字形
# 不使用 BLOCK / INSERT，不使用 ezdxf TEXT，不使用點陣字型。
# =========================================================

RDW_PAGE_WIDTH = 800.0
RDW_PAGE_HEIGHT = 800.0
RDW_COLS = 8
RDW_ROWS = 10
# 只用作每組 SN 的排列中心距，不建立 100 × 80 mm 標籤格或外框。
RDW_GRID_PITCH_X = RDW_PAGE_WIDTH / RDW_COLS    # 100 mm
RDW_GRID_PITCH_Y = RDW_PAGE_HEIGHT / RDW_ROWS   # 80 mm
RDW_DIGIT_GAP = 3.0                              # 數字字距 3 mm


def _rdw_digit_file_path(digit):
    """依序尋找 static/artifacts/digitN.dxf 及專案根目錄 digitN.dxf。"""
    base_dir = Path(__file__).resolve().parent
    candidates = (
        base_dir / "static" / "artifacts" / f"digit{digit}.dxf",
        base_dir / f"digit{digit}.dxf",
        base_dir.parent / "static" / "artifacts" / f"digit{digit}.dxf",
    )
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(
        f"找不到數字字形檔 digit{digit}.dxf，"
        "請放在 static/artifacts/ 或 dxf_qr_utils.py 同一目錄。"
    )


def load_rdworks_glyph_sources():
    """每次請求只讀取 10 個 digit DXF 一次，並快取字形邊界。"""
    from ezdxf import bbox

    glyph_sources = {}
    for digit in "0123456789":
        source_path = _rdw_digit_file_path(digit)
        source_doc = ezdxf.readfile(str(source_path))
        source_entities = list(source_doc.modelspace())
        if not source_entities:
            raise ValueError(f"digit{digit}.dxf 沒有可用的向量圖形。")

        unsupported = sorted({
            entity.dxftype()
            for entity in source_entities
            if entity.dxftype() in {"INSERT", "IMAGE", "PDFUNDERLAY", "DWFUNDERLAY", "DGNUNDERLAY"}
        })
        if unsupported:
            raise ValueError(
                f"digit{digit}.dxf 含有不支援的參照圖形：{', '.join(unsupported)}。"
                "請使用實際向量實體，不要使用 BLOCK/INSERT。"
            )

        extents = bbox.extents(source_entities, fast=False)
        if not extents.has_data:
            raise ValueError(f"無法計算 digit{digit}.dxf 的圖形邊界。")

        min_x = float(extents.extmin.x)
        min_y = float(extents.extmin.y)
        width = float(extents.extmax.x) - min_x
        height = float(extents.extmax.y) - min_y
        if width <= 0 or height <= 0:
            raise ValueError(f"digit{digit}.dxf 的寬度或高度無效。")

        glyph_sources[digit] = {
            "source_doc": source_doc,
            "min_x": min_x,
            "min_y": min_y,
            "width": width,
            "height": height,
        }
    return glyph_sources


def _rdw_import_digit_glyphs(doc, glyph_sources):
    """將快取來源匯入輸出文件，不再重讀 DXF 或重算字形邊界。"""
    from ezdxf.addons import Importer

    glyphs = {}
    target_msp = doc.modelspace()
    for digit in "0123456789":
        source_doc = glyph_sources[digit]["source_doc"]
        handles_before = {
            entity.dxf.handle
            for entity in target_msp
            if entity.dxf.hasattr("handle")
        }

        importer = Importer(source_doc, doc)
        importer.import_modelspace()
        importer.finalize()

        imported = [
            entity for entity in target_msp
            if entity.dxf.hasattr("handle")
            and entity.dxf.handle not in handles_before
        ]
        if not imported:
            raise ValueError(f"digit{digit}.dxf 沒有成功匯入任何向量實體。")

        source = glyph_sources[digit]
        glyphs[digit] = {
            "entities": [entity.copy() for entity in imported],
            "min_x": source["min_x"],
            "min_y": source["min_y"],
            "width": source["width"],
            "height": source["height"],
        }
        for entity in imported:
            target_msp.delete_entity(entity)
    return glyphs

def _rdw_add_digit(msp, glyph, center_x, center_y):
    """複製一個數字的原始向量實體，平移至指定中心點。"""
    source_center_x = glyph["min_x"] + glyph["width"] / 2
    source_center_y = glyph["min_y"] + glyph["height"] / 2
    matrix = Matrix44.translate(
        center_x - source_center_x,
        center_y - source_center_y,
        0,
    )

    for source_entity in glyph["entities"]:
        entity = source_entity.copy()
        entity.transform(matrix)
        msp.add_entity(entity)


def generate_rdworks_dxf(
    output_path,
    sn_values,
    glyph_sources=None,
    progress_callback=None,
    progress_offset=0,
    total_count=None,
    timing_callback=None,
    diagnostics_callback=None,
):
    """固定 800 × 800 mm 畫布；8 × 10 排列中心，只輸出數字向量。"""
    sn_values = [str(value).strip() for value in sn_values if str(value).strip()]
    if not sn_values:
        raise ValueError("沒有可生成的 SN 資料。")
    for index, sn in enumerate(sn_values, start=1):
        if not re.fullmatch(r"\d+", sn):
            raise ValueError(f"第 {index} 筆 SN「{sn}」含有非數字字元，只接受 0–9。")

    if len(sn_values) > RDW_COLS * RDW_ROWS:
        raise ValueError(f"每張 DXF 最多只能排列 {RDW_COLS * RDW_ROWS} 組 SN。")

    if glyph_sources is None:
        glyph_sources = load_rdworks_glyph_sources()
    if total_count is None:
        total_count = len(sn_values)

    stage_started = time.perf_counter()
    doc = ezdxf.new("R2010")
    if timing_callback:
        timing_callback("NEW DOC", time.perf_counter() - stage_started)

    doc.header["$INSUNITS"] = 4
    doc.header["$MEASUREMENT"] = 1
    doc.header["$EXTMIN"] = (0, 0, 0)
    doc.header["$EXTMAX"] = (RDW_PAGE_WIDTH, RDW_PAGE_HEIGHT, 0)
    doc.header["$LIMMIN"] = (0, 0)
    doc.header["$LIMMAX"] = (RDW_PAGE_WIDTH, RDW_PAGE_HEIGHT)

    stage_started = time.perf_counter()
    glyphs = _rdw_import_digit_glyphs(doc, glyph_sources)
    if timing_callback:
        timing_callback("IMPORT", time.perf_counter() - stage_started)
    msp = doc.modelspace()

    stage_started = time.perf_counter()
    for index, sn in enumerate(sn_values):
        row, col = divmod(index, RDW_COLS)

        # 每組 SN 只使用固定排列中心；不建立格線、標籤框或 100 × 80 mm 邊界。
        center_x = col * RDW_GRID_PITCH_X + RDW_GRID_PITCH_X / 2
        center_y = RDW_PAGE_HEIGHT - (row * RDW_GRID_PITCH_Y + RDW_GRID_PITCH_Y / 2)

        digit_widths = [glyphs[digit]["width"] for digit in sn]
        total_width = sum(digit_widths) + RDW_DIGIT_GAP * max(0, len(sn) - 1)

        # 數字整組以排列中心對齊；不再限制 SN 必須容納在 100 × 80 mm 格內。
        cursor_x = center_x - total_width / 2
        for digit, digit_width in zip(sn, digit_widths):
            glyph = glyphs[digit]
            _rdw_add_digit(msp, glyph, cursor_x + digit_width / 2, center_y)
            cursor_x += digit_width + RDW_DIGIT_GAP

        if progress_callback:
            progress_callback(progress_offset + index + 1, total_count, sn)

    if timing_callback:
        timing_callback("GENERATE", time.perf_counter() - stage_started)

    # Modelspace 只包含從 digit0.dxf～digit9.dxf 複製的數字向量實體。
    # 儲存前只統計既有物件，不額外序列化文件，以免診斷本身增加 SAVE 耗時。
    if diagnostics_callback:
        entity_type_counts = dict(sorted(Counter(
            entity.dxftype() for entity in msp
        ).items()))
        diagnostics_callback("BEFORE SAVE", {
            "modelspace_entities": sum(entity_type_counts.values()),
            "entitydb_entries": len(doc.entitydb),
            "entity_types": entity_type_counts,
        })

    stage_started = time.perf_counter()
    doc.saveas(output_path)
    save_elapsed = time.perf_counter() - stage_started
    if timing_callback:
        timing_callback("SAVE", save_elapsed)
    if diagnostics_callback:
        diagnostics_callback("AFTER SAVE", {
            "file_size_bytes": os.path.getsize(output_path),
            "save_elapsed_ms": round(save_elapsed * 1000, 1),
        })
    return output_path
