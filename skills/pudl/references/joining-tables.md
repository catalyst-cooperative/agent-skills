# Joining PUDL Tables

## Use this when

- Combining any two PUDL tables, especially FERC-sourced with EIA-sourced ones.
- Choosing between a name column and an ID column as a join key, or asking whether an ID is stable.
- Mapping raw FERC Form 1 IDs to `utility_id_ferc1` and `utility_id_pudl`.
- Deciding which ID, generator, boiler or unit column identifies an entity, and whether it is safe to keep across PUDL releases.
- Matching names from a spreadsheet or a question to PUDL entities.

The jq examples assume `PKG=$(python scripts/fetch_descriptor.py --print-dir)/pudl_parquet_datapackage.json`.

## Procedure for any join or ID question

1. **Use the exact column and table names the user gave.**
    Search every resource in the descriptor for that exact name before reading about similar ones.
    `unit_id_pudl`, `utility_id_pudl`, `plant_id_pudl` and `unit_id_eia` are different columns; never answer about a similar column and conclude the requested one does not exist.
1. **Read each table's `primaryKey` and `foreignKeys`** with jq (below).
    The descriptor is the only place these are declared.
    The `primaryKey` lists every column of the grain, including the date column.
1. **Pick the join column.**
    If both tables declare a foreign key to the same entity table (for example both point `plant_id_pudl` at `core_pudl__entity_plants_pudl`), join on that column.
    Otherwise route through the crosswalk tables in the next section.
1. **Run the join in DuckDB** (or polars) over the Parquet files.
    See [Loading PUDL Parquet Tables](./loading-parquet.md) for the S3 setup, sampling and size checks, and [Units](./units.md) before summing quantities.

## Which ID identifies what

Agencies assign their own IDs, and PUDL adds its own.
PUDL-assigned IDs link the agencies together, but their values can change between PUDL releases; the agency IDs are the durable ones.

| Entity    | Agency IDs                                                  | PUDL-assigned ID  | Hub or crosswalk                                                                                                 |
| --------- | ----------------------------------------------------------- | ----------------- | ---------------------------------------------------------------------------------------------------------------- |
| Utility   | `utility_id_eia`; `utility_id_ferc1` (itself PUDL-assigned) | `utility_id_pudl` | `core_pudl__entity_utilities_pudl`, `core_pudl__assn_eia_pudl_utilities`, `core_pudl__assn_ferc1_pudl_utilities` |
| Plant     | `plant_id_eia`; `plant_id_ferc1` and `plant_name_ferc1`     | `plant_id_pudl`   | `core_pudl__entity_plants_pudl`, `core_pudl__assn_eia_pudl_plants`, `core_pudl__assn_ferc1_pudl_plants`          |
| Generator | `generator_id`, unique only within a `plant_id_eia`         | none              | `core_eia__entity_generators`                                                                                    |
| Boiler    | `boiler_id`, unique only within a `plant_id_eia`            | none              | `core_eia860__assn_boiler_generator` links boilers to generators                                                 |
| Unit      | `unit_id_eia` (EIA-reported where available)                | `unit_id_pudl`    | built from the boiler-generator association; unique only within a `plant_id_eia`                                 |

- The descriptor carries a warning on each PUDL-assigned ID, for example `plant_id_pudl` "May not be constant over time", `utility_id_pudl` "May not be stable over time", `utility_id_ferc1` "is not expected to be stable from year to year", `unit_id_pudl` "is not guaranteed to be static long term".
- Within one release, use the PUDL IDs to link agencies.
    Across releases, store the agency IDs and look the PUDL ID up again in each release through the `core_pudl__assn_*` tables.
- `generator_id`, `boiler_id` and the unit IDs are only meaningful together with `plant_id_eia`, and a unit ID can be NULL where PUDL could not assign one.
- To find an entity from a name, search the entity tables (`core_pudl__entity_utilities_pudl`, `core_eia__entity_plants`), confirm the match, and use its ID from then on.

### Time columns

FERC Form 1 tables are yearly and carry `report_year`; EIA tables carry `report_date`, monthly or yearly.
Read the grain from each table's `primaryKey`, and truncate or aggregate the finer side to the coarser one before joining.

```sql
-- Monthly generation next to each generator's yearly attributes.
-- The join columns are the shared parts of both primary keys.
WITH gen AS (
    SELECT plant_id_eia, generator_id, date_trunc('year', report_date) AS report_date,
        sum(net_generation_mwh) AS net_generation_mwh
    FROM read_parquet('s3://pudl.catalyst.coop/nightly/out_eia923__monthly_generation.parquet')
    WHERE report_date >= '2022-01-01'
    GROUP BY ALL
)
SELECT gen.*, g.capacity_mw
FROM gen
LEFT JOIN read_parquet('s3://pudl.catalyst.coop/nightly/out_eia__yearly_generators.parquet') AS g
    USING (plant_id_eia, generator_id, report_date);
```

## Joining PUDL tables: use declared foreign keys, and PUDL's ID crosswalks

**Before joining two PUDL resources, check `schema.foreignKeys` on each — don't join
on matching column names, and never join on a name/label field when an ID field is
available.** This is the general `datapackage` skill rule (see its
[Joining resources](../../datapackage/references/joining-resources.md)),
and it applies with extra force in PUDL because the same real-world entity (a
utility, a plant) is reported under **different ID systems by different source
agencies** — FERC assigns its own utility IDs, EIA assigns its own, and they don't
match.

```bash
# Check a table's declared primary key and foreign keys before joining.
# A table with none has these properties absent (or `[]` in older releases): treat both as "none declared".
jq '.resources[] | select(.name == "out_ferc1__yearly_income_statements_sched114") | {primaryKey: (.schema.primaryKey // []), foreignKeys: (.schema.foreignKeys // [])}' "$PKG"
```

