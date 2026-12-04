#!/usr/bin/env python3
"""md_to_book.py - Convert an Arabic Markdown file into a fancy book PDF.

Usage:
    python3 md_to_book.py [INPUT.md] [--title "العنوان"] [--description "وصف الكتاب"] [--output book.pdf]

Any missing values (input file, title, description) are requested interactively.

The script renders a book with:
  * a decorative cover page (title + description),
  * an auto-generated table of contents with dotted leaders and page numbers,
  * properly shaped right-to-left Arabic body text (via WeasyPrint/HarfBuzz),
  * fancy styling for headings, nested lists, blockquotes, ``---`` rules and the
    Obsidian ``> [!quran]`` / ``> [!info]`` callouts found in the source notes,
  * embedded Obsidian ``![[image.png]]`` wikilink images (also inside blockquotes
    and callouts), resolved anywhere in the Obsidian vault.
"""

import argparse
import html as html_lib
import os
import re
import sys
from pathlib import Path

try:
    import markdown as md
except ImportError:
    sys.exit("Missing dependency: pip install --user Markdown")

try:
    from weasyprint import HTML
except ImportError:
    sys.exit("Missing dependency: pip install --user weasyprint")


CALLOUT_RE = re.compile(r"^>\s*\[!([a-zA-Z-]+)\]([+-]?)\s*(.*)$")
HEADING_RE = re.compile(r"<(h[1-6])>(.*?)</\1>", re.S)
ATX_HEADING_RE = re.compile(r"^[ ]{1,3}(#{1,6})(?:\s|$)")
WIKILINK_IMAGE_RE = re.compile(r"!\[\[([^\]|]+?)(?:\|([^\]]*))?\]\]")
IMAGE_SIZE_RE = re.compile(r"(\d+)(?:\s*x\s*(\d+))?", re.IGNORECASE)

DEFAULT_CALLOUT_TITLES = {
    "info": "معلومة",
    "note": "ملاحظة",
    "tip": "إرشاد",
    "hint": "تلميح",
    "important": "مهم",
    "warning": "تحذير",
    "caution": "احتراز",
    "attention": "انتباه",
    "danger": "خطر",
    "error": "خطأ",
    "bug": "خلل",
    "success": "نجاح",
    "check": "صحيح",
    "done": "تم",
    "question": "سؤال",
    "help": "مساعدة",
    "faq": "أسئلة شائعة",
    "quote": "اقتباس",
    "cite": "اقتباس",
    "example": "مثال",
    "abstract": "ملخص",
    "summary": "ملخص",
    "tldr": "خلاصة",
}

VAULT_SKIP_DIRS = {".obsidian", ".git", ".trash", ".stfolder", "node_modules"}


class ImageResolver:
    """Resolve Obsidian ``![[image.png]]`` wikilinks to real files.

    Obsidian stores attachments anywhere in the vault, so a wikilink is looked
    up next to the note first, then anywhere under the vault root (the closest
    ancestor directory containing ``.obsidian``)."""

    def __init__(self, md_path: Path):
        self.md_path = md_path
        self.cache = {}
        self.vault = None
        for parent in md_path.parents:
            if (parent / ".obsidian").is_dir():
                self.vault = parent
                break

    def find(self, name: str):
        if name in self.cache:
            return self.cache[name]
        found = None
        candidate = self.md_path.parent / name
        if candidate.is_file():
            found = candidate.resolve()
        if found is None and self.vault is not None:
            wanted = Path(name).name if ("/" in name or "\\" in name) else None
            for root, dirs, files in os.walk(self.vault):
                dirs[:] = [d for d in dirs if d not in VAULT_SKIP_DIRS]
                if name in files:
                    found = (Path(root) / name).resolve()
                    break
                if wanted is not None and wanted in files:
                    found = (Path(root) / wanted).resolve()
                    break
        self.cache[name] = found
        return found

    def img_html(self, match) -> str:
        name = match.group(1).strip()
        extra = (match.group(2) or "").strip()
        alt, style = "", ""
        if extra:
            size = IMAGE_SIZE_RE.fullmatch(extra)
            if size:
                style = f"width:{size.group(1)}px"
                if size.group(2):
                    style += f";height:{size.group(2)}px"
                alt = Path(name).stem
            else:
                alt = extra
        path = self.find(name)
        if path is None:
            return (
                '<span class="missing-image">الصورة غير موجودة: '
                f"{html_lib.escape(name)}</span>"
            )
        attrs = f' src="{html_lib.escape(path.as_uri())}" alt="{html_lib.escape(alt)}"'
        if style:
            attrs += f' style="{style}"'
        return f"<img{attrs}/>"

    def render_inline(self, text: str) -> str:
        """HTML-escape plain text while turning wikilink images into ``<img>``."""
        out = []
        pos = 0
        for m in WIKILINK_IMAGE_RE.finditer(text):
            out.append(html_lib.escape(text[pos : m.start()]))
            out.append(self.img_html(m))
            pos = m.end()
        out.append(html_lib.escape(text[pos:]))
        return "".join(out)

    def resolve_document(self, text: str) -> str:
        """Replace wikilink images everywhere (incl. inside blockquotes)."""
        return WIKILINK_IMAGE_RE.sub(self.img_html, text)


