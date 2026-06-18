# generate-schema

Generate a Snowflake star schema with synthetic data from a YAML specification.

## Usage

```
/generate-schema [spec_path]
```

If `$ARGUMENTS` is provided, use it as the spec path. Otherwise list available specs in `specs/` and ask the user which to use.

## Steps

1. **Confirm spec path.** If no argument was given, list `specs/*.yaml` and ask. If only one spec exists, use it directly.

2. **Validate dependencies.** Check that `faker` and `pyyaml` are installed:
   ```bash
   pip show faker pyyaml 2>&1 | grep -E "^(Name|not found)"
   ```
   If missing, run `pip install -r requirements.txt` first.

3. **Run the generator:**
   ```bash
   python main.py --spec <spec_path> --output output/
   ```

4. **Report output.** After success, show:
   - Path to DDL file (`output/ddl/<schema>_create.sql`)
   - Path to COPY INTO file (`output/ddl/<schema>_copy_into.sql`)
   - Each data file path with its row count
   - The recommended load order (dims before facts)

5. **Show next steps** for loading into Snowflake:
   ```sql
   -- 1. Run DDL (creates schema, stage, tables)
   snowsql -c <your_connection> -f output/ddl/<schema>_create.sql

   -- 2. PUT data files to stage
   PUT file://output/data/*.csv @CORE.synthetic_data_stage AUTO_COMPRESS=TRUE;

   -- 3. Run COPY INTO
   snowsql -c <your_connection> -f output/ddl/<schema>_copy_into.sql
   ```

## Modifying a spec

If the user asks to change the schema (add a table, change row counts, add a column), edit the YAML spec and re-run. The generator is fully idempotent — DDL uses `CREATE OR REPLACE`.

## Creating a new spec

A valid spec needs:
- `schema`, `database`, `schema_name` (top level)
- `dimensions[]` and/or `facts[]`

Each table needs `name`, `rows`, and `columns[]` with at least one `role: surrogate_key` column.

### Column roles
| Role | Behaviour |
|------|-----------|
| `surrogate_key` | `NUMBER AUTOINCREMENT PRIMARY KEY` — excluded from CSV load |
| `natural_key` | VARCHAR business key, included in load |
| `foreign_key` | Must set `references: <table>.<col>` — values drawn from that dim's SK pool |
| `attribute` | Standard column, loaded as-is |
| `measure` | Same as attribute (semantic marker only) |

### Available generators

**Built-in:**  
`uuid` · `sequence` · `full_name` · `first_name` · `last_name` · `email` · `phone` · `company` · `city` · `state` · `zip_code` · `country` · `job_title` · `department` · `product_name` · `boolean` · `currency_code` · `date_range` · `random_float` · `random_int` · `category`

**date_range** — requires `start` and `end` (ISO dates)  
**random_float** — requires `min`, `max`; optional `decimals` (default 2)  
**random_int** — requires `min`, `max`  
**category** — requires `values: [...]` or `weights: {label: weight, ...}`  
**country** — optional `weights: {country_name: weight, ...}`

**Custom value lists:**

`from_list` — picks from a named list defined in the `lists:` section (supports flat arrays or weighted dicts):
```yaml
lists:
  my_statuses: [Active, Inactive, Suspended]

columns:
  - name: status
    type: VARCHAR(20)
    generator: from_list
    list: my_statuses
    weights: {Active: 0.80, Inactive: 0.15, Suspended: 0.05}   # optional override
```

`correlated` — value depends on a sibling column already generated in the same row:
```yaml
lists:
  region_countries:
    EMEA: [Germany, France, UK, Netherlands]
    APAC: [Japan, Australia, Singapore, India]
    AMER: [USA, Canada, Brazil, Mexico]

columns:
  - {name: region,  generator: from_list, list: regions}
  - name: country
    generator: correlated
    depends_on: region          # must appear AFTER the parent column
    map: region_countries       # named list key (dict of lists) OR inline dict
    default: Unknown            # used when parent value has no entry in map
```

The `map` value can also be an inline dict instead of a list name.  
The parent list can also be a dict-of-dicts for weighted child picks (see `ticket_priorities` in `templates/saas.yaml`).

### Domain templates

Add `include_template: <name>` at the top of your spec to import pre-built lists.  
Available: `ecommerce` · `healthcare` · `finance` · `saas`

```yaml
include_template: healthcare
lists:
  my_extra_list: [A, B, C]   # merged on top — your lists win on key conflicts
```

Template files live in `templates/<name>.yaml`. To create a custom domain template, add a YAML file there with a top-level `lists:` key.

### SCD Type 2
Add `scd_type: 2` to a dimension — generator appends `effective_date`, `expiry_date`, `is_current` columns automatically.
