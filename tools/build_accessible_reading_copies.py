#!/usr/bin/env python3
"""Build source-bound semantic HTML reading copies for the three TeX candidates.

TeX4ht performs TeX interpretation; this script fixes its heading/table semantics
and binds the outputs to the exact authored inputs. The HTML is a draft until an
actual screen-reader review is recorded.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict
from urllib.parse import unquote
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
MARKETING = ROOT / "docs/marketing"
OUTPUT = MARKETING / "accessibility"
NS = "http://www.w3.org/1999/xhtml"
ET.register_namespace("", NS)


class SourceSpec(TypedDict):
    source: str
    files: list[str]
    title: str
    source_id: str


class ArtifactSpec(SourceSpec, total=False):
    subtitle: str
    economics_slide: int


ARTIFACTS: dict[str, ArtifactSpec] = {
    "paper": {
        "source": "runspindle-paper.tex",
        "files": [
            "runspindle-paper.tex",
            "paper/diagrams/comparison-contract.tex",
            "paper/diagrams/stop-triage.tex",
            "paper/diagrams/effort-ledger.tex",
            "paper/diagrams/workflow-boundaries.tex",
            "paper/diagrams/evaluation-register.tex",
        ],
        "title": "Runspindle: Testing Maintained Workflows Under Explicit Authority",
        "source_id": "SRC-002",
    },
    "argument": {
        "source": "argument.tex",
        "economics_slide": 8,
        "files": [
            "argument.tex",
            "presentations/style.tex",
            "presentations/shared/accepted-work.tex",
            "presentations/shared/diagnosis.tex",
            "presentations/shared/effort.tex",
            "presentations/shared/market.tex",
            "presentations/shared/economics.tex",
            "presentations/shared/durability.tex",
            "presentations/shared/references.tex",
            "presentations/argument/mechanism.tex",
            "presentations/argument/comparison.tex",
            "presentations/argument/evidence.tex",
        ],
        "title": "Runspindle: Authorized Work",
        "subtitle": "A testable case for task-specific integration",
        "source_id": "SRC-003",
    },
    "fleet": {
        "source": "fleet.tex",
        "economics_slide": 10,
        "files": [
            "fleet.tex",
            "presentations/style.tex",
            "presentations/shared/accepted-work.tex",
            "presentations/shared/diagnosis.tex",
            "presentations/shared/effort.tex",
            "presentations/shared/market.tex",
            "presentations/shared/economics.tex",
            "presentations/shared/durability.tex",
            "presentations/shared/references.tex",
            "presentations/fleet/mechanism.tex",
            "presentations/fleet/comparison.tex",
            "presentations/fleet/evidence.tex",
        ],
        "title": "Runspindle: Fleet Boundaries",
        "subtitle": "Native identity, observation and human control",
        "source_id": "SRC-004",
    },
}

EQUATION_DESCRIPTION = (
    "Cost identity: C equals model cost plus tool cost plus human task effort, "
    "independent verification, maintenance, recovery and allocated fixed cost. "
    "Unit cost U equals C divided by A only when A is greater than zero. "
    "When A is zero, U is undefined, including when C is zero."
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tag(name: str) -> str:
    return f"{{{NS}}}{name}"


def element(parent: ET.Element, name: str, text: str = "", **attrs: str) -> ET.Element:
    node = ET.SubElement(parent, tag(name), attrs)
    node.text = text
    return node


def clean_ids(raw: str) -> str:
    # TeX4ht's overlay anchors contain ``<1>`` in otherwise valid XHTML IDs.
    return re.sub(r"<([0-9]+)>", r"-\1-", raw)


def parse_html(path: Path, *, encoding: str = "utf-8") -> ET.Element:
    # Retained HTML is UTF-8. Raw TeX4ht files use Latin-1.
    raw = path.read_text(encoding=encoding)
    raw = re.sub(r"\A\s*<!doctype\s+html\s*>\s*", "", raw, count=1, flags=re.I)
    return ET.fromstring(clean_ids(raw))


def text_content(node: ET.Element) -> str:
    return " ".join("".join(node.itertext()).split())


def accessible_content(node: ET.Element) -> bool:
    if text_content(node):
        return True
    return any(image.get("alt", "").strip() for image in node.iter(tag("img")))


def children_named(node: ET.Element, name: str) -> list[ET.Element]:
    return list(node.iter(tag(name)))


def table_semantics(table: ET.Element, label: str, *, definitions: bool = False) -> int:
    """Normalize cells and return the receipt's column-header count."""
    rows = [node for node in list(table) if node.tag == tag("tr")]
    nonempty = [
        row
        for row in rows
        if any(
            accessible_content(cell)
            for cell in list(row)
            if cell.tag in (tag("td"), tag("th"))
        )
    ]
    if not nonempty and not definitions:
        return 0
    for row in rows:
        if row not in nonempty:
            table.remove(row)
    table.set("aria-label", label)
    table.set("role", "table")
    if definitions:
        # presentations/shared/economics.tex has five pairs and no heading row.
        symbols = ("M,T", "H,V", "K,R", "F", "A")
        if len(nonempty) != len(symbols):
            raise ValueError("unexpected economics row count")
        for row, symbol in zip(nonempty, symbols):
            if (
                len(row) != 2
                or text_content(row[0]) != symbol
                or any(
                    cell.tag not in (tag("td"), tag("th"))
                    or not text_content(cell)
                    or cell.get("rowspan", "1") != "1"
                    or cell.get("colspan", "1") != "1"
                    for cell in row
                )
            ):
                raise ValueError("unexpected economics definition pair")
            row[0].tag = tag("th")
            row[0].set("scope", "row")
            row[1].tag = tag("td")
            row[1].attrib.pop("scope", None)
        return 0
    header = nonempty[0]
    header_cells = [cell for cell in list(header) if cell.tag in (tag("td"), tag("th"))]
    for cell in header_cells:
        cell.tag = tag("th")
        cell.set("scope", "col")
    for row in nonempty[1:]:
        cells = [cell for cell in list(row) if cell.tag in (tag("td"), tag("th"))]
        if len(cells) > 1 and text_content(cells[0]):
            cells[0].tag = tag("th")
            cells[0].set("scope", "row")
    return len(header_cells)


