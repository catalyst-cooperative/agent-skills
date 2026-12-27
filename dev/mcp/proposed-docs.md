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

### The latest year is often incomplete

This has two parts that need different fixes: the year isn't over, and some respondents are missing.

- **Where:**
    - **A usage warning,** which PUDL could add automatically to tables whose data stops partway through a year. That depends on how often a source is published, not on its resolution: FERC-714 is hourly but comes out once a year, so its years are always complete. The warning would cover EIA-923, EIA-930, EPA CEMS, EPA MATS, FERC EQR and any similar source added later, and go away by itself when the year is complete.
    - **The "Most-recent data" line** of each table's description, which could give the last month or quarter, not only the year.
    - **The data itself.** Six EIA-923 tables of generation and boiler fuel, such as `out_eia923__monthly_generation`, have rows for every month of 2026, but no values after August. Their last date makes the year look complete. PUDL could leave those rows out.
    - **`core_pudl__codes_data_maturities`** already says that not all respondents have to report during the year. Nothing more is needed there, but see the next entry on how people find it.
    - **The dates and periods page** above, for the general explanation.
    - **The EIA-923 page,** for which plants are missing, as this is specific to that source.
- **What to say:**
    - Compare the latest year with the same months of earlier years.
    - In EIA-923, plants that file once a year are missing until the full year is published. Leave them out of earlier years too, such as by keeping only plants whose `reporting_frequency_code` is `M`.
    - Plants that file monthly may not be typical. For hydro, wind and solar, EIA-930 is a better guide to this year's trend.
    - PUDL drops EIA's own estimates for plants that haven't reported, which have the plant ID 99999.
- **Why:** 13,996 plants are in the EIA-923 generation data for 2025, but only 3,566 in that for 2026. Comparing January to August of both years with all plants shows gas down 8% and wind down 20%. With the same plants, gas is up 2% and wind up 4%. Half of hydro generation is missing, and the plants that remain show a rise of 9%, against 0.4% in EIA-930. We made this mistake ourselves, in the reference answer to an eval case.
- **Also:** `out_eia__yearly_generators` and other annual EIA-860 tables have rows for 2026 that describe the latest month, not the end of the year.

### Codes are explained in tables of their own

- **Where:** the page on table naming conventions, or a short page on how PUDL's tables fit together. The `pudl` skill's advice on joins could then link to it.
- **What to say:** PUDL's tables are normalized, so a code's meaning is kept once, in one of the 46 tables with `__codes_` in their names. Even the wide `out_` tables leave most of these out. A column's foreign key says which one to join, and most have `code`, `label` and `description` columns. Look there before guessing what a code means or using it as a filter.
- **Also:** PUDL could add a sentence naming the codes table to the description of each column that has such a foreign key, as the server now does. Most people see the column's description, and few look at foreign keys.
- **Why:** 116 columns link to a codes table. The best explanation of what is missing from this year's EIA-923 data is in one, and none of the agents we tested looked there.

### How to use a changelog table

- **Where:** the same page, or the documentation of EIA-860M.
- **What to say:** how to rebuild the table as of a date with `report_date` and `valid_until_date`, and how to compare two dates.
- **Why:** 1,520 rows of `core_eia860m__changelog_generators` are dated 2021-01-01, but 30,367 were in effect then.

### Heat rates of combined-cycle plants

- **Where:** the EIA-923 data source page.
- **What to say:** the steam part of a combined-cycle plant (prime mover `CA`) often reports generation but no fuel, as it runs on waste heat. Keep those rows when dividing fuel by generation.
- **Why:** dropping rows without fuel raises the heat rate of US gas generation in January 2024 from 7.46 to 8.09 MMBtu/MWh. Qwen4 did this in 2 of 3 runs.

### How composite keys identify parts of a plant