To see how two tables relate, list the foreign keys of both and look for a shared target:

```bash
jq -r '.resources[] | select(.name == "out_eia923__monthly_generation" or .name == "out_eia__yearly_generators") | "\(.name)  pk=\(.schema.primaryKey // [])\n" + ((.schema.foreignKeys // []) | map("  \(.fields) -> \(.reference.resource)") | join("\n"))' "$PKG"
```

PUDL resolves the multi-agency-ID problem with a **crosswalk hub**:
`utility_id_pudl` (and `plant_id_pudl` for plants) is PUDL's own surrogate ID, and
`core_pudl__assn_*` tables declare the links from each source system's ID to it —
for example `out_ferc1__yearly_income_statements_sched114.utility_id_ferc1` has a
declared foreign key to `core_pudl__assn_ferc1_pudl_utilities.utility_id_ferc1`,
and `core_pudl__assn_eia_pudl_utilities.utility_id_pudl` links to the same
`core_pudl__entity_utilities_pudl` hub. To join a FERC-sourced table to an
EIA-sourced table, route through `utility_id_pudl`, not through utility name
strings:

```
out_ferc1__...(utility_id_ferc1)
  → core_pudl__assn_ferc1_pudl_utilities (utility_id_ferc1 → utility_id_pudl)
  → core_pudl__assn_eia_pudl_utilities (utility_id_pudl → utility_id_eia)
  → core_eia861__... (utility_id_eia)
```

**Many `out_*` tables already carry `utility_id_pudl` and `plant_id_pudl`.**
When both tables you want to join carry the same PUDL ID with a declared foreign key to the same entity table, join on that column directly; the crosswalk hops above are for raw and `core_*` tables that only have the agency ID.

**Declared `foreignKeys` coverage varies by table and can change over time** — a
table may carry a `utility_id_eia` or `plant_id_eia` column with no `foreignKeys`
entry pointing it at the corresponding crosswalk table, even though it's the same
key. Don't take an undeclared link as evidence no relationship exists: check for it
with jq first, but if it's absent, still prefer joining on the shared `utility_id_*`
/ `plant_id_*` column over a name column — the ID system is the reliable part even
when the formal declaration is missing — and treat the result as unverified until
you spot-check it (e.g. confirm a handful of joined rows resolve to the entity you
expect).

**Worked failure mode**: searching a table by utility *name* (e.g.
`utility_name_eia ILIKE '%tri-state%'`) can return an entirely unrelated company —
"Tri-State Electric Member Corp," a Georgia/Tennessee/North Carolina cooperative,
is a false-positive match for a search meant to find Colorado's "Tri-State
Generation and Transmission Association." Going through the ID crosswalk
(`utility_id_ferc1` → `utility_id_pudl` → `utility_id_eia`) instead of name
matching returns the correct entity and would have caught the mismatch immediately,
since the crosswalked EIA ID and the name-matched EIA ID are different numbers.

### Raw FERC Form 1 IDs to PUDL IDs and names

The raw per-form FERC tables identify a respondent by the agency's own ID: `entity_id` in raw XBRL tables (2021 onward) and `respondent_id` in raw DBF tables (through 2020).
PUDL assigns one `utility_id_ferc1` to a utility across both eras, and `utility_id_pudl` to link it to the other agencies.
Three crosswalk tables connect them; every Form 1 table in the main PUDL descriptor already carries the integrated IDs and `utility_name_ferc1`.

| Table                                       | Links                                                             |
| ------------------------------------------- | ----------------------------------------------------------------- |
| `core_pudl__assn_ferc1_xbrl_pudl_utilities` | `utility_id_ferc1_xbrl` (raw `entity_id`) → `utility_id_ferc1`    |
| `core_pudl__assn_ferc1_dbf_pudl_utilities`  | `utility_id_ferc1_dbf` (raw `respondent_id`) → `utility_id_ferc1` |
| `core_pudl__assn_ferc1_pudl_utilities`      | `utility_id_ferc1` → `utility_id_pudl`, with `utility_name_ferc1` |
| `core_pudl__entity_utilities_pudl`          | `utility_id_pudl` → `utility_name_pudl`                           |

```sql
-- Raw XBRL: entity_id to the PUDL IDs and names
SELECT x.entity_id, a.utility_id_ferc1, a.utility_id_pudl, a.utility_name_ferc1, e.utility_name_pudl
FROM (SELECT DISTINCT entity_id FROM read_parquet('s3://pudl.catalyst.coop/nightly/ferc1_xbrl/miscellaneous_general_expenses_335_duration.parquet')) AS x
LEFT JOIN read_parquet('s3://pudl.catalyst.coop/nightly/core_pudl__assn_ferc1_xbrl_pudl_utilities.parquet') AS xa
    ON x.entity_id = xa.utility_id_ferc1_xbrl
LEFT JOIN read_parquet('s3://pudl.catalyst.coop/nightly/core_pudl__assn_ferc1_pudl_utilities.parquet') AS a
    USING (utility_id_ferc1)
LEFT JOIN read_parquet('s3://pudl.catalyst.coop/nightly/core_pudl__entity_utilities_pudl.parquet') AS e
    USING (utility_id_pudl);
```

For a raw DBF table, join `respondent_id` to `core_pudl__assn_ferc1_dbf_pudl_utilities.utility_id_ferc1_dbf` in the same way.
Use `LEFT JOIN` and count the rows with a NULL `utility_id_ferc1` or `utility_id_pudl` before dropping them: a respondent may not be mapped, and a `utility_id_ferc1` may have no `utility_id_pudl`.
Display `utility_name_ferc1` for a FERC-only analysis and `utility_name_pudl` when mixing with other sources.
