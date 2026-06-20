import csv
import json
import random
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from faker import Faker

# Fixed seeds ensure the same spec always produces identical output files
fake = Faker()
Faker.seed(42)
random.seed(42)


def generate_all_data(spec: dict, output_dir: str):
    out = Path(output_dir) / "data"
    out.mkdir(parents=True, exist_ok=True)

    spec_lists = spec.get("lists", {})
    dim_sk_pools: dict[str, list[int]] = {}

    # Dimensions must be written first so their SK pools are available
    # when fact FK columns resolve random.choice(pool)
    for dim in spec.get("dimensions", []):
        sk_pool = _write_table(dim, out, dim_sk_pools, spec_lists, is_fact=False)
        dim_sk_pools[dim["name"]] = sk_pool

    for fact in spec.get("facts", []):
        _write_table(fact, out, dim_sk_pools, spec_lists, is_fact=True)


def _write_table(
    table: dict,
    out_dir: Path,
    dim_sk_pools: dict,
    spec_lists: dict,
    is_fact: bool,
) -> list[int]:
    name = table["name"]
    rows = table["rows"]
    inject_frac = float(table.get("inject_duplicates", 0)) if is_fact else 0.0

    # Surrogate key is excluded — Snowflake AUTOINCREMENT populates it on load
    load_cols = [c for c in table["columns"] if c.get("role") != "surrogate_key"]
    if not is_fact and table.get("scd_type") == 2:
        load_cols += [
            {"name": "effective_date", "_scd": "effective_date"},
            {"name": "expiry_date",    "_scd": "expiry_date"},
            {"name": "is_current",     "_scd": "is_current"},
        ]

    filepath = out_dir / f"{name}.csv"

    if inject_frac > 0:
        # Must buffer all rows before sampling duplicates — can't sample from a stream
        all_rows: list[list] = []
        for i in range(1, rows + 1):
            row: list = []
            row_state: dict[str, Any] = {}
            for col in load_cols:
                val = _value(col, i, dim_sk_pools, spec_lists, row_state)
                row.append(val)
                row_state[col["name"]] = val
            all_rows.append(row)

        n_dupes = max(1, int(rows * inject_frac))
        dupes = random.sample(all_rows, min(n_dupes, rows))
        all_rows.extend(dupes)
        random.shuffle(all_rows)

        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
            writer.writerow([c["name"] for c in load_cols])
            for row in all_rows:
                writer.writerow(row)

        print(f"  {filepath.name}: {len(all_rows):,} rows (incl. {n_dupes:,} injected dupes)")
    else:
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
            writer.writerow([c["name"] for c in load_cols])
            for i in range(1, rows + 1):
                row = []
                row_state: dict[str, Any] = {}
                for col in load_cols:
                    val = _value(col, i, dim_sk_pools, spec_lists, row_state)
                    row.append(val)
                    row_state[col["name"]] = val
                writer.writerow(row)

        print(f"  {filepath.name}: {rows:,} rows")

    return list(range(1, rows + 1))


def _value(
    col: dict,
    row_idx: int,
    dim_sk_pools: dict,
    spec_lists: dict,
    row_state: dict,
) -> Any:
    scd = col.get("_scd")
    if scd == "effective_date":
        return fake.date_between(start_date="-3y", end_date=date.today())
    if scd == "expiry_date":
        return "9999-12-31"
    if scd == "is_current":
        return True

    role = col.get("role", "attribute")
    if role == "foreign_key":
        ref_table = col["references"].split(".")[0]
        pool = dim_sk_pools.get(ref_table, [1])
        return random.choice(pool)

    return _dispatch(col.get("generator", ""), col, row_idx, spec_lists, row_state)


