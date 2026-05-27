"""Tests for migra — uses only SQLite, no external deps needed."""

import sqlite3
import os
import tempfile
import pytest
from migra import profile, reconcile, schema_diff


def make_db(path: str, rows: list[dict], table: str = "customers", schema: str | None = None):
    conn = sqlite3.connect(path)
    if not schema:
        schema = "CREATE TABLE customers (customer_id INTEGER PRIMARY KEY, name TEXT, email TEXT, amount REAL)"
    conn.execute(schema)
    for r in rows:
        cols = ", ".join(r.keys())
        vals = ", ".join("?" * len(r))
        conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({vals})", list(r.values()))
    conn.commit()
    conn.close()


SOURCE_ROWS = [
    {"customer_id": 1, "name": "Alice", "email": "alice@example.com", "amount": 100.0},
    {"customer_id": 2, "name": "Bob",   "email": "bob@example.com",   "amount": 200.0},
    {"customer_id": 3, "name": "Carol", "email": "carol@example.com", "amount": 300.0},
]


class TestProfile:
    def test_basic_profile(self, tmp_path):
        db = str(tmp_path / "src.db")
        make_db(db, SOURCE_ROWS)
        report = profile(f"sqlite:///{db}", "customers", key="customer_id")
        assert report.row_count == 3
        assert report.column_count == 4
        assert report.duplicate_key_count == 0

    def test_detects_nulls(self, tmp_path):
        db = str(tmp_path / "src.db")
        rows = [
            {"customer_id": 1, "name": None,    "email": "a@b.com", "amount": 10.0},
            {"customer_id": 2, "name": "Alice",  "email": "b@b.com", "amount": 20.0},
        ]
        make_db(db, rows)
        report = profile(f"sqlite:///{db}", "customers")
        name_col = next(c for c in report.columns if c.name == "name")
        assert name_col.null_count == 1
        assert name_col.null_pct == 50.0

    def test_detects_duplicate_keys(self, tmp_path):
        db = str(tmp_path / "src.db")
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE customers (customer_id INTEGER, name TEXT, email TEXT, amount REAL)")
        for r in SOURCE_ROWS:
            conn.execute("INSERT INTO customers VALUES (?,?,?,?)",
                         [r["customer_id"], r["name"], r["email"], r["amount"]])
        # Duplicate key
        conn.execute("INSERT INTO customers VALUES (1,'Duplicate','dup@x.com',99)")
        conn.commit()
        conn.close()

        report = profile(f"sqlite:///{db}", "customers", key="customer_id")
        assert report.duplicate_key_count == 1
        assert any("duplicate" in w.lower() for w in report.warnings)

    def test_profile_to_dict(self, tmp_path):
        db = str(tmp_path / "src.db")
        make_db(db, SOURCE_ROWS)
        report = profile(f"sqlite:///{db}", "customers")
        d = report.to_dict()
        assert d["table"] == "customers"
        assert d["row_count"] == 3
        assert len(d["columns"]) == 4


