#!/usr/bin/env python3
"""
Snowflake Star Schema Synthetic Data Generator

Usage:
  python main.py --spec specs/sales_dwh.yaml
  python main.py --spec specs/sales_dwh.yaml --output output/ --skip-data
"""
import argparse
import sys
from pathlib import Path

from generator.schema_parser import parse_spec
from generator.ddl_generator import generate_ddl, generate_copy_into
from generator.data_generator import generate_all_data


def main():
    parser = argparse.ArgumentParser(
        description="Generate Snowflake star schema DDL + synthetic data from a YAML spec"
    )
    parser.add_argument("--spec",      required=True, help="Path to YAML spec file")
    parser.add_argument("--output",    default="output", help="Output directory (default: output/)")
    parser.add_argument("--skip-data", action="store_true", help="Generate DDL only, skip data files")
    args = parser.parse_args()

    try:
        print(f"Parsing spec: {args.spec}")
        spec = parse_spec(args.spec)
    except (FileNotFoundError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    out = Path(args.output)
    ddl_dir = out / "ddl"
    ddl_dir.mkdir(parents=True, exist_ok=True)

    ddl = generate_ddl(spec)
    ddl_path = ddl_dir / f"{spec['schema']}_create.sql"
    ddl_path.write_text(ddl)
    print(f"DDL:         {ddl_path}")

    copy_sql = generate_copy_into(spec)
    copy_path = ddl_dir / f"{spec['schema']}_copy_into.sql"
    copy_path.write_text(copy_sql)
    print(f"COPY INTO:   {copy_path}")

    if not args.skip_data:
        print("\nGenerating data:")
        generate_all_data(spec, args.output)

    _print_summary(spec, out)


def _print_summary(spec: dict, out: Path):
    dims = spec.get("dimensions", [])
    facts = spec.get("facts", [])

    print("\n--- Load order ---")
    print("Step 1 — Dimensions (run create.sql, then COPY INTO each):")
    for d in dims:
        scd = f"  [SCD{d['scd_type']}]" if "scd_type" in d else ""
        print(f"  {d['name']:<35} {d['rows']:>10,} rows{scd}")

    print("Step 2 — Facts:")
    for f in facts:
        print(f"  {f['name']:<35} {f['rows']:>10,} rows")

    print(f"\nOutput: {out.resolve()}/")


if __name__ == "__main__":
    main()
