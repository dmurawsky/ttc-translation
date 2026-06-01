#!/usr/bin/env python3
"""Generate markdown translations from DaoIsOpen comparison-chart PDFs."""

from __future__ import annotations

import re
from pathlib import Path

import pdfplumber
from pycccedict.cccedict import CcCedict

TTC_DIR = Path("/Users/cmurawsky/Desktop/TTC")
MANUSCRIPTS = ["WB", "HSG", "FY", "MWD A", "MWD B", "GD", "YDDJ"]
PAIR_RE = re.compile(r"([\u4e00-\u9fff□_]+)\s*([a-z]+\d)")
CHART_MARKERS = {".", "<", "-", "_"}
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def build_lookup(cedict: CcCedict) -> dict[tuple[str, str], list[str]]:
    lookup: dict[tuple[str, str], list[str]] = {}
    for entry in cedict.get_entries():
        trad = entry.get("traditional") or ""
        simp = entry.get("simplified") or ""
        py = (entry.get("pinyin") or "").lower().replace(" ", "")
        defs = entry.get("definitions") or []
        if not py or not defs:
            continue
        for word in (trad, simp):
            if len(word) == 1:
                lookup.setdefault((word, py), defs)
    return lookup


def format_gloss(definitions: list[str] | None, max_items: int = 6) -> str:
    if not definitions:
        return "—"
    cleaned: list[str] = []
    for d in definitions:
        d = d.strip()
        if d.startswith("CL:") or d.startswith("(Tw)"):
            continue
        if re.match(r"^surname\s", d, re.I) or re.match(r"^abbr\. for\b", d, re.I):
            continue
        if len(d) > 120:
            d = d[:117] + "…"
        cleaned.append(d)
        if len(cleaned) >= max_items:
            break
    if not cleaned:
        cleaned = [definitions[0].strip()]
    return "; ".join(cleaned) if cleaned else "—"


def gloss_for(lookup: dict[tuple[str, str], list[str]], char: str, pinyin: str) -> str:
    if char in {"□", "_"}:
        return "*(missing in this manuscript column)*"
    if char in {".", "<"}:
        return "*(section marker in chart)*"
    py = pinyin.lower()
    defs = lookup.get((char, py))
    if defs:
        return format_gloss(defs)
    # Fallback: any reading for this character
    for (ch, _), d in lookup.items():
        if ch == char:
            return format_gloss(d) + " *(reading may differ)*"
    return "—"


def primary_glyph(pairs: list[tuple[str, str]]) -> tuple[str, str]:
    for char, py in pairs:
        if char not in {"□", "_", ".", "<"}:
            return char, py
    return pairs[0] if pairs else ("", "")


def variants_note(pairs: list[tuple[str, str]]) -> str:
    glyphs = [c for c, _ in pairs if c not in {"□", "_"}]
    unique = list(dict.fromkeys(glyphs))
    if len(unique) <= 1:
        return unique[0] if unique else "—"
    parts = []
    for g in unique:
        cols = [MANUSCRIPTS[i] for i, (c, _) in enumerate(pairs) if c == g and i < len(MANUSCRIPTS)]
        if cols:
            parts.append(f"{g} ({', '.join(cols)})")
        else:
            parts.append(g)
    return "; ".join(parts)


def parse_chapter_number(text: str) -> tuple[int, str]:
    m = re.search(r"Chapter\s+(\d+)(?:\s*\(([^)]+)\))?", text, re.I)
    if not m:
        return 0, ""
    num = int(m.group(1))
    note = (m.group(2) or "").strip()
    return num, note


def extract_body_lines(pdf_path: Path) -> tuple[int, str, list[str]]:
    chunks: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            t = page.extract_text() or ""
            if "©" in t:
                t = t.split("©")[0]
            chunks.append(t)
    full = "\n".join(chunks)
    chapter_num, chapter_note = parse_chapter_number(full)
    lines = full.splitlines()
    body: list[str] = []
    started = False
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if "WB" in s and "HSG" in s:
            started = True
            continue
        if not started:
            continue
        if s.startswith("Dao De Jing"):
            continue
        if re.match(r"^Chapter\s+\d+", s, re.I):
            continue
        body.append(s)
    return chapter_num, chapter_note, body


