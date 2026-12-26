# Units

## Use this when

- Reading a field's `unit` value, or looking up a custom unit definition in the `unit_registry`.
- Summing, subtracting, comparing or joining quantity columns from different fields or tables.

The jq examples assume `PKG=$(python scripts/fetch_descriptor.py --print-dir)/pudl_parquet_datapackage.json`.

## Package-level unit registry: `unit_registry`

The top-level descriptor carries a `unit_registry` object defining non-SI units used in
`schema.fields[].unit` values, in [Pint](https://pint.readthedocs.io/en/stable/) format:

```jsonc
{
  "format": "pint",
  "definitions": ["MMBtu = 1e6 * BTU = MMBTU", "Mcf = 1000 * cubic_foot", "USD = [currency]"]
}
```

To look up what an unfamiliar `unit` value (e.g. `MMBtu`, `Mcf`, `VAr`) means:

```bash
# Show all custom unit definitions
jq -r '.unit_registry.definitions[]' "$PKG"

# Find the definition for a specific unit
jq -r --arg u "MMBtu" '.unit_registry.definitions[] | select(startswith($u + " ="))' "$PKG"
```

**Most `unit` values need no lookup at all.** Things like `MW`, `MWh`, `foot`, `acre`,
`gallon / minute`, and `percent` are units [Pint](https://pint.readthedocs.io/en/stable/) already
understands out of the box from a plain `pint.UnitRegistry()` — `unit_registry` exists
only for the smaller set of non-standard abbreviations Pint doesn't know natively:
`MMBtu`, `Mcf`, `MMcf`, `TBtu`, `VAr`, `MVAr`, and the currency unit `USD` (Pint has no
built-in notion of currency at all). Notably, the oil-and-gas convention of doubling the
prefix letter for "million" (`MM` in `MMcf`, `MMBtu`) is **not** the same as SI's single
`M` for "mega" — a real source of confusion if you guess a conversion instead of
resolving it against the registry.

### Using units safely when combining data

Two fields can look combinable — same rough topic, plausible-looking column names — and
still be in different units. Before summing, averaging, or joining quantity columns
drawn from more than one field or resource, check each one's `unit`. Don't assume a
matching or similar-looking column name implies a matching unit.

Load all of `unit_registry.definitions` into your Pint registry unconditionally, every
time — don't try to first judge whether a given field's unit "looks standard enough" to
skip it. The definitions are few, defining them is essentially free, and none of them
collide with anything Pint already knows: there's no upside to guessing which fields
need the lookup when you can just always have it available.

**Worked failure mode**: `unit_registry` defines both `Mcf` (thousand cubic feet) and
`MMcf` (million cubic feet) for natural gas volumes — a 1,000x difference. Add a
quantity reported in `Mcf` to one reported in `MMcf` without converting first, and the
total is silently off by a factor of 1,000 — no error, no warning, just a wrong number
that still looks plausible.

```bash
# Check the unit for every field you're about to combine, on every resource involved
jq '.resources[] | select(.name == "TABLE_A") | .schema.fields[] | select(.name == "FIELD_A") | {name, unit}' "$PKG"
jq '.resources[] | select(.name == "TABLE_B") | .schema.fields[] | select(.name == "FIELD_B") | {name, unit}' "$PKG"
```

If the two `unit` values differ, convert onto a common basis before combining. Build the
Pint registry once, up front, from the default registry plus all of
`unit_registry.definitions` (as above), then let Pint track the conversion:

```python
import pint

ureg = pint.UnitRegistry()  # already parses MW, foot, gallon / minute, percent, ...
for definition in descriptor["unit_registry"]["definitions"]:
    ureg.define(definition)  # adds MMBtu, Mcf, MMcf, TBtu, VAr, MVAr, USD on top

gas_a = ureg.Quantity(1_200, "Mcf")  # table A reports in Mcf
gas_b = ureg.Quantity(1.5, "MMcf")  # table B reports in MMcf

# Wrong: adding raw magnitudes treats 1.5 (MMcf) as if it were 1.5 Mcf
wrong_total = gas_a.magnitude + gas_b.magnitude  # 1_201.5 -- silently ~1,000x too low

# Right: convert onto a common unit first, then combine
right_total = gas_a + gas_b.to("Mcf")  # 2_700 Mcf
```
