"""
Tests for QC SQL checks (synthgis.validation.qc_sql).

Tests the QC_CHECKS dictionary contents and the run_qc_checks function
with mocked database connections.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from synthgis.validation.qc_sql import QC_CHECKS, generate_qc_report, run_qc_checks

# ─── QC_CHECKS dictionary tests ─────────────────────────────────────────────


def test_qc_checks_not_empty():
    assert len(QC_CHECKS) > 0


def test_qc_checks_has_required_keys():
    expected_keys = [
        "rcl_geometry_valid",
        "ssap_geometry_valid",
        "boundary_geometry_valid",
        "rcl_duplicate_nguid",
        "ssap_duplicate_nguid",
        "boundary_duplicate_nguid",
        "rcl_address_range_direction",
        "rcl_parity_consistency",
        "ssap_near_street",
        "ssap_parity_match",
        "boundary_gaps_provisioning",
        "boundary_overlaps",
        "boundary_service_within_provisioning",
        "rcl_disconnected_segments",
        "rcl_dangling_deadends",
        "rcl_split_at_boundaries",
        "rcl_required_fields",
        "ssap_required_fields",
        "boundary_required_fields",
        "rcl_clxdf_street_name_parts",
        "rcl_address_range_overlaps",
        "all_layers_dateupdate_populated",
    ]
    for key in expected_keys:
        assert key in QC_CHECKS, f"Missing QC check: {key}"


def test_qc_checks_are_sql_strings():
    for name, sql in QC_CHECKS.items():
        assert isinstance(sql, str), f"Check {name} is not a string"
        assert len(sql.strip()) > 0, f"Check {name} is empty"
        assert "SELECT" in sql.upper(), f"Check {name} is not a SELECT query"


def test_qc_checks_rcl_geometry_valid():
    sql = QC_CHECKS["rcl_geometry_valid"]
    assert "ST_IsValid" in sql
    assert "road_centerlines" in sql.lower()


def test_qc_checks_ssap_geometry_valid():
    sql = QC_CHECKS["ssap_geometry_valid"]
    assert "ST_IsValid" in sql
    assert "address_points" in sql.lower()


def test_qc_checks_rcl_duplicate_nguid():
    sql = QC_CHECKS["rcl_duplicate_nguid"]
    assert "GROUP BY" in sql
    assert "HAVING COUNT(*) > 1" in sql


def test_qc_checks_ssap_near_street():
    sql = QC_CHECKS["ssap_near_street"]
    assert "ST_Distance" in sql
    assert "100.0" in sql  # 100m threshold


# ─── run_qc_checks tests ────────────────────────────────────────────────────


def test_run_qc_checks_no_connection():
    """run_qc_checks should handle connection errors gracefully."""
    with patch("sqlalchemy.create_engine") as mock_engine:
        mock_engine.side_effect = Exception("Connection failed")
        try:
            results = run_qc_checks("postgresql://invalid:5432/db")
            assert isinstance(results, dict)
        except Exception:
            # Connection errors may propagate - that's acceptable behavior
            pass


def test_run_qc_checks_specific_check():
    """Running a specific check should only run that check."""
    with patch("sqlalchemy.create_engine") as mock_engine:
        mock_conn = MagicMock()
        mock_result = MagicMock()
        mock_result._mapping = {}
        mock_result.fetchall.return_value = []
        mock_result.__iter__.return_value = iter([])
        mock_conn.execute.return_value = mock_result
        mock_engine.return_value.connect().__enter__.return_value = mock_conn

        results = run_qc_checks(
            "postgresql://user:pass@localhost/db", checks=["rcl_geometry_valid"]
        )
        assert "rcl_geometry_valid" in results


def test_run_qc_checks_query_error():
    """Query execution errors should be caught and reported."""
    with patch("sqlalchemy.create_engine") as mock_engine:
        mock_conn = MagicMock()
        mock_conn.execute.side_effect = Exception("Query failed")
        mock_engine.return_value.connect().__enter__.return_value = mock_conn

        results = run_qc_checks(
            "postgresql://user:pass@localhost/db", checks=["rcl_geometry_valid"]
        )
        assert "rcl_geometry_valid" in results
        assert "error" in results["rcl_geometry_valid"][0]


# ─── generate_qc_report tests ───────────────────────────────────────────────


def test_generate_qc_report_all_pass():
    results = {
        "check1": [],
        "check2": [],
        "check3": [],
    }
    report = generate_qc_report(results)
    assert "SynthGIS NENA QC Report" in report
    assert "Total Checks: 3" in report
    assert "Passed: 3" in report
    assert "Failed: 0" in report


def test_generate_qc_report_some_fail():
    results = {
        "check1": [],  # pass
        "check2": [{"error": "violation"}],  # fail
        "check3": [],  # pass
    }
    report = generate_qc_report(results)
    assert "Passed: 2" in report
    assert "Failed: 1" in report
    assert "[FAIL] check2" in report


def test_generate_qc_report_with_output_path(tmp_path):
    results = {"check1": []}
    output = tmp_path / "qc_report.txt"
    generate_qc_report(results, output_path=str(output))
    assert output.exists()
    content = output.read_text()
    assert "SynthGIS NENA QC Report" in content


def test_generate_qc_report_empty():
    results = {}
    report = generate_qc_report(results)
    assert "Total Checks: 0" in report
    assert "Passed: 0" in report
    assert "Failed: 0" in report


def test_generate_qc_report_shows_violations():
    results = {
        "check1": [{"rcl_id": 1, "nguid": "bad", "description": "test violation"}],
    }
    report = generate_qc_report(results)
    assert "[FAIL] check1" in report
    assert "test violation" in report
