# Synthetic Star Schema Generator — How to Use

Turn a YAML spec into Snowflake DDL + realistic CSV data in one command.
Great for prototypes, BI demos, analytics practice, and wireframe validation.

---

## Quick Start

```bash
# 1. Install dependencies (one-time)
pip install -r requirements.txt

# 2. Run the Canva product analytics demo
python main.py --spec specs/canva_product.yaml --output output/

# 3. Check what was generated
ls output/ddl/     # → canva_product_create.sql, canva_product_copy_into.sql
ls output/data/    # → dim_date.csv, dim_users.csv, fct_events.csv, ...
```

Or from Claude Code:
```
/generate-schema specs/canva_product.yaml
```

---

## What Gets Generated

For every spec, the tool produces three things:

```
output/
├── ddl/
│   ├── <schema>_create.sql       ← CREATE TABLE + stage (run this first)
│   └── <schema>_copy_into.sql    ← COPY INTO for each table
└── data/
    ├── dim_users.csv
    ├── dim_templates.csv
    └── fct_events.csv             ← with injected dupes if configured
```

---

## How a Spec File Works

A spec is a YAML file with three sections:

```
┌────────────────────────────────────────────────────────────┐
│  Header         database, schema_name, optional template   │
│  lists:         named value pools (shared across tables)   │
│  dimensions[]   lookup / reference tables                  │
│  facts[]        event / transaction / snapshot tables      │
└────────────────────────────────────────────────────────────┘
```

### Minimal working example

```yaml
schema: my_app
database: ANALYTICS
schema_name: APP

dimensions:
  - name: dim_users
    rows: 1000
    columns:
      - {name: user_sk,  type: NUMBER,       role: surrogate_key}
      - {name: user_id,  type: VARCHAR(36),  role: natural_key, generator: uuid}
      - {name: email,    type: VARCHAR(120),  generator: email}
      - {name: country,  type: VARCHAR(60),   generator: country}
      - {name: signed_up, type: DATE,         generator: date_range, start: "2025-01-01", end: "2025-12-31"}

facts:
  - name: fct_logins
    rows: 20000
    columns:
      - {name: login_sk,   type: NUMBER, role: surrogate_key}
      - {name: user_sk,    type: NUMBER, role: foreign_key, references: dim_users.user_sk}
      - {name: login_date, type: DATE,   generator: date_range, start: "2025-01-01", end: "2025-12-31"}
```

Run it: `python main.py --spec specs/my_app.yaml --output output/`

---

## Configuring Columns

Every column needs a `name`, a `type`, and usually a `generator`.

```yaml
- name: acquisition_channel    # column name in Snowflake
  type: VARCHAR(30)            # Snowflake data type
  role: attribute              # optional — see roles table below
  generator: from_list         # how to generate the data
  list: acquisition_channels   # extra params depend on the generator
```

### Column roles

| Role | What it does |
|------|--------------|
| `surrogate_key` | `AUTOINCREMENT PRIMARY KEY` — automatically excluded from the CSV load |
| `natural_key` | Business key, included in load |
| `foreign_key` | Must also set `references: dim_table.column` — values drawn from that dim |
| `attribute` | Standard column (default if role is omitted) |
| `measure` | Same as attribute — semantic label for BI tools |

### Quoting types with commas

Wrap types that contain commas in quotes to prevent YAML parsing errors:

```yaml
type: "NUMBER(10,2)"    # ✅ correct
type: NUMBER(10,2)      # ❌ YAML parses the comma as a field separator
```

---

## All Generators

### Identifiers

| Generator | Output | Notes |
|-----------|--------|-------|
| `uuid` | `3f7e9c2a-1b4d-...` | Unique per row |
| `sequence` | `1`, `2`, `3`, … | Auto-incrementing integer |

### People & organisations

| Generator | Example output |
|-----------|---------------|
| `full_name` | `Jane Smith` |
| `first_name` | `Jane` |
| `last_name` | `Smith` |
| `email` | `jsmith@example.com` |
| `phone` | `+1 (555) 234-5678` |
| `company` | `Acme Corp` |
| `job_title` | `Senior Product Manager` |
| `department` | `Engineering` |

### Geography

| Generator | Example output |
|-----------|---------------|
| `city` | `Austin` |
| `state` | `Texas` |
| `zip_code` | `78701` |
| `country` | Random country — add `weights:` to bias toward specific countries |

### Numbers & booleans

| Generator | Required params | Optional | Example |
|-----------|-----------------|----------|---------|
| `random_int` | `min`, `max` | — | `42` |
| `random_float` | `min`, `max` | `decimals` (default 2) | `12.99` |
| `boolean` | — | — | `true` / `false` |

### Dates & timestamps

