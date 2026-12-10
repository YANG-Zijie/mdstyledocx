from __future__ import annotations

import base64
import io
import json
import re
import struct
import tempfile
import unittest
import zipfile
import zlib
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path

from docx import Document as WordDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Twips

from mdstyledocx import __version__
from mdstyledocx.cli import main
from mdstyledocx.docx_writer import build_docx
from mdstyledocx.markdown import parse_markdown
from mdstyledocx.model import FigureBlock, FigureReferenceSpan, HyperlinkSpan
from mdstyledocx.presets import (
    list_presets,
    load_preset,
    load_preset_definition,
    load_preset_rules,
    load_preset_schema,
)

def _png_image_bytes(width: int, height: int) -> bytes:
    def chunk(name: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + name + data
            + struct.pack(">I", zlib.crc32(name + data))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress((b"\0" + b"\x90\xb0\xd0" * width) * height))
        + chunk(b"IEND", b"")
    )


SAMPLE_MARKDOWN = """# 关于开展示例工作的通知

各有关单位：

为统一输出格式，现将有关事项通知如下。

## 一、工作目标

1. 统一内容源。
2. 统一输出格式。

<!-- pagebreak -->

## 二、工作要求

请各单位按要求执行。
"""

SAMPLE_MARKDOWN_WITH_SUBHEADING = """# 关于开展示例工作的通知

各有关单位：

为统一输出格式，现将有关事项通知如下。

## 一、工作目标

### （一）总体要求

请各单位按要求执行。
"""

SAMPLE_MARKDOWN_WITH_UNNUMBERED_HEADINGS = """# 关于开展示例工作的通知

各有关单位：

## 工作目标

### 总体要求

#### 任务分工

请各单位按要求执行。
"""

SAMPLE_MARKDOWN_WITH_MIXED_HEADING_NUMBERS = """# 关于开展示例工作的通知

## 一、工作目标

### （一）总体要求

#### 1. 任务分工

## 结语

请各单位按要求执行。
"""

SAMPLE_MARKDOWN_WITH_PAGE_CONTENT = """---
title: 关于开展示例工作的通知
date: 2026-08-19
header:
  left: "某某单位 {title}"
  right: 内部材料
footer:
  left: "{date}"
  center: "— {page} / {pages} —"
  right: 校对稿
watermark:
  text: 内部资料
---

正文内容。
"""

SAMPLE_MARKDOWN_WITH_TWO_ZONE_HEADER = """---
header:
  left: 杭州红帆智药科技有限公司
  right: 内部资料，请勿外传
footer:
  center: "— {page} —"
---

# 公司制度

正文内容。
"""

SAMPLE_MARKDOWN_WITH_TABLE = """# 项目情况表

| 序号 | 事项说明 |
| :---: | --- |
| 1 | 简要事项 |
| 2 | 这是用于验证内容较多的列能够获得更多页面宽度的较长说明，避免所有列默认等宽。 |
| 3 | A \\| B |
"""

SAMPLE_MARKDOWN_WITH_ADJACENT_TABLES = """| 费用项目 | 测算标准 | 单只小鼠金额 |
| --- | ---: | ---: |
| 实验小鼠购置 | 100 元/只 | 100 元 |
| 合计 |  | 100 元 |

| 测算项目 | 计算方式 | 测算金额 |
| --- | ---: | ---: |
| 小鼠数量 | 738 × 3 | 2,214 只 |
| 样品制备 | 2,214 只 × 560 元/只 | 1,239,840 元 |
"""

ICH_LINK_TEXT = "ICH M3(R2)：支持药物临床试验和上市许可的非临床安全性研究"
ICH_LINK_TARGET = (
    "https://database.ich.org/sites/default/files/M3_R2__Guideline.pdf"
)
SAMPLE_MARKDOWN_WITH_HYPERLINKS = f"""- [{ICH_LINK_TEXT}]({ICH_LINK_TARGET})

• [{ICH_LINK_TEXT}]({ICH_LINK_TARGET})

| 参考资料 |
| --- |
| [{ICH_LINK_TEXT}]({ICH_LINK_TARGET}) |
"""

PNG_1X1_BASE64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+yF9kAAAAASUVORK5CYII="
)


