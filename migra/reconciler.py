"""
migra.reconciler — compare source vs target after migration.

Checks: row counts, schema alignment, row-level value diffs, missing/extra rows.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any


@dataclass
class RowDiff:
    key_value: Any
    column: str
    source_value: Any
    target_value: Any


@dataclass
class ReconcileReport:
    table: str
    key: str
    source_count: int
    target_count: int
    matched_count: int
    missing_in_target: list[Any]      # key values present in source but not target
    extra_in_target: list[Any]         # key values present in target but not source
    value_diffs: list[RowDiff]         # rows where values differ
    schema_issues: list[str] = field(default_factory=list)

    @property
    def is_clean(self) -> bool:
        return (
            self.source_count == self.target_count
            and not self.missing_in_target
            and not self.extra_in_target
            and not self.value_diffs
            and not self.schema_issues
        )

    @property
    def count_match(self) -> bool:
        return self.source_count == self.target_count

    def print(self):
        status = "✅ CLEAN" if self.is_clean else "❌ ISSUES FOUND"
        print(f"\n🔍 Reconcile: {self.table}  [{status}]")
        print(f"   Source rows : {self.source_count:,}")
        print(f"   Target rows : {self.target_count:,}  {'✅' if self.count_match else '❌ COUNT MISMATCH'}")
        print(f"   Matched     : {self.matched_count:,}")

        if self.missing_in_target:
            print(f"\n   ❌ Missing in target ({len(self.missing_in_target):,} rows):")
            for k in self.missing_in_target[:10]:
                print(f"      {self.key} = {k}")
            if len(self.missing_in_target) > 10:
                print(f"      ... and {len(self.missing_in_target)-10} more")

        if self.extra_in_target:
            print(f"\n   ⚠️  Extra in target ({len(self.extra_in_target):,} rows — possible duplicate load):")
            for k in self.extra_in_target[:10]:
                print(f"      {self.key} = {k}")

        if self.value_diffs:
            print(f"\n   ❌ Value differences ({len(self.value_diffs):,} cells):")
            for d in self.value_diffs[:10]:
                print(f"      {self.key}={d.key_value}  [{d.column}]: source={d.source_value!r}  target={d.target_value!r}")
            if len(self.value_diffs) > 10:
                print(f"      ... and {len(self.value_diffs)-10} more")

        if self.schema_issues:
            print(f"\n   ⚠️  Schema issues:")
            for s in self.schema_issues:
                print(f"      • {s}")

    def to_dict(self) -> dict:
        return {
            "table": self.table,
            "key": self.key,
            "is_clean": self.is_clean,
            "source_count": self.source_count,
            "target_count": self.target_count,
            "matched_count": self.matched_count,
            "missing_in_target_count": len(self.missing_in_target),
            "extra_in_target_count": len(self.extra_in_target),
            "value_diff_count": len(self.value_diffs),
            "missing_in_target": [str(k) for k in self.missing_in_target[:100]],
            "extra_in_target": [str(k) for k in self.extra_in_target[:100]],
            "value_diffs": [
                {"key": str(d.key_value), "column": d.column,
                 "source": str(d.source_value), "target": str(d.target_value)}
                for d in self.value_diffs[:200]
            ],
            "schema_issues": self.schema_issues,
        }

    def to_csv(self, path: str):
        import csv
        with open(path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["issue_type", "key_value", "column", "source_value", "target_value"])
            for k in self.missing_in_target:
                writer.writerow(["MISSING_IN_TARGET", k, "", "", ""])
            for k in self.extra_in_target:
                writer.writerow(["EXTRA_IN_TARGET", k, "", "", ""])
            for d in self.value_diffs:
                writer.writerow(["VALUE_DIFF", d.key_value, d.column, d.source_value, d.target_value])
        print(f"📄 CSV saved: {path}")


def reconcile(
    source,
    target,
    table: str,
    key: str,
    columns: list[str] | None = None,
    ignore_columns: list[str] | None = None,
    sample: int | None = None,
) -> ReconcileReport:
    """
    Compare source vs target table after migration.

    Args:
        source: DSN string or connector for source DB.
        target: DSN string or connector for target DB.
        table: Table name to compare.
        key: Primary key column name.
        columns: Which columns to compare (default: all shared columns).
        ignore_columns: Columns to skip (e.g. audit timestamps).
        sample: If set, only compare a random sample of N rows.

    Returns:
        ReconcileReport with full diff details.

    Example:
        from migra import reconcile
        result = reconcile(
            "sqlite:///source.db",
            "sqlite:///target.db",
            table="customers",
            key="customer_id",
            ignore_columns=["created_at", "updated_at"]
        )
        result.print()
        result.to_csv("diff.csv")
    """
    from migra.connectors.base import connect, BaseConnector

    src_conn = connect(source) if isinstance(source, str) else source
    tgt_conn = connect(target) if isinstance(target, str) else target
    src_close = isinstance(source, str)
    tgt_close = isinstance(target, str)

    try:
        # Schema check
        src_cols = {c["name"]: c["type"] for c in src_conn.columns(table)}
        tgt_cols = {c["name"]: c["type"] for c in tgt_conn.columns(table)}
        schema_issues = []

        only_in_src = set(src_cols) - set(tgt_cols)
        only_in_tgt = set(tgt_cols) - set(src_cols)
        for col in only_in_src:
            schema_issues.append(f"Column '{col}' exists in source but NOT in target")
        for col in only_in_tgt:
            schema_issues.append(f"Column '{col}' exists in target but NOT in source")
        for col in set(src_cols) & set(tgt_cols):
            if src_cols[col] != tgt_cols[col]:
                schema_issues.append(f"Column '{col}': type mismatch — source={src_cols[col]}, target={tgt_cols[col]}")

        # Determine columns to compare
        shared = sorted(set(src_cols) & set(tgt_cols))
        ignore = set(ignore_columns or [])
        compare_cols = [c for c in (columns or shared) if c not in ignore and c in shared]
        if key not in compare_cols:
            compare_cols = [key] + compare_cols

        # Fetch data
        src_rows = src_conn.fetch_all(table, compare_cols)
        tgt_rows = tgt_conn.fetch_all(table, compare_cols)

        if sample and sample < len(src_rows):
            import random
            src_rows = random.sample(src_rows, sample)

        src_count = len(src_rows)
        tgt_count = len(tgt_rows)

        # Index by key
        src_index = {str(r.get(key)): r for r in src_rows}
        tgt_index = {str(r.get(key)): r for r in tgt_rows}

        src_keys = set(src_index)
        tgt_keys = set(tgt_index)

        missing_in_target = [src_index[k].get(key) for k in sorted(src_keys - tgt_keys)]
        extra_in_target = [tgt_index[k].get(key) for k in sorted(tgt_keys - src_keys)]

        # Value-level diff for matched rows
        value_diffs = []
        for k in src_keys & tgt_keys:
            src_row = src_index[k]
            tgt_row = tgt_index[k]
            for col in compare_cols:
                if col == key:
                    continue
                sv = src_row.get(col)
                tv = tgt_row.get(col)
                if str(sv) != str(tv):
                    value_diffs.append(RowDiff(
                        key_value=src_row.get(key),
                        column=col,
                        source_value=sv,
                        target_value=tv,
                    ))

        matched = len(src_keys & tgt_keys)

        return ReconcileReport(
            table=table,
            key=key,
            source_count=src_count,
            target_count=tgt_count,
            matched_count=matched,
            missing_in_target=missing_in_target,
            extra_in_target=extra_in_target,
            value_diffs=value_diffs,
            schema_issues=schema_issues,
        )
    finally:
        if src_close:
            src_conn.close()
        if tgt_close:
            tgt_conn.close()
