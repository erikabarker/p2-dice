"""Index the private English 2004 factory wiring PDF by physical page."""

import argparse
import hashlib
import importlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

DIGEST = "71f682c85282e8e802e6f16638134b90b791503978912261d61daf853ecf8b12"
SOURCE = "http://www.xc90.dk/DIY/2004_V70_XC70_V70R_XC90_wiring_diagram.pdf"
TITLE = "Wiring Diagram V70/XC70/V70R/XC90, 2004"
# Connector letter suffixes identify different connectors. On modules they denote terminals.
IDENTIFIER = r"(?:54/\d+[A-Z]{0,2}(?:\.\d+)?|\d{1,2}[A-E]?/\d+)"
CALLOUT = re.compile(rf"(?<![\w/])({IDENTIFIER})(?![\d/])")
NAME_ROW = re.compile(rf"({IDENTIFIER})\s+([A-Za-z0-9].*)")
MODULE_ROW = re.compile(rf"[A-Z][A-Z/]+\s+({IDENTIFIER})\s+([A-Za-z0-9].*)")
FUSE_ROW = re.compile(rf"(?:\d{{1,2}} )?({IDENTIFIER})(?::\d+)?\s+([A-Za-z0-9].*)")

TERMINAL = re.compile(rf"(?<![\w/])({IDENTIFIER})(?:[A-Z0-9]*:[A-Z0-9]+)?\s+")
WIRE_COLOR = r"(?:BL|BN|GN|GR|OR|P|R|SB|VO|W|Y)"
WIRE_NAME = re.compile(rf"([A-Za-z0-9].*?)\s+{WIRE_COLOR}(?:-{WIRE_COLOR})?")


@dataclass(frozen=True)
class Label:
    x: int
    y: int
    text: str
    factory_font: bool


def factory_text(text: str) -> str:
    # The archival PDF uses glyph names G3..G97 for ASCII space through tilde.
    return re.sub(
        r"/G(\d+)", lambda m: chr(int(m[1]) + 29) if 3 <= int(m[1]) <= 97 else " ", text
    ).strip()


def page_kind(page: int) -> str:
    # Physical page ranges of the hash-verified archival copy, including its six navigation pages.
    if page in (12, 13) or 43 <= page <= 148:
        return "schematic"
    if page in (39, 41) or 204 <= page <= 262:
        return "component_location"
    return "reference"


def separate_callouts(text: str, known: set[str]) -> str:
    # The PDF occasionally places two adjacent component labels in one text run.
    text = re.sub(r"(?<=\d)(?=11[A-E]/)", " ", text)

    def expand(match: re.Match[str]) -> str:
        token = match[0]
        splits: list[list[str]] = [[] for _ in range(len(token) + 1)]
        splits[0] = [""]
        for end in range(1, len(token) + 1):
            for start in range(max(0, end - 12), end):
                part = token[start:end]
                if part in known:
                    splits[end].extend(f"{prefix} {part}" for prefix in splits[start][:2])
        return splits[-1][0] if len(splits[-1]) == 1 else " "

    return re.sub(r"(?<![\w/])[0-9]+[A-E]?/[A-Z0-9]+(?:/[A-Z0-9]+)+", expand, text)


