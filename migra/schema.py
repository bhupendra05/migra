"""migra.schema — detect schema drift between source and target."""

from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class SchemaDiff:
    table: str
    columns_only_in_source: list[str]
    columns_only_in_target: list[str]
    type_mismatches: list[dict]   # [{column, source_type, target_type}]
    nullable_mismatches: list[dict]

    @property
    def has_drift(self) -> bool:
        return bool(
            self.columns_only_in_source
            or self.columns_only_in_target
            or self.type_mismatches
        )

    def print(self):
        status = "❌ DRIFT DETECTED" if self.has_drift else "✅ SCHEMAS MATCH"
        print(f"\n🗂  Schema diff: {self.table}  [{status}]")

        if self.columns_only_in_source:
            print(f"\n   Columns in SOURCE only (will fail on INSERT):")
            for c in self.columns_only_in_source:
                print(f"      ❌ {c}")

        if self.columns_only_in_target:
            print(f"\n   Columns in TARGET only (will be NULL after migration):")
            for c in self.columns_only_in_target:
                print(f"      ⚠️  {c}")

        if self.type_mismatches:
            print(f"\n   Type mismatches (may cause cast failures):")
            for m in self.type_mismatches:
                print(f"      ❌ {m['column']}: source={m['source_type']}  →  target={m['target_type']}")

        if not self.has_drift:
            print("   All columns and types match.")

    def to_dict(self) -> dict:
        return {
            "table": self.table,
            "has_drift": self.has_drift,
            "columns_only_in_source": self.columns_only_in_source,
            "columns_only_in_target": self.columns_only_in_target,
            "type_mismatches": self.type_mismatches,
            "nullable_mismatches": self.nullable_mismatches,
        }


def schema_diff(source, target, table: str) -> SchemaDiff:
    """
    Compare source vs target schema for a table.

    Args:
        source: DSN string or connector for source DB.
        target: DSN string or connector for target DB.
        table: Table name to compare.

    Returns:
        SchemaDiff showing any column or type differences.

    Example:
        from migra import schema_diff
        diff = schema_diff("sqlite:///old.db", "sqlite:///new.db", "customers")
        diff.print()
    """
    from migra.connectors.base import connect

    src_conn = connect(source) if isinstance(source, str) else source
    tgt_conn = connect(target) if isinstance(target, str) else target
    src_close = isinstance(source, str)
    tgt_close = isinstance(target, str)

    try:
        src_cols = {c["name"]: c for c in src_conn.columns(table)}
        tgt_cols = {c["name"]: c for c in tgt_conn.columns(table)}

        only_src = sorted(set(src_cols) - set(tgt_cols))
        only_tgt = sorted(set(tgt_cols) - set(src_cols))

        type_mismatches = []
        nullable_mismatches = []

        for col in set(src_cols) & set(tgt_cols):
            st = src_cols[col].get("type", "").upper()
            tt = tgt_cols[col].get("type", "").upper()
            if st != tt:
                type_mismatches.append({"column": col, "source_type": st, "target_type": tt})

            sn = src_cols[col].get("is_nullable", "YES")
            tn = tgt_cols[col].get("is_nullable", "YES")
            if sn != tn:
                nullable_mismatches.append({"column": col, "source_nullable": sn, "target_nullable": tn})

        return SchemaDiff(
            table=table,
            columns_only_in_source=only_src,
            columns_only_in_target=only_tgt,
            type_mismatches=sorted(type_mismatches, key=lambda x: x["column"]),
            nullable_mismatches=sorted(nullable_mismatches, key=lambda x: x["column"]),
        )
    finally:
        if src_close:
            src_conn.close()
        if tgt_close:
            tgt_conn.close()