def normalize_headings(text: str) -> str:
    """Strip up to 3 leading spaces from ATX headings and force blank lines
    around them. Obsidian notes often indent headings and omit blank lines,
    which makes Python-Markdown swallow them into a literal paragraph."""
    lines = text.split("\n")
    out = []
    for i, line in enumerate(lines):
        if ATX_HEADING_RE.match(line):
            if out and out[-1].strip():
                out.append("")
            out.append(line.lstrip())
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if nxt.strip():
                out.append("")
        else:
            out.append(line)
    return "\n".join(out)


def render_callout(ctype: str, header: str, body_lines, resolver: ImageResolver) -> str:
    """Render an Obsidian callout as a styled HTML block.

    ``[!quran]`` keeps the dedicated gold/cream Quran styling; every other
    callout type (info, note, warning, ...) becomes a generic colored box.
    Wikilink images inside the body are resolved to real ``<img>`` tags."""
    if ctype == "quran":
        verses = [resolver.render_inline(v) for v in body_lines if v.strip()]
        return (
            '<div class="quran-callout">\n'
            f'  <div class="qc-header">{html_lib.escape(header)}</div>\n'
            f'  <div class="qc-text">{"<br/>".join(verses)}</div>\n'
            "</div>\n"
        )
    cls = "oc-" + re.sub(r"[^a-z0-9-]", "", ctype)
    if header:
        title = header
    else:
        title = DEFAULT_CALLOUT_TITLES.get(ctype, "")
    header_html = (
        f'\n  <div class="oc-header">{html_lib.escape(title)}</div>' if title else ""
    )
    parts = [resolver.render_inline(v) for v in body_lines if v.strip()]
    body_html = (
        f'\n  <div class="oc-body">{"<br/>".join(parts)}</div>' if parts else ""
    )
    return f'<div class="obsidian-callout {cls}">{header_html}{body_html}\n</div>\n'


def preprocess_callouts(text: str, resolver: ImageResolver) -> str:
    """Convert Obsidian ``> [!type] Title`` callouts into styled HTML blocks
    before the Markdown parser sees them (so regular blockquotes still work)."""
    lines = text.split("\n")
    out = []
    i, n = 0, len(lines)
    while i < n:
        m = CALLOUT_RE.match(lines[i])
        if m:
            ctype = m.group(1).lower()
            header = m.group(3).strip()
            body = []
            i += 1
            while i < n and lines[i].lstrip().startswith(">"):
                body.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            out.append(render_callout(ctype, header, body, resolver))
        else:
            out.append(lines[i])
            i += 1
    return "\n".join(out)


