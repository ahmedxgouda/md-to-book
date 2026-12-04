# md-to-book

Convert an Arabic Markdown file into a fancy book PDF with a decorative cover page, an auto-generated table of contents with dotted leaders and page numbers, and properly shaped right-to-left Arabic body text.

## Usage

```bash
python3 md_to_book.py INPUT.md --title "العنوان" --description "وصف الكتاب" -o output.pdf
```

After installing with Poetry, a `md-to-book` command is also available:

```bash
md-to-book INPUT.md --title "العنوان" --description "وصف الكتاب" -o output.pdf
```

### Options

| Argument         | Required | Description                                  |
| ---------------- | -------- | -------------------------------------------- |
| `markdown`       | Yes      | Path to the source `.md` file                |
| `--title`        | Yes      | Book title (used on the cover)               |
| `--description`  | Yes      | Book description (used on the cover)         |
| `-o`, `--output` | No       | Output PDF path (default: `<input>.pdf`)     |

## Install

```bash
poetry install
poetry run md-to-book --help
```

## Dependencies

### Python (managed by Poetry)

- [`markdown`](https://pypi.org/project/Markdown/) >=3.5
- [`weasyprint`](https://pypi.org/project/weasyprint/) >=59

### System

WeasyPrint requires native libraries and Arabic fonts which are **not** pip packages.

**Native libraries** (Pango with HarfBuzz for Arabic shaping):

```bash
# Debian / Ubuntu
sudo apt install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b
```

**Arabic fonts** used by the default styling:

```bash
# Debian / Ubuntu
sudo apt install fonts-hosny-amiri fonts-noto-core fonts-scheherazade
```

The cover headings and Quran callouts use, in order of preference: _Amiri_,
_Noto Naskh Arabic_, _Noto Kufi Arabic_, _Amiri Quran_, _Scheherazade_. Any
missing font gracefully falls back to the next entry.

## Features

- **Cover page** — dark green with a gold double-border frame, basmala, title, divider, and description, perfectly centered.
- **Table of contents** — auto-generated from `##`–`######` headings with dotted leaders and resolved page numbers.
- **RTL Arabic** — full right-to-left layout, properly shaped by HarfBuzz.
- **Styling**:
  - Headings with gold accent borders and per-chapter page breaks
  - Nested lists with distinct markers per depth (`•` → `◦` → `▪` → `–`) and dotted guide lines
  - Fancy `---` separators with a center diamond
  - Obsidian `> [!quran]` callouts rendered as cream/gold boxes with Quran-font verses
  - Other Obsidian callouts (`> [!info]`, `> [!warning]`, …) rendered as colored boxes
  - Obsidian `![[image.png]]` wikilink images (also inside blockquotes and callouts), resolved anywhere in the vault, with optional Obsidian size hints (`![[image.png|300]]`)
  - Regular blockquotes with a gold side-border
  - Running header (book title) and page numbers in the footer
- A5 page size.