import yaml
from pathlib import Path

VALID_ROLES = {"surrogate_key", "natural_key", "foreign_key", "date", "measure", "attribute"}

VALID_GENERATORS = {
    "autoincrement", "uuid", "sequence",
    "full_name", "first_name", "last_name", "email", "phone", "company",
    "city", "state", "zip_code", "country", "job_title", "department",
    "product_name", "currency_code", "boolean",
    "date_range", "datetime_range", "date_sequence",
    "random_float", "random_int", "category",
    # custom value list generators
    "from_list", "correlated",
    # semi-structured
    "json_object",
}


def parse_spec(spec_path: str) -> dict:
    path = Path(spec_path)
    if not path.exists():
        raise FileNotFoundError(f"Spec file not found: {spec_path}")
    with open(path) as f:
        spec = yaml.safe_load(f)

    _resolve_templates(spec, Path(__file__).parent.parent / "templates")
    _validate_spec(spec)
    _validate_list_references(spec)
    return spec


def _resolve_templates(spec: dict, templates_dir: Path):
    # pop so the key doesn't reach _validate_spec as an unknown top-level field
    template_name = spec.pop("include_template", None)
    if not template_name:
        return

    template_path = templates_dir / f"{template_name}.yaml"
    if not template_path.exists():
        available = [p.stem for p in templates_dir.glob("*.yaml")] if templates_dir.exists() else []
        raise FileNotFoundError(
            f"Template '{template_name}' not found at {template_path}. "
            f"Available: {available}"
        )

    with open(template_path) as f:
        template = yaml.safe_load(f)

    # Spec-defined lists win over template defaults for the same key
    merged = {**template.get("lists", {}), **spec.get("lists", {})}
    spec["lists"] = merged


def _validate_spec(spec: dict):
    required = {"schema", "database", "schema_name"}
    missing = required - set(spec.keys())
    if missing:
        raise ValueError(f"Missing required top-level keys: {missing}")

    if not spec.get("dimensions") and not spec.get("facts"):
        raise ValueError("Spec must define at least one dimension or fact table")

    all_table_names: set[str] = set()
    for table in spec.get("dimensions", []) + spec.get("facts", []):
        _validate_table(table, all_table_names)


def _validate_table(table: dict, known_names: set):
    for key in ("name", "columns", "rows"):
        if key not in table:
            raise ValueError(f"Table is missing required field '{key}': {table}")

    name = table["name"]
    if name in known_names:
        raise ValueError(f"Duplicate table name: {name}")
    known_names.add(name)

    if not isinstance(table["rows"], int) or table["rows"] < 1:
        raise ValueError(f"Table '{name}' rows must be a positive integer")

    # Every table needs exactly one surrogate key so FK pools can reference it by integer range
    has_sk = any(c.get("role") == "surrogate_key" for c in table["columns"])
    if not has_sk:
        raise ValueError(f"Table '{name}' must have a column with role: surrogate_key")

    col_names: set[str] = set()
    for col in table["columns"]:
        _validate_column(col, name, col_names)


def _validate_column(col: dict, table_name: str, col_names: set):
    if "name" not in col:
        raise ValueError(f"Column in table '{table_name}' is missing 'name'")

    col_name = col["name"]
    if col_name in col_names:
        raise ValueError(f"Duplicate column '{col_name}' in table '{table_name}'")
    col_names.add(col_name)

    col_type = col.get("type", "")
    if col_type and not isinstance(col_type, str):
        raise ValueError(
            f"Column '{col_name}' in '{table_name}' has invalid type '{col_type}'. "
            "Quote types containing commas in YAML flow mappings, e.g. type: \"NUMBER(10,2)\""
        )

    role = col.get("role")
    if role and role not in VALID_ROLES:
        raise ValueError(f"Column '{col_name}' in '{table_name}' has unknown role '{role}'")

    if role == "foreign_key" and "references" not in col:
        raise ValueError(f"FK column '{col_name}' in '{table_name}' must define 'references'")

    generator = col.get("generator")
    if generator and generator not in VALID_GENERATORS:
        raise ValueError(
            f"Column '{col_name}' in '{table_name}' uses unknown generator '{generator}'. "
            f"Valid: {sorted(VALID_GENERATORS)}"
        )

    if generator == "category" and not col.get("values") and not col.get("weights"):
        raise ValueError(f"Column '{col_name}': generator 'category' requires 'values' or 'weights'")

    if generator == "from_list" and not col.get("list"):
        raise ValueError(f"Column '{col_name}': generator 'from_list' requires a 'list' key")

    if generator == "correlated":
        if not col.get("depends_on"):
            raise ValueError(f"Column '{col_name}': generator 'correlated' requires 'depends_on'")
        if not col.get("map"):
            raise ValueError(f"Column '{col_name}': generator 'correlated' requires 'map'")

    if generator == "json_object":
        if not col.get("fields"):
            raise ValueError(f"Column '{col_name}': generator 'json_object' requires 'fields' (list of {{key, generator, ...}})")

    if generator == "date_sequence" and not col.get("start"):
        raise ValueError(f"Column '{col_name}': generator 'date_sequence' requires 'start' (ISO date string)")


def _validate_list_references(spec: dict):
    defined_lists = set(spec.get("lists", {}).keys())
    all_tables = spec.get("dimensions", []) + spec.get("facts", [])

    for table in all_tables:
        for col in table["columns"]:
            generator = col.get("generator")

            if generator == "from_list":
                ref = col["list"]
                if ref not in defined_lists:
                    raise ValueError(
                        f"Column '{col['name']}' in '{table['name']}' references undefined list "
                        f"'{ref}'. Defined lists: {sorted(defined_lists)}"
                    )

            if generator == "correlated":
                map_ref = col.get("map", "")
                if isinstance(map_ref, str) and map_ref and map_ref not in defined_lists:
                    raise ValueError(
                        f"Column '{col['name']}' in '{table['name']}' references undefined map "
                        f"'{map_ref}'. Defined lists: {sorted(defined_lists)}"
                    )

            if generator == "json_object":
                for field in col.get("fields", []):
                    key = field.get("key", "<unnamed>")
                    fg = field.get("generator", "")
                    if fg == "from_list":
                        ref = field.get("list", "")
                        if ref not in defined_lists:
                            raise ValueError(
                                f"json_object field '{key}' in column '{col['name']}' / '{table['name']}' "
                                f"references undefined list '{ref}'. Defined lists: {sorted(defined_lists)}"
                            )
                    if fg == "json_array":
                        items = field.get("items", {})
                        if items.get("generator") == "from_list":
                            ref = items.get("list", "")
                            if ref not in defined_lists:
                                raise ValueError(
                                    f"json_array items in field '{key}' / column '{col['name']}' / '{table['name']}' "
                                    f"references undefined list '{ref}'. Defined lists: {sorted(defined_lists)}"
                                )
