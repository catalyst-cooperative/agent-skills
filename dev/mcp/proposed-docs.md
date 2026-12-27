# Proposed changes to PUDL's documentation

Gaps in PUDL's documentation and metadata that came up while testing agents, to propose for PUDL when we're ready.
Wording that the server can try out goes in `pudl_mcp/proposed_metadata.json` instead.

Say where each change belongs, what it should say, and what shows that it's needed.
Delete an entry once it's in PUDL.

## Documentation

### How dates and periods work

- **Where:** a new page under Methodology, linked from the `report_date` descriptions.
- **What to say:**
    - `report_date` stands for the whole period a row is about: a month in monthly tables, and a year in annual ones. It is written as the first day of the period so that it can be a real date, which time series tools need.
    - Tables mix duration facts, such as generation, which are totals over the period, with instant facts, such as capacity, which are normally as of its end.
    - Many output tables join annual attributes to monthly data, so the attributes repeat and can't show changes within a year.
    - Plans or capacity at the start of 2021 are in the annual rows dated 2020-01-01, or in the monthly `core_eia860m__changelog_generators`.
    - The latest year may only describe the months so far. For many attributes of plants and generators, PUDL keeps the value reported most consistently that year, not the last one.
- **Why:** `report_date` is described only as "Date reported." in all 211 tables that have it. In 3 of 3 runs, Qwen4 took the annual rows dated 2021-01-01 as the plans in January 2021.
- **Still to check:** whether instant facts are as of the end of the period in sources other than EIA-860.

### How to use a changelog table

- **Where:** the same page, or the documentation of EIA-860M.
- **What to say:** how to rebuild the table as of a date with `report_date` and `valid_until_date`, and how to compare two dates.
- **Why:** 1,520 rows of `core_eia860m__changelog_generators` are dated 2021-01-01, but 30,367 were in effect then.

### Heat rates of combined-cycle plants

- **Where:** the EIA-923 data source page.
- **What to say:** the steam part of a combined-cycle plant (prime mover `CA`) often reports generation but no fuel, as it runs on waste heat. Keep those rows when dividing fuel by generation.
- **Why:** dropping rows without fuel raises the heat rate of US gas generation in January 2024 from 7.46 to 8.09 MMBtu/MWh. Qwen4 did this in 2 of 3 runs.

### Average fuel prices

- **Where:** the EIA-923 data source page.
- **What to say:** weight prices by heat content, and leave deliveries with no price out of both the cost and the heat content.
- **Why:** 4% of the gas delivered in 2024, by heat content, has no price. Counting it gives $2.65 per MMBtu instead of $2.77. Qwen4 made this kind of mistake in all 3 runs.

## Metadata that the server can't try out

- **Instant or duration:** add a field such as `time_basis` to columns, next to `unit`. Units can't stand in for it, since capacity is an instant fact in MW but peak demand is about a period. Start with the most used numeric columns, `operational_status` and planned dates.
- **`total_fuel_cost` and `total_mmbtu`:** the descriptions say "Total annual", even in monthly tables.
- **`month_as_date`:** the warning says that the date "arbitrarily uses the first of the month". The proposed text for `report_date` could replace it.
- **`_core_eia923__yearly_fuel_stocks`:** its rows are monthly, despite its name.
- **`core_eia__yearly_fuel_receipts_costs_aggs`:** it has annual, quarterly and monthly rows, told apart by `temporal_agg`, despite its name.