def rows_from_lines(body: list[str]) -> list[dict]:
    rows: list[dict] = []
    for line in body:
        pairs = PAIR_RE.findall(line)
        if not pairs:
            continue
        char, _py = primary_glyph(pairs)
        if char in CHART_MARKERS:
            continue
        char, py = primary_glyph(pairs)
        ms_cols = {}
        for i, label in enumerate(MANUSCRIPTS):
            if i < len(pairs):
                c, p = pairs[i]
                ms_cols[label] = f"{c} ({p})" if p else c
            else:
                ms_cols[label] = "—"
        rows.append(
            {
                "char": char,
                "pinyin": py,
                "pairs": pairs,
                "manuscripts": ms_cols,
            }
        )
    return rows


def daoisopen_pdf_name(local_name: str) -> str:
    """DaoIsOpen hosts CC1.pdf–CC9.pdf without a leading zero."""
    m = re.match(r"^CC0*(\d+)\.pdf$", local_name, re.I)
    if m:
        return f"CC{int(m.group(1))}.pdf"
    return local_name


def render_markdown(
    pdf_name: str,
    chapter_num: int,
    chapter_note: str,
    rows: list[dict],
    lookup: dict[tuple[str, str], list[str]],
) -> str:
    title = f"Dao De Jing — Chapter {chapter_num}"
    if chapter_note:
        title += f" ({chapter_note})"
    remote_pdf = daoisopen_pdf_name(pdf_name)
    lines = [
        f"# {title}",
        "",
        f"English glosses per character from the comparison chart "
        f"([{pdf_name}](http://www.daoisopen.com/downloads/{remote_pdf})).",
        "",
        "Dictionary: [CC-CEDICT](https://cc-cedict.org/) (character senses; "
        "classical usage may differ). Manuscript columns: "
        + ", ".join(MANUSCRIPTS) + ".",
        "",
        "| # | Character | Pinyin | English | Variants across texts | "
        + " | ".join(MANUSCRIPTS) + " |",
        "|---:|:---:|:---:|---|---|" + "|".join(["---"] * len(MANUSCRIPTS)) + "|",
    ]
    for i, row in enumerate(rows, 1):
        char = row["char"]
        py = row["pinyin"]
        eng = gloss_for(lookup, char, py)
        eng = eng.replace("|", "\\|")
        var = variants_note(row["pairs"]).replace("|", "\\|")
        ms = " | ".join(row["manuscripts"][l].replace("|", "\\|") for l in MANUSCRIPTS)
        lines.append(f"| {i} | {char} | {py} | {eng} | {var} | {ms} |")
    lines.append("")
    # Readable primary-line gloss sequence (Wang Bi column when present)
    gloss_words: list[str] = []
    for row in rows:
        pairs = row["pairs"]
        if not pairs:
            continue
        c, p = pairs[0]
        if c in {"□", "_", ".", "<"}:
            continue
        g = gloss_for(lookup, c, p)
        first = g.split(";")[0].strip()
        if first.startswith("*("):
            continue
        gloss_words.append(first)
    if gloss_words:
        lines.extend(
            [
                "## Approximate gloss sequence (Wang Bi column)",
                "",
                " ".join(gloss_words) + ".",
                "",
                "*Sequential first gloss per character — not a polished translation.*",
                "",
            ]
        )
    return "\n".join(lines)


def main() -> None:
    cedict = CcCedict()
    lookup = build_lookup(cedict)
    pdfs = sorted(TTC_DIR.glob("CC*.pdf"), key=lambda p: int(p.stem[2:]))
    if not pdfs:
        raise SystemExit(f"No CC*.pdf files in {TTC_DIR}")

    for pdf_path in pdfs:
        chapter_num, chapter_note, body = extract_body_lines(pdf_path)
        rows = rows_from_lines(body)
        md = render_markdown(pdf_path.name, chapter_num, chapter_note, rows, lookup)
        out = pdf_path.with_suffix(".md")
        out.write_text(md, encoding="utf-8")
        print(f"Wrote {out.name} ({len(rows)} characters)")

    print("Done.")


if __name__ == "__main__":
    main()