| Generator | Required params | Output | Notes |
|-----------|-----------------|--------|-------|
| `date_range` | `start`, `end` | DATE | Random date in range |
| `datetime_range` | `start`, `end` | TIMESTAMP | Random date + time |
| `date_sequence` | `start` | DATE | One date per row in order — use for date dimensions |

```yaml
# Date dimension — one row per day, no gaps
- {name: calendar_date, type: DATE, generator: date_sequence, start: "2025-01-01"}

# Event timestamp — random moment in the year
- {name: event_ts, type: TIMESTAMP_NTZ, generator: datetime_range, start: "2025-01-01", end: "2025-12-31"}
```

### Categories & lists

| Generator | How to use |
|-----------|-----------|
| `category` | Inline list with `values: [A, B, C]` or weighted with `weights: {A: 0.7, B: 0.3}` |
| `from_list` | Pick from a named list defined in `lists:` — reusable across tables |
| `correlated` | Value depends on another column already generated in the same row |
| `json_object` | Outputs a JSON string — can contain nested arrays via `json_array` |

### Other

| Generator | Example |
|-----------|---------|
| `product_name` | `Streamlined content platform` |
| `currency_code` | `USD`, `EUR`, `GBP` |

---

## Making Data Realistic

### 1. Control distributions with weights

Without weights, each option is equally likely. Use weights to match real-world frequencies:

```yaml
- name: acquisition_channel
  type: VARCHAR(30)
  generator: category
  weights:
    organic: 0.45       # 45% of users come from organic search
    paid_search: 0.22
    social: 0.21
    referral: 0.12
```

Or define the weights in a named list for reuse:

```yaml
lists:
  channels:
    organic: 0.45
    paid_search: 0.22
    social: 0.21
    referral: 0.12

columns:
  - {name: channel, type: VARCHAR(30), generator: from_list, list: channels}
```

### 2. Set your time horizon

Change the `start` / `end` dates on any date column to shift your analysis window:

```yaml
# Shift to 2024 — change both dates on all date columns
- {name: event_date, type: DATE, generator: date_range, start: "2024-01-01", end: "2024-12-31"}
```

For a date dimension, also update `rows:` to match:

```yaml
# 2024 is a leap year → 366 days
- name: dim_date
  rows: 366
  columns:
    - {name: calendar_date, type: DATE, generator: date_sequence, start: "2024-01-01"}
```

### 3. Correlate columns within the same row

Make one column's value depend on another column already generated in the same row.
**The parent column must appear BEFORE the correlated column.**

```yaml
lists:
  plan_features:
    free:  [Basic Dashboard, 5 Users, 1GB Storage]
    pro:   [Advanced Analytics, Unlimited Users, 100GB Storage, SSO]
    teams: [Advanced Analytics, Unlimited Users, Unlimited Storage, SSO, Audit Logs]

columns:
  - name: plan                     # generated first
    type: VARCHAR(20)
    generator: from_list
    list: subscription_plans

  - name: feature_set              # uses the value from 'plan' above
    type: VARCHAR(200)
    generator: correlated
    depends_on: plan               # name of the parent column
    map: plan_features             # named list: parent_value → child options
    default: Basic Dashboard       # fallback if plan value not in map
```

The map can contain:
- **List** → picks one at random: `pro: [Feature A, Feature B, Feature C]`
- **Weighted dict** → picks by weight: `bug: {Critical: 0.20, High: 0.40, Medium: 0.30, Low: 0.10}`
- **Scalar** → returns the value directly: `pro: 12.99`

### 4. Generate JSON for semi-structured columns

```yaml
- name: properties_json
  type: VARCHAR
  generator: json_object
  fields:
    - {key: template_id,  generator: random_int,  min: 1, max: 60}
    - {key: design_type,  generator: from_list,   list: design_types}
    - key: features_used
      generator: json_array              # produces a JSON array
      items: {generator: from_list, list: feature_names}
      min_items: 1
      max_items: 4                       # picks 1–4 unique values
```

Output: `{"template_id": 23, "design_type": "story", "features_used": ["animation", "text", "image"]}`

In Snowflake:
```sql
-- Extract a scalar field
select parse_json(properties_json):template_id::int as template_id from fct_events;

-- Explode an array field
select f.value::string as feature
from fct_events,
     lateral flatten(input => parse_json(properties_json):features_used) f;
```

### 5. Inject duplicate rows for data quality practice

Simulates double-ingestion — great for teaching `QUALIFY ROW_NUMBER()` dedup patterns:

```yaml
- name: fct_events
  rows: 150000
  inject_duplicates: 0.015   # adds ~1.5% extra duplicate rows
```

Dedup in Snowflake:
```sql
select * from fct_events
qualify row_number() over (partition by event_id order by loaded_at desc) = 1;
```

### 6. Reuse lists across multiple tables

Define once, reference anywhere — guaranteed consistent values across tables:

