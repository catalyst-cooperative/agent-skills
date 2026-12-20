# Table Naming and Tiers

## Use this when

- Interpreting a table name such as `out_eia923__generation` or `_core_eia860__cooling_equipment`.
- Choosing between `out_*`, `core_*`, `_core_*` and raw tables, or judging how far to trust a table.

## Table and asset naming conventions

PUDL asset names follow this pattern (double underscore separates source from the rest):

```text
{layer}_{source}__{asset_type}_{asset_name}
```

### Layers

| Prefix   | Layer        | What it contains                                                                                                      |
| -------- | ------------ | --------------------------------------------------------------------------------------------------------------------- |
| `raw_`   | Raw          | Direct extractions from source files — pickle files, not analyst-facing                                               |
| `core_`  | Core         | Cleaned, normalized, well-modeled building blocks with logical primary keys and tidy structure                        |
| `out_`   | Output       | Wide, analyst-ready tables — joined foreign keys, decoded codes, **start here for analysis**                          |
| `_core_` | Intermediate | Private processing steps, not intended for users; may appear in outputs temporarily but can be removed without notice |

`source` is the dataset short code (e.g. `eia860`, `ferc1`, `epacems`). In the output
layer it is optional, since some assets combine multiple sources. Use `pudl` as the
source when an asset was derived by PUDL contributors (e.g. entity-resolution tables).
For the full list of source codes see [Source Metadata](./source-metadata.md).

### Asset types (core layer)

The `asset_type` component describes the data model role of the table:

| Type                            | Meaning                                                          | Example                                 |
| ------------------------------- | ---------------------------------------------------------------- | --------------------------------------- |
| `assn`                          | Association — links entities across datasets                     | `core_pudl__assn_plants_eia`            |
| `changelog`                     | Tracks first-reported change in entity attributes over time      | `core_eia860m__changelog_generators`    |
| `codes`                         | Categorical code lookup table (from source data dictionaries)    | `core_eia__codes_balancing_authorities` |
| `entity`                        | Static entity attributes (e.g. plant location, boiler ownership) | `core_eia__entity_boilers`              |
| `scd`                           | Slowly changing dimension — attributes that rarely change        | `core_eia860__scd_generators`           |
| `yearly` / `monthly` / `hourly` | Time-series measurements at the stated frequency                 | `core_ferc1__yearly_plant_in_service`   |

In the output layer, `asset_type` often describes reporting frequency and is optional.
Examples: `out_eia923__monthly_generation`, `out_ferc714__hourly_planning_area_demand`.
