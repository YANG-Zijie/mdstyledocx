# Changelog

[English](CHANGELOG.md) | [简体中文](CHANGELOG.zh-CN.md)

## Unreleased

## 0.7.0 - 2026-12-14

- Export inline [Airalogy Markdown (AIMD) review marks](https://github.com/airalogy/airalogy/blob/main/docs/airalogy/en/syntax/review-marks.md) based on [CriticMarkup](https://github.com/CriticMarkup/CriticMarkup-toolkit) as native Word highlights, comments, tracked insertions, deletions and replacements. A comment immediately after a highlight covers the highlighted text.

## 0.6.0 - 2026-12-10

- Add the document-level `paragraph_per_line: true` option for authors who write one body paragraph per source line. Each paragraph uses the selected preset’s indentation and spacing.

## 0.5.0 - 2026-12-07

- Add `::: align` blocks for text paragraphs. Signatures and dates can align right while retaining the preset’s typography, Markdown line breaks, and inline formatting. The same directive supports left, center, and justified alignment.

## 0.4.6 - 2026-11-13

- Match footer Chinese fonts to headers across all four official-document presets: FangSong for the system-font variants and FangSong_GB2312 for the GB2312 variants, all at 10.5 pt. Keep Times New Roman for Latin text and digits, including dynamic page fields, and preserve the three-zone footer layout.

## 0.4.5 - 2026-10-13

- Support Markdown hard line breaks (two or more trailing spaces or a trailing backslash) as Word breaks within the same paragraph, including simple list continuations. Preserve soft wrapping, paragraph boundaries, and literal code. Prevent short manually broken lines from stretching to full width in justified paragraphs.

## 0.4.4 - 2026-10-05

- Proportionally shrink images against both available page height and width, accounting for margins, gutter, paragraph indents and spacing. Keep smaller images at their original size and reserve basic caption space for structured figures. Keep images with captions while allowing legends to flow across pages without shrinking images further.

## 0.4.3 - 2026-09-27

- Center standalone Markdown image paragraphs and clear inherited first-line, left, and hanging indents. Preserve automatic line height so images are not clipped.
- Preserve paragraph layout for inline images mixed with text or links, list items, headings, and structured `fig` blocks. Add regression coverage across all five presets and custom body indents.
- Update installation examples and the repository Skill to require 0.4.3 and document standalone image layout.

## 0.4.2 - 2026-09-14

- Keep table headers with the first data row so a header is not left alone at the bottom of a page, while preserving repeating headers and normal pagination for later rows. Header-only tables remain independent of following content.
- Update installation examples and the repository Skill to require 0.4.2 so exports include the pagination fix.

## 0.4.1 - 2026-09-11

- Fix the missing two-character first-line indent for third-level headings (`####`) in all four Chinese official-document presets. The indent is 32 pt for the 16 pt variants and 24 pt for the 12 pt variants.
- Cover numbered and unnumbered headings in DOCX regression tests and document the preset rule.

## 0.4.0 - 2026-09-09

- Add AIMD-compatible `cite` / BibTeX `refs` with first-citation numbering across headings, paragraphs, lists, and tables, shared reference numbers, and grouped citations.
- Link citations to native Word bibliography bookmarks and reference titles to URLs or DOIs; support preset-controlled source ordering, superscripts, and reference styles.
- Validate the literal BibTeX subset, missing citation targets, and duplicate IDs. Preserve citation examples in code, retain uncited entries after cited entries, and render the bibliography at the first `refs` block with author-controlled headings and page breaks.
- Export inline Markdown links as native external Word hyperlinks in headings, paragraphs, lists, and table cells.
- Keep consecutive Markdown tables visually separate in DOCX output by inserting one empty paragraph at the active preset's body line height.
- Update installation and Skill requirements to 0.4.0 and correct the page-content example to use the supported two-zone header.

## 0.3.0 - 2026-08-27

- Add a repository-managed pre-push preflight for workflow action references, tests, and distribution builds.
- Add AIMD-derived fenced `fig` blocks and `ref_fig` references with local image resolution, automatic numbering, captions, legends, Word bookmarks, internal links, validation, and preset-controlled labels and styles. Unreferenced figures may omit `id` without modifying the Markdown source.
- Add explicit `<!-- blankline -->` and `<!-- blankline: N -->` markers for inserting one or `1–20` blank body lines at the active preset's line height.
- Format list items in the Chinese official-document presets as natural paragraphs with a two-character first-line indent and flush-left continuation lines, while preserving hanging indentation in the default preset.
- Extend preset list settings with an optional validated `first_line_indent` value that is mutually exclusive with hanging indentation.

## 0.2.0 - 2026-08-20

- Rename the canonical Chinese presets to `official-doc-cn*`, retaining the old names only as internal compatibility aliases.
- Add 12 pt and common-system-font variants.
- Define global paragraph defaults for the 28 pt and 20 pt official-document baselines.
- Treat heading numbers as explicit Markdown content in the official-document presets, while retaining opt-in automatic numbering for custom presets.
- Add nested YAML frontmatter, two-zone headers, three-zone footers, dynamic Word page fields, and text watermarks.
- Add the versioned preset JSON Schema and resolved-preset CLI inspection.
- Add native Markdown tables with bold repeating headers and content-aware autofit widths.
- Add a post-title gap, two-character first- and second-level heading indents, justified body text, and disabled punctuation overflow to the Chinese official-document presets.
- Match Chinese official-document header and footer sizes at 10.5 pt, add a thin header rule, and align right-zone header content to the right text boundary.
- Render a YAML frontmatter `date` automatically below the level-one title, centered with the body font and size.
- Define explicit Word Header/Footer styles and emit page numbers as complete complex fields, pinning Latin and complex-script fonts so field refreshes do not fall back to Calibri.
- Limit headers to left and right zones, remove the built-in Header/Footer style tabs, and add a single tab at the current right text boundary; unsupported center headers now fail explicitly.
- Configure the linked Header Char/Footer Char styles so refreshed page fields do not inherit Calibri.
- Do not enable Word's global update-fields-on-open setting for page fields, avoiding misleading external-file warnings for documents that contain only internal page numbering.
- Add GitHub Release-triggered PyPI Trusted Publishing with release-tag version checks and separate build and publish jobs.
- Expand the installable Agent Skill and public usage documentation.

## 0.1.0 - 2026-03-31

- Initial PyPI release with Markdown-to-DOCX conversion and reusable presets.
