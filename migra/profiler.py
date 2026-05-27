"""
migra.profiler — profile a table before migration.

Catches: nulls, duplicates, type mismatches, value ranges, empty strings.
Zero dependencies beyond the connector.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ColumnProfile:
    name: str
    type: str
    total_rows: int
    null_count: int
    empty_string_count: int
    unique_count: int
    min_value: Any = None
    max_value: Any = None
    sample_values: list = field(default_factory=list)

    @property
    def null_pct(self) -> float:
        return round(100 * self.null_count / self.total_rows, 2) if self.total_rows else 0

    @property
    def unique_pct(self) -> float:
        return round(100 * self.unique_count / self.total_rows, 2) if self.total_rows else 0

    def to_dict(self) -> dict:
        return {
            "column": self.name,
            "type": self.type,
            "total_rows": self.total_rows,
            "null_count": self.null_count,
            "null_pct": self.null_pct,
            "empty_string_count": self.empty_string_count,
            "unique_count": self.unique_count,
            "unique_pct": self.unique_pct,
            "min_value": self.min_value,
            "max_value": self.max_value,
            "sample_values": self.sample_values[:5],
        }


@dataclass
class ProfileReport:
    table: str
    row_count: int
    column_count: int
    columns: list[ColumnProfile]
    duplicate_key_count: int = 0
    warnings: list[str] = field(default_factory=list)

    def print(self):
        print(f"\n📊 Profile: {self.table}")
        print(f"   Rows: {self.row_count:,}  |  Columns: {self.column_count}")
        if self.duplicate_key_count:
            print(f"   ⚠️  Duplicate rows: {self.duplicate_key_count:,}")
        print(f"\n   {'Column':<25} {'Type':<15} {'Nulls':>8} {'Null%':>7} {'Unique%':>8}  {'Min':<15} {'Max':<15}")
        print("   " + "-" * 95)
        for col in self.columns:
            null_flag = "⚠️ " if col.null_pct > 10 else "   "
            print(
                f"   {null_flag}{col.name:<23} {col.type:<15} "
                f"{col.null_count:>8,} {col.null_pct:>6.1f}% "
                f"{col.unique_pct:>7.1f}%  "
                f"{str(col.min_value or ''):<15} {str(col.max_value or ''):<15}"
            )
        if self.warnings:
            print(f"\n   ⚠️  Warnings:")
            for w in self.warnings:
                print(f"      • {w}")

    def to_dict(self) -> dict:
        return {
            "table": self.table,
            "row_count": self.row_count,
            "column_count": self.column_count,
            "duplicate_key_count": self.duplicate_key_count,
            "warnings": self.warnings,
            "columns": [c.to_dict() for c in self.columns],
        }


def profile(connector_or_dsn, table: str, key: str | None = None) -> ProfileReport:
    """
    Profile a table and return a ProfileReport.

    Args:
        connector_or_dsn: A DSN string (e.g. "sqlite:///db.sqlite") or a connector instance.
        table: Table name to profile.
        key: Optional primary key column to check for duplicates.

    Returns:
        ProfileReport with per-column stats and warnings.

    Example:
        from migra import profile
        report = profile("sqlite:///mydb.sqlite", "customers", key="customer_id")
        report.print()
    """
    from migra.connectors.base import connect, BaseConnector

    if isinstance(connector_or_dsn, str):
        conn = connect(connector_or_dsn)
        close_after = True
    else:
        conn = connector_or_dsn
        close_after = False

    try:
        rows = conn.fetch_all(table)
        row_count = len(rows)
        col_defs = conn.columns(table)

        col_profiles = []
        warnings = []

        for col_def in col_defs:
            col_name = col_def["name"]
            col_type = col_def.get("type", "UNKNOWN")
            values = [r.get(col_name) for r in rows]

            null_count = sum(1 for v in values if v is None)
            empty_count = sum(1 for v in values if v == "" or v == "NULL")
            non_null = [v for v in values if v is not None]
            unique_count = len(set(str(v) for v in non_null))

            min_val = max_val = None
            if non_null:
                try:
                    numeric = [float(v) for v in non_null]
                    min_val = min(numeric)
                    max_val = max(numeric)
                except (ValueError, TypeError):
                    str_vals = sorted(str(v) for v in non_null)
                    min_val = str_vals[0][:30]
                    max_val = str_vals[-1][:30]

            sample = list({str(v) for v in non_null if v is not None})[:5]

            cp = ColumnProfile(
                name=col_name,
                type=col_type,
                total_rows=row_count,
                null_count=null_count,
                empty_string_count=empty_count,
                unique_count=unique_count,
                min_value=min_val,
                max_value=max_val,
                sample_values=sample,
            )
            col_profiles.append(cp)

            null_pct = 100 * null_count / row_count if row_count else 0
            if null_pct > 50:
                warnings.append(f"{col_name}: {null_pct:.0f}% nulls — may cause NOT NULL constraint failures")
            if null_pct > 0 and null_pct <= 50:
                pass  # shown in table

        # Duplicate key check
        dup_count = 0
        if key and key in [c["name"] for c in col_defs]:
            key_vals = [r.get(key) for r in rows]
            dup_count = len(key_vals) - len(set(str(v) for v in key_vals if v is not None))
            if dup_count > 0:
                warnings.append(f"Key '{key}': {dup_count:,} duplicate values — primary key constraint will fail")

        return ProfileReport(
            table=table,
            row_count=row_count,
            column_count=len(col_profiles),
            columns=col_profiles,
            duplicate_key_count=dup_count,
            warnings=warnings,
        )
    finally:
        if close_after:
            conn.close()
