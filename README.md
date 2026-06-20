# star-schema-gen

Generate Snowflake star schemas with realistic synthetic data from a YAML spec file.

One command turns a spec into three things:

```
output/
├── ddl/
│   ├── my_schema_create.sql      ← run this first in Snowflake
│   └── my_schema_copy_into.sql   ← run this after PUT
└── data/
    ├── dim_users.csv             ← referential integrity guaranteed
    ├── dim_date.csv
    └── fct_events.csv            ← FKs always resolve to dim rows
```

---

## Quick start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Generate the starter schema (copy this, make it yours)
python main.py --spec specs/starter.yaml --output output/

# 3. Load into Snowflake
snowsql -c <your_connection> -f output/ddl/starter_create.sql
snowsql -c <your_connection> --query "PUT file://output/data/*.csv @ANALYTICS.MY_SCHEMA.synthetic_data_stage AUTO_COMPRESS=TRUE;"
snowsql -c <your_connection> -f output/ddl/starter_copy_into.sql

# Try a domain example
python main.py --spec specs/examples/sales_dwh.yaml --output output/
```

---

## Writing your own spec

1. Copy the starter and rename it:
   ```bash
   cp specs/starter.yaml specs/my_project.yaml
   ```

2. Change the three header fields at the top:
   ```yaml
   schema:      my_project     # used as the output filename prefix
   database:    ANALYTICS      # your Snowflake database
   schema_name: MY_SCHEMA      # your Snowflake schema
   ```

3. Rename tables and columns. Adjust `rows:` counts. Add or remove columns.

4. Run it:
   ```bash
   python main.py --spec specs/my_project.yaml --output output/
   ```

The starter spec is heavily annotated — every concept is explained inline. Start there.

---

## Project layout

```
star-schema-gen/
├── main.py                        entry point — run this
├── requirements.txt               faker + pyyaml
│
├── specs/
│   ├── starter.yaml               ← start here — copy and customise
│   └── examples/
│       ├── sales_dwh.yaml         retail sales warehouse
│       ├── healthcare_dwh.yaml    clinical encounters
│       └── canva_product.yaml     product analytics (events + MRR)
│
├── templates/                     pre-built value lists by domain
│   ├── ecommerce.yaml             order statuses, channels, payment methods
│   ├── finance.yaml               account types, transaction types, risk ratings
│   ├── healthcare.yaml            specialties, diagnoses, ICD-10 codes
│   ├── product_analytics.yaml     events, devices, features, subscription plans
│   └── saas.yaml                  plan tiers, churn reasons, support priorities
│
├── generator/                     Python source (you rarely need to touch this)
│   ├── schema_parser.py           reads and validates YAML specs
│   ├── ddl_generator.py           writes Snowflake DDL
│   └── data_generator.py          generates synthetic data rows
│
└── HOW_TO_USE.md                  full reference — all generators, all options
```

---

## Example specs

| Spec | Domain | Tables | Rows |
|------|--------|--------|------|
| `specs/starter.yaml` | Generic SaaS app — **start here** | 3 | 51,365 |
| `specs/examples/sales_dwh.yaml` | Retail / e-commerce | 5 (4 dims + 1 fact) | ~2M |
| `specs/examples/healthcare_dwh.yaml` | Clinical / healthcare | 6 (5 dims + 1 fact) | ~605k |
| `specs/examples/canva_product.yaml` | Product analytics + MRR | 5 (3 dims + 2 facts) | ~205k |

---

## Domain templates

Add one line to your spec to import a pre-built set of value lists:

```yaml
include_template: ecommerce     # or: finance, healthcare, saas, product_analytics
```

Your own `lists:` override any template list with the same key.

---

## Column generator cheatsheet

| Generator | What it produces | Key params |
|-----------|-----------------|------------|
| `uuid` | `3f7e-...` unique ID | — |
| `sequence` | 1, 2, 3, … | — |
| `first_name` / `last_name` / `full_name` | Realistic names | — |
| `email` | `jane@example.com` | — |
| `city` / `state` / `country` | Place names | `weights:` to bias countries |
| `date_range` | Random DATE in range | `start:` `end:` (ISO dates) |
| `datetime_range` | Random TIMESTAMP in range | `start:` `end:` |
| `date_sequence` | Sequential dates, one per row | `start:` |
| `random_int` | Integer in range | `min:` `max:` |
| `random_float` | Decimal in range | `min:` `max:` `decimals:` |
| `boolean` | true / false | — |
| `category` | Pick from inline list | `values: [A,B,C]` or `weights: {A: 0.7, B: 0.3}` |
| `from_list` | Pick from a named list | `list: <name>` |
| `correlated` | Value driven by another column | `depends_on:` `map:` `default:` |
| `json_object` | JSON string with nested fields | `fields: [...]` |

> **Full documentation:** see [HOW_TO_USE.md](HOW_TO_USE.md)
