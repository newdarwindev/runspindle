from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree as ET

from tools import build_accessible_reading_copies as builder


class AccessibleReadingCopiesTests(unittest.TestCase):
    def required_element(self, parent: ET.Element, path: str) -> ET.Element:
        node = parent.find(path)
        if node is None:
            self.fail(f"missing element {path}")
        return node

    def test_combined_paper_links_resolve_without_split_files(self) -> None:
        with TemporaryDirectory() as tmp:
            build = Path(tmp)
            section = build / "runspindle-paperse1.html"
            main = build / "runspindle-paper.html"
            external = "https://example.org/runspindle-paperse1.html#part"
            main.write_text(
                f'<html xmlns="{builder.NS}"><body><h1>Paper</h1>'
                '<a href="runspindle-paperse1.html#part">Section</a>'
                f'<a href="{external}">External</a></body></html>'
            )
            section.write_text(
                f'<html xmlns="{builder.NS}"><body><h3 id="part">Part</h3>'
                '<a href="#part">Here</a>'
                '<a href="runspindle-paperli1.html#ref">Citation</a></body></html>'
            )
            (build / "runspindle-paperli1.html").write_text(
                f'<html xmlns="{builder.NS}"><body><p id="ref">Ref</p></body></html>'
            )
            original = {p: p.read_bytes() for p in build.iterdir()}
            root, _ = builder.paper_document(build, "Paper")
            self.assertEqual(
                [a.get("href") for a in root.iter(builder.tag("a"))],
                ["#part", external, "#part", "#ref"],
            )
            self.assertEqual(original, {p: p.read_bytes() for p in build.iterdir()})
            builder.verify_document(root, build / "index.html")
            section.write_text(section.read_text().replace("#ref", "#absent"))
            broken, _ = builder.paper_document(build, "Paper")
            with self.assertRaisesRegex(ValueError, "broken in-page link"):
                builder.verify_document(broken, build / "index.html")

    def test_retained_copy_rejects_uncombined_paper_links(self) -> None:
        for href in (
            "runspindle-paperse1.html#topic",
            "./runspindle-paperli1.html#topic",
            "runspindle-paper.html",
        ):
            with self.subTest(href=href):
                root = ET.fromstring(
                    f'<html xmlns="{builder.NS}"><body><h1 id="topic">Paper</h1>'
                    f'<a href="{href}">Topic</a></body></html>'
                )
                with self.assertRaisesRegex(ValueError, "stale split-page link"):
                    builder.verify_document(root, Path("index.html"))

    def test_serialization_preserves_trailing_text_whitespace(self) -> None:
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / "index.html"
            root = ET.fromstring(
                f'<html xmlns="{builder.NS}"><head/><body><h1>Title</h1>'
                '<a id="target" />after'
                "<p>café  \n<em>inline</em>\t\nnext</p>"
                "<pre> literal  \n next</pre><code>code\t\n</code>"
                "<textarea>input  \n</textarea></body></html>"
            )
            body = self.required_element(root, builder.tag("body"))
            expected = list(body.itertext())
            builder.write_document(root, output, "")
            raw = output.read_text(encoding="utf-8")
            self.assertNotRegex(raw, r"(?m)[ \t]+$")
            self.assertIn('<a id="target"></a>after', raw)
            parsed = builder.parse_html(output)
            actual = self.required_element(parsed, builder.tag("body"))
            self.assertEqual(list(actual.itertext()), expected)

    def test_reading_copies_preserve_utf8_text(self) -> None:
        for name in builder.ARTIFACTS:
            with self.subTest(artifact=name):
                path = builder.OUTPUT / name / "index.html"
                raw = path.read_text(encoding="utf-8")
                expected = ET.fromstring(raw.split("\n", 1)[1])
                self.assertEqual(
                    list(builder.parse_html(path).itertext()), list(expected.itertext())
                )

    def test_current_generated_copies_reparse_and_have_no_empty_layout_rows(
        self,
    ) -> None:
        for name in builder.ARTIFACTS:
            with self.subTest(artifact=name):
                output = builder.OUTPUT / name / "index.html"
                root = builder.parse_html(output)
                builder.verify_document(root, output)

    def test_current_review_status_binds_current_and_historical_hashes(self) -> None:
        receipt_path = builder.OUTPUT / "receipt.json"
        status_path = builder.OUTPUT / "screen-reader-review-status-20261208.json"
        previous_path = builder.OUTPUT / "screen-reader-review-20261208.json"
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        status = json.loads(status_path.read_text(encoding="utf-8"))
        previous = json.loads(previous_path.read_text(encoding="utf-8"))

        self.assertEqual(receipt["screen_reader_review"], "not_run")
        self.assertEqual(
            receipt["owner_baseline_and_publication_approval"], "not_inferred"
        )
        self.assertEqual(
            status["manual_screen_reader_status"], "not_run_for_current_output_hashes"
        )
        self.assertFalse(status["previous_review"]["applies_to_current_outputs"])
        self.assertEqual(
            status["previous_review"]["sha256"],
            hashlib.sha256(previous_path.read_bytes()).hexdigest(),
        )
        for name, artifact in receipt["artifacts"].items():
            key = artifact["source_id"]
            output = builder.OUTPUT / name / "index.html"
            digest = hashlib.sha256(output.read_bytes()).hexdigest()
            self.assertEqual(artifact["output_bytes"], output.stat().st_size)
            if name in ("argument", "fleet"):
                root = builder.parse_html(output)
                before = ET.tostring(root)
                counts = builder.normalize_deck_tables(root, name)
                self.assertEqual(counts, (artifact["tables"], artifact["header_cells"]))
                self.assertEqual(ET.tostring(root), before)
            self.assertEqual(artifact["output_sha256"], digest)
            self.assertEqual(status["current_outputs"][key]["sha256"], digest)
            self.assertNotEqual(previous["artifacts"][key]["sha256"], digest)

    def test_cost_definitions_have_only_row_headers_in_both_decks(self) -> None:
        tag = builder.tag
        pairs = [
            ("M,T", "Model and tool costs"),
            ("H,V", "Human task effort and independent verification"),
            ("K,R", "Maintenance/support and recovery/repair"),
            ("F", "Fixed cost allocated to the period, including setup"),
            ("A", "Independently accepted, authorized completions in that period"),
        ]
        for name, number in (("argument", 8), ("fleet", 10)):
            with self.subTest(deck=name):
                root = builder.parse_html(builder.OUTPUT / name / "index.html")
                section = self.required_element(
                    root,
                    f".//{tag('section')}[@aria-labelledby='{name}-slide-{number}']",
                )
                title = builder.text_content(self.required_element(section, tag("h2")))
                self.assertEqual(title, "Cost of accepted work")
                (table,) = section.iter(tag("table"))
                # Recreate TeX4ht's all-data cells from the retained table.
                raw = ET.Element(tag("html"))
                body = ET.SubElement(raw, tag("body"))
                for _ in range(number):
                    slide = ET.SubElement(body, tag("div"), {"class": "slide"})
                ET.SubElement(
                    slide, tag("span"), {"class": "ec-lmssbx-10x-x-144"}
                ).text = title
                slide.append(table)
                for row in table.findall(tag("tr")):
                    for cell in row:
                        cell.tag = tag("td")
                        cell.attrib.pop("scope", None)
                with patch.object(builder, "parse_html", return_value=raw):
                    builder.deck_document(builder.OUTPUT, name, builder.ARTIFACTS[name])
                rows = table.findall(tag("tr"))
                self.assertEqual(
                    [tuple(map(builder.text_content, row)) for row in rows], pairs
                )
                for label, definition in rows:
                    self.assertEqual(
                        (label.tag, label.get("scope")), (tag("th"), "row")
                    )
                    self.assertEqual(
                        (definition.tag, definition.get("scope")), (tag("td"), None)
                    )

    def test_cost_table_rejects_placement_and_shape_drift(self) -> None:
        tag = builder.tag
        for fault in (
            "moved",
            "duplicate",
            "missing pair",
            "extra cell",
            "wrong symbol",
        ):
            with self.subTest(fault=fault):
                root = builder.parse_html(builder.OUTPUT / "argument/index.html")
                section = list(root.iter(tag("section")))[7]
                (table,) = section.iter(tag("table"))
                row = self.required_element(table, tag("tr"))
                if fault == "moved":
                    self.required_element(section, tag("h2")).text = "Other"
                elif fault == "duplicate":
                    ET.SubElement(section, tag("table"))
                elif fault == "missing pair":
                    table.remove(row)
                elif fault == "extra cell":
                    ET.SubElement(row, tag("td")).text = "Extra"
                else:
                    row[0].text = "Wrong"
                with self.assertRaisesRegex(ValueError, "economics"):
                    builder.normalize_deck_tables(root, "argument")

    def test_table_semantics_removes_layout_rows_and_keeps_data_rows(self) -> None:
        table = ET.Element(builder.tag("table"))
        ET.SubElement(table, builder.tag("tr"))
        header = ET.SubElement(table, builder.tag("tr"))
        ET.SubElement(header, builder.tag("td")).text = "Category"
        ET.SubElement(header, builder.tag("td")).text = "Meaning"
        spacer = ET.SubElement(table, builder.tag("tr"), {"class": "hline"})
        ET.SubElement(ET.SubElement(spacer, builder.tag("td")), builder.tag("hr"))
        data = ET.SubElement(table, builder.tag("tr"))
        ET.SubElement(data, builder.tag("td")).text = "Task"
        ET.SubElement(data, builder.tag("td")).text = "Authorized work"

        header_count = builder.table_semantics(table, "Example table")

        self.assertEqual(header_count, 2)
        rows = [node for node in list(table) if node.tag == builder.tag("tr")]
        self.assertEqual(len(rows), 2)
        self.assertEqual(builder.text_content(rows[0]), "CategoryMeaning")
        self.assertEqual(rows[0][0].tag, builder.tag("th"))
        self.assertEqual(rows[0][1].get("scope"), "col")
        self.assertEqual(rows[1][0].get("scope"), "row")
        self.assertEqual(table.get("aria-label"), "Example table")

    def test_alt_text_keeps_nontext_image_rows(self) -> None:
        row = ET.Element(builder.tag("tr"))
        cell = ET.SubElement(row, builder.tag("td"))
        ET.SubElement(cell, builder.tag("img"), {"alt": "Diagram summary"})

        self.assertTrue(builder.accessible_content(cell))

    def test_verify_document_rejects_empty_layout_rows(self) -> None:
        root = ET.Element(builder.tag("html"))
        body = ET.SubElement(root, builder.tag("body"))
        ET.SubElement(body, builder.tag("h1")).text = "Title"
        table = ET.SubElement(body, builder.tag("table"), {"aria-label": "Table"})
        row = ET.SubElement(table, builder.tag("tr"))
        ET.SubElement(row, builder.tag("th"), {"scope": "col"}).text = "Value"
        ET.SubElement(table, builder.tag("tr"))

        with self.assertRaisesRegex(ValueError, "empty layout row"):
            builder.verify_document(root, builder.OUTPUT / "paper/index.html")

    def test_verify_document_rejects_empty_cells(self) -> None:
        root = ET.Element(builder.tag("html"))
        body = ET.SubElement(root, builder.tag("body"))
        ET.SubElement(body, builder.tag("h1")).text = "Title"
        table = ET.SubElement(body, builder.tag("table"), {"aria-label": "Table"})
        header = ET.SubElement(table, builder.tag("tr"))
        ET.SubElement(header, builder.tag("th"), {"scope": "col"}).text = "Value"
        row = ET.SubElement(table, builder.tag("tr"))
        ET.SubElement(row, builder.tag("td")).text = "known"
        ET.SubElement(row, builder.tag("td"))

        with self.assertRaisesRegex(ValueError, "empty cell"):
            builder.verify_document(root, builder.OUTPUT / "paper/index.html")


if __name__ == "__main__":
    unittest.main()
