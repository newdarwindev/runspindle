from __future__ import annotations

import hashlib
import json
import unittest
from xml.etree import ElementTree as ET

from tools import build_accessible_reading_copies as builder


class AccessibleReadingCopiesTests(unittest.TestCase):
    def test_current_generated_copies_reparse_and_have_no_empty_layout_rows(self) -> None:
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
        self.assertFalse(status["previous_review"]["applies_to_current_outputs"])
        self.assertEqual(
            status["previous_review"]["sha256"],
            hashlib.sha256(previous_path.read_bytes()).hexdigest(),
        )
        for name, artifact in receipt["artifacts"].items():
            key = artifact["source_id"]
            output = builder.OUTPUT / name / "index.html"
            digest = hashlib.sha256(output.read_bytes()).hexdigest()
            self.assertEqual(artifact["output_sha256"], digest)
            self.assertEqual(status["current_outputs"][key]["sha256"], digest)
            self.assertNotEqual(previous["artifacts"][key]["sha256"], digest)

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