def deduplicate_ids(root: ET.Element) -> None:
    seen: set[str] = set()
    for parent in root.iter():
        for node in list(parent):
            value = node.get("id")
            if not value:
                continue
            if value not in seen:
                seen.add(value)
                continue
            if node.tag == tag("a") and not node.get("href") and not text_content(node):
                parent.remove(node)
                continue
            suffix = 2
            candidate = f"{value}-{suffix}"
            while candidate in seen:
                suffix += 1
                candidate = f"{value}-{suffix}"
            node.set("id", candidate)
            seen.add(candidate)


def verify_document(root: ET.Element, output: Path) -> None:
    headings = [
        node for node in root.iter() if node.tag in (tag("h1"), tag("h2"), tag("h3"))
    ]
    if not headings or headings[0].tag != tag("h1"):
        raise ValueError("reading copy must begin with one document h1")
    if any(not text_content(node) for node in headings):
        raise ValueError("reading copy contains an empty heading")
    ids = [node.get("id") for node in root.iter() if node.get("id")]
    if len(ids) != len(set(ids)):
        raise ValueError("reading copy contains duplicate IDs")
    id_set = set(ids)
    for link in root.iter(tag("a")):
        href = link.get("href", "")
        # A retained reading copy must work without TeX4ht's temporary pages.
        filename = unquote(href.partition("#")[0].partition("?")[0])
        if re.fullmatch(r"(?:\./)?runspindle-paper(?:(?:se|li)\d+)?\.html", filename):
            raise ValueError(f"stale split-page link: {href}")
        if href.startswith("#") and unquote(href[1:]) not in id_set:
            raise ValueError(f"broken in-page link: {href}")
        if href and not text_content(link):
            raise ValueError(f"unnamed link: {href}")
    for table in root.iter(tag("table")):
        if not table.get("aria-label") or not any(
            node.tag == tag("th") for node in table.iter()
        ):
            raise ValueError("every table needs an accessible name and header cells")
        if any(
            node.get("scope") not in ("col", "row") for node in table.iter(tag("th"))
        ):
            raise ValueError("every table header needs an explicit row or column scope")
        if any(
            not any(
                accessible_content(cell)
                for cell in list(row)
                if cell.tag in (tag("td"), tag("th"))
            )
            for row in (node for node in list(table) if node.tag == tag("tr"))
        ):
            raise ValueError("table contains an empty layout row")
        if any(
            not accessible_content(cell)
            for row in (node for node in list(table) if node.tag == tag("tr"))
            for cell in list(row)
            if cell.tag in (tag("td"), tag("th"))
        ):
            raise ValueError("table contains an empty cell")
    for image in root.iter(tag("img")):
        if not image.get("alt"):
            raise ValueError("non-decorative image lacks alternative text")
        source = image.get("src", "")
        if source and not (output.parent / source).is_file():
            raise ValueError(f"missing local image asset: {source}")


def clean_navigation(body: ET.Element) -> None:
    for node in list(body.iter()):
        if node.tag == tag("div") and "crosslinks" in node.get("class", "").split():
            parent = next((p for p in body.iter() if node in list(p)), None)
            if parent is not None:
                parent.remove(node)