- **Where:** a new page under Methodology, linked from the descriptions of the ID columns.
- **What to say:**
    - Most reported IDs of a plant's parts are chosen by whoever reports them, so different plants reuse the same ones. A generator is identified by `plant_id_eia` and `generator_id` together, and a boiler by `plant_id_eia` and `boiler_id`.
    - The same goes for IDs that PUDL assigns within a plant, such as `unit_id_pudl`. It goes with `plant_id_eia`, not `plant_id_pudl`, which can combine several EIA plants.
    - EPA's emissions units go with `plant_id_epa`, which isn't always the same as `plant_id_eia`.
    - Most tables add a date to the key, and many add a category such as fuel or customer class. Joining tables on only part of a key repeats rows, so first add up each table to the same level of detail.
    - Show one worked example of a join that is right, and one that isn't.
- **Why:** 42 of PUDL's 380 tables have a part of a plant in their primary key, and another 119 combine a reporting entity with some other category. 4,311 plants have a generator called `1`. The documentation doesn't explain any of this. Qwen4 joined on `generator_id` alone, and reported 626 million MWh for a plant that generated 5.7 million.
- **Still to check:** `subplant_id`, `unit_id_rus` and `emission_control_id_eia`, which may need more than the plant to be unique.

### Average fuel prices

- **Where:** the EIA-923 data source page.
- **What to say:**
    - Prices are confidential for every plant whose `regulatory_status_code` is `NR`, whatever the fuel. Say how PUDL fills them in, and how to tell from `fuel_cost_per_mmbtu_source`. Only the descriptions of `core_eia923__fuel_receipts_costs` and `out_eia923__fuel_receipts_costs` explain it now, and not those of the monthly and yearly tables.
    - Weight prices by heat content, and leave deliveries with no price out of both the cost and the heat content.
- **Why:** in 2024, 49% of the gas delivered, by heat content, had no price in the `core` table. That was 95% in the Northeast (New England, New York, New Jersey and Pennsylvania) and 41% elsewhere, so 70% of it was outside the Northeast. The real divide is regulation: 100% was missing at `NR` plants, and 0.7% at `RE` ones. Coal and oil follow the same rule, as do 2010, 2015 and 2020. After PUDL fills in averages, 4% has no price, including all gas in Maine. Counting that 4% gives $2.65 per MMBtu instead of $2.77. Qwen4 made this kind of mistake in at least 5 of 9 runs.

### What "harvesting" means

- **Where:** the entity resolution page, the "Harvested" entry on the usage warnings page, and the usage warnings themselves.
- **What to say:**
    - "Harvesting" is PUDL's own word. It covers two steps that have common names: collecting every value reported for an entity, then keeping one of them. The second step is called data fusion or conflict resolution in research, and survivorship in master data management. The result is a golden or canonical record.
    - Entity resolution usually means working out which records describe the same entity. For EIA data the reported IDs mostly settle that, so the page is mainly about the second step.
    - In warnings, use plain words, such as "This table's values have not been reconciled with those in other EIA-860 and EIA-923 tables, and may disagree with them."
- **Why:** agents and users can't be expected to know the word. The entity resolution page mentions it only once, in passing. Asked about a table that hasn't been harvested, Qwen4 described it as not normalized with the other EIA tables.

## Metadata that the server can't try out

- **Instant or duration:** add a field such as `time_basis` to columns, next to `unit`. Units can't stand in for it, since capacity is an instant fact in MW but peak demand is about a period. Start with the most used numeric columns, `operational_status` and planned dates.
- **`total_fuel_cost` and `total_mmbtu`:** the descriptions say "Total annual", even in monthly tables.
- **`month_as_date`:** the warning says that the date "arbitrarily uses the first of the month". The proposed text for `report_date` could replace it.
- **`_core_eia923__yearly_fuel_stocks`:** its rows are monthly, despite its name.
- **`core_eia__yearly_fuel_receipts_costs_aggs`:** it has annual, quarterly and monthly rows, told apart by `temporal_agg`, despite its name.
- **IDs of a plant's parts:** add a field to these columns that names the ID they belong with, such as `unique_within: plant_id_eia`. PUDL could then write the column descriptions and a usage warning from it. `component_ids` in `proposed_metadata.json` is a trial of this.
- **`regulatory_status_code`:** the description should say that `NR` plants' fuel prices are confidential, and what the two codes mean.
- **Share of prices redacted:** the description of `core_eia923__fuel_receipts_costs` says that about a third of prices from 2009 to 2021 are redacted. That counts rows, but by heat content it is about half for gas.
