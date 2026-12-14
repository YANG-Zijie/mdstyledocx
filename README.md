# mdstyledocx

[![PyPI version](https://img.shields.io/pypi/v/mdstyledocx.svg)](https://pypi.org/project/mdstyledocx/)
[![Python versions](https://img.shields.io/pypi/pyversions/mdstyledocx.svg)](https://pypi.org/project/mdstyledocx/)
[![License](https://img.shields.io/pypi/l/mdstyledocx.svg)](https://pypi.org/project/mdstyledocx/)

一个按约定编写 Markdown、再一键导出标准化 Word (`.docx`) 的小工具。

当前设计重点不是“完整支持所有 Markdown 语法”，而是“稳定地把结构化 Markdown 落成统一版式的 Word 文档”。它适合做：

- 政府公文预设
- 单位通知 / 简报 / 汇报材料
- 团队内部统一模板

## 核心思路

把 Markdown 当成“内容源”，把版式规范抽成“preset”。

你只要按固定约定写 Markdown：

- `#`：文档标题
- `##`：一级标题
- `###`：二级标题
- 普通正文用空行分段，公文模板可启用回车分段
- `::: align right` 让签字、单位名称和日期靠右排列
- `-` / `*` / `+`：无序列表
- `1.`：有序列表
- `[文字](https://example.com)`：可点击的 Word 外部超链接
- `{==待核对==}` 等[审阅标记](#审阅标记)导出为 Word 高亮、修订和批注
- `| ... |`：Markdown 表格；导出为原生 Word 表格
- fenced `fig`：带自动编号、图题、图例和可选稳定 ID 的结构化图片
- `{{ref_fig|...}}`：引用结构化图片并生成可点击的图号
- `{{cite|...}}` 与 fenced `refs`：按首次引用顺序自动编号的参考资料及 Word 内部跳转
- `<!-- blankline -->` / `<!-- blankline: N -->`：空一行或指定 `1–20` 行
- `<!-- pagebreak -->`：分页

然后执行一次命令，就能得到带统一字体、字号、缩进、页边距的 `.docx`。

## 审阅标记

从 0.7.0 起，可在 Markdown 中直接标出待核对的文字、修订建议和批注。语法沿用 [Airalogy Markdown（AIMD）的审阅标记](https://github.com/airalogy/airalogy/blob/main/docs/airalogy/zh/syntax/review-marks.md)，源自 [CriticMarkup](https://github.com/CriticMarkup/CriticMarkup-toolkit)。

| 用途 | Markdown | 在 Word 中的效果 |
| --- | --- | --- |
| 高亮 | `{==待核对==}` | 原生黄色文本突出显示 |
| 添加 | `{++新增文字++}` | 插入修订，可接受或拒绝 |
| 删除 | `{--原有文字--}` | 删除修订，可接受或拒绝 |
| 替换 | `{~~原文~>新文~~}` | 相邻的删除和插入修订 |
| 批注 | `{>>请核对日期<<}` | 原生批注，备注内容不进入正文 |

例如，要把一条批注准确地附在某几个字上，可以紧跟高亮写批注。

```markdown
会议拟于{==星期三==}{>>请核对日期<<}召开，地点为{~~一楼~>二楼~~}报告厅。
```

批注默认指向同一段中紧邻的前一个行内片段。段首或单独成段的批注锚定在当前位置。修订和批注的作者为 `mdstyledocx`。删除的文字和批注仍保存在文件内，定稿前请在 Word 中处理修订与批注，或清理 Markdown 标记后重新导出。

标题、正文、列表、对齐段落和表格单元格均可使用。每个标记在同一段内闭合，可包含加粗、斜体等行内格式。批注内容按纯文本处理。请勿嵌套审阅标记或在标记中放置图片。行内代码和普通围栏代码块保留原文。需要在正文展示语法时，在开头的花括号前加反斜杠，如 `\{==原样显示==}`。

完整示例见 [review_marks.md](examples/review_marks.md)。

## 换行与分段

### 公文正文按回车分段

在 Markdown 模板开头设置 `paragraph_per_line: true`，以后写正文时按一次回车就能另起一段。可以直接复制[公文示例](examples/gov_notice.md)使用。

```markdown
---
paragraph_per_line: true
---

# 工作通知

请各部门在周五前提交材料。
汇总结果将在下周例会上通报。
```

这两行正文导出为两个 Word 段落。公文预设为每个自然段首行缩进两字。长段落由 Word 按页宽折行，续行从段落左边界开始。编辑器的自动折行不会创建新段。正文中间已有的空行仍可用来分段，连续空行也不会增加空白段落。

这个设置也适用于 `::: align` 块里的文字段落，各段沿用指定的对齐方式。标题、列表项及其续行、表格和代码块沿用各自的 Markdown 结构。

### 通用 Markdown 与段内换行

省略 `paragraph_per_line` 或设为 `false` 时，普通正文保持 Markdown 的默认约定：直接换行的文字在同一段内连续排版，隔一个空行才开始新段。

两种模式都支持少数需要固定断行位置的场景。行末写 `\` 再回车会在同一段内换行，效果相当于 Word 的 Shift+Enter。下一行沿用该段格式，不会再次产生首行缩进。行末两个或更多 ASCII 空格也兼容 [CommonMark 硬换行](https://spec.commonmark.org/0.31.2/#hard-line-breaks)。两端对齐时，手动换行前的短行不会拉伸到整行宽度。

需要在版面上实际留出一行空白时，单独写一行 `<!-- blankline -->`。需要多行时使用 `<!-- blankline: N -->`，N 取 1–20。

## 签字落款与段落对齐

从 0.5.0 起，签字落款可以这样写。开始和结束标记各占一行。

```markdown
::: align right
签字：____________\
2026年12月7日
:::
```

签字和日期会在同一个 Word 段落内分两行靠右排列。块内用空行可以另起一段，结束后的正文自动恢复预设排版。

同一条 `align` 指令接受 `left`（左对齐）、`center`（居中）、`right`（右对齐）和 `justify`（两端对齐）。它用于普通文字段落，支持加粗、斜体和链接，沿用正文的字体、字号和段落间距。居中和右对齐会清除首行和悬挂缩进。标题、列表、表格和图片应放在块外。

## 引用与参考资料

正文使用 AIMD 的 `{{cite|资料ID}}`，参考资料集中以 BibTeX 写在 `refs` 代码块中。本功能自 `mdstyledocx 0.4.0` 起提供。

````markdown
# 合作方案

先引用乙资料{{cite|source_b}}，再引用甲资料{{cite|source_a}}。
重复引用及多项引用{{cite|source_b,source_a}}。

<!-- pagebreak -->

# 参考资料

```refs
@misc{source_a,
  title = {甲资料},
  author = {{某发布机构}},
  year = {2026},
  url = {https://example.com/a}
}
@misc{source_b,
  title = {乙资料},
  note = {相关条款：第十二条},
  url = {https://example.com/b}
}
```
````

导出后，正文依次显示 `[1]`、`[2]`、`[1, 2]`，文末依次为乙资料、甲资料。编号按整个文档的阅读顺序计算，包含标题、段落、列表以及逐行从左到右读取的表格单元格。同一引用中的编号去重并升序显示；同一资料在不同位置引用时沿用原编号。调整正文后重新导出即可重新计算，Markdown 中的资料 ID 和 BibTeX 排列不会被改写。

正文编号是链接到对应 Word 书签的内部超链接；资料标题在提供 `url` 时链接到该地址，否则可链接到 `doi`。默认引用标记为同行方括号。参考资料采用简洁格式，展示已有的作者 / 编辑者 / 机构、题名、刊物 / 会议名、卷期、出版社、日期 / 年份、页码、备注和访问日期；同时提供 URL 和 DOI 时还展示 DOI 链接。不推测缺失信息，不自动检索或下载资料。本格式不宣称完整符合 GB/T 7714，也不提供著者—出版年制或 CSL 格式化。

引用语法与 [AIMD 的 `cite` / `refs`](https://github.com/airalogy/airalogy/blob/main/docs/airalogy/zh/syntax/cite-in-aimd.md)一致，导出规则有以下明确约定：

- mdstyledocx 默认按正文首次引用顺序编号；AIMD 当前前端按 `refs` 列表顺序编号。如需保持一致，可显式设置 `citation_settings.order` 为 `source`。
- 在首个 `refs` 块的位置输出完整参考资料列表，不自动移动标题或添加分页。建议在文末放一个 `refs` 块，并用 Markdown 标题和分页标记安排版式。多个 `refs` 块的定义会合并，列表只输出一次。
- 已定义但未引用的条目仍会保留，排在已引用条目之后，彼此按定义顺序排列。
- 支持 `{...}`、`"..."`、数字字面量、嵌套保护花括号、常用转义标点、`%` 行注释以及花括号 / 圆括号条目。每个条目须有唯一 ID 和非空 `title`；其他字段可选，未知字段保留在解析结果中但不参与简洁格式输出。
- 重复 ID、缺失引用目标、错误 BibTeX、未闭合 `refs` 块会使转换失败。BibTeX 宏、`#` 拼接、`@string`、`@preamble`、`@comment` 不在字面量子集内，会明确报错；TeX 命令不执行。
- 行内代码与普通 fenced 代码块中的引用示例保持原样，不参与编号。表格内的 `{{cite|...}}` 无需转义竖线。

自定义 preset 可配置排序、引用上标以及 `styles.reference` 样式：

```json
{
  "schema_version": 1,
  "extends": "official-doc-cn-system-fonts",
  "citation_settings": {
    "order": "first-citation",
    "superscript": true
  }
}
```

不定义 `styles.reference` 时，参考资料继承正文的字体、字号和行距，并采用两字符悬挂缩进；若定义，则使用完整的常规 style 对象。所有内置 preset 默认 `order: first-citation`、`superscript: false`。这些配置只影响导出，Word 中手工修改引用不会同步回 Markdown。

## 内置预设

各 preset 的详细说明都放在 `src/mdstyledocx/preset_specs/` 下：

- [default](https://github.com/YANG-Zijie/mdstyledocx/blob/main/src/mdstyledocx/preset_specs/default.md)：通用正式文档版式
- [official-doc-cn](https://github.com/YANG-Zijie/mdstyledocx/blob/main/src/mdstyledocx/preset_specs/official-doc-cn.md)：二号标题、三号标题层级和正文，全文固定 `28 pt` 行距
- [official-doc-cn-12pt](https://github.com/YANG-Zijie/mdstyledocx/blob/main/src/mdstyledocx/preset_specs/official-doc-cn-12pt.md)：小二号标题、小四号标题层级和正文，全文固定 `20 pt` 行距
- [official-doc-cn-system-fonts](https://github.com/YANG-Zijie/mdstyledocx/blob/main/src/mdstyledocx/preset_specs/official-doc-cn-system-fonts.md)：使用通用黑体、楷体、仿宋字体名称的三号版本
- [official-doc-cn-system-fonts-12pt](https://github.com/YANG-Zijie/mdstyledocx/blob/main/src/mdstyledocx/preset_specs/official-doc-cn-system-fonts-12pt.md)：使用通用字体名称的小四版本

目录约定：

- `*.json`：唯一的机器可读样式源；`paragraph_defaults` 定义全文通用行距和段距，`styles` 定义正文样式差异，`page_styles` 定义页眉、页脚和水印样式
- `*.md`：该模板的写作约定、推荐语法和边界说明

JSON 中的字号使用半磅（`size_half_points`），行距、段距和缩进使用 twip（`20 twips = 1 pt`）。对应 Markdown 说明统一换算成磅值，并以结构化样式表展示。

所有新 preset 文件都声明 `schema_version: 1`，其正式结构由 [`preset.schema.json`](https://github.com/YANG-Zijie/mdstyledocx/blob/main/src/mdstyledocx/preset.schema.json) 定义。可以直接从 CLI 查看 JSON Schema 或某个继承解析后的完整 preset：

```bash
mdstyledocx --show-preset-schema
mdstyledocx --show-preset-json official-doc-cn-12pt
```

## 安装

已发布到 PyPI：

- https://pypi.org/project/mdstyledocx/

如果你使用 `uv`，推荐直接安装为命令行工具：

```bash
uv tool install "mdstyledocx>=0.7.0"
mdstyledocx --version
mdstyledocx --list-presets
```

如果你只想临时执行一次，也可以：

```bash
uvx --from "mdstyledocx>=0.7.0" mdstyledocx --list-presets
```

如果你使用 `pip`：

```bash
pip install "mdstyledocx>=0.7.0"
mdstyledocx --version
mdstyledocx --list-presets
```

正文回车分段从 0.6.0 起支持，审阅标记从 0.7.0 起支持。已有安装可通过 `uv tool upgrade mdstyledocx` 或 `pip install --upgrade mdstyledocx` 更新，再运行 `mdstyledocx --version` 确认版本。

## Codex / AI Agent Skill

本仓库同时提供 [`mdstyledocx` Skill](https://github.com/YANG-Zijie/mdstyledocx/tree/main/.agents/skills/mdstyledocx)，用于让 Codex 或兼容 Agent Skills 结构的 AI 工具选择 preset、整理受支持的 Markdown，并调用 `mdstyledocx` 生成和检查 Word 文档。

当前能力不需要单独发布 Codex plugin：转换完全由本地 CLI 完成，公开仓库中的 Skill 已足以提供模型侧的发现、选型和执行说明。只有以后需要额外的账号连接、远程服务或交互界面时，才有必要再考虑 plugin。

在本仓库目录中启动 Codex 时，它会自动发现这个 Skill。也可以让 Codex 从公开 GitHub 仓库安装：

```text
$skill-installer
请从 https://github.com/YANG-Zijie/mdstyledocx/tree/main/.agents/skills/mdstyledocx 安装 mdstyledocx skill。
```

Skill 执行时优先使用本仓库或已安装的 `mdstyledocx >= 0.7.0` 命令，也可以通过 `uvx --from "mdstyledocx>=0.7.0" mdstyledocx` 临时运行。首次下载依赖可能需要用户允许联网。

## 使用方式

安装完成后，可以直接这样使用：

```bash
mdstyledocx --list-presets
mdstyledocx --show-preset-rules official-doc-cn
mdstyledocx --show-preset-json official-doc-cn
mdstyledocx examples/gov_notice.md -o examples/gov_notice.docx --preset official-doc-cn
```

带页眉、页脚和水印的完整示例见 [`examples/page_content.md`](https://github.com/YANG-Zijie/mdstyledocx/blob/main/examples/page_content.md)。

如果你是在本仓库里做开发，推荐直接用 `uv`：

```bash
uv sync
uv run python -m unittest
uv run mdstyledocx --list-presets
uv run mdstyledocx --show-preset-rules official-doc-cn
uv run mdstyledocx examples/gov_notice.md -o examples/gov_notice.docx --preset official-doc-cn
```

如果要从其他项目测试尚未发布的本地开发版本，可以直接指向 `mdstyledocx` 源码目录：

```bash
cd /path/to/document-project
uv run --project /path/to/mdstyledocx \
  mdstyledocx input.md -o output.docx \
  --preset official-doc-cn
```

这种方式使用本地工作区中的最新代码和 preset，包括尚未提交的修改，不依赖 PyPI 上已经发布的版本。

如果不使用 `uv`，也可以用传统方式：

```bash
pip install -e .
python3 -m unittest
mdstyledocx examples/gov_notice.md -o examples/gov_notice.docx --preset official-doc-cn
```

维护者发布新版本时，请遵循 [`RELEASING.md`](https://github.com/YANG-Zijie/mdstyledocx/blob/main/RELEASING.md)；GitHub Release 发布后将通过 PyPI Trusted Publishing 自动上传构建产物。

## 自定义预设

可以在内置 preset 基础上再叠加一个 JSON 覆盖文件：

```bash
mdstyledocx input.md -o output.docx --preset official-doc-cn --preset-file my-preset.json
```

如果想先看某个模板要求什么 Markdown 写法：

```bash
mdstyledocx --show-preset-rules official-doc-cn
```

示例：

```json
{
  "schema_version": 1,
  "extends": "official-doc-cn",
  "paragraph_defaults": {
    "line": 520,
    "line_rule": "exact"
  },
  "styles": {
    "title": {
      "size_half_points": 40
    }
  }
}
```

## YAML frontmatter

Markdown 文件开头可以使用嵌套 YAML frontmatter，为当前文档提供日期、页眉、页脚和文本水印内容：

```yaml
---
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
```

`date` 会按填写内容自动显示在一级标题正下方，居中且使用正文的字体与字号；标题原有的后间距会移到日期之后。若不需要正文日期，请不要填写 `date`。日期仍可通过 `{date}` 在页眉或页脚中复用。

页眉支持 `left`、`right` 两个位置；页脚支持 `left`、`center`、`right` 三个位置，也可以直接写一个字符串作为居中页脚。中页眉不受支持，填写 `header.center` 会使转换失败。支持以下动态字段：

- `{page}`：当前页码，对应 Word `PAGE` 字段
- `{pages}`：总页数，对应 Word `NUMPAGES` 字段
- `{title}`：frontmatter 中的标题或正文一级标题
- `{date}`：frontmatter 中的日期；未提供时使用导出日期

这些动态字段只在页眉和页脚中展开。`watermark` 可以直接写字符串，也可以使用包含 `text` 和 `enabled` 的对象；`enabled: false` 用于关闭水印。

自 0.4.6 起，四个公文预设的页眉、页脚中文字体保持一致：系统字体系列使用仿宋，GB2312 系列使用 `仿宋_GB2312`，均为五号（`10.5 pt`）；英文、数字及动态页码使用 `Times New Roman`，同为 `10.5 pt`。

`{page}` 和 `{pages}` 会写入原生 Word 域，但不会启用“打开文档时更新所有域”的全局设置，以免 Word 对仅含内部页码域的文档误报“域可能引用其他文件”。

frontmatter 记录文档内容和可选的正文分段方式。字体、字号、颜色、透明度和旋转角度等版式参数由 preset JSON 的 `page_styles` 与 `watermark_defaults` 统一控制，写入 frontmatter 的样式字段会被拒绝。`official-doc-*` 默认不添加普通页眉、页脚或水印，只有 frontmatter 提供内容时才生成。当前版本在所有页面使用同一套页眉和页脚，暂不区分首页与奇偶页；公文版心外页码等专门规则也不由通用 `footer` 自动推断。

## Markdown 约定

README 只保留通用约定。某个 preset 的专用写法，以对应的 `preset_specs/*.md` 为准。

通用写法：

```md
# 关于开展示例工作的通知

各有关单位：

为统一输出格式，现将有关事项通知如下。

## 一、工作目标

1. 统一内容源。
2. 统一输出格式。

## 二、工作要求

请各单位按要求执行。
```

`official-doc-cn*` 默认把编号视为标题内容：需要编号时在 Markdown 中明确写入 `一、`、`（一）`、`1.`，不需要编号时直接写标题文字。导出器会保持原文，不会自动添加、删除或重排编号，因此同一级别可以混用有编号和无编号标题。

只有在自定义 preset 明确要求所有对应层级连续编号时，才建议选择自动编号：

```json
{
  "schema_version": 1,
  "extends": "official-doc-cn",
  "heading_numbering": {
    "2": "cn-section",
    "3": "cn-paren",
    "4": "arabic-dot"
  }
}
```

## 超链接

使用标准 Markdown 行内链接写法：

```md
- [ICH M3(R2)：支持药物临床试验和上市许可的非临床安全性研究](https://database.ich.org/sites/default/files/M3_R2__Guideline.pdf)
```

导出后只显示链接文字，目标地址写入 DOCX 的外部超链接关系，可在 Word 中点击打开。超链接可用于标题、正文、列表和表格单元格；链接文字内部暂不解析加粗、斜体等嵌套 Markdown 样式。

## 结构化图片

普通 Markdown 图片 `![](path)` 适合不需要编号和引用的插图。正式文档中需要把图片、图号、图题和图例绑定为一个整体时，可以使用 fenced `fig`：

````md
正文中可通过 {{ref_fig|lab_team}} 引用该图。

```fig
id: lab_team
src: images/lab-team.jpeg
title: 实验室团队合影
legend: 这是可选的详细图例说明。
```
````

`fig` 按文档出现顺序自动编号；`official-doc-cn*` preset 输出“图 1：图题”，`default` preset 输出“Figure 1: Title”。`src` 必填，`id`、`title` 与 `legend` 可选。仅需编号和图题时可以省略 `id`，转换器会在内存中为 Word 编号与书签分配内部标识，但不会改写 Markdown 源文件；需要使用 `{{ref_fig|lab_team}}` 引用图片时，目标图片必须显式声明唯一的 `id`。重复 `id`、不存在的引用、未知字段和未闭合代码块都会使转换失败。`legend` 可以使用 YAML `|` 编写多行内容。

这套 `fig` / `ref_fig` 写法源自 [Airalogy Markdown（AIMD）的结构化图片语法](https://github.com/airalogy/airalogy/blob/main/docs/airalogy/en/syntax/fig.md)。`mdstyledocx` 实现的是适合独立 Markdown 文档的本地图片子集，并额外允许不参与 `ref_fig` 引用的图片省略 `id`；严格的 AIMD 文件仍应显式填写 `id`。`src` 按 Markdown 文件目录解析为本地路径；网络 URL、Airalogy File ID 和 `.aira` 资源解析仍由 Airalogy 工具链负责。

普通图片不会参与编号。需要正式图号时应使用 `fig`，不要手工在图片下方另写“图 1”，也不要把图片放进 Markdown 标题中。

普通段落仅含图片（允许图片间有空白）时，图片居中且无首行、左侧或悬挂缩进，不继承正文的两字符缩进。若要让图片独立成段，请在它与相邻正文之间留一个空行；图片与文字或链接混排时，保留所在段落的排版。列表项和标题中的图片也保留其所在段落的规则。含图片的段落使用自动行高，避免固定行距裁切图片。

图片同时受页面可用宽度和高度限制：超宽、超高或两者均超限时，按较严格的比例等比缩小；小图不会被放大。可用空间扣除页边距、装订线及所在段落的缩进和间距，`fig` 还会为一行图题预留基本空间。图片与图题保持同页（两者合计超过整页容量时除外）；`legend` 紧随其后、允许自然跨页，不会为了容纳图例而进一步缩小图片。此限制针对一整页的可用区域；当前页剩余空间不足时，由 Word 正常换页。多行图题不做精确高度测量。

图题与图例样式分别由 preset 的 `styles.figure_caption` 和 `styles.figure_legend` 控制；`figure_settings.label` 与 `figure_settings.title_separator` 控制图号标签和图题分隔符。

## 支持范围

当前版本优先保证：

- 标题、段落、列表、表格、外部超链接、分页、本地图片及结构化 `fig` 可稳定导出
- 结构化图片可自动编号、输出图题与图例，并通过 `ref_fig` 生成 Word 内部链接
- `cite` / BibTeX `refs` 支持按首次引用顺序编号、重复与组合引用，以及参考资料内部跳转和来源链接
- 表格首行自动加粗并在跨页时重复显示，列宽依据各列内容分配后继续允许 Word 自动调整
- 表头与首条数据行保持同页，避免页末孤立表头；后续数据行仍可正常跨页
- YAML frontmatter 驱动的页眉、页脚、动态页码字段和文本水印
- 预设版式可复用
- 产物是标准 `.docx`

暂未覆盖：

- 合并单元格、表格内图片等复杂表格能力
- 脚注
- 复杂嵌套列表
- 目录自动生成

如果后面继续做，这个工具可以自然扩展成：

- 多个行业 preset 集合
- 首页与奇偶页使用不同的页眉、页脚
- 更完整的 Markdown 语法支持
- GUI 或 Web 包装层