class TestReconcile:
    def test_clean_migration(self, tmp_path):
        src = str(tmp_path / "src.db")
        tgt = str(tmp_path / "tgt.db")
        make_db(src, SOURCE_ROWS)
        make_db(tgt, SOURCE_ROWS)
        result = reconcile(f"sqlite:///{src}", f"sqlite:///{tgt}", "customers", key="customer_id")
        assert result.is_clean
        assert result.matched_count == 3
        assert len(result.missing_in_target) == 0
        assert len(result.value_diffs) == 0

    def test_missing_rows(self, tmp_path):
        src = str(tmp_path / "src.db")
        tgt = str(tmp_path / "tgt.db")
        make_db(src, SOURCE_ROWS)
        make_db(tgt, SOURCE_ROWS[:2])  # Only 2 rows
        result = reconcile(f"sqlite:///{src}", f"sqlite:///{tgt}", "customers", key="customer_id")
        assert not result.is_clean
        assert result.source_count == 3
        assert result.target_count == 2
        assert 3 in result.missing_in_target

    def test_value_differences(self, tmp_path):
        src = str(tmp_path / "src.db")
        tgt = str(tmp_path / "tgt.db")
        make_db(src, SOURCE_ROWS)
        # Corrupt one value
        modified = [r.copy() for r in SOURCE_ROWS]
        modified[0]["amount"] = 999.0
        make_db(tgt, modified)
        result = reconcile(f"sqlite:///{src}", f"sqlite:///{tgt}", "customers", key="customer_id")
        assert not result.is_clean
        assert len(result.value_diffs) == 1
        assert result.value_diffs[0].column == "amount"
        assert result.value_diffs[0].source_value == 100.0
        assert result.value_diffs[0].target_value == 999.0

    def test_ignore_columns(self, tmp_path):
        src = str(tmp_path / "src.db")
        tgt = str(tmp_path / "tgt.db")
        make_db(src, SOURCE_ROWS)
        modified = [r.copy() for r in SOURCE_ROWS]
        modified[0]["amount"] = 999.0  # Diff in ignored column
        make_db(tgt, modified)
        result = reconcile(
            f"sqlite:///{src}", f"sqlite:///{tgt}", "customers",
            key="customer_id", ignore_columns=["amount"]
        )
        assert result.is_clean  # amount is ignored

    def test_extra_in_target(self, tmp_path):
        src = str(tmp_path / "src.db")
        tgt = str(tmp_path / "tgt.db")
        make_db(src, SOURCE_ROWS[:2])
        make_db(tgt, SOURCE_ROWS)  # Target has more rows
        result = reconcile(f"sqlite:///{src}", f"sqlite:///{tgt}", "customers", key="customer_id")
        assert len(result.extra_in_target) == 1

    def test_to_dict(self, tmp_path):
        src = str(tmp_path / "src.db")
        tgt = str(tmp_path / "tgt.db")
        make_db(src, SOURCE_ROWS)
        make_db(tgt, SOURCE_ROWS[:1])
        result = reconcile(f"sqlite:///{src}", f"sqlite:///{tgt}", "customers", key="customer_id")
        d = result.to_dict()
        assert d["source_count"] == 3
        assert d["target_count"] == 1
        assert d["missing_in_target_count"] == 2

    def test_csv_export(self, tmp_path):
        src = str(tmp_path / "src.db")
        tgt = str(tmp_path / "tgt.db")
        make_db(src, SOURCE_ROWS)
        make_db(tgt, SOURCE_ROWS[:1])
        result = reconcile(f"sqlite:///{src}", f"sqlite:///{tgt}", "customers", key="customer_id")
        out = str(tmp_path / "diff.csv")
        result.to_csv(out)
        assert os.path.exists(out)
        with open(out) as f:
            lines = f.readlines()
        assert len(lines) == 3  # header + 2 missing rows


class TestSchemaDiff:
    def test_matching_schemas(self, tmp_path):
        src = str(tmp_path / "src.db")
        tgt = str(tmp_path / "tgt.db")
        make_db(src, SOURCE_ROWS)
        make_db(tgt, SOURCE_ROWS)
        diff = schema_diff(f"sqlite:///{src}", f"sqlite:///{tgt}", "customers")
        assert not diff.has_drift

    def test_missing_column(self, tmp_path):
        src = str(tmp_path / "src.db")
        tgt = str(tmp_path / "tgt.db")
        make_db(src, SOURCE_ROWS)
        # Target has 3 columns only — insert only those cols
        tgt_rows = [{"customer_id": r["customer_id"], "name": r["name"], "email": r["email"]} for r in SOURCE_ROWS]
        make_db(tgt, tgt_rows,
                schema="CREATE TABLE customers (customer_id INTEGER, name TEXT, email TEXT)")
        diff = schema_diff(f"sqlite:///{src}", f"sqlite:///{tgt}", "customers")
        assert diff.has_drift
        assert "amount" in diff.columns_only_in_source

    def test_extra_column_in_target(self, tmp_path):
        src = str(tmp_path / "src.db")
        tgt = str(tmp_path / "tgt.db")
        make_db(src, SOURCE_ROWS)
        make_db(tgt, SOURCE_ROWS,
                schema="CREATE TABLE customers (customer_id INTEGER, name TEXT, email TEXT, amount REAL, created_at TEXT)")
        diff = schema_diff(f"sqlite:///{src}", f"sqlite:///{tgt}", "customers")
        assert diff.has_drift
        assert "created_at" in diff.columns_only_in_target


class TestHTMLReport:
    def test_html_report_generates(self, tmp_path):
        from migra.report import to_html
        src = str(tmp_path / "src.db")
        tgt = str(tmp_path / "tgt.db")
        make_db(src, SOURCE_ROWS)
        make_db(tgt, SOURCE_ROWS[:2])
        result = reconcile(f"sqlite:///{src}", f"sqlite:///{tgt}", "customers", key="customer_id")
        out = str(tmp_path / "report.html")
        to_html([result], out, project="Test Migration")
        assert os.path.exists(out)
        with open(out) as f:
            content = f.read()
        assert "Test Migration" in content
        assert "customers" in content
        assert "ISSUES" in content