class MarkdownParsingTests(unittest.TestCase):
    def test_alignment_block_boundaries_and_literal_markers(self) -> None:
        source = (
            "- 清单\n::: align right\n落款\n单位\n\n日期\n:::\n"
            "~~~markdown\n::: align right\n示例\n:::\n~~~\n正文中的 :::"
        )
        blocks = parse_markdown(source).blocks
        self.assertEqual([b.kind for b in blocks], ["list_item", "paragraph", "paragraph", "code", "paragraph"])
        self.assertEqual([b.alignment for b in blocks], [None, "right", "right", None, None])
        self.assertEqual(blocks[1].spans[0].text, "落款单位")
        self.assertEqual(blocks[3].spans[0].text, "::: align right\n示例\n:::")
        self.assertEqual(blocks[4].spans[0].text, "正文中的 :::")

    def test_alignment_block_reports_invalid_input(self) -> None:
        cases = [
            ("::: align", "Expected"),
            ("::: align bottom", "Expected"),
            ("::: align right extra", "Expected"),
            ("::: align right\n签字", "Unterminated"),
            (":::", "Unexpected"),
            ("::: align right\n::: align center\n签字\n:::\n:::", "Nested"),
        ]
        for content in (
            "# 标题", "- 列表", "1. 列表", "文字\n> 引文",
            "| 列 |\n| --- |", "请见 ![图](photo.png)",
            "~~~text\n示例\n~~~", "<!-- pagebreak -->", "<!-- blankline -->",
        ):
            cases.append((f"::: align right\n{content}\n:::", "only text paragraphs"))
        for source, message in cases:
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                parse_markdown(source)

    def test_hard_breaks_and_soft_breaks_in_paragraphs(self) -> None:
        cases = [
            ("中文\n内容", "中文内容"),
            ("first\nsecond", "first second"),
            ("first \nsecond", "first second"),
            ("first  \n   second", "first\nsecond"),
            ("first     \nsecond", "first\nsecond"),
            ("first\\\nsecond", "first\nsecond"),
            ("first\\\\\nsecond", "first\\\\second"),
            ("first\t\nsecond", "first second"),
            ("> first  \n> second", "first\nsecond"),
            ("（1）第一项  \n（2）第二项", "（1）第一项\n（2）第二项"),
            ("first  \r\nsecond", "first\nsecond"),
        ]
        for source, expected in cases:
            with self.subTest(source=source):
                document = parse_markdown(source)
                self.assertEqual(len(document.blocks), 1)
                self.assertEqual(document.blocks[0].kind, "paragraph")
                self.assertEqual("".join(span.text for span in document.blocks[0].spans), expected)

    def test_hard_breaks_do_not_apply_to_code_or_end_of_block(self) -> None:
        for source in ("`first  \nsecond`", "``first\\\nsecond``"):
            with self.subTest(source=source):
                span = parse_markdown(source).blocks[0].spans[0]
                self.assertTrue(span.code)
                self.assertNotIn("\n", span.text)
        document = parse_markdown("first\\\n\nsecond  \n\n## Heading\\\n")
        self.assertEqual(len(document.blocks), 3)
        self.assertEqual(document.blocks[0].spans[0].text, "first\\")
        self.assertEqual(document.blocks[1].spans[0].text, "second")
        self.assertEqual(document.blocks[2].spans[0].text, "Heading\\")
        code = parse_markdown("```text\nfirst  \nsecond\\\n```").blocks[0]
        self.assertEqual(code.kind, "code")
        self.assertEqual(code.spans[0].text, "first  \nsecond\\")

    def test_paragraph_per_line_preserves_inline_code_and_other_block_types(self) -> None:
        source = (
            "---\nparagraph_per_line: true\n---\n"
            "# Title\nUse `alpha\nbeta`.\nNext paragraph.\n"
            "- list item\n  continuation\n\n"
            "| Header |\n| --- |\n| Value |\n\n"
            "```text\none\ntwo\n```"
        )
        blocks = parse_markdown(source).blocks
        self.assertEqual([block.kind for block in blocks],
                         ["heading", "paragraph", "paragraph", "list_item", "table", "code"])
        self.assertEqual([span.text for span in blocks[1].spans if span.code], ["alpha beta"])
        self.assertEqual(blocks[2].spans[0].text, "Next paragraph.")
        self.assertEqual(blocks[3].spans[0].text, "list item continuation")
        self.assertEqual(blocks[5].spans[0].text, "one\ntwo")

    def test_paragraph_per_line_requires_a_boolean(self) -> None:
        for value in ('"false"', "null", "1", "[]"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "paragraph_per_line"):
                parse_markdown(f"---\nparagraph_per_line: {value}\n---\nText")

    def test_simple_list_continuations_preserve_hard_breaks(self) -> None:
        document = parse_markdown("- first  \n  second\n- next\n\n1. first\\\n   second\n2. next")
        self.assertEqual(len(document.blocks), 4)
        self.assertTrue(all(block.kind == "list_item" for block in document.blocks))
        self.assertEqual(document.blocks[0].spans[0].text, "first\nsecond")
        self.assertEqual(document.blocks[2].spans[0].text, "first\nsecond")
        self.assertEqual(document.blocks[2].number, 1)

    def test_parse_markdown_blocks(self) -> None:
        document = parse_markdown(SAMPLE_MARKDOWN)

        self.assertEqual(document.blocks[0].kind, "heading")
        self.assertEqual(document.blocks[0].level, 1)
        self.assertEqual(document.blocks[1].kind, "paragraph")
        self.assertEqual(document.blocks[3].kind, "heading")
        self.assertEqual(document.blocks[4].kind, "list_item")
        self.assertEqual(document.blocks[6].kind, "page_break")

    def test_parse_blankline_markers_with_default_and_explicit_counts(self) -> None:
        document = parse_markdown(
            "第一段。\n<!-- blankline -->\n<!--blankline: 3-->\n第二段。"
        )

        self.assertEqual(
            [block.kind for block in document.blocks],
            ["paragraph", "blank_line", "blank_line", "paragraph"],
        )
        self.assertEqual(document.blocks[1].blank_lines, 1)
        self.assertEqual(document.blocks[2].blank_lines, 3)

    def test_blankline_marker_rejects_invalid_counts_and_syntax(self) -> None:
        for marker in (
            "<!-- blankline: 0 -->",
            "<!-- blankline: -1 -->",
            "<!-- blankline: 21 -->",
            "<!-- blankline: many -->",
        ):
            with self.subTest(marker=marker), self.assertRaisesRegex(
                ValueError, "[Bb]lankline"
            ):
                parse_markdown(marker)

    def test_parse_markdown_image_span_uses_base_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            image_path = temp_path / "seal.png"
            image_path.write_bytes(base64.b64decode(PNG_1X1_BASE64))

            document = parse_markdown("![公章](seal.png)", base_path=temp_path)

            image_span = document.blocks[0].spans[0]
            self.assertEqual(image_span.alt_text, "公章")
            self.assertEqual(image_span.path, str(image_path.resolve()))

    def test_parse_markdown_hyperlinks_in_lists_paragraphs_and_tables(self) -> None:
        document = parse_markdown(SAMPLE_MARKDOWN_WITH_HYPERLINKS)

        list_link = document.blocks[0].spans[0]
        paragraph_link = document.blocks[1].spans[1]
        table_link = document.blocks[2].table_rows[1][0][0]
        for link in (list_link, paragraph_link, table_link):
            self.assertIsInstance(link, HyperlinkSpan)
            self.assertEqual(link.text, ICH_LINK_TEXT)
            self.assertEqual(link.target, ICH_LINK_TARGET)

    def test_parse_markdown_table_with_alignment_and_escaped_pipe(self) -> None:
        document = parse_markdown(SAMPLE_MARKDOWN_WITH_TABLE)

        table = document.blocks[1]
        self.assertEqual(table.kind, "table")
        self.assertEqual(table.table_alignments, ["center", None])
        self.assertEqual(len(table.table_rows), 4)
        self.assertEqual(table.table_rows[0][0][0].text, "序号")
        self.assertEqual(table.table_rows[3][1][0].text, "A | B")

    def test_parse_aimd_compatible_figure_blocks_and_references(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            document = parse_markdown(
                "参见 {{ref_fig|lab_team}}。\n\n"
                "```fig\n"
                "id: lab_team\n"
                "src: images/team.png\n"
                "title: 实验室团队合影\n"
                "legend: |\n"
                "  第一行说明。\n"
                "  第二行说明。\n"
                "```\n",
                base_path=temp_path,
            )

        reference = document.blocks[0].spans[1]
        figure = document.blocks[1]
        self.assertIsInstance(reference, FigureReferenceSpan)
        self.assertEqual(reference.figure_id, "lab_team")
        self.assertIsInstance(figure, FigureBlock)
        self.assertEqual(figure.figure_id, "lab_team")
        self.assertEqual(figure.title, "实验室团队合影")
        self.assertEqual(figure.legend, "第一行说明。\n第二行说明。")
        self.assertEqual(
            figure.image.path,
            str((temp_path / "images/team.png").resolve()),
        )

    def test_parse_unreferenced_figure_without_id(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            document = parse_markdown(
                "```fig\n"
                "src: images/team.png\n"
                "title: 实验室团队合影\n"
                "```\n",
                base_path=temp_path,
            )

        figure = document.blocks[0]
        self.assertIsInstance(figure, FigureBlock)
        self.assertIsNone(figure.figure_id)
        self.assertEqual(figure.image.alt_text, "实验室团队合影")

    def test_figure_contract_rejects_invalid_ids_fields_and_references(self) -> None:
        duplicate = """```fig
id: repeated
src: first.png
```

```fig
id: repeated
src: second.png
```
"""
        with self.assertRaisesRegex(ValueError, 'Duplicate fig id "repeated"'):
            parse_markdown(duplicate)
        with self.assertRaisesRegex(ValueError, "Unknown ref_fig target.*missing"):
            parse_markdown("参见 {{ref_fig|missing}}。")
        with self.assertRaisesRegex(ValueError, 'non-empty "src"'):
            parse_markdown("```fig\nid: no_source\n```")
        with self.assertRaisesRegex(ValueError, "Unsupported fig fields: width"):
            parse_markdown("```fig\nid: extra\nsrc: image.png\nwidth: 10\n```")
        with self.assertRaisesRegex(ValueError, "fig src must be a local image path"):
            parse_markdown("```fig\nid: remote\nsrc: https://example.com/image.png\n```")
        with self.assertRaisesRegex(ValueError, "Unterminated fig block"):
            parse_markdown("```fig\nid: open\nsrc: image.png")

    def test_parse_nested_yaml_frontmatter(self) -> None:
        document = parse_markdown(SAMPLE_MARKDOWN_WITH_PAGE_CONTENT)

        self.assertEqual(
            document.metadata["header"]["left"],
            "某某单位 {title}",
        )
        self.assertEqual(document.metadata["footer"]["center"], "— {page} / {pages} —")
        self.assertEqual(document.metadata["watermark"]["text"], "内部资料")
        self.assertEqual(document.blocks[0].kind, "heading")
        self.assertEqual(document.blocks[0].level, 1)
        self.assertEqual(document.blocks[1].kind, "date")
        self.assertEqual(document.blocks[1].spans[0].text, "2026-08-19")

    def test_invalid_yaml_frontmatter_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Invalid YAML frontmatter"):
            parse_markdown("---\nheader: [\n---\n正文")

    def test_frontmatter_requires_top_level_mapping(self) -> None:
        with self.assertRaisesRegex(TypeError, "mapping at the top level"):
            parse_markdown("---\n- first\n- second\n---\n正文")

    def test_header_center_zone_is_rejected(self) -> None:
        document = parse_markdown(
            "---\nheader:\n  center: 不支持的中页眉\n---\n\n# 标题"
        )

        with self.assertRaisesRegex(ValueError, "Unsupported 'header' fields: center"):
            build_docx(document, load_preset("official-doc-cn-system-fonts-12pt"))


class PresetLoadingTests(unittest.TestCase):
    def test_preset_schema_is_packaged_and_versioned(self) -> None:
        schema = json.loads(load_preset_schema())

        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(schema["properties"]["schema_version"]["const"], 1)
        self.assertIn("style", schema["$defs"])
        self.assertIn("overflow_punctuation", schema["$defs"]["style"]["properties"])
        self.assertIn("figure_caption", schema["properties"]["styles"]["properties"])
        self.assertIn("figure_legend", schema["properties"]["styles"]["properties"])
        self.assertIn("figure_settings", schema["properties"])

    def test_builtin_presets_are_loaded_from_spec_files(self) -> None:
        presets = dict(list_presets())

        self.assertIn("default", presets)
        self.assertIn("official-doc-cn", presets)
        self.assertIn("official-doc-cn-12pt", presets)
        self.assertIn("official-doc-cn-system-fonts", presets)
        self.assertIn("official-doc-cn-system-fonts-12pt", presets)
        self.assertNotIn("gov-cn", presets)
        self.assertNotIn("gov-cn-hei", presets)
        self.assertEqual(
            presets["official-doc-cn"], "Chinese official document baseline preset"
        )

    def test_preset_rules_are_available(self) -> None:
        rules = load_preset_rules("official-doc-cn")

        self.assertIn("推荐 Markdown 写法", rules)
        self.assertIn("仿宋_GB2312", rules)

    def test_legacy_preset_names_are_compatibility_aliases(self) -> None:
        self.assertEqual(load_preset("gov-cn").name, "official-doc-cn")
        self.assertEqual(
            load_preset("gov-cn-hei").name, "official-doc-cn-system-fonts"
        )
        self.assertEqual(
            load_preset_rules("gov-cn"), load_preset_rules("official-doc-cn")
        )

    def test_official_doc_presets_apply_global_paragraph_defaults(self) -> None:
        for name in ("official-doc-cn", "official-doc-cn-system-fonts"):
            with self.subTest(preset=name):
                preset = load_preset(name)

                self.assertEqual(preset.styles["title"].size_half_points, 44)
                for style_name in ("heading1", "heading2", "heading3", "body"):
                    self.assertEqual(preset.styles[style_name].size_half_points, 32)
                for style in preset.styles.values():
                    self.assertEqual(style.line, 560)
                    self.assertEqual(style.line_rule, "exact")
                    self.assertEqual(style.spacing_before, 0)
                self.assertEqual(preset.styles["title"].spacing_after, 560)
                for style_name in ("heading1", "heading2", "heading3", "body"):
                    self.assertEqual(preset.styles[style_name].spacing_after, 0)
                self.assertEqual(preset.styles["heading1"].first_line_indent, 640)
                self.assertEqual(preset.styles["heading2"].first_line_indent, 640)
                self.assertEqual(preset.styles["body"].align, "both")
                self.assertFalse(preset.styles["body"].overflow_punctuation)

    def test_12pt_presets_apply_compact_hierarchy_and_global_spacing(self) -> None:
        for name in ("official-doc-cn-12pt", "official-doc-cn-system-fonts-12pt"):
            with self.subTest(preset=name):
                preset = load_preset(name)

                self.assertEqual(preset.styles["title"].size_half_points, 36)
                for style_name in ("heading1", "heading2", "heading3", "body"):
                    self.assertEqual(preset.styles[style_name].size_half_points, 24)
                self.assertEqual(preset.styles["body"].first_line_indent, 480)
                for style in preset.styles.values():
                    self.assertEqual(style.line, 400)
                    self.assertEqual(style.line_rule, "exact")
                    self.assertEqual(style.spacing_before, 0)
                self.assertEqual(preset.styles["title"].spacing_after, 400)
                for style_name in ("heading1", "heading2", "heading3", "body"):
                    self.assertEqual(preset.styles[style_name].spacing_after, 0)
                self.assertEqual(preset.styles["heading1"].first_line_indent, 480)
                self.assertEqual(preset.styles["heading2"].first_line_indent, 480)
                self.assertEqual(preset.styles["body"].align, "both")
                self.assertFalse(preset.styles["body"].overflow_punctuation)

    def test_official_doc_presets_leave_heading_numbering_to_markdown(self) -> None:
        for name in (
            "official-doc-cn",
            "official-doc-cn-12pt",
            "official-doc-cn-system-fonts",
            "official-doc-cn-system-fonts-12pt",
        ):
            with self.subTest(preset=name):
                self.assertEqual(load_preset(name).heading_numbering, {})

    def test_official_doc_presets_format_lists_as_natural_paragraphs(self) -> None:
        expected_indents = {
            "official-doc-cn": 640,
            "official-doc-cn-12pt": 480,
            "official-doc-cn-system-fonts": 640,
            "official-doc-cn-system-fonts-12pt": 480,
        }

        for name, expected_indent in expected_indents.items():
            with self.subTest(preset=name):
                preset = load_preset(name)
                self.assertEqual(preset.list_settings.base_left_indent, 0)
                self.assertEqual(
                    preset.list_settings.first_line_indent,
                    expected_indent,
                )
                self.assertEqual(preset.list_settings.hanging, 0)
                self.assertEqual(preset.list_settings.level_step, 0)

                payload = build_docx(parse_markdown(SAMPLE_MARKDOWN), preset)
                word_document = WordDocument(io.BytesIO(payload))
                list_item = next(
                    paragraph
                    for paragraph in word_document.paragraphs
                    if paragraph.text == "1. 统一内容源。"
                )
                self.assertEqual(list_item.paragraph_format.left_indent.twips, 0)
                self.assertEqual(
                    list_item.paragraph_format.first_line_indent.twips,
                    expected_indent,
                )

    def test_default_preset_keeps_hanging_list_layout(self) -> None:
        payload = build_docx(
            parse_markdown(SAMPLE_MARKDOWN),
            load_preset("default"),
        )
        word_document = WordDocument(io.BytesIO(payload))
        list_item = next(
            paragraph
            for paragraph in word_document.paragraphs
            if paragraph.text == "1. 统一内容源。"
        )

        self.assertEqual(list_item.paragraph_format.left_indent.twips, 720)
        self.assertEqual(list_item.paragraph_format.first_line_indent.twips, -360)

    def test_presets_define_figure_labels_and_styles(self) -> None:
        default = load_preset("default")
        official = load_preset("official-doc-cn-system-fonts-12pt")

        self.assertEqual(default.figure_settings.label, "Figure")
        self.assertEqual(default.figure_settings.title_separator, ": ")
        self.assertEqual(official.figure_settings.label, "图")
        self.assertEqual(official.figure_settings.title_separator, "：")
        self.assertEqual(official.styles["figure_caption"].size_half_points, 24)
        self.assertEqual(official.styles["figure_caption"].align, "center")
        self.assertEqual(official.styles["figure_legend"].first_line_indent, 0)

    def test_presets_define_page_content_styles(self) -> None:
        for name in (
            "default",
            "official-doc-cn",
            "official-doc-cn-12pt",
            "official-doc-cn-system-fonts",
            "official-doc-cn-system-fonts-12pt",
        ):
            with self.subTest(preset=name):
                preset = load_preset(name)

                self.assertIn("header", preset.page_styles)
                self.assertIn("footer", preset.page_styles)
                self.assertIn("watermark", preset.page_styles)
                self.assertEqual(
                    preset.page_styles["header"].size_half_points,
                    preset.page_styles["footer"].size_half_points,
                )
                if name.startswith("official-doc-cn"):
                    self.assertEqual(
                        preset.page_styles["header"].size_half_points,
                        21,
                    )
                    expected_font = "仿宋" if "system-fonts" in name else "仿宋_GB2312"
                    for region in ("header", "footer"):
                        self.assertEqual(preset.page_styles[region].font_east_asia, expected_font)
                        self.assertEqual(preset.page_styles[region].font_ascii, "Times New Roman")
                self.assertEqual(preset.watermark_defaults.color, "D9D9D9")
                self.assertEqual(preset.watermark_defaults.opacity, 0.25)
                self.assertEqual(preset.watermark_defaults.rotation, -45)

    def test_style_override_takes_priority_over_paragraph_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            preset_file = Path(temp_dir) / "override.json"
            preset_file.write_text(
                json.dumps(
                    {
                        "extends": "official-doc-cn",
                        "paragraph_defaults": {"line": 520},
                        "styles": {"title": {"line": 600}},
                    }
                ),
                encoding="utf-8",
            )

            preset = load_preset("default", preset_file)

        self.assertEqual(preset.styles["body"].line, 520)
        self.assertEqual(preset.styles["heading1"].line, 520)
        self.assertEqual(preset.styles["title"].line, 600)

    def test_resolved_preset_definition_applies_inheritance(self) -> None:
        definition = load_preset_definition("official-doc-cn-12pt")

        self.assertNotIn("extends", definition)
        self.assertEqual(definition["schema_version"], 1)
        self.assertEqual(definition["paragraph_defaults"]["line"], 400)
        self.assertEqual(definition["styles"]["title"]["size_half_points"], 36)
        self.assertIn("watermark", definition["page_styles"])

    def test_custom_preset_rejects_unknown_schema_or_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            unsupported_version = temp_path / "version.json"
            unsupported_version.write_text(
                json.dumps({"schema_version": 2, "extends": "default"}),
                encoding="utf-8",
            )
            unknown_field = temp_path / "field.json"
            unknown_field.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "extends": "default",
                        "line_spacing": 400,
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "Unsupported preset schema_version"):
                load_preset("default", unsupported_version)
            with self.assertRaisesRegex(ValueError, "Unsupported preset fields"):
                load_preset("default", unknown_field)


class DocxGenerationTests(unittest.TestCase):
    def test_signature_alignment_inherits_body_typography_and_stays_scoped(self) -> None:
        source = (
            "前文\n::: align right\n**签字**：张三\\\n2026年12月7日\n\n"
            "[经办单位](https://example.com)\n:::\n后文"
        )
        preset = load_preset("official-doc-cn-system-fonts-12pt")
        output = WordDocument(io.BytesIO(build_docx(parse_markdown(source), preset)))
        before, signature, unit, after = output.paragraphs
        self.assertEqual([p.text for p in output.paragraphs], ["前文", "签字：张三\n2026年12月7日", "经办单位", "后文"])
        self.assertTrue(signature.runs[0].bold)
        self.assertEqual(len(signature._p.xpath(".//w:br")), 1)
        self.assertEqual(unit.hyperlinks[0].address, "https://example.com")
        self.assertEqual(before._p.pPr.xml, after._p.pPr.xml)
        self.assertEqual(before.paragraph_format.first_line_indent.twips, 480)
        for paragraph in (signature, unit):
            self.assertEqual(paragraph.alignment, WD_ALIGN_PARAGRAPH.RIGHT)
            fmt = paragraph.paragraph_format
            self.assertEqual(fmt.first_line_indent.twips, 0)
            self.assertEqual((fmt.line_spacing.pt, fmt.space_before.pt, fmt.space_after.pt), (20, 0, 0))
        run = signature.runs[0]
        self.assertEqual(run._r.rPr.rFonts.get(qn("w:eastAsia")), "仿宋")
        self.assertEqual(run.font.size.pt, 12)

    def test_alignment_values_with_custom_body_hanging_indent(self) -> None:
        preset = load_preset("default")
        preset.styles["body"] = replace(preset.styles["body"], hanging=240, left_indent=480)
        modes = {
            "left": (WD_ALIGN_PARAGRAPH.LEFT, -240),
            "center": (WD_ALIGN_PARAGRAPH.CENTER, 0),
            "right": (WD_ALIGN_PARAGRAPH.RIGHT, 0),
            "justify": (WD_ALIGN_PARAGRAPH.JUSTIFY, -240),
        }
        source = "\n".join(f"::: align {mode}\ntext  \nnext\n:::" for mode in modes)
        output = WordDocument(io.BytesIO(build_docx(parse_markdown(source), preset)))
        self.assertEqual(len(output.paragraphs), len(modes))
        for paragraph, (alignment, indent) in zip(output.paragraphs, modes.values()):
            self.assertEqual(paragraph.text, "text\nnext")
            self.assertEqual(paragraph.alignment, alignment)
            self.assertEqual(paragraph.paragraph_format.left_indent.twips, 480)
            self.assertEqual(paragraph.paragraph_format.first_line_indent.twips, indent)

    def test_hard_breaks_export_as_word_breaks_not_new_paragraphs(self) -> None:
        source = "**联系人**  \n[联系邮箱](mailto:contact@example.com)\\\n地址\n续写\n\n新段落\n\n<!-- blankline -->\n\n（1）职责  \n（2）职责"
        for preset_name, _ in list_presets():
            with self.subTest(preset=preset_name):
                exported = WordDocument(io.BytesIO(build_docx(
                    parse_markdown(source), load_preset(preset_name)
                )))
                self.assertEqual(len(exported.paragraphs), 4)
                self.assertEqual(len(exported.paragraphs[0]._p.xpath(".//w:br")), 2)
                self.assertEqual(len(exported.settings.element.xpath(".//w:doNotExpandShiftReturn")), 1)
                self.assertTrue(exported.paragraphs[0].runs[0].bold)
                self.assertEqual(len(exported.paragraphs[0]._p.xpath(".//w:hyperlink")), 1)
                self.assertEqual(exported.paragraphs[1].text, "新段落")
                self.assertEqual(exported.paragraphs[2].text, "")
                self.assertEqual(exported.paragraphs[3].text, "（1）职责\n（2）职责")
                self.assertEqual(len(exported.paragraphs[3]._p.xpath(".//w:numPr")), 0)

    def test_per_line_paragraphs_use_preset_indents_and_preserve_explicit_breaks(self) -> None:
        source = (
            "---\r\nparagraph_per_line: true\r\n---\r\n"
            "第一段\r\n第二段\\\r\n段内续行  \r\n再次续行\r\n\r\n第三段\r\n"
            "::: align right\r\n单位名称\r\n日期\r\n:::\r\n末段"
        )
        for preset_name, _ in list_presets():
            with self.subTest(preset=preset_name):
                preset = load_preset(preset_name)
                doc = WordDocument(io.BytesIO(build_docx(parse_markdown(source), preset)))
                self.assertEqual([p.text for p in doc.paragraphs],
                                 ["第一段", "第二段\n段内续行\n再次续行", "第三段", "单位名称", "日期", "末段"])
                self.assertEqual(len(doc.paragraphs[1]._p.xpath(".//w:br")), 2)
                for i in (0, 1, 2, 5):
                    indent = doc.paragraphs[i].paragraph_format.first_line_indent
                    self.assertEqual(indent.twips if indent else 0, preset.styles["body"].first_line_indent)
                for i in (3, 4):
                    self.assertEqual(doc.paragraphs[i]._p.xpath("w:pPr/w:jc/@w:val"), ["right"])

        for settings in ("", "---\nparagraph_per_line: false\n---\n"):
            with self.subTest(settings=settings):
                blocks = parse_markdown(settings + "第一行\n第二行").blocks
                self.assertEqual(len(blocks), 1)
                self.assertEqual(blocks[0].spans[0].text, "第一行第二行")

    def test_blankline_marker_emits_empty_body_lines(self) -> None:
        document = parse_markdown(
            "第一段。\n\n<!-- blankline: 2 -->\n\n第二段。"
        )
        payload = build_docx(
            document,
            load_preset("official-doc-cn-system-fonts-12pt"),
        )
        word_document = WordDocument(io.BytesIO(payload))

        self.assertEqual(
            [paragraph.text for paragraph in word_document.paragraphs],
            ["第一段。", "", "", "第二段。"],
        )
        for paragraph in word_document.paragraphs[1:3]:
            self.assertEqual(paragraph.paragraph_format.line_spacing.pt, 20)
            self.assertEqual(paragraph.paragraph_format.first_line_indent.twips, 0)

    def test_official_doc_preset_contains_expected_markers(self) -> None:
        document = parse_markdown(SAMPLE_MARKDOWN)
        payload = build_docx(document, load_preset("official-doc-cn"))

        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            names = set(archive.namelist())
            xml = archive.read("word/document.xml").decode("utf-8")

        self.assertIn("word/document.xml", names)
        self.assertIn("docProps/core.xml", names)
        self.assertIn("仿宋_GB2312", xml)
        self.assertIn("方正小标宋简体", xml)
        self.assertIn('w:sz w:val="44"', xml)
        self.assertIn('w:sz w:val="32"', xml)
        self.assertIn('w:firstLine="640"', xml)
        self.assertIn('w:line="560"', xml)
        self.assertIn('w:lineRule="exact"', xml)
        self.assertNotIn("一、一、工作目标", xml)

    def test_system_fonts_preset_contains_expected_markers(self) -> None:
        document = parse_markdown(SAMPLE_MARKDOWN_WITH_SUBHEADING)
        payload = build_docx(document, load_preset("official-doc-cn-system-fonts"))

        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")

        self.assertIn("黑体", xml)
        self.assertIn("楷体", xml)
        self.assertIn("仿宋", xml)
        self.assertNotIn("方正小标宋简体", xml)
        self.assertNotIn("楷体_GB2312", xml)
        self.assertNotIn("仿宋_GB2312", xml)

    def test_official_doc_presets_preserve_mixed_heading_numbers(self) -> None:
        document = parse_markdown(SAMPLE_MARKDOWN_WITH_MIXED_HEADING_NUMBERS)
        payload = build_docx(document, load_preset("official-doc-cn-system-fonts"))

        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")
        visible_text = re.sub(r"<[^>]+>", "", xml)

        self.assertIn("一、工作目标", visible_text)
        self.assertIn("（一）总体要求", visible_text)
        self.assertIn("1. 任务分工", visible_text)
        self.assertIn("结语", visible_text)
        self.assertNotIn("二、结语", visible_text)

    def test_custom_preset_can_opt_in_to_automatic_heading_numbering(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            preset_file = Path(temp_dir) / "numbered.json"
            preset_file.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "extends": "official-doc-cn-system-fonts",
                        "heading_numbering": {
                            "2": "cn-section",
                            "3": "cn-paren",
                            "4": "arabic-dot",
                        },
                    }
                ),
                encoding="utf-8",
            )
            document = parse_markdown(SAMPLE_MARKDOWN_WITH_UNNUMBERED_HEADINGS)
            payload = build_docx(document, load_preset("default", preset_file))

        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")
        visible_text = re.sub(r"<[^>]+>", "", xml)

        self.assertIn("一、工作目标", visible_text)
        self.assertIn("（一）总体要求", visible_text)
        self.assertIn("1. 任务分工", visible_text)

    def test_12pt_preset_uses_compact_hierarchy_and_spacing(self) -> None:
        document = parse_markdown(SAMPLE_MARKDOWN_WITH_UNNUMBERED_HEADINGS)
        payload = build_docx(document, load_preset("official-doc-cn-12pt"))

        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")

        self.assertIn('w:sz w:val="36"', xml)
        self.assertIn('w:sz w:val="24"', xml)
        self.assertIn('w:firstLine="480"', xml)
        self.assertIn('w:line="400"', xml)
        self.assertIn('w:lineRule="exact"', xml)
        self.assertNotIn('w:sz w:val="32"', xml)

    def test_official_doc_layout_uses_title_gap_heading_indents_and_justified_body(
        self,
    ) -> None:
        document = parse_markdown(SAMPLE_MARKDOWN_WITH_SUBHEADING)
        payload = build_docx(
            document, load_preset("official-doc-cn-system-fonts-12pt")
        )
        word_document = WordDocument(io.BytesIO(payload))

        title = word_document.paragraphs[0]
        heading1 = next(
            p for p in word_document.paragraphs if p.text == "一、工作目标"
        )
        heading2 = next(
            p for p in word_document.paragraphs if p.text == "（一）总体要求"
        )
        body = next(
            p for p in word_document.paragraphs if p.text == "请各单位按要求执行。"
        )

        self.assertEqual(title.paragraph_format.space_after.twips, 400)
        self.assertEqual(heading1.paragraph_format.first_line_indent.twips, 480)
        self.assertEqual(heading2.paragraph_format.first_line_indent.twips, 480)
        self.assertEqual(body.alignment, WD_ALIGN_PARAGRAPH.JUSTIFY)
        overflow = body._p.pPr.find(qn("w:overflowPunct"))
        self.assertIsNotNone(overflow)
        self.assertEqual(overflow.get(qn("w:val")), "0")

    def test_third_level_heading_indent_matches_official_preset_font_size(self) -> None:
        expected_indents = {
            "official-doc-cn": 640,
            "official-doc-cn-system-fonts": 640,
            "official-doc-cn-12pt": 480,
            "official-doc-cn-system-fonts-12pt": 480,
            "default": 0,
        }
        for name, expected_indent in expected_indents.items():
            for text in ("1. 上市前融资", "上市前融资"):
                with self.subTest(preset=name, heading=text):
                    payload = build_docx(
                        parse_markdown(f"# 示例\n\n#### {text}\n"),
                        load_preset(name),
                    )
                    document = WordDocument(io.BytesIO(payload))
                    title, heading = document.paragraphs
                    self.assertEqual(heading.text, text)
                    self.assertEqual(heading.paragraph_format.left_indent.twips, 0)
                    self.assertEqual(
                        heading.paragraph_format.first_line_indent.twips,
                        expected_indent,
                    )
                    self.assertEqual(title.paragraph_format.first_line_indent.twips, 0)

    def test_frontmatter_date_is_centered_below_title_using_body_font(self) -> None:
        document = parse_markdown(
            "---\ndate: 2026年8月20日\n---\n\n# 公司制度\n\n正文内容。"
        )
        payload = build_docx(
            document, load_preset("official-doc-cn-system-fonts-12pt")
        )
        word_document = WordDocument(io.BytesIO(payload))

        title, date, body = word_document.paragraphs
        self.assertEqual(title.text, "公司制度")
        self.assertEqual(date.text, "2026年8月20日")
        self.assertEqual(body.text, "正文内容。")
        self.assertEqual(title.paragraph_format.space_after.twips, 0)
        self.assertEqual(date.alignment, WD_ALIGN_PARAGRAPH.CENTER)
        self.assertEqual(date.paragraph_format.first_line_indent.twips, 0)
        self.assertEqual(date.paragraph_format.space_after.twips, 400)
        self.assertEqual(date.runs[0].font.size.pt, 12)
        self.assertEqual(
            date.runs[0]._r.rPr.rFonts.get(qn("w:eastAsia")),
            "仿宋",
        )

    def test_markdown_table_has_bold_header_and_content_aware_autofit_widths(
        self,
    ) -> None:
        document = parse_markdown(SAMPLE_MARKDOWN_WITH_TABLE)
        payload = build_docx(
            document, load_preset("official-doc-cn-system-fonts-12pt")
        )
        word_document = WordDocument(io.BytesIO(payload))

        self.assertEqual(len(word_document.tables), 1)
        table = word_document.tables[0]
        self.assertTrue(table.autofit)
        self.assertEqual(table.rows[3].cells[1].text, "A | B")
        self.assertTrue(
            all(
                run.bold is True
                for cell in table.rows[0].cells
                for run in cell.paragraphs[0].runs
                if run.text
            )
        )
        self.assertTrue(
            all(
                run.bold is not True
                for cell in table.rows[1].cells
                for run in cell.paragraphs[0].runs
                if run.text
            )
        )
        self.assertLess(table.columns[0].width, table.columns[1].width)

        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")
        self.assertIn('<w:tblLayout w:type="autofit"', xml)
        self.assertIn('<w:tblHeader w:val="true"', xml)

    def test_table_header_stays_with_first_body_row_without_binding_later_rows(
        self,
    ) -> None:
        for preset_name, _ in list_presets():
            for body_row_count in (1, 40):
                with self.subTest(preset=preset_name, body_rows=body_row_count):
                    markdown = (
                        "| 项目 | | [说明](https://example.com) |\n"
                        "| --- | --- | --- |\n"
                    )
                    markdown += "\n".join(
                        f"| 项目 {index} | {index} | 内容 |"
                        for index in range(body_row_count)
                    )
                    payload = build_docx(
                        parse_markdown(markdown), load_preset(preset_name)
                    )
                    table = WordDocument(io.BytesIO(payload)).tables[0]
                    self.assertEqual(len(table.rows), body_row_count + 1)
                    self.assertEqual(len(table.columns), 3)

                    for row_index, row in enumerate(table.rows):
                        self.assertEqual(len(row._tr.xpath("./w:trPr/w:cantSplit")), 1)
                        self.assertEqual(
                            len(row._tr.xpath("./w:trPr/w:tblHeader")),
                            1 if row_index == 0 else 0,
                        )
                        for cell in row.cells:
                            for paragraph in cell.paragraphs:
                                keep_next = paragraph.paragraph_format.keep_with_next
                                if row_index == 0:
                                    self.assertIs(keep_next, True)
                                else:
                                    self.assertIsNone(keep_next)

    def test_header_only_table_does_not_bind_following_content(self) -> None:
        for preset_name, _ in list_presets():
            with self.subTest(preset=preset_name):
                payload = build_docx(
                    parse_markdown("| 项目 | 金额 |\n| --- | --- |\n\n表后正文。"),
                    load_preset(preset_name),
                )
                word_document = WordDocument(io.BytesIO(payload))
                table = word_document.tables[0]
                self.assertEqual(len(table.rows), 1)
                self.assertEqual(word_document.paragraphs[0].text, "表后正文。")
                for cell in table.rows[0].cells:
                    for paragraph in cell.paragraphs:
                        self.assertIsNone(paragraph.paragraph_format.keep_with_next)

    def test_adjacent_markdown_tables_are_separated_by_one_body_line(self) -> None:
        document = parse_markdown(SAMPLE_MARKDOWN_WITH_ADJACENT_TABLES)
        payload = build_docx(
            document, load_preset("official-doc-cn-system-fonts-12pt")
        )
        word_document = WordDocument(io.BytesIO(payload))

        self.assertEqual(len(word_document.tables), 2)
        self.assertEqual(len(word_document.paragraphs), 1)
        separator = word_document.paragraphs[0]
        self.assertEqual(separator.text, "")
        self.assertEqual(separator.paragraph_format.line_spacing.twips, 400)
        self.assertEqual(
            [child.tag for child in word_document._element.body],
            [qn("w:tbl"), qn("w:p"), qn("w:tbl"), qn("w:sectPr")],
        )

    def test_markdown_hyperlinks_are_native_external_word_links(self) -> None:
        payload = build_docx(
            parse_markdown(SAMPLE_MARKDOWN_WITH_HYPERLINKS),
            load_preset("official-doc-cn-system-fonts-12pt"),
        )

        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            document_xml = archive.read("word/document.xml").decode("utf-8")
            relationships_xml = archive.read(
                "word/_rels/document.xml.rels"
            ).decode("utf-8")

        self.assertEqual(document_xml.count("<w:hyperlink"), 3)
        self.assertEqual(document_xml.count(ICH_LINK_TEXT), 3)
        self.assertNotIn(f"[{ICH_LINK_TEXT}]({ICH_LINK_TARGET})", document_xml)
        self.assertIn('w:color w:val="0563C1"', document_xml)
        self.assertIn('w:u w:val="single"', document_xml)
        self.assertIn(
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"',
            relationships_xml,
        )
        self.assertIn(f'Target="{ICH_LINK_TARGET}"', relationships_xml)
        self.assertIn('TargetMode="External"', relationships_xml)

    def test_cli_writes_docx_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            input_path = temp_path / "notice.md"
            output_path = temp_path / "notice.docx"
            input_path.write_text(SAMPLE_MARKDOWN, encoding="utf-8")

            exit_code = main(
                [
                    str(input_path),
                    "-o",
                    str(output_path),
                    "--preset",
                    "official-doc-cn",
                ]
            )

            self.assertEqual(exit_code, 0)
            self.assertTrue(output_path.exists())
            self.assertGreater(output_path.stat().st_size, 0)

    def test_cli_does_not_write_an_omitted_figure_id_back_to_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            input_path = temp_path / "figures.md"
            output_path = temp_path / "figures.docx"
            image_path = temp_path / "figure.png"
            image_path.write_bytes(base64.b64decode(PNG_1X1_BASE64))
            source = """```fig
src: figure.png
title: 实验室团队合影
```
"""
            input_path.write_text(source, encoding="utf-8")

            exit_code = main([str(input_path), "-o", str(output_path)])

            self.assertEqual(exit_code, 0)
            self.assertTrue(output_path.exists())
            self.assertEqual(input_path.read_text(encoding="utf-8"), source)

    def test_image_is_embedded_and_uses_single_spacing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            image_path = temp_path / "seal.png"
            image_path.write_bytes(base64.b64decode(PNG_1X1_BASE64))
            markdown = "# 标题\n\n![公章](seal.png)\n"

            document = parse_markdown(markdown, base_path=temp_path)
            payload = build_docx(document, load_preset("official-doc-cn-system-fonts"))

            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                xml = archive.read("word/document.xml").decode("utf-8")
                rels = archive.read("word/_rels/document.xml.rels").decode("utf-8")
                media = set(archive.namelist())

            self.assertIn("<w:drawing>", xml)
            self.assertIn('w:line="240"', xml)
            self.assertIn('w:lineRule="auto"', xml)
            self.assertIn('relationships/image', rels)
            self.assertIn("media/image1.png", rels)
            self.assertIn("word/media/image1.png", media)

    def test_images_fit_page_width_and_height_without_changing_aspect_ratio(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            for width, height in ((150, 1600), (1600, 150), (800, 3000), (72, 36)):
                image_path = temp_path / f"{width}-{height}.png"
                image_path.write_bytes(_png_image_bytes(width, height))
                for preset_name, _ in list_presets():
                    for structured in (False, True, "legend"):
                        with self.subTest(size=(width, height), preset=preset_name, fig=structured):
                            preset = load_preset(preset_name)
                            markdown = (
                                f"```fig\nsrc: {image_path.name}\ntitle: Caption\n"
                                + ("legend: Legend\n" if structured == "legend" else "")
                                + "```"
                                if structured else f"![Image]({image_path.name})"
                            )
                            word_document = WordDocument(io.BytesIO(build_docx(
                                parse_markdown(markdown, base_path=temp_path), preset
                            )))
                            shape = word_document.inline_shapes[0]
                            page = preset.page
                            self.assertLessEqual(shape.width, Twips(page.width - page.margin_left - page.margin_right))
                            self.assertLess(shape.height, Twips(page.height - page.margin_top - page.margin_bottom))
                            # Integer EMU dimensions can round by less than one unit.
                            self.assertLessEqual(abs(shape.width * height - shape.height * width), width + height)
                            self.assertLessEqual(shape.width, Inches(width / 72))
                            self.assertLessEqual(shape.height, Inches(height / 72))
                            if (width, height) == (72, 36):
                                self.assertEqual(shape.width, Inches(1))
                                self.assertEqual(shape.height, Inches(0.5))

                # Reuse the same tall/wide asset with a smaller custom page.
                preset = load_preset("default")
                preset.page = replace(preset.page, height=7200, margin_top=1800, margin_bottom=1800, gutter=720)
                preset.styles["body"] = replace(preset.styles["body"], spacing_before=120, spacing_after=240)
                paragraph = WordDocument(io.BytesIO(build_docx(
                    parse_markdown(f"![Image]({image_path.name})", base_path=temp_path), preset
                )))
                shape = paragraph.inline_shapes[0]
                self.assertLessEqual(shape.width, Twips(preset.page.width - preset.page.margin_left - preset.page.margin_right - 720))
                self.assertLess(shape.height, Twips(3600 - 120 - 240))

    def test_wide_inline_images_account_for_paragraph_indents_and_gutter(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            image_path = temp_path / "image.png"
            image_path.write_bytes(_png_image_bytes(2000, 100))
            for preset_name, _ in list_presets():
                preset = load_preset(preset_name)
                # The source image is wider than the page, including without indents.
                preset.page = replace(preset.page, width=5000, margin_left=1800, margin_right=1800, gutter=240)
                for markdown in ("Text ![Image](image.png)", "- ![Image](image.png)"):
                    with self.subTest(preset=preset_name, markdown=markdown):
                        word_document = WordDocument(io.BytesIO(build_docx(
                            parse_markdown(markdown, base_path=temp_path), preset
                        )))
                        formatting = word_document.paragraphs[0].paragraph_format
                        available = Twips(1160) - max(0, formatting.left_indent or 0) - max(0, formatting.first_line_indent or 0)
                        self.assertLessEqual(word_document.inline_shapes[0].width, available)

    def test_image_rejects_page_layout_with_no_usable_height(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            (temp_path / "image.png").write_bytes(base64.b64decode(PNG_1X1_BASE64))
            preset = load_preset("default")
            preset.page = replace(preset.page, height=preset.page.margin_top + preset.page.margin_bottom + 100)
            with self.assertRaisesRegex(ValueError, "no space for an image"):
                build_docx(parse_markdown("![Image](image.png)", base_path=temp_path), preset)

    def test_standalone_images_are_centered_without_body_indents(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            (temp_path / "image.png").write_bytes(base64.b64decode(PNG_1X1_BASE64))
            for preset_name, _ in list_presets():
                for images in (
                    "![image](image.png)",
                    "  ![image](image.png)  ",
                    "![image](image.png)  ![second](image.png)",
                ):
                    with self.subTest(preset=preset_name, images=images):
                        preset = load_preset(preset_name)
                        document = parse_markdown(
                            f"Before.\n\n{images}\n\nAfter.", base_path=temp_path
                        )
                        word_document = WordDocument(io.BytesIO(build_docx(document, preset)))
                        before, image, after = word_document.paragraphs
                        self.assertEqual(image.alignment, WD_ALIGN_PARAGRAPH.CENTER)
                        self.assertEqual(image.paragraph_format.first_line_indent.twips, 0)
                        self.assertEqual(image.paragraph_format.left_indent.twips, 0)
                        self.assertEqual(image.paragraph_format.line_spacing, 1.0)
                        self.assertEqual(len(image._p.xpath(".//w:drawing")), images.count("!["))
                        for paragraph in (before, after):
                            self.assertEqual(
                                paragraph.paragraph_format.first_line_indent.twips,
                                preset.styles["body"].first_line_indent,
                            )

    def test_standalone_image_clears_custom_hanging_and_left_indents(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            (temp_path / "image.png").write_bytes(base64.b64decode(PNG_1X1_BASE64))
            preset = load_preset("default")
            preset.styles["body"] = replace(
                preset.styles["body"], left_indent=720, hanging=240
            )
            payload = build_docx(
                parse_markdown("![image](image.png)", base_path=temp_path), preset
            )
            paragraph = WordDocument(io.BytesIO(payload)).paragraphs[0]
            self.assertEqual(paragraph.alignment, WD_ALIGN_PARAGRAPH.CENTER)
            self.assertEqual(paragraph.paragraph_format.first_line_indent.twips, 0)
            self.assertEqual(paragraph.paragraph_format.left_indent.twips, 0)

    def test_inline_list_and_heading_images_preserve_paragraph_layout(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            (temp_path / "image.png").write_bytes(base64.b64decode(PNG_1X1_BASE64))
            image = "![image](image.png)"
            for preset_name, _ in list_presets():
                for markdown in (
                    f"Before {image} after.",
                    f"{image} [Source](https://example.com)",
                    f"- {image}",
                    f"1. {image}",
                    f"## {image}",
                ):
                    with self.subTest(preset=preset_name, markdown=markdown):
                        preset = load_preset(preset_name)
                        actual = WordDocument(io.BytesIO(build_docx(
                            parse_markdown(markdown, base_path=temp_path), preset
                        ))).paragraphs[0]
                        expected = WordDocument(io.BytesIO(build_docx(
                            parse_markdown(markdown.replace(image, "Image")), preset
                        ))).paragraphs[0]
                        self.assertEqual(actual.alignment, expected.alignment)
                        self.assertEqual(
                            actual.paragraph_format.first_line_indent,
                            expected.paragraph_format.first_line_indent,
                        )
                        self.assertEqual(
                            actual.paragraph_format.left_indent,
                            expected.paragraph_format.left_indent,
                        )
                        self.assertEqual(len(actual._p.xpath(".//w:drawing")), 1)
                        self.assertEqual(actual.paragraph_format.line_spacing, 1.0)

    def test_structured_figures_render_numbered_captions_legends_and_links(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            image_path = temp_path / "figure.png"
            image_path.write_bytes(base64.b64decode(PNG_1X1_BASE64))
            markdown = """参见{{ref_fig|platform}}。

```fig
src: figure.png
title: 实验室团队合影
```

```fig
id: platform
src: figure.png
title: 神农天然药物知识平台首页
legend: 展示平台的主要检索入口和知识关联导航。
```
"""
            document = parse_markdown(markdown, base_path=temp_path)
            payload = build_docx(
                document,
                load_preset("official-doc-cn-system-fonts-12pt"),
            )
            word_document = WordDocument(io.BytesIO(payload))

            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                xml = archive.read("word/document.xml").decode("utf-8")
                media = {
                    name for name in archive.namelist() if name.startswith("word/media/")
                }

        visible_text = re.sub(r"<[^>]+>", "", xml)
        self.assertIn("参见图 2。", visible_text)
        self.assertIn("图 1：实验室团队合影", visible_text)
        self.assertIn("图 2：神农天然药物知识平台首页", visible_text)
        self.assertIn("展示平台的主要检索入口和知识关联导航。", visible_text)
        self.assertIn('w:anchor="mdstyledocx_fig_2"', xml)
        self.assertIn('w:name="mdstyledocx_fig_1"', xml)
        self.assertIn('w:name="mdstyledocx_fig_2"', xml)
        self.assertEqual(xml.count("<w:keepNext/>"), 2)
        self.assertEqual(xml.count("<w:drawing>"), 2)
        self.assertEqual(len(media), 1)

        caption = next(
            paragraph
            for paragraph in word_document.paragraphs
            if paragraph.text == "图 2：神农天然药物知识平台首页"
        )
        legend = next(
            paragraph
            for paragraph in word_document.paragraphs
            if paragraph.text == "展示平台的主要检索入口和知识关联导航。"
        )
        self.assertEqual(caption.alignment, WD_ALIGN_PARAGRAPH.CENTER)
        self.assertEqual(caption.paragraph_format.first_line_indent.twips, 0)
        self.assertEqual(legend.paragraph_format.first_line_indent.twips, 0)
        self.assertTrue(caption.paragraph_format.keep_together)
        self.assertFalse(caption.paragraph_format.keep_with_next)
        self.assertFalse(legend.paragraph_format.keep_together)
        self.assertFalse(legend.paragraph_format.keep_with_next)

    def test_figure_legend_does_not_shrink_image_or_bind_caption_to_legend(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            (temp_path / "tall.png").write_bytes(_png_image_bytes(150, 1600))
            for preset_name, _ in list_presets():
                with self.subTest(preset=preset_name):
                    sizes = []
                    for legend in ("", "Short legend", "Long legend text. " * 300):
                        source = "```fig\nsrc: tall.png\ntitle: Caption\n"
                        if legend:
                            source += f"legend: {legend}\n"
                        source += "```"
                        exported = WordDocument(io.BytesIO(build_docx(
                            parse_markdown(source, base_path=temp_path),
                            load_preset(preset_name),
                        )))
                        shape = exported.inline_shapes[0]
                        sizes.append((shape.width, shape.height))
                        image, caption = exported.paragraphs[:2]
                        self.assertTrue(image.paragraph_format.keep_with_next)
                        self.assertTrue(caption.paragraph_format.keep_together)
                        self.assertFalse(caption.paragraph_format.keep_with_next)
                        if legend:
                            paragraph = exported.paragraphs[2]
                            self.assertFalse(paragraph.paragraph_format.keep_together)
                            self.assertFalse(paragraph.paragraph_format.keep_with_next)
                    self.assertEqual(sizes[0], sizes[1])
                    self.assertEqual(sizes[0], sizes[2])

    def test_yaml_frontmatter_adds_header_footer_fields_and_watermark(self) -> None:
        document = parse_markdown(SAMPLE_MARKDOWN_WITH_PAGE_CONTENT)
        payload = build_docx(document, load_preset("official-doc-cn"))

        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            names = set(archive.namelist())
            header_xml = archive.read("word/header1.xml").decode("utf-8")
            footer_xml = archive.read("word/footer1.xml").decode("utf-8")
            settings_xml = archive.read("word/settings.xml").decode("utf-8")

        self.assertIn("word/header1.xml", names)
        self.assertIn("word/footer1.xml", names)
        self.assertIn("某某单位", header_xml)
        self.assertIn("关于开展示例工作的通知", header_xml)
        self.assertIn("内部材料", header_xml)
        self.assertIn('<v:shapetype id="_x0000_t136"', header_xml)
        self.assertIn("<v:shape", header_xml)
        self.assertIn('type="#_x0000_t136"', header_xml)
        self.assertIn('string="内部资料"', header_xml)
        self.assertIn('fillcolor="#D9D9D9"', header_xml)
        self.assertIn("rotation:315", header_xml)
        self.assertIn("<w10:wrap", header_xml)
        self.assertIn("<w:instrText", footer_xml)
        self.assertIn(" PAGE ", footer_xml)
        self.assertIn(" NUMPAGES ", footer_xml)
        self.assertEqual(footer_xml.count('w:fldCharType="begin"'), 2)
        self.assertEqual(footer_xml.count('w:fldCharType="separate"'), 2)
        self.assertEqual(footer_xml.count('w:fldCharType="end"'), 2)
        self.assertIn("2026-08-19", footer_xml)
        self.assertIn("校对稿", footer_xml)
        self.assertNotIn("<w:updateFields", settings_xml)

    def test_two_zone_header_uses_right_tab_and_bottom_border(self) -> None:
        document = parse_markdown(SAMPLE_MARKDOWN_WITH_TWO_ZONE_HEADER)
        payload = build_docx(
            document, load_preset("official-doc-cn-system-fonts-12pt")
        )

        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            header_xml = archive.read("word/header1.xml").decode("utf-8")
            footer_xml = archive.read("word/footer1.xml").decode("utf-8")

        self.assertIn("杭州红帆智药科技有限公司", header_xml)
        self.assertIn("内部资料，请勿外传", header_xml)
        self.assertEqual(header_xml.count("<w:tab/>"), 1)
        self.assertIn('w:val="right"', header_xml)
        self.assertNotIn('w:val="center"', header_xml)
        self.assertNotIn('w:val="clear"', header_xml)
        self.assertIn('w:sz w:val="21"', header_xml)
        self.assertIn('w:sz w:val="21"', footer_xml)
        self.assertIn('w:cs="Times New Roman"', header_xml)
        self.assertIn('w:cs="Times New Roman"', footer_xml)
        self.assertIn('w:szCs w:val="21"', header_xml)
        self.assertIn('w:szCs w:val="21"', footer_xml)
        self.assertRegex(
            footer_xml,
            r'<w:pPr>.*?<w:rPr><w:rFonts[^>]*w:ascii="Times New Roman"'
            r'[^>]*w:hAnsi="Times New Roman"[^>]*w:eastAsia="仿宋"'
            r'[^>]*w:cs="Times New Roman"',
        )
        self.assertRegex(
            header_xml,
            r'<w:bottom w:val="single" w:sz="4" w:space="1" w:color="000000"',
        )
        self.assertEqual(footer_xml.count("<w:tab/>"), 0)
        self.assertIn('<w:jc w:val="center"', footer_xml)
        self.assertIn(" PAGE ", footer_xml)
        self.assertEqual(footer_xml.count('w:fldCharType="begin"'), 1)
        self.assertEqual(footer_xml.count('w:fldCharType="separate"'), 1)
        self.assertEqual(footer_xml.count('w:fldCharType="end"'), 1)

        word_document = WordDocument(io.BytesIO(payload))
        header_style = word_document.styles["Header"]
        footer_style = word_document.styles["Footer"]
        header_character_style = word_document.styles["Header Char"]
        footer_character_style = word_document.styles["Footer Char"]
        self.assertEqual(header_style.font.name, "Times New Roman")
        self.assertEqual(footer_style.font.name, "Times New Roman")
        self.assertEqual(header_character_style.font.name, "Times New Roman")
        self.assertEqual(footer_character_style.font.name, "Times New Roman")
        self.assertEqual(header_style.font.size.pt, 10.5)
        self.assertEqual(footer_style.font.size.pt, 10.5)
        self.assertIsNone(header_style.element.pPr.find(qn("w:tabs")))
        self.assertIsNone(footer_style.element.pPr.find(qn("w:tabs")))
        self.assertEqual(
            header_style.element.rPr.rFonts.get(qn("w:eastAsia")),
            "仿宋",
        )
        self.assertEqual(
            footer_style.element.rPr.rFonts.get(qn("w:eastAsia")),
            "仿宋",
        )
        self.assertEqual(
            footer_character_style.element.rPr.rFonts.get(qn("w:ascii")),
            "Times New Roman",
        )

    def test_official_page_fonts_preserve_footer_zones_and_dynamic_fields(self) -> None:
        document = parse_markdown("""---
header:
  left: 调研报告 Report 2026
  right: 内部资料
footer:
  left: 调研人：杨子杰
  center: 第 {page} 页 / 共 {pages} 页
  right: 报告 Report 2026
---
# 调研报告

正文内容。
""")
        for name, expected_font in (
            ("official-doc-cn", "仿宋_GB2312"),
            ("official-doc-cn-12pt", "仿宋_GB2312"),
            ("official-doc-cn-system-fonts", "仿宋"),
            ("official-doc-cn-system-fonts-12pt", "仿宋"),
        ):
            with self.subTest(preset=name):
                preset = load_preset(name)
                exported = WordDocument(io.BytesIO(build_docx(document, preset)))
                section = exported.sections[0]
                header = section.header.paragraphs[0]
                footer = section.footer.paragraphs[0]
                self.assertEqual(header.text, "调研报告 Report 2026\t内部资料")
                self.assertEqual(footer.text, "调研人：杨子杰\t第 1 页 / 共 1 页\t报告 Report 2026")
                self.assertEqual(len(footer._p.xpath("./w:r/w:tab")), 2)
                self.assertEqual(footer.alignment, WD_ALIGN_PARAGRAPH.LEFT)
                width = preset.page.width - preset.page.margin_left - preset.page.margin_right
                tabs = footer._p.xpath("./w:pPr/w:tabs/w:tab")
                self.assertEqual([tab.get(qn("w:val")) for tab in tabs], ["center", "right"])
                # Tab positions use whole twips; the content width can be odd.
                self.assertAlmostEqual(int(tabs[0].get(qn("w:pos"))), width / 2, delta=1)
                self.assertEqual(int(tabs[1].get(qn("w:pos"))), width)
                self.assertEqual(
                    [node.text.strip() for node in footer._p.xpath(".//w:instrText")],
                    ["PAGE", "NUMPAGES"],
                )
                self.assertEqual(
                    [node.get(qn("w:fldCharType")) for node in footer._p.xpath(".//w:fldChar")],
                    ["begin", "separate", "end"] * 2,
                )

                # Check text, field instructions/results, paragraph marks, and
                # named paragraph/character styles after serializing the DOCX.
                properties = [exported.styles[style_name].element.rPr for style_name in
                              ("Header", "Header Char", "Footer", "Footer Char")]
                for paragraph in (header, footer):
                    properties.append(paragraph._p.pPr.find(qn("w:rPr")))
                    properties.extend(run._r.rPr for run in paragraph.runs)
                for rpr in properties:
                    self.assertIsNotNone(rpr)
                    fonts = rpr.find(qn("w:rFonts"))
                    self.assertIsNotNone(fonts)
                    self.assertEqual(fonts.get(qn("w:eastAsia")), expected_font)
                    for alphabet in ("ascii", "hAnsi", "cs"):
                        self.assertEqual(fonts.get(qn(f"w:{alphabet}")), "Times New Roman")
                    for size_tag in ("sz", "szCs"):
                        self.assertEqual(rpr.find(qn(f"w:{size_tag}")).get(qn("w:val")), "21")

                title = next(p for p in exported.paragraphs if p.text == "调研报告")
                body = next(p for p in exported.paragraphs if p.text == "正文内容。")
                for paragraph, font, size in (
                    (title, "黑体" if "system-fonts" in name else "方正小标宋简体",
                     18 if name.endswith("12pt") else 22),
                    (body, expected_font, 12 if name.endswith("12pt") else 16),
                ):
                    self.assertEqual(paragraph.runs[0]._r.rPr.rFonts.get(qn("w:eastAsia")), font)
                    self.assertEqual(paragraph.runs[0].font.size.pt, size)

    def test_page_content_rejects_style_fields_in_frontmatter(self) -> None:
        document = parse_markdown(
            "---\nwatermark:\n  text: 草案\n  opacity: 0.5\n---\n正文"
        )

        with self.assertRaisesRegex(ValueError, "Unsupported 'watermark' fields"):
            build_docx(document, load_preset("official-doc-cn"))

    def test_cli_can_print_preset_rules(self) -> None:
        stream = io.StringIO()
        with redirect_stdout(stream):
            exit_code = main(["--show-preset-rules", "official-doc-cn"])

        self.assertEqual(exit_code, 0)
        self.assertIn("结构化样式表", stream.getvalue())

    def test_cli_reports_version_schema_and_resolved_preset(self) -> None:
        version_output = io.StringIO()
        with self.assertRaises(SystemExit) as exit_context, redirect_stdout(version_output):
            main(["--version"])
        self.assertEqual(exit_context.exception.code, 0)
        self.assertEqual(version_output.getvalue().strip(), f"mdstyledocx {__version__}")

        schema_output = io.StringIO()
        with redirect_stdout(schema_output):
            self.assertEqual(main(["--show-preset-schema"]), 0)
        self.assertEqual(json.loads(schema_output.getvalue())["title"], "mdstyledocx preset")

        preset_output = io.StringIO()
        with redirect_stdout(preset_output):
            self.assertEqual(
                main(["--show-preset-json", "official-doc-cn-12pt"]), 0
            )
        definition = json.loads(preset_output.getvalue())
        self.assertEqual(definition["paragraph_defaults"]["line"], 400)
        self.assertNotIn("extends", definition)