```yaml
lists:
  countries:
    US: 0.30
    AU: 0.10
    GB: 0.12

dimensions:
  - name: dim_users
    columns:
      - {name: country, generator: from_list, list: countries}

  - name: dim_stores
    columns:
      - {name: store_country, generator: from_list, list: countries}
```

---

## Domain Templates

Jump-start a domain without writing all the lists yourself. Add one line to your spec:

```yaml
include_template: product_analytics
```

Your own `lists:` are merged on top — same key in your spec wins.

| Template | What's included |
|----------|----------------|
| `product_analytics` | Event names, devices, design types, features, subscription plans, user segments, acquisition channels |
| `ecommerce` | Product categories, sub-categories, order statuses, payment methods, channels, shipping |
| `healthcare` | Specialties, procedures, diagnosis categories, ICD-10 codes, insurance types, encounter types |
| `finance` | Account types, transaction types, merchant categories, risk ratings, loan purposes |
| `saas` | Plan tiers, features, event types, churn reasons, support ticket priorities |

To create your own domain template, add a `.yaml` file to `templates/` with a top-level `lists:` key.

---

## Special Table Features

### Date dimension (no gaps)

Use `date_sequence` + set `rows` to exactly the number of days in your range:

```yaml
- name: dim_date
  rows: 365               # 2025 = 365 days
  columns:
    - {name: date_sk,       type: NUMBER, role: surrogate_key}
    - {name: calendar_date, type: DATE,   generator: date_sequence, start: "2025-01-01"}
    - {name: day_of_week,   type: VARCHAR(10), generator: from_list, list: day_names}
    - {name: is_weekend,    type: BOOLEAN,     generator: boolean}
```

### SCD Type 2

Add `scd_type: 2` to a dimension — the generator appends `effective_date`, `expiry_date`, and `is_current` automatically:

```yaml
- name: dim_users
  rows: 3000
  scd_type: 2
  columns:
    - ...     # effective_date / expiry_date / is_current added automatically
```

### Snapshot (semi-additive) fact tables

MRR, subscriber counts, and inventory are semi-additive: valid to `SUM` across users on a single day, but double-counting if summed across days.

```yaml
- name: fct_daily_subscriptions
  rows: 50000
  grain: one row per active subscriber per day (snapshot / semi-additive)
  columns:
    - {name: snapshot_date, type: DATE,         generator: date_range, start: "2025-01-01", end: "2025-12-31"}
    - {name: mrr,           type: "NUMBER(8,2)", generator: random_float, min: 12.99, max: 29.99}
```

In Snowflake — always filter to one date before summing:
```sql
-- ✅ CORRECT: MRR on a specific day
select sum(mrr) from fct_daily_subscriptions
where snapshot_date = '2025-12-31';

-- ❌ WRONG: sums every row across all days — massively over-counts
select sum(mrr) from fct_daily_subscriptions;
```

---

## Creating a New Spec From Scratch

1. Copy an existing spec as a starting point:
   ```bash
   cp specs/canva_product.yaml specs/my_project.yaml
   ```

2. Change the header:
   ```yaml
   schema: my_project
   database: ANALYTICS
   schema_name: MY_SCHEMA
   ```

3. Rename tables and columns to your domain.

4. Set `rows:` counts:
   - Small dimensions (lookup tables): 50–500
   - Large dimensions (users, products): 1,000–100,000
   - Fact tables: 10,000–10,000,000

5. Add a `lists:` section for your domain-specific values, or use `include_template:`.

6. Run it and check the output:
   ```bash
   python main.py --spec specs/my_project.yaml --output output/
   ```

---

## Loading into Snowflake

```bash
# 1. Create schema + tables (run once)
snowsql -c <your_connection> -f output/ddl/canva_product_create.sql

# 2. Stage the CSV files
snowsql -c <your_connection> --query \
  "PUT file://$(pwd)/output/data/*.csv @ANALYTICS.PRODUCT.synthetic_data_stage AUTO_COMPRESS=TRUE;"

# 3. Load data into tables
snowsql -c <your_connection> -f output/ddl/canva_product_copy_into.sql
```

The DDL uses `CREATE OR REPLACE` — safe to re-run after changing the spec and regenerating.

---

## Troubleshooting

| Error | What to do |
|-------|-----------|
| `Quote types containing commas` | Use `type: "NUMBER(10,2)"` — quotes required in YAML |
| `named list 'X' not defined` | Add `X:` under `lists:` or check for a typo |
| `Template 'X' not found` | Confirm `templates/X.yaml` exists |
| `correlated requires depends_on` | Add `depends_on: <column_name>` |
| Correlated column picks wrong values | Parent column must appear BEFORE the correlated one in `columns:` |
| `json_object requires fields` | Add `fields: [...]` list to the column |
| Date dimension has gaps | Use `date_sequence` (not `date_range`) and set `rows:` to the exact day count |
| MRR sums look too large | You're summing across all snapshot dates — filter to a single date first |