def separate_blockquotes(text: str) -> str:
    """Insert a blank line after a blockquote run that is directly followed by
    non-quote content (e.g. a ``-`` list). Without the blank line, Python-Markdown
    swallows the following lines into the quote paragraph as literal text."""
    lines = text.split("\n")
    out = []
    for i, line in enumerate(lines):
        out.append(line)
        if line.lstrip().startswith(">"):
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if nxt.strip() and not nxt.lstrip().startswith(">"):
                out.append("")  # force the blockquote to close
    return "\n".join(out)


def fix_horizontal_rules(text: str) -> str:
    """Ensure blank lines around ``---`` (and ``***``/``___``) thematic breaks.
    Without a blank line before ``---``, Python-Markdown reads the preceding
    content + the ``---`` as a Setext heading (e.g. a bullet line becomes an H2)."""
    rule_re = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
    lines = text.split("\n")
    out = []
    for i, line in enumerate(lines):
        if rule_re.match(line):
            if out and out[-1].strip() and not rule_re.match(out[-1]):
                out.append("")  # blank line before the rule
            out.append(line)
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if nxt.strip() and not rule_re.match(nxt):
                out.append("")  # blank line after the rule
        else:
            out.append(line)
    return "\n".join(out)


def add_heading_ids(body_html: str):
    """Attach unique ids to every heading and collect TOC entries."""
    counter = {"n": 0}
    entries = []

    def repl(match):
        counter["n"] += 1
        tag = match.group(1)
        inner = match.group(2)
        hid = f"sec-{counter['n']}"
        level = int(tag[1])
        text = re.sub(r"<[^>]+>", "", inner).strip()
        entries.append((level, hid, text))
        return f'<{tag} id="{hid}">{inner}</{tag}>'

    new_html = HEADING_RE.sub(repl, body_html)
    return new_html, entries


def build_toc(entries) -> str:
    items = []
    for level, hid, text in entries:
        if level < 2:
            continue
        items.append(
            f'<li class="toc-l{level}">'
            f'<a href="#{hid}" class="toc-link">'
            f'<span class="toc-text">{html_lib.escape(text)}</span>'
            "</a></li>"
        )
    if not items:
        return ""
    return '<ul class="toc-list">\n' + "\n".join(items) + "\n</ul>"


