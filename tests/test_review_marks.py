"""AIMD / CriticMarkup input and the WordprocessingML a reviewer receives."""

from __future__ import annotations

import io
import unittest
import zipfile
from xml.etree import ElementTree as ET

from docx import Document
from docx.oxml.ns import qn

from mdstyledocx.docx_writer import build_docx
from mdstyledocx.markdown import parse_markdown
from mdstyledocx.presets import list_presets, load_preset

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def export(source: str, preset: str = "default") -> bytes:
    return build_docx(parse_markdown(source), load_preset(preset))


def xml(data: bytes, path: str = "word/document.xml"):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return ET.fromstring(archive.read(path))


def read_view(node, *, accept: bool) -> str:
    """Project both Word review outcomes, including revisions inside links."""
    if node.tag == qn("w:del" if accept else "w:ins"):
        return ""
    if node.tag in (qn("w:t"), qn("w:delText")):
        return node.text or ""
    return "".join(read_view(child, accept=accept) for child in node)


class ReviewMarkTests(unittest.TestCase):
    def test_all_presets_accept_and_reject(self):
        source = "甲{++新++}乙{--旧--}{~~上午~>下午~~}{==日期==}{>>请核对<<}。"
        for preset, _ in list_presets():
            with self.subTest(preset=preset):
                data = export(source, preset)
                root = xml(data)
                self.assertEqual(read_view(root, accept=True), "甲新乙下午日期。")
                self.assertEqual(read_view(root, accept=False), "甲乙旧上午日期。")
                self.assertEqual(len(root.findall(".//w:ins", NS)), 2)
                self.assertEqual(len(root.findall(".//w:del", NS)), 2)
                self.assertFalse(root.findall(".//w:del//w:t", NS))
                self.assertEqual(
                    [t.text for t in root.findall(".//w:delText", NS)], ["旧", "上午"]
                )
                self.assertEqual(
                    root.find(".//w:highlight", NS).get(qn("w:val")), "yellow"
                )
                self.assertEqual(
                    [c.text for c in Document(io.BytesIO(data)).comments], ["请核对"]
                )

    def test_comment_range_covers_formatted_highlight_only(self):
        data = export("前{==**甲**与*乙*==}{>>核对 & 确认<<}后")
        p = xml(data).find(".//w:p", NS)
        start = p.find("w:commentRangeStart", NS)
        end = p.find("w:commentRangeEnd", NS)
        selected = list(p)[list(p).index(start) + 1 : list(p).index(end)]
        self.assertEqual("".join(read_view(r, accept=True) for r in selected), "甲与乙")
        self.assertEqual(len(p.findall(".//w:highlight", NS)), 3)
        self.assertEqual(selected[0].find(".//w:b", NS).get(qn("w:val"), "1"), "1")
        self.assertEqual(selected[-1].find(".//w:i", NS).get(qn("w:val"), "1"), "1")
        ref = p.find(".//w:commentReference", NS)
        comment = xml(data, "word/comments.xml").find("w:comment", NS)
        self.assertEqual(
            len({n.get(qn("w:id")) for n in (start, end, ref, comment)}), 1
        )
        self.assertEqual(read_view(comment, accept=True), "核对 & 确认")
        self.assertTrue(
            any(
                r.get("Type", "").endswith("/comments")
                for r in xml(data, "word/_rels/document.xml.rels")
            )
        )
        self.assertTrue(
            any(
                r.get("PartName") == "/word/comments.xml"
                for r in xml(data, "[Content_Types].xml")
            )
        )

    def test_revisions_and_comments_share_state_across_blocks(self):
        data = export(
            "# {~~旧标题~>新标题~~}{>>标题备注<<}\n\n"
            "- {++**加粗**与普通++}\n\n"
            "::: align right\n{>>段首备注<<}签字{--待定--}\n:::\n\n"
            "| 列 |\n| --- |\n| {~~甲~>乙~~}{>>表格备注<<} |"
        )
        root = xml(data)
        changes = root.findall(".//w:ins", NS) + root.findall(".//w:del", NS)
        self.assertEqual(len(changes), 6)
        self.assertEqual(len({int(c.get(qn("w:id"))) for c in changes}), 6)
        for change in changes:
            self.assertEqual(change.get(qn("w:author")), "mdstyledocx")
            self.assertTrue(change.get(qn("w:date")).endswith("Z"))
        self.assertEqual(len(root.findall(".//w:tc//w:ins", NS)), 1)
        self.assertEqual(len(root.findall(".//w:tc//w:del", NS)), 1)
        self.assertEqual(len(root.findall(".//w:commentReference", NS)), 3)
        doc = Document(io.BytesIO(data))
        self.assertEqual(
            [c.text for c in doc.comments], ["标题备注", "段首备注", "表格备注"]
        )
        self.assertEqual(doc.core_properties.title, "新标题")

    def test_code_escapes_and_unmatched_marks_are_literal(self):
        source = (
            r"\{++原样++} \{--原样--} \{~~甲~>乙~~} \{>>备注<<} \{==高亮==}"
            "\n\n`{>>code<<}`\n\n~~~text\n{==literal==}\n~~~\n\n"
            "{~~missing separator~~} and {++unclosed"
        )
        data = export(source)
        root = xml(data)
        text = read_view(root, accept=True)
        for value in (
            "{++原样++}",
            "{--原样--}",
            "{~~甲~>乙~~}",
            "{>>备注<<}",
            "{==高亮==}",
            "{>>code<<}",
            "{==literal==}",
            "{~~missing separator~~}",
            "{++unclosed",
        ):
            self.assertIn(value, text)
        self.assertNotIn("\\", text)
        for tag in ("ins", "del", "highlight", "commentReference"):
            self.assertFalse(root.findall(f".//w:{tag}", NS))
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.assertNotIn("word/comments.xml", archive.namelist())

    def test_highlight_and_revisions_preserve_links_and_citations(self):
        data = export(
            "{==[资料](https://example.org)==}{--[旧](https://example.net)--}"
            "{++{{cite|item}}++}\n\n```refs\n@misc{item, title={Paper}}\n```"
        )
        root = xml(data)
        self.assertIsNotNone(root.find(".//w:hyperlink//w:highlight", NS))
        self.assertIsNotNone(root.find(".//w:hyperlink/w:del/w:r/w:delText", NS))
        self.assertIsNotNone(root.find(".//w:hyperlink/w:ins/w:r/w:t", NS))
        self.assertTrue(read_view(root, accept=True).startswith("资料[1]"))
        self.assertTrue(read_view(root, accept=False).startswith("资料旧"))

    def test_unsupported_nesting_does_not_silently_drop_content(self):
        for source in ("{=={++nested++}==}", "{--![alt](pic.png)--}"):
            with (
                self.subTest(source=source),
                self.assertRaisesRegex(TypeError, "Review marks"),
            ):
                parse_markdown(source)

    def test_whitespace_and_comment_only_paragraphs(self):
        data = export("{>>独立备注<<}\n\nA{-- old --}{++ new ++}B")
        root = xml(data)
        self.assertEqual(read_view(root, accept=True), "A new B")
        self.assertEqual(read_view(root, accept=False), "A old B")
        self.assertEqual(root.find(".//w:delText", NS).get(qn("xml:space")), "preserve")
        self.assertEqual(len(root.findall(".//w:commentRangeStart", NS)), 1)

    def test_metadata_and_page_fields_exclude_comments_and_old_values(self):
        source = (
            '---\ntitle: "{~~Old~>New~~}{>>private<<}"\n'
            'date: "{~~Mon~>Wed~~}"\nheader:\n  left: "{title} {date}"\n---\n\nBody'
        )
        data = export(source)
        self.assertEqual(Document(io.BytesIO(data)).core_properties.title, "New")
        header = read_view(xml(data, "word/header1.xml"), accept=True)
        self.assertEqual(header.strip(), "New Wed")

    def test_later_mark_survives_an_unclosed_opener(self):
        root = xml(export("Before {==broken and {==valid==} after"))
        self.assertEqual(
            read_view(root, accept=True), "Before {==broken and valid after"
        )
        marked = root.findall(".//w:highlight/../../w:t", NS)
        self.assertEqual([n.text for n in marked], ["valid"])
