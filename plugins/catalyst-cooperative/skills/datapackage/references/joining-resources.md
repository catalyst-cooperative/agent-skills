# Joining Resources

## Use this when

- Combining two resources, or rolling one up, in any datapackage.
- Choosing a join column, or deciding whether a shared column name is safe to join on.
- A descriptor declares no `foreignKeys` where a relationship seems to exist.

## Joining resources: primary keys and foreign keys

**Before joining two resources, or aggregating one, check their declared keys —
don't infer a join column from matching names.** The Table Schema spec gives every
resource an explicit `schema.primaryKey` (the field or fields that uniquely identify
a row) and an optional `schema.foreignKeys` array (each entry a `fields` list plus a
`reference` naming the target resource and field it points to). When both ends of a
join are declared, you can walk the relationship directly instead of guessing:

```bash
# Check a resource's primary key and declared foreign keys together
jq '.resources[] | select(.name == "my_table") | {primaryKey: .schema.primaryKey, foreignKeys: .schema.foreignKeys}' "$PKG"

# Find every resource with at least one declared foreign key
jq '.resources[] | select(.schema.foreignKeys | length > 0) | .name' "$PKG"

# Find what a specific field's foreign key points to
jq '.resources[] | select(.name == "my_table") | .schema.foreignKeys[] | select(.fields == ["utility_id"])' "$PKG"
```

Two columns can share a name and still not be safe to join on — and, more subversively,
two columns that share a name can refer to *different entities*, not just different
formats of the same entity. A `name` field on two resources might be one resource's
row-identifying string and another's free-text label; only the declared `primaryKey`
tells you which. Never join on a human-readable name/label column (company name,
site name, description) when an ID column is available, even if the ID column's
values look opaque — string identity is a coincidence until proven otherwise, ID
identity is asserted by the schema.

**Not every join path is declared.** `foreignKeys` coverage is often incomplete in
real-world descriptors — a resource may have an obviously-joinable ID column (same
name, same apparent meaning as another resource's primary key) with no formal
`foreignKeys` entry linking them. Treat a missing declaration as "unverified," not
"no relationship exists": fall back to matching same-named ID columns across
resources, but confirm the join is sound before trusting its output — spot-check a
handful of joined rows, or verify a known identity (e.g. component values summing to
a reported total) rather than assuming a plausible-looking join is a correct one.

**Worked failure mode**: two resources each have a `facility_name` column that looks
joinable — same rough meaning, similar-looking values. Joining directly on
`facility_name` silently merges rows for facilities that share a name but are
different entities (a common company name reused across unrelated sites, or a
generic name like "Plant 1" reused across operators) — no error, no warning, just
rows matched to the wrong facility. Checking `schema.primaryKey` on the source
resource first would have shown the real identifying column (e.g. `facility_id`) to
join on instead.

## Using the declared keys in a query

Each `foreignKeys` entry names the local `fields` and the `reference.resource` /
`reference.fields` they point to. Both `fields` arrays are equal-length lists — for a
composite key, join on every corresponding pair, not just the first.

Use those field names directly in the join, whether the resources are plain files or
tables in an attached database:

```sql
-- Column names come from the foreignKeys lookup above, not from guessing
SELECT r.station_id, r.date, r.temp_max_c, s.station_name, s.elevation_m
FROM read_csv('daily-readings.csv') AS r
JOIN read_csv('stations.csv') AS s
  ON r.station_id = s.station_id
LIMIT 10;
```