def paper_document(build: Path, title: str) -> tuple[ET.Element, dict[str, int]]:
    base = "runspindle-paper"
    main = parse_html(build / f"{base}.html", encoding="latin-1")
    body = main.find(tag("body"))
    if body is None:
        raise ValueError("missing document body")
    page_title = body.find(tag("h1"))
    if page_title is not None:
        page_title.text = title
    chunks = [build / f"{base}.html"]
    chunks.extend(sorted(build.glob(f"{base}se*.html")))
    chunks.extend(sorted(build.glob(f"{base}li*.html")))
    for chunk in chunks[1:]:
        other = parse_html(chunk, encoding="latin-1").find(tag("body"))
        if other is None:
            raise ValueError(f"missing body in {chunk.name}")
        for node in list(other):
            body.append(node)
    clean_navigation(body)
    # Only the combined copy loses the TeX4ht chunk filenames. The document
    # verifier checks that each resulting fragment resolves to a unique ID.
    chunk_names = {chunk.name for chunk in chunks}
    for link in body.iter(tag("a")):
        filename, separator, fragment = link.get("href", "").partition("#")
        if separator and filename in chunk_names:
            link.set("href", "#" + fragment)
    for heading in list(body.iter(tag("h3"))):
        heading.tag = tag("h2")
    tables = 0
    headers = 0
    for table in children_named(body, "table"):
        wrapper = next((p for p in body.iter() if table in list(p)), None)
        caption = ""
        if wrapper is not None:
            figure = next(
                (
                    p
                    for p in body.iter(tag("div"))
                    if wrapper in list(p) and "figure" in p.get("class", "").split()
                ),
                None,
            )
            if figure is not None:
                caption = next(
                    (
                        text_content(x)
                        for x in figure.iter(tag("div"))
                        if "caption" in x.get("class", "").split() and text_content(x)
                    ),
                    "",
                )
        label = caption or f"Diagram or data table {tables + 1} in the research paper"
        headers += table_semantics(table, label)
        tables += 1
    return main, {"tables": tables, "header_cells": headers, "chunks": len(chunks)}


def normalize_deck_tables(root: ET.Element, name: str) -> tuple[int, int]:
    expected = ARTIFACTS[name].get("economics_slide")
    if expected is None or expected < 1:
        raise ValueError("missing or invalid economics slide number")
    sections = children_named(root, "section")
    if len(sections) < expected:
        raise ValueError("missing economics slide")
    tables = headers = 0
    for number, section in enumerate(sections, start=1):
        heading = section.find(tag("h2"))
        if heading is None or heading.get("id") != section.get("aria-labelledby"):
            raise ValueError("missing or unbound slide heading")
        title = text_content(heading)
        definitions = number == expected
        items = children_named(section, "table")
        if (title == "Cost of accepted work") != definitions or (
            definitions
            and (
                len(items) != 1
                or section.get("aria-labelledby") != f"{name}-slide-{number}"
            )
        ):
            raise ValueError("unexpected economics table placement")
        for table in items:
            headers += table_semantics(table, f"{title} table", definitions=definitions)
            tables += 1
    return tables, headers


def deck_document(
    build: Path, name: str, spec: ArtifactSpec
) -> tuple[ET.Element, dict[str, int]]:
    root = parse_html(build / f"{name}.html", encoding="latin-1")
    body = root.find(tag("body"))
    if body is None:
        raise ValueError("missing document body")
    original = list(body)
    for node in original:
        body.remove(node)
    h1 = element(body, "h1", spec["title"])
    h1.set("id", f"{name}-title")
    subtitle_text = spec.get("subtitle")
    if subtitle_text is None:
        raise ValueError(f"missing subtitle for {name}")
    subtitle = element(body, "p", subtitle_text, **{"class": "subtitle"})
    subtitle.set("class", "subtitle")
    slides = [
        node
        for node in original
        if node.tag == tag("div") and "slide" in node.get("class", "").split()
    ]
    for number, slide in enumerate(slides, start=1):
        title_spans = [
            node
            for node in slide.iter(tag("span"))
            if "ec-lmssbx-10x-x-144" in node.get("class", "").split()
        ]
        title = " ".join(text_content(node) for node in title_spans).strip()
        if number == 1:
            title = "Opening"
        section = ET.Element(
            tag("section"), {"aria-labelledby": f"{name}-slide-{number}"}
        )
        heading = element(
            section, "h2", title or f"Slide {number}", id=f"{name}-slide-{number}"
        )
        heading.tail = "\n"
        for span in title_spans:
            parent = next((p for p in slide.iter() if span in list(p)), None)
            if parent is not None:
                parent.remove(span)
        for old_heading in list(slide.iter(tag("h2"))):
            if "frametitle" in old_heading.get("class", "").split():
                parent = next((p for p in slide.iter() if old_heading in list(p)), None)
                if parent is not None:
                    parent.remove(old_heading)
        for image in children_named(slide, "img"):
            image.set("role", "img")
            image.set("alt", EQUATION_DESCRIPTION)
        for child in list(slide):
            slide.remove(child)
            section.append(child)
        body.append(section)
    if not slides:
        raise ValueError(f"TeX4ht produced no slide containers for {name}")
    tables, headers = normalize_deck_tables(root, name)
    return root, {"slides": len(slides), "tables": tables, "header_cells": headers}


