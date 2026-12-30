import json
from io import BytesIO
from zipfile import ZipFile
from openpyxl import Workbook
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fault_evaluation import evaluate, fixture, replace
from workflow import analyze_archive, audit_workflow, main, write_json
from ingest import HEADERS, WORKBOOK, sha256
from quality_checks import profile_rows
from contracts import audit_rows


class WorkflowTests(unittest.TestCase):
    def test_one_pass_matches_original_aggregators(self):
        rows = fixture() + [fixture()[0]]
        report, refs = audit_workflow(iter(rows))
        self.assertEqual(report["quality"], profile_rows(rows))
        self.assertEqual(report["contract"], audit_rows(rows))
        self.assertEqual(report["workflow"]["rows_by_highest_severity"],
                         {"pass": 4, "warning": 1, "block": 0})
        self.assertEqual(refs, [])

    def test_block_overrides_repeat_and_optional_warning(self):
        rows = fixture()
        bad = replace(replace(rows[0], 3, "2"), 6, None)
        report, refs = audit_workflow([bad, bad] + rows[1:])
        self.assertEqual(report["workflow"]["rows_by_highest_severity"],
                         {"pass": 3, "warning": 0, "block": 2})
        self.assertEqual(refs, [
            {"worksheet_row": 2, "blocking_rules": ["quantity_invalid_integer"]},
            {"worksheet_row": 3, "blocking_rules": ["quantity_invalid_integer"]},
        ])
        self.assertNotIn("CustomerID", json.dumps(refs))

    def test_clean_control(self):
        report, refs = audit_workflow(fixture())
        self.assertEqual(report["workflow"]["incident_status"], "clear")
        self.assertEqual(report["workflow"]["incidents"], [])
        self.assertEqual(refs, [])

    def test_fault_matrix(self):
        result = evaluate()
        self.assertEqual(result["total"], 7)
        self.assertEqual(result["passed"], 7, result)

    def test_cli_rejects_source_as_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.zip"
            source.write_bytes(b"not to overwrite")
            with self.assertRaises(SystemExit):
                main([str(source), "--report", str(source)])
            self.assertEqual(source.read_bytes(), b"not to overwrite")

    def test_cli_failed_audit_does_not_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive, report, quarantine = (Path(tmp) / name for name in ("raw.zip", "report.json", "local.json"))
            report.write_text("earlier report")
            with patch("workflow.analyze_archive", side_effect=ValueError("bad source")):
                with self.assertRaises(ValueError):
                    main([str(archive), "--report", str(report), "--quarantine", str(quarantine)])
            self.assertEqual(report.read_text(), "earlier report")
            self.assertFalse(quarantine.exists())

    def test_archive_workflow_and_row_references(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "fixture.zip"
            workbook = Workbook()
            worksheet = workbook.active
            worksheet.append(HEADERS)
            rows = fixture()
            worksheet.append(rows[0])
            worksheet.append(replace(rows[1], 3, "bad"))
            payload = BytesIO()
            workbook.save(payload)
            workbook.close()
            with ZipFile(raw, "w") as archive:
                archive.writestr(WORKBOOK, payload.getvalue())
            fingerprint = sha256(raw)
            report, refs = analyze_archive(raw, expected_sha=fingerprint, expected_rows=2)
            self.assertEqual(refs, [{"worksheet_row": 3,
                                    "blocking_rules": ["quantity_invalid_integer"]}])
            self.assertEqual(report["source"]["archive_sha256"], fingerprint)
            self.assertEqual(sha256(raw), fingerprint)
            with self.assertRaises(ValueError):
                analyze_archive(raw, expected_sha=fingerprint, expected_rows=3)

    def test_atomic_json_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "reports" / "out.json"
            write_json(target, {"foo": 1})
            self.assertEqual(json.loads(target.read_text()), {"foo": 1})
            with self.assertRaises(ValueError):
                write_json(target, {"bad": float("nan")})
            self.assertEqual(json.loads(target.read_text()), {"foo": 1})
            self.assertEqual(list(target.parent.iterdir()), [target])


if __name__ == "__main__":
    unittest.main()