def _dispatch(
    generator: str,
    col: dict,
    row_idx: int,
    spec_lists: dict,
    row_state: dict,
) -> Any:
    col_name = col.get("name") or col.get("key", "<unnamed>")

    # ── named list reference ───────────────────────────────────────────────
    if generator == "from_list":
        list_name = col.get("list", "")
        the_list = spec_lists.get(list_name)
        if the_list is None:
            raise ValueError(
                f"Column '{col_name}': named list '{list_name}' not defined. "
                f"Available lists: {sorted(spec_lists)}"
            )
        weights = col.get("weights", {})
        if weights:
            return _weighted_choice(weights)
        if isinstance(the_list, dict):
            return _weighted_choice(the_list)
        return random.choice(the_list)

    # ── correlated column (value depends on a sibling column) ─────────────
    if generator == "correlated":
        depends_on = col["depends_on"]
        parent_val = row_state.get(depends_on)

        map_ref = col.get("map", "")
        value_map = spec_lists.get(map_ref, {}) if isinstance(map_ref, str) else map_ref

        options = value_map.get(str(parent_val))
        if options is None:
            return col.get("default", fake.word())
        if isinstance(options, list):
            return random.choice(options)
        if isinstance(options, dict):
            return _weighted_choice(options)
        # scalar value (e.g. plan_mrr_values: {pro: 12.99})
        return options

    # ── JSON object (for semi-structured columns like properties_json) ─────
    if generator == "json_object":
        obj: dict = {}
        for field in col.get("fields", []):
            key = field["key"]
            # expose "name" so nested _dispatch calls produce useful error messages
            field_spec = {**field, "name": key}
            field_gen = field.get("generator", "")

            if field_gen == "json_array":
                items_spec = {**field.get("items", {}), "name": f"{key}[item]"}
                n = random.randint(field.get("min_items", 1), field.get("max_items", 3))
                arr: list = []
                seen: set = set()
                # Oversample by 4x to fill n unique items when the value pool is small;
                # stops early once n is reached to avoid an infinite loop on tiny lists
                for _ in range(n * 4):
                    if len(arr) >= n:
                        break
                    v = _dispatch(items_spec.get("generator", ""), items_spec, row_idx, spec_lists, row_state)
                    sv = str(v)
                    if sv not in seen:
                        arr.append(v)
                        seen.add(sv)
                obj[key] = arr
            else:
                obj[key] = _dispatch(field_gen, field_spec, row_idx, spec_lists, row_state)
        return json.dumps(obj)

    # ── built-in generators ────────────────────────────────────────────────
    if generator == "uuid":
        return str(uuid.uuid4())
    if generator == "sequence":
        return row_idx
    if generator == "full_name":
        return fake.name()
    if generator == "first_name":
        return fake.first_name()
    if generator == "last_name":
        return fake.last_name()
    if generator == "email":
        return fake.email()
    if generator == "phone":
        return fake.phone_number()
    if generator == "company":
        return fake.company()
    if generator == "city":
        return fake.city()
    if generator == "state":
        return fake.state()
    if generator == "zip_code":
        return fake.postcode()
    if generator == "job_title":
        return fake.job()
    if generator == "department":
        return random.choice(["Engineering", "Sales", "Marketing", "Finance", "HR", "Operations", "Legal"])
    if generator == "product_name":
        return fake.catch_phrase()
    if generator == "boolean":
        return random.choice([True, False])
    if generator == "currency_code":
        return random.choice(["USD", "EUR", "GBP", "JPY", "CAD", "AUD", "CHF", "SEK"])

    if generator == "country":
        weights = col.get("weights", {})
        return _weighted_choice(weights) if weights else fake.country()

    if generator == "category":
        weights = col.get("weights", {})
        values = col.get("values", [])
        if weights:
            return _weighted_choice(weights)
        return random.choice(values)

    if generator == "date_range":
        start = _parse_date(col.get("start", "2020-01-01"))
        end = _parse_date(col.get("end", "2025-12-31"))
        return fake.date_between(start_date=start, end_date=end)

    if generator == "datetime_range":
        start = _parse_date(col.get("start", "2020-01-01"))
        end = _parse_date(col.get("end", "2025-12-31"))
        return fake.date_time_between(start_date=start, end_date=end)

    if generator == "date_sequence":
        # row_idx is 1-based, so day 0 maps to `start` exactly
        start = _parse_date(col.get("start", "2020-01-01"))
        return start + timedelta(days=row_idx - 1)

    if generator == "random_float":
        lo = col.get("min", 0)
        hi = col.get("max", 1000)
        decimals = col.get("decimals", 2)
        return round(random.uniform(lo, hi), decimals)

    if generator == "random_int":
        lo = col.get("min", 0)
        hi = col.get("max", 1000)
        return random.randint(lo, hi)

    return _heuristic(col)


def _parse_date(s: str) -> date:
    return date.fromisoformat(s)


def _weighted_choice(weights: dict) -> str:
    items = list(weights.keys())
    wts = [float(w) for w in weights.values()]
    return random.choices(items, weights=wts, k=1)[0]


def _heuristic(col: dict) -> Any:
    n = col.get("name", "").lower()
    t = col.get("type", "VARCHAR").upper()

    if "date" in n:
        return fake.date_between(start_date="-3y", end_date=date.today())
    if "email" in n:
        return fake.email()
    if "name" in n:
        return fake.name()
    if any(x in n for x in ("amount", "revenue", "price", "cost", "total", "mrr")):
        return round(random.uniform(10, 10_000), 2)
    if any(x in n for x in ("qty", "quantity", "count", "units")):
        return random.randint(1, 500)
    if "NUMBER" in t or "INT" in t or "BIGINT" in t:
        return random.randint(1, 100_000)
    if "BOOLEAN" in t:
        return random.choice([True, False])
    if "FLOAT" in t or "DECIMAL" in t or "NUMERIC" in t:
        return round(random.uniform(0, 1000), 2)
    return fake.word()