def css_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def build_css(title: str) -> str:
    title_css = css_escape(title)
    return f"""
/* ============================ Fonts ============================ */
html {{ direction: rtl; }}
body {{
  font-family: "Amiri", "Noto Naskh Arabic", serif;
  direction: rtl;
  text-align: justify;
  line-height: 1.9;
  font-size: 9.5pt;
  color: #1c1c1c;
  margin: 0;
}}

/* ============================ Pages ============================ */
@page {{
  size: A5;
  margin: 20mm 17mm 18mm 17mm;
  @top-center {{
    content: "{title_css}";
    font-family: "Amiri", serif;
    font-size: 8.5pt;
    color: #a07d35;
    letter-spacing: 0.4px;
  }}
  @bottom-center {{
    content: counter(page);
    font-family: "Amiri", serif;
    font-size: 9pt;
    color: #a07d35;
  }}
}}

.cover {{ page: cover; break-after: page; }}
@page cover {{
  margin: 0;
  @top-center {{ content: none; }}
  @bottom-center {{ content: none; }}
}}

.toc-page {{ page: toc; break-after: page; }}
@page toc {{
  @top-center {{ content: none; }}
  @bottom-center {{ content: counter(page, lower-roman); }}
}}

/* ============================ Cover ============================ */
.cover {{
  position: relative;
  width: 148mm;
  height: 210mm;
  background: #123a2c;
  color: #f6efd9;
  overflow: hidden;
}}
.cover-frame {{
  box-sizing: border-box;
  position: absolute;
  top: 11mm; left: 11mm; right: 11mm; bottom: 11mm;
  border: 1.4mm double #d4af37;
  border-radius: 2mm;
}}
.cover-content {{
  position: absolute;
  top: 50%; left: 0; right: 0;
  transform: translateY(-50%);
  text-align: center;
  direction: rtl;
  padding: 0 6mm;
}}
.cover-frame::before, .cover-frame::after {{
  content: ""; position: absolute; left: 50%;
  width: 10px; height: 10px; background: #d4af37;
  transform: translateX(-50%) rotate(45deg);
}}
.cover-frame::before {{ top: 15mm; }}
.cover-frame::after  {{ bottom: 15mm; }}
.cover-kicker {{
  font-family: "Amiri", "Noto Kufi Arabic", serif;
  font-size: 22pt;
  color: #d4af37;
  text-align: center;
  margin: 0 0 10mm;
}}
.cover-title {{
  font-family: "Noto Kufi Arabic", "Amiri", serif;
  font-size: 26pt;
  font-weight: bold;
  color: #f0cf6e;
  line-height: 1.5;
  margin: 0 4mm;
  text-align: center;
}}
.cover-divider {{ text-align: center; margin: 10mm 0; white-space: nowrap; }}
.cover-divider .line {{
  display: inline-block; width: 24mm; vertical-align: middle;
  border-top: 1px solid #d4af37; height: 0;
}}
.cover-divider .diamond {{
  display: inline-block; width: 9px; height: 9px;
  background: #d4af37; transform: rotate(45deg);
  margin: 0 5mm; vertical-align: middle;
}}
.cover-description {{
  font-family: "Amiri", serif;
  font-size: 12pt;
  color: #f6efd9;
  line-height: 2;
  margin: 0 6mm;
  text-align: center;
}}

/* ============================ Table of contents ============================ */
.toc-title {{
  font-family: "Noto Kufi Arabic", "Amiri", serif;
  font-size: 20pt;
  color: #123a2c;
  text-align: center;
  margin: 0 0 6mm;
  padding-bottom: 3mm;
  border-bottom: 2px solid #d4af37;
}}
ul.toc-list {{ list-style: none; margin: 0; padding: 0; }}
ul.toc-list li {{ margin: 1.4mm 0; }}
.toc-link {{
  display: block; text-decoration: none; color: #1c1c1c;
}}
.toc-link::after {{
  content: leader('.  ') target-counter(attr(href url), page);
  color: #a07d35; font-weight: bold;
}}
.toc-text {{ color: #123a2c; }}
.toc-l2 {{ font-size: 11.5pt; font-weight: bold; margin-top: 2.5mm; }}
.toc-l3 {{ font-size: 10.5pt; padding-right: 6mm; }}
.toc-l4 {{ font-size: 10pt;   padding-right: 12mm; }}
.toc-l5 {{ font-size: 9.5pt;  padding-right: 18mm; }}
.toc-l6 {{ font-size: 9pt;    padding-right: 24mm; }}

/* ============================ Headings ============================ */
h1, h2, h3, h4, h5, h6 {{
  font-family: "Noto Kufi Arabic", "Amiri", serif;
  color: #123a2c; font-weight: bold; line-height: 1.5;
}}
.content h2 {{
  font-size: 17pt; margin: 0 0 4mm; break-after: avoid; break-before: page;
  padding-bottom: 2.5mm; border-bottom: 1.5px solid #d4af37;
}}
.content h2:first-of-type {{ break-before: auto; }}
.content h3 {{
  font-size: 14pt; margin: 7mm 0 2mm; break-after: avoid; color: #1d4a3a;
  border-right: 3px solid #d4af37; padding-right: 3mm;
}}
.content h4 {{ font-size: 12pt; color: #1d4a3a; margin: 5mm 0 1.5mm; break-after: avoid; }}
.content h5 {{ font-size: 11pt; color: #29614a; margin: 4mm 0 1mm;  break-after: avoid; }}
.content h6 {{ font-size: 10.5pt; color: #29614a; margin: 3mm 0 1mm; break-after: avoid; }}

/* ============================ Body text ============================ */
p {{ margin: 1.5mm 0; }}

ul, ol {{ margin: 2.5mm 0; padding-right: 8mm; padding-left: 0; }}
li {{ margin: 2mm 0; font-size: 12pt; line-height: 2; }}
li > ul, li > ol {{ margin: 1.5mm 0; padding-right: 6mm; border-right: 1px dotted #e0cba0; }}

/* distinct marker per nesting depth for readability */
ul > li::marker {{ content: "•  "; color: #123a2c; font-size: 12pt; }}
ul ul > li::marker {{ content: "◦  "; color: #c9a227; font-size: 10pt; }}
ul ul ul > li::marker {{ content: "▪  "; color: #8a6d2f; font-size: 8.5pt; }}
ul ul ul ul > li::marker {{ content: "–  "; color: #a07d35; font-size: 9pt; }}
ol > li::marker {{ color: #123a2c; font-weight: bold; font-size: 12pt; }}
ol ol > li::marker {{ color: #8a6d2f; font-weight: bold; }}
ol ol ol > li::marker {{ color: #a07d35; font-weight: bold; }}

/* keep a clear gap between Quran callouts and adjacent lists */
ul + .quran-callout, ol + .quran-callout {{ margin-top: 6mm; }}
.quran-callout + ul, .quran-callout + ol {{ margin-top: 6mm; }}
ul + .obsidian-callout, ol + .obsidian-callout {{ margin-top: 6mm; }}
.obsidian-callout + ul, .obsidian-callout + ol {{ margin-top: 6mm; }}

/* ============================ Images ============================ */
img {{
  max-width: 100%; height: auto;
  display: block; margin: 3mm auto;
  border-radius: 1mm;
}}
blockquote img {{ margin: 2mm auto; }}
.missing-image {{
  display: block; text-align: center; direction: rtl;
  color: #a04040; background: #fbf2f2;
  border: 1px dashed #c98080; border-radius: 2px;
  padding: 2mm 3mm; margin: 3mm 0; font-size: 8.5pt;
}}

/* ============================ Obsidian callouts ============================ */
.obsidian-callout {{
  margin: 5mm 0; padding: 3mm 5mm;
  background: #f5f4ec; color: #333333;
  border-right: 3px solid #4a7c59; border-radius: 2px;
  break-inside: avoid;
}}
.oc-header {{
  font-family: "Noto Kufi Arabic", "Amiri", serif;
  font-size: 10pt; font-weight: bold; color: #2c5a41;
  margin-bottom: 1.5mm;
}}
.oc-body {{ line-height: 1.9; }}
.oc-info, .oc-note {{ border-right-color: #1d5c8a; }}
.oc-info .oc-header, .oc-note .oc-header {{ color: #1d5c8a; }}
.oc-tip, .oc-hint, .oc-important {{ border-right-color: #0e7a5f; }}
.oc-tip .oc-header, .oc-hint .oc-header, .oc-important .oc-header {{ color: #0e7a5f; }}
.oc-warning, .oc-caution, .oc-attention {{ background: #faf5e8; border-right-color: #b07d2b; }}
.oc-warning .oc-header, .oc-caution .oc-header, .oc-attention .oc-header {{ color: #8a6d2f; }}
.oc-danger, .oc-error, .oc-bug {{ background: #fbf2f2; border-right-color: #a04040; }}
.oc-danger .oc-header, .oc-error .oc-header, .oc-bug .oc-header {{ color: #a04040; }}
.oc-success, .oc-check, .oc-done {{ border-right-color: #2e7d32; }}
.oc-success .oc-header, .oc-check .oc-header, .oc-done .oc-header {{ color: #2e7d32; }}

blockquote {{
  margin: 4mm 0; padding: 2.5mm 5mm;
  border-right: 3px solid #d4af37;
  background: #f7f1e1; color: #333333;
  break-inside: avoid;
}}
blockquote p {{ margin: 1mm 0; }}
ul + blockquote, ol + blockquote {{ margin-top: 5mm; }}
blockquote + ul, blockquote + ol {{ margin-top: 5mm; }}

hr {{
  border: none; height: 1px; background: #d4af37;
  margin: 6mm 31%; width: 38%; position: relative;
}}
hr::after {{
  content: ""; position: absolute; top: -3px; left: 50%;
  width: 7px; height: 7px; background: #d4af37;
  transform: translateX(-50%) rotate(45deg);
}}

/* ============================ Quran callouts ============================ */
.quran-callout {{
  margin: 6mm 0; background: #fbf6e6;
  border: 1px solid #dcc792; border-right: 4px solid #d4af37;
  border-radius: 2px; padding: 4mm 6mm;
  break-inside: avoid; text-align: center;
}}
.quran-callout .qc-header {{
  font-family: "Noto Kufi Arabic", "Amiri", serif;
  font-size: 9.5pt; color: #123a2c; font-weight: bold;
  margin-bottom: 2mm; letter-spacing: 0.3px;
}}
.quran-callout .qc-text {{
  font-family: "Amiri Quran", "Amiri", serif;
  font-size: 14pt; color: #262626; line-height: 2.2; direction: rtl;
}}
"""