def write_document(root: ET.Element, path: Path, css: str) -> None:
    head = root.find(tag("head"))
    body = root.find(tag("body"))
    if head is None or body is None:
        raise ValueError("missing document head or body")
    deduplicate_ids(root)
    for child in list(head):
        head.remove(child)
    heading = body.find(tag("h1"))
    if heading is None:
        heading = body.find(tag("h2"))
    element(
        head,
        "title",
        text_content(heading) if heading is not None else "Accessible reading copy",
    )
    meta = element(head, "meta")
    meta.set("charset", "utf-8")
    viewport = element(head, "meta")
    viewport.set("name", "viewport")
    viewport.set("content", "width=device-width, initial-scale=1")
    element(head, "style", css)
    verify_document(root, path)
    markup = ET.tostring(root, encoding="unicode", method="xml")
    # HTML parsers ignore the self-closing slash on empty target anchors.
    markup = re.sub(r"<a\b([^<>]*) />", r"<a\1></a>", markup)
    # Keep the exact parsed text without leaving trailing whitespace in Git.
    # Raw text in style and script elements does not decode character references.
    markup = re.sub(
        r"<(style|script)\b.*?</\1>|[ \t](?=\n|\Z)",
        lambda m: m[0] if m[1] else f"&#{ord(m[0])};",
        markup,
        flags=re.DOTALL | re.IGNORECASE,
    )
    path.write_text("<!doctype html>\n" + markup + "\n", encoding="utf-8")


def main() -> int:
    htlatex = shutil.which("htlatex")
    dvisvgm = shutil.which("dvisvgm")
    if not htlatex or not dvisvgm:
        print("requires TeX4ht htlatex and dvisvgm", file=sys.stderr)
        return 2
    build_base = Path("/srv/builds/cargo")
    build_base.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["TEXINPUTS"] = str(MARKETING / "") + "//:" + env.get("TEXINPUTS", "")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    css = """
body{overflow-wrap:anywhere;max-width:70rem;margin:0 auto;padding:2rem 1.25rem;font:1.08rem/1.65 system-ui,sans-serif;color:#172b3a;background:#fff}
h1{font-size:2.25rem;line-height:1.15}h2{margin:2.2rem 0 .7rem;line-height:1.25}
section{border-top:1px solid #cad5dd;margin-top:1.5rem;padding-top:.8rem}
.subtitle{font-size:1.25rem;color:#405568}table{border-collapse:collapse;margin:1rem 0;max-width:100%;display:block;overflow-x:auto}
th,td{border:1px solid #8ba0ad;padding:.45rem .65rem;text-align:left;vertical-align:top}
th{background:#eef3f6}img{max-width:100%;height:auto}.visually-hidden{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}
"""
    receipt: dict[str, object] = {
        "schema_version": 1,
        "classification": "draft_accessible_reading_copy",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "composition_head": subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip(),
        "build_command": "htlatex <source> xhtml,2,svg",
        "converter": {"htlatex": htlatex, "dvisvgm": dvisvgm},
        "artifacts": {},
        "screen_reader_review": "not_run",
        "owner_baseline_and_publication_approval": "not_inferred",
    }
    with tempfile.TemporaryDirectory(
        prefix="runspindle-accessible-html-", dir=build_base
    ) as scratch:
        build = Path(scratch)
        results: dict[str, dict[str, object]] = {}
        for name, spec in ARTIFACTS.items():
            source = MARKETING / spec["source"]
            run = subprocess.run(
                [htlatex, str(source), "xhtml,2,svg", "", ""],
                cwd=build,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=180,
                check=False,
            )
            if run.returncode:
                print(run.stdout[-5000:], file=sys.stderr)
                return run.returncode
            if name == "paper":
                root, counts = paper_document(build, spec["title"])
            else:
                root, counts = deck_document(build, name, spec)
            outdir = OUTPUT / name
            outdir.mkdir(parents=True, exist_ok=True)
            for svg in build.glob(f"{name}*.svg"):
                shutil.copy2(svg, outdir / svg.name)
            out = outdir / "index.html"
            write_document(root, out, css)
            results[name] = {
                **counts,
                "output_bytes": out.stat().st_size,
                "output_sha256": sha256(out),
                "source_files": {
                    path: sha256(MARKETING / path) for path in spec["files"]
                },
                "source_id": spec["source_id"],
            }
        receipt["artifacts"] = results
    (OUTPUT / "receipt.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
