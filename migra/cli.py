"""migra CLI — data migration validation from the terminal."""

import click
import json
import sys


@click.group()
@click.version_option("0.1.0", prog_name="migra")
def main():
    """migra — data migration validation and reconciliation."""
    pass


@main.command()
@click.argument("dsn")
@click.argument("table")
@click.option("--key", "-k", default=None, help="Primary key column to check for duplicates")
@click.option("--output", "-o", type=click.Choice(["text", "json"]), default="text")
def profile(dsn, table, key, output):
    """Profile TABLE in DSN before migration.

    \b
    Examples:
      migra profile sqlite:///mydb.sqlite customers --key customer_id
      migra profile postgresql://user:pass@host/db orders --key order_id --output json
      migra profile csv:///data/ products
    """
    from migra.profiler import profile as _profile
    try:
        report = _profile(dsn, table, key=key)
        if output == "json":
            click.echo(json.dumps(report.to_dict(), indent=2, default=str))
        else:
            report.print()
    except Exception as e:
        click.echo(f"❌ Error: {e}", err=True)
        sys.exit(1)


@main.command()
@click.argument("source_dsn")
@click.argument("target_dsn")
@click.argument("table")
@click.option("--key", "-k", required=True, help="Primary key column name")
@click.option("--ignore", "-i", multiple=True, help="Columns to ignore (e.g. --ignore updated_at)")
@click.option("--sample", "-s", type=int, default=None, help="Only compare N random rows")
@click.option("--output", "-o", type=click.Choice(["text", "json", "csv", "html"]), default="text")
@click.option("--out-file", default=None, help="Output file path (for csv/html output)")
def reconcile(source_dsn, target_dsn, table, key, ignore, sample, output, out_file):
    """Compare SOURCE_DSN vs TARGET_DSN for TABLE after migration.

    \b
    Examples:
      migra reconcile sqlite:///source.db sqlite:///target.db customers --key customer_id
      migra reconcile postgresql://src/db postgresql://tgt/db orders --key id --ignore updated_at
      migra reconcile csv:///source/ csv:///target/ products --key sku --output html --out-file report.html
    """
    from migra.reconciler import reconcile as _reconcile
    try:
        report = _reconcile(
            source_dsn, target_dsn, table, key=key,
            ignore_columns=list(ignore), sample=sample
        )
        if output == "text":
            report.print()
        elif output == "json":
            click.echo(json.dumps(report.to_dict(), indent=2, default=str))
        elif output == "csv":
            path = out_file or f"migra_{table}_diff.csv"
            report.to_csv(path)
        elif output == "html":
            from migra.report import to_html
            path = out_file or f"migra_{table}_report.html"
            to_html([report], path)
        sys.exit(0 if report.is_clean else 1)
    except Exception as e:
        click.echo(f"❌ Error: {e}", err=True)
        sys.exit(1)


@main.command("schema-diff")
@click.argument("source_dsn")
@click.argument("target_dsn")
@click.argument("table")
@click.option("--output", "-o", type=click.Choice(["text", "json"]), default="text")
def schema_diff(source_dsn, target_dsn, table, output):
    """Compare schema of TABLE in SOURCE vs TARGET.

    \b
    Examples:
      migra schema-diff sqlite:///source.db sqlite:///target.db customers
      migra schema-diff postgresql://src/db postgresql://tgt/db orders --output json
    """
    from migra.schema import schema_diff as _schema_diff
    try:
        diff = _schema_diff(source_dsn, target_dsn, table)
        if output == "json":
            click.echo(json.dumps(diff.to_dict(), indent=2))
        else:
            diff.print()
        sys.exit(1 if diff.has_drift else 0)
    except Exception as e:
        click.echo(f"❌ Error: {e}", err=True)
        sys.exit(1)


@main.command()
@click.argument("source_dsn")
@click.argument("target_dsn")
@click.option("--key-map", "-k", multiple=True, help="table:key_column pairs e.g. customers:customer_id")
@click.option("--ignore", "-i", multiple=True, help="Columns to ignore globally")
@click.option("--out-file", default="migra_report.html", help="Output HTML report path")
@click.option("--project", default="Migration", help="Project name for report header")
def report(source_dsn, target_dsn, key_map, ignore, out_file, project):
    """Reconcile ALL tables and generate a single HTML report.

    \b
    Examples:
      migra report sqlite:///src.db sqlite:///tgt.db \\
        -k customers:customer_id \\
        -k orders:order_id \\
        -k products:sku \\
        --out-file final_report.html \\
        --project "CRM Migration Q2 2026"
    """
    from migra.reconciler import reconcile as _reconcile
    from migra.report import to_html

    if not key_map:
        click.echo("❌ Provide at least one --key-map table:key_column pair", err=True)
        sys.exit(1)

    results = []
    all_clean = True

    for km in key_map:
        if ":" not in km:
            click.echo(f"⚠️  Skipping invalid key-map '{km}' (expected table:column)", err=True)
            continue
        table, key = km.split(":", 1)
        click.echo(f"  Reconciling {table}...")
        try:
            r = _reconcile(source_dsn, target_dsn, table, key=key, ignore_columns=list(ignore))
            results.append(r)
            if not r.is_clean:
                all_clean = False
            status = "✅" if r.is_clean else "❌"
            click.echo(f"  {status} {table}: {r.matched_count:,} matched, {len(r.missing_in_target):,} missing, {len(r.value_diffs):,} diffs")
        except Exception as e:
            click.echo(f"  ❌ {table}: {e}", err=True)

    if results:
        to_html(results, out_file, project=project)
        click.echo(f"\n{'✅ All tables clean!' if all_clean else '❌ Issues found — see report'}")
    sys.exit(0 if all_clean else 1)