def build_html_document(
    title: str, description: str, toc_html: str, body_html: str
) -> str:
    cover = f"""
    <section class="cover">
      <div class="cover-frame">
        <div class="cover-content">
          <div class="cover-kicker">﷽</div>
          <div class="cover-title">{html_lib.escape(title)}</div>
          <div class="cover-divider">
            <span class="line"></span>
            <span class="diamond"></span>
            <span class="line"></span>
          </div>
          <div class="cover-description">{html_lib.escape(description)}</div>
        </div>
      </div>
    </section>
    """
    toc_section = f"""
    <section class="toc-page">
      <h1 class="toc-title">فهرس المحتويات</h1>
      {toc_html}
    </section>
    """
    content = f'<section class="content">\n{body_html}\n</section>'
    css = build_css(title)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="ar" dir="rtl">\n<head>\n<meta charset="utf-8">\n'
        f"<style>{css}</style>\n</head>\n<body>\n"
        f"{cover}\n{toc_section}\n{content}\n"
        "</body>\n</html>"
    )


def convert(md_path: Path, title: str, description: str, out_path: Path) -> Path:
    raw = md_path.read_text(encoding="utf-8")
    raw = normalize_headings(raw)
    resolver = ImageResolver(md_path)
    raw = preprocess_callouts(raw, resolver)
    raw = resolver.resolve_document(raw)
    raw = separate_blockquotes(raw)
    raw = fix_horizontal_rules(raw)

    body_html = md.markdown(
        raw,
        extensions=["extra", "sane_lists"],
    )

    body_html, entries = add_heading_ids(body_html)
    # Drop the first H1 (the document title) since it lives on the cover.
    body_html = re.sub(r"<h1\b[^>]*>.*?</h1>", "", body_html, count=1, flags=re.S)

    toc_html = build_toc(entries)
    document = build_html_document(title, description, toc_html, body_html)

    HTML(string=document, base_url=str(md_path.parent)).write_pdf(str(out_path))
    return out_path


def main():
    parser = argparse.ArgumentParser(
        description="Convert an Arabic Markdown file into a fancy book PDF.",
    )
    parser.add_argument("markdown", nargs="?", help="Path to the source .md file")
    parser.add_argument("--title", help="Book title (used on the cover)")
    parser.add_argument(
        "--description", help="Book description (used on the cover)"
    )
    parser.add_argument("--output", "-o", help="Output PDF path (default: <input>.pdf)")
    args = parser.parse_args()

    md_path = (
        Path(args.markdown)
        if args.markdown
        else Path(input("Path to source .md file: ").strip())
    )
    if not md_path.is_file():
        sys.exit(f"File not found: {md_path}")

    title = args.title or input("Book title: ").strip()
    description = args.description or input("Book description: ").strip()
    if not title or not description:
        sys.exit("Title and description must not be empty.")

    if args.output:
        out_path = Path(args.output)
    else:
        out_dir = input(
            f"Output directory (default: {md_path.parent}): "
        ).strip()
        out_dir = Path(out_dir) if out_dir else md_path.parent
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / (md_path.stem + ".pdf")

    convert(md_path, title, description, out_path)
    print(f"Created: {out_path}")


if __name__ == "__main__":
    main()