def index_pages(pages: list[list[Label]]) -> dict:
    references: dict[str, set[int]] = defaultdict(set)
    xc70_legend: dict[str, set[str]] = defaultdict(set)
    descriptions: dict[str, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    known = {
        token
        for labels in pages
        for label in labels
        for token in label.text.split()
        if re.fullmatch(IDENTIFIER, token)
    }
    catalog = []
    for page, labels in enumerate(pages, 1):
        kind = page_kind(page)
        headings = [label.text for label in labels if label.factory_font and label.y >= 790]
        title = " — ".join(dict.fromkeys(headings))
        catalog.append({"page": page, "kind": kind, "title": title})
        if any(heading in {"Ground connection", "Ground connections"} for heading in headings):
            columns: dict[int, list[Label]] = defaultdict(list)
            for label in labels:
                if label.factory_font:
                    columns[label.y].append(label)
            for row in columns.values():
                ordered = sorted(row, key=lambda label: label.x)
                for identifier, name in pairwise(ordered):
                    match = re.fullmatch(
                        rf"-({IDENTIFIER})(?:[A-Z]?[A-Za-z0-9]*:[A-Za-z0-9]+)?", identifier.text
                    )
                    if (
                        match
                        and re.match(r"^-\s*[A-Za-z0-9]", name.text)
                        and 0 < name.x - identifier.x < 125
                    ):
                        descriptions[match[1]][name.text.lstrip("- ")].add(page)
                        references[match[1]].add(page)
        for label in labels:
            text = separate_callouts(label.text, known)
            if 12 <= page <= 262 and (not label.factory_font or label.y < 790):
                for match in CALLOUT.finditer(text):
                    references[match[1]].add(page)
            name = None
            if label.factory_font:
                if 149 <= page <= 173:
                    terminals = list(TERMINAL.finditer(text))
                    for i, terminal in enumerate(terminals):
                        end = terminals[i + 1].start() if i + 1 < len(terminals) else len(text)
                        named = WIRE_NAME.fullmatch(text[terminal.end() : end].strip())
                        if named:
                            descriptions[terminal[1]][named[1]].add(page)
                            references[terminal[1]].add(page)
                if "List of components" in headings:
                    name = NAME_ROW.fullmatch(text)
                elif page in (40, 42):
                    name = MODULE_ROW.fullmatch(text)
                    if page == 40 and name:
                        xc70_legend[name[1]].update(text.split(maxsplit=1)[0].split("/"))
                elif "Fuses" in headings:
                    name = FUSE_ROW.fullmatch(text)
                if name:
                    designation, description = name.groups()
                    if "Fuses" in headings:
                        # The fuse table can end the same extracted row with via IDs and amps.
                        description = re.sub(
                            rf"(?:\s+{IDENTIFIER})*\s+\d{{1,2}}$|(?:\s+{IDENTIFIER})+$",
                            "",
                            description,
                        )
                    if not re.search(r"[A-Za-z]", description):
                        continue
                    descriptions[designation][description].add(page)
                    references[designation].add(page)
                continue

    components = []
    for designation, found in references.items():
        variants = descriptions[designation]
        # The component list is the primary name source, followed by module legends and fuse tables.
        names = sorted(
            variants, key=lambda n: (264 not in variants[n], not bool({40, 42} & variants[n]), n)
        )
        components.append(
            {
                "designation": designation,
                **(
                    {"xc70_legend_codes": sorted(xc70_legend[designation])}
                    if designation in xc70_legend
                    else {}
                ),
                "description": names[0] if names else "",
                "descriptions": [{"text": name, "pages": sorted(variants[name])} for name in names],
                "pages": sorted(found),
                "schematic_pages": sorted(p for p in found if page_kind(p) == "schematic"),
                "location_pages": sorted(p for p in found if page_kind(p) == "component_location"),
                "description_pages": sorted({p for name in names for p in variants[name]}),
            }
        )
    components.sort(key=lambda c: c["designation"])
    return {"components": components, "page_catalog": catalog}


def page_labels(page) -> list[Label]:
    labels: list[Label] = []

    def visit(text, _cm, tm, font, _size):
        factory = font is not None and "Volvo.Sans." in str(font.get("/BaseFont"))
        for line in text.split("\n"):
            value = factory_text(line) if factory else line.strip()
            if value:
                labels.append(Label(round(tm[4]), round(tm[5]), value, factory))

    page.extract_text(visitor_text=visit)
    return labels


def build_index(path: Path) -> dict:
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != DIGEST:
        raise ValueError("PDF differs from the verified TP 3971202 archival copy")
    reader = importlib.import_module("pypdf").PdfReader(path)
    pages = [page_labels(page) for page in reader.pages]
    if len(pages) != 265 or not any(label.text == "TP 3971202" for label in pages[6]):
        raise ValueError("PDF cover or physical page count differs from TP 3971202")
    return {
        "schema_version": 1,
        "source": {
            "title": TITLE,
            "publication": "TP 3971202",
            "sha256": digest,
            "page_count": len(pages),
            "url": SOURCE,
            "revision_note": "Includes changes introduced through March 2003 (physical PDF page 8).",
            "scope": "Factory reference covering V70, XC70, V70R and XC90. Equipment varies by model and configuration.",
            "coverage": "Searchable designations and factory descriptions present in this archival PDF. A blank description means a drawing label has no matched name. Page numbers refer to the PDF viewer.",
        },
        **index_pages(pages),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    args = parser.parse_args()
    print(json.dumps(build_index(args.pdf), ensure_ascii=False))


if __name__ == "__main__":
    main()
