"""Look up the things PUDL's data is about by name, code or ID.

The names and IDs all come from PUDL's own tables. ``KINDS`` only says which
tables link them, as one query for each kind of thing. Each query gives, in this
order: every name it goes by (a list, the main one first), its IDs (a struct of
lists), its state, and a few words to tell it from others with similar names. A
query can add a number that says how active the thing is, to put the most active
first.
"""

import difflib
import re
from collections import Counter
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from catalog import Catalog
from database import Database, identifier, literal

# More rows than any kind has, so that none are left out without our noticing.
ALL_ROWS = 1_000_000


@dataclass(frozen=True)
class Kind:
    """A kind of thing that can be looked up, and how."""

    label: str
    tables: tuple[str, ...]
    sql: str
    # Too large or too narrow to search unless asked for.
    on_request: bool = False
    # So many names that initials would match at random.
    initials: bool = True


KINDS: dict[str, Kind] = {
    "utility": Kind(
        "Utilities and other companies that own or run power plants",
        (
            "core_pudl__assn_eia_pudl_utilities",
            "core_pudl__assn_ferc1_pudl_utilities",
            "core_pudl__assn_ferc1_xbrl_pudl_utilities",
            "core_pudl__assn_ferc1_dbf_pudl_utilities",
            "core_eia860__scd_utilities",
            "core_eia860__scd_generators",
            "core_eia861__yearly_sales",
            "core_ferc1__yearly_income_statements_sched114",
            "core_ferc714__respondent_id",
            "core_sec10k__assn_sec10k_filers_and_eia_utilities",
        ),
        # One company can have several EIA IDs, of which only one reports sales,
        # so say what each company reports, and put the most active EIA ID first.
        """
        WITH known AS (
            SELECT utility_id_pudl, utility_name_eia AS name, utility_id_eia,
                NULL AS utility_id_ferc1
            FROM core_pudl__assn_eia_pudl_utilities
            UNION ALL
            SELECT utility_id_pudl, utility_name_ferc1, NULL, utility_id_ferc1
            FROM core_pudl__assn_ferc1_pudl_utilities
        ), latest AS (
            SELECT utility_id_eia, max_by(state, report_date) AS state,
                max_by(city, report_date) AS city
            FROM core_eia860__scd_utilities GROUP BY 1
        ), sales AS (
            SELECT utility_id_eia, max(year(report_date)) AS sales,
                string_agg(DISTINCT state, ' ' ORDER BY state) AS sales_states
            FROM (
                SELECT * FROM core_eia861__yearly_sales
                QUALIFY report_date = max(report_date) OVER (
                    PARTITION BY utility_id_eia)
            ) GROUP BY 1
        ), generators AS (
            SELECT utility_id_eia, max(year(report_date)) AS generators
            FROM core_eia860__scd_generators
            WHERE operational_status = 'existing' GROUP BY 1
        ), form1 AS (
            SELECT utility_id_ferc1, max(report_year) AS form1
            FROM core_ferc1__yearly_income_statements_sched114 GROUP BY 1
        ), companies AS (
            SELECT utility_id_pudl, list(name ORDER BY name) AS names, {
                    utility_id_eia: list(utility_id_eia ORDER BY
                        sales DESC NULLS LAST, generators DESC NULLS LAST,
                        utility_id_eia),
                    company_id_ferc: list(DISTINCT utility_id_ferc1_xbrl),
                    utility_id_ferc1_xbrl: list(DISTINCT utility_id_ferc1_xbrl),
                    utility_id_ferc1_dbf: list(DISTINCT utility_id_ferc1_dbf),
                    central_index_key: list(DISTINCT central_index_key),
                    utility_id_ferc1: list(DISTINCT utility_id_ferc1),
                    respondent_id_ferc714: list(DISTINCT respondent_id_ferc714),
                    utility_id_pudl: [utility_id_pudl]
                } AS ids,
                max_by(state, utility_id_eia) AS state,
                max_by(city, utility_id_eia) AS city, max(sales) AS sales,
                max_by(sales_states, sales) AS sales_states,
                max(generators) AS generators, max(form1) AS form1
            FROM known
            LEFT JOIN latest USING (utility_id_eia)
            LEFT JOIN sales USING (utility_id_eia)
            LEFT JOIN generators USING (utility_id_eia)
            LEFT JOIN form1 USING (utility_id_ferc1)
            LEFT JOIN core_pudl__assn_ferc1_xbrl_pudl_utilities
                USING (utility_id_ferc1)
            LEFT JOIN core_pudl__assn_ferc1_dbf_pudl_utilities
                USING (utility_id_ferc1)
            LEFT JOIN core_sec10k__assn_sec10k_filers_and_eia_utilities
                USING (utility_id_eia)
            LEFT JOIN core_ferc714__respondent_id
                ON respondent_id_ferc714_xbrl = utility_id_ferc1_xbrl
            GROUP BY utility_id_pudl
        )
        SELECT names, ids, state, concat_ws(', ', city,
                'retail sales in ' || sales_states || ' to ' || sales,
                'generators to ' || generators,
                'FERC Form 1 to ' || form1),
            2 * coalesce(sales >= max(sales) OVER () - 1, false)::INT
                + coalesce(generators >= max(generators) OVER () - 1, false)::INT
                + coalesce(form1 >= max(form1) OVER () - 1, false)::INT
        FROM companies
        """,
    ),
    "plant": Kind(
        "Power plants",
        (
            "core_pudl__assn_eia_pudl_plants",
            "core_pudl__assn_ferc1_pudl_plants",
            "core_eia__entity_plants",
            "core_epa__assn_eia_epacamd",
        ),
        """
        WITH known AS (
            SELECT plant_id_pudl, plant_name_eia AS name, plant_id_eia,
                NULL AS utility_id_ferc1, NULL AS ferc
            FROM core_pudl__assn_eia_pudl_plants
            UNION ALL
            SELECT plant_id_pudl, plant_name_ferc1, NULL, utility_id_ferc1,
                plant_name_ferc1
            FROM core_pudl__assn_ferc1_pudl_plants
        ), epa AS (
            SELECT plant_id_eia, any_value(plant_id_epa) AS plant_id_epa
            FROM core_epa__assn_eia_epacamd GROUP BY 1
        )
        SELECT list(DISTINCT name ORDER BY name), {
                plant_id_eia: list(DISTINCT plant_id_eia),
                plant_id_pudl: [plant_id_pudl],
                plant_id_epa: list(DISTINCT plant_id_epa),
                plant_name_ferc1: list(DISTINCT ferc),
                utility_id_ferc1: list(DISTINCT known.utility_id_ferc1)
            }, max(state), max(county || ' County')
        FROM known
        LEFT JOIN core_eia__entity_plants USING (plant_id_eia)
        LEFT JOIN epa USING (plant_id_eia)
        GROUP BY plant_id_pudl
        """,
    ),
    "balancing_authority": Kind(
        "Balancing authorities, including the grid operators (ISOs and RTOs)",
        (
            "core_eia__codes_balancing_authorities",
            "core_eia861__yearly_balancing_authority",
        ),
        """
        SELECT list_distinct([any_value(description)]
                || list(DISTINCT balancing_authority_name_eia)), {
                balancing_authority_code_eia: [code],
                balancing_authority_id_eia: list(DISTINCT balancing_authority_id_eia)
            }, NULL, concat_ws(', ',
                any_value(balancing_authority_region_name_eia) || ' region',
                any_value(interconnect_code_eia) || ' interconnection',
                'retired ' || any_value(balancing_authority_retirement_date)::VARCHAR)
        FROM core_eia__codes_balancing_authorities
        LEFT JOIN core_eia861__yearly_balancing_authority
            ON code = balancing_authority_code_eia
        GROUP BY code
        """,
    ),
    "balancing_authority_subregion": Kind(
        "Parts of balancing authorities",
        ("core_eia__codes_balancing_authority_subregions",),
        """
        SELECT [balancing_authority_subregion_name_eia], {
                balancing_authority_code_eia: [balancing_authority_code_eia],
                balancing_authority_subregion_code_eia:
                    [balancing_authority_subregion_code_eia]
            }, NULL, 'part of ' || balancing_authority_code_eia
        FROM core_eia__codes_balancing_authority_subregions
        """,
    ),
    "iso_rto": Kind(
        "Grid operators' codes, as EIA-860 gives them for plants",
        ("core_eia860__scd_plants",),
        """
        SELECT [iso_rto_code], {iso_rto_code: [iso_rto_code]}, NULL, NULL
        FROM core_eia860__scd_plants WHERE iso_rto_code IS NOT NULL
        GROUP BY iso_rto_code
        """,
    ),
    "nerc_region": Kind(
        "NERC reliability regions, past and present",
        ("core_eia860__scd_plants",),
        """
        SELECT [nerc_region], {nerc_region: [nerc_region]}, NULL,
            'plants from ' || min(year(report_date)) || ' to ' || max(year(report_date))
        FROM core_eia860__scd_plants WHERE nerc_region IS NOT NULL
        GROUP BY nerc_region
        """,
    ),
    "state": Kind(
        "US states and territories, and Canadian provinces",
        ("core_pudl__codes_subdivisions",),
        """
        SELECT [subdivision_name], {
                state: [subdivision_code], state_id_fips: [state_id_fips]
            }, subdivision_code,
            concat_ws(', ', subdivision_type, division_name_us_census || ' division')
        FROM core_pudl__codes_subdivisions
        """,
    ),
    "county": Kind(
        "US counties",
        ("out_censusdp1tract__counties", "core_pudl__codes_subdivisions"),
        """
        SELECT [county], {county_id_fips: [county_id_fips]}, subdivision_code, NULL
        FROM out_censusdp1tract__counties
        LEFT JOIN core_pudl__codes_subdivisions
            ON left(county_id_fips, 2) = state_id_fips
        """,
    ),
    "ferc_company": Kind(
        "Companies registered with FERC",
        ("core_ferc__entity_companies",),
        """
        SELECT [company_name], {company_id_ferc: [company_id_ferc]}, state, program
        FROM core_ferc__entity_companies
        """,
    ),
    "ferc714_respondent": Kind(
        "Balancing authorities and utilities that file FERC Form 714",
        ("core_ferc714__respondent_id", "out_ferc714__respondents_with_fips"),
        """
        WITH types AS (
            SELECT respondent_id_ferc714, max_by(respondent_type, report_date) AS type
            FROM out_ferc714__respondents_with_fips GROUP BY 1
        )
        SELECT list(DISTINCT respondent_name_ferc714), {
                respondent_id_ferc714: [respondent_id_ferc714],
                eia_code: list(DISTINCT eia_code),
                respondent_id_ferc714_xbrl: list(DISTINCT respondent_id_ferc714_xbrl)
            }, NULL, max(type)
        FROM core_ferc714__respondent_id LEFT JOIN types USING (respondent_id_ferc714)
        GROUP BY respondent_id_ferc714
        """,
    ),
    "rural_coop": Kind(
        "Electric cooperatives that borrow from the Rural Utilities Service",
        ("core_rus7__entity_borrowers", "core_rus12__entity_borrowers"),
        """
        SELECT list(DISTINCT borrower_name_rus), {borrower_id_rus: [borrower_id_rus]},
            max(state), string_agg(DISTINCT form, ' and ' ORDER BY form)
        FROM (
            SELECT *, 'RUS Form 7' AS form FROM core_rus7__entity_borrowers
            UNION ALL BY NAME
            SELECT *, 'RUS Form 12' AS form FROM core_rus12__entity_borrowers
        ) GROUP BY borrower_id_rus
        """,
    ),
    "gas_distributor": Kind(
        "Operators of natural gas distribution systems",
        ("core_phmsagas__yearly_distribution_operators",),
        """
        SELECT list(DISTINCT operator_name_phmsa), {
                operator_id_phmsa: [operator_id_phmsa]
            }, max_by(headquarters_state, report_date),
            'reported ' || min(year(report_date)) || ' to ' || max(year(report_date))
        FROM core_phmsagas__yearly_distribution_operators
        WHERE operator_id_phmsa > 0 GROUP BY operator_id_phmsa
        """,
    ),
    "gas_storage": Kind(
        "Underground natural gas storage fields",
        ("core_eia191__monthly_gas_storage",),
        """
        SELECT list_distinct(
                list(DISTINCT field_name) || list(DISTINCT reservoir_name)), {
                storage_field_id_eia: [storage_field_id_eia],
                gas_field_id_eia: list(DISTINCT gas_field_id_eia),
                reservoir_id_eia: list(DISTINCT reservoir_id_eia)
            }, max(state), max_by(company_name, report_date)
        FROM core_eia191__monthly_gas_storage GROUP BY storage_field_id_eia
        """,
    ),
    "coal_mine": Kind(
        "Coal mines that supply power plants",
        ("core_eia923__entity_coalmine",),
        """
        SELECT [mine_name], {
                mine_id_pudl: [mine_id_pudl], mine_id_msha: [mine_id_msha],
                county_id_fips: [county_id_fips]
            }, state, NULL
        FROM core_eia923__entity_coalmine WHERE mine_name IS NOT NULL
        """,
    ),
    "sec_company": Kind(
        "Companies that file a Form 10-K with the SEC",
        (
            "core_sec10k__quarterly_company_information",
            "out_sec10k__changelog_company_name",
            "core_sec10k__assn_sec10k_filers_and_eia_utilities",
        ),
        """
        WITH filers AS (
            SELECT central_index_key, max_by(company_name, filename_sec10k) AS name,
                max_by(industry_name_sic, filename_sec10k) AS industry,
                max_by(business_state, filename_sec10k) AS state,
                any_value(taxpayer_id_irs) AS taxpayer_id_irs
            FROM core_sec10k__quarterly_company_information GROUP BY 1
        ), former AS (
            SELECT central_index_key, list(DISTINCT company_name_old) AS names
            FROM out_sec10k__changelog_company_name GROUP BY 1
        ), eia AS (
            SELECT central_index_key, list(DISTINCT utility_id_eia) AS ids
            FROM core_sec10k__assn_sec10k_filers_and_eia_utilities GROUP BY 1
        )
        SELECT list_distinct([name] || coalesce(names, [])), {
                central_index_key: [central_index_key], utility_id_eia: ids,
                taxpayer_id_irs: [taxpayer_id_irs]
            }, state, industry
        FROM filers LEFT JOIN former USING (central_index_key)
        LEFT JOIN eia USING (central_index_key)
        """,
        initials=False,
    ),
    "industry": Kind(
        "Industries that SEC filers belong to",
        ("core_sec10k__quarterly_company_information",),
        """
        SELECT [industry_name_sic], {industry_id_sic: [industry_id_sic]}, NULL, NULL
        FROM core_sec10k__quarterly_company_information
        WHERE industry_name_sic IS NOT NULL GROUP BY ALL
        """,
    ),
    "sec_subsidiary": Kind(
        "Subsidiaries that SEC filers list, with their parent companies",
        ("out_sec10k__parents_and_subsidiaries",),
        """
        SELECT list(DISTINCT subsidiary_company_name), {
                subsidiary_company_id_sec10k: [subsidiary_company_id_sec10k],
                subsidiary_company_utility_id_eia:
                    list(DISTINCT subsidiary_company_utility_id_eia),
                parent_company_central_index_key:
                    [max_by(parent_company_central_index_key, report_date)]
            }, NULL, 'parent: ' || max_by(parent_company_name, report_date)
                || ', listed to ' || max(year(report_date))
        FROM out_sec10k__parents_and_subsidiaries
        WHERE subsidiary_company_name ILIKE '%' || $word || '%'
        GROUP BY subsidiary_company_id_sec10k
        """,
        on_request=True,
    ),
}

# Parts of plants, which have IDs but no names. Each query gives rows for the
# plants whose EIA IDs replace $plants, with the plant's ID first.
UNITS: dict[str, tuple[str, str]] = {
    "generator": (
        "core_eia860__scd_generators",
        """
        SELECT plant_id_eia, generator_id, unit_id_pudl, prime_mover_code,
            energy_source_code_1, capacity_mw, operational_status, report_date
        FROM (
            SELECT g.*, u.unit_id_pudl FROM core_eia860__scd_generators g
            LEFT JOIN (
                SELECT plant_id_eia, generator_id,
                    max_by(unit_id_pudl, report_date) AS unit_id_pudl
                FROM core_eia860__assn_boiler_generator GROUP BY ALL
            ) u USING (plant_id_eia, generator_id)
        )
        WHERE plant_id_eia IN ($plants)
        QUALIFY row_number() OVER (
            PARTITION BY plant_id_eia, generator_id ORDER BY report_date DESC) = 1
        ORDER BY plant_id_eia, generator_id
        """,
    ),
    "boiler": (
        "core_eia860__assn_boiler_generator",
        """
        SELECT plant_id_eia, boiler_id, list(DISTINCT generator_id) AS generator_ids,
            max_by(unit_id_pudl, report_date) AS unit_id_pudl,
            max(report_date) AS report_date
        FROM core_eia860__assn_boiler_generator
        WHERE plant_id_eia IN ($plants) AND boiler_id IS NOT NULL
        GROUP BY ALL ORDER BY plant_id_eia, boiler_id
        """,
    ),
    "emissions_unit": (
        "core_epa__assn_eia_epacamd",
        """
        SELECT plant_id_eia, plant_id_epa, emissions_unit_id_epa,
            list(DISTINCT generator_id) AS generator_ids,
            list(DISTINCT boiler_id) AS boiler_ids
        FROM core_epa__assn_eia_epacamd WHERE plant_id_eia IN ($plants)
        GROUP BY ALL ORDER BY plant_id_eia, emissions_unit_id_epa
        """,
    ),
    "emissions_control": (
        "out_eia860__yearly_emissions_control_equipment",
        """
        SELECT plant_id_eia, emission_control_id_pudl,
            emission_control_equipment_type_code, so2_control_id_eia,
            nox_control_id_eia, particulate_control_id_eia, mercury_control_id_eia,
            operational_status, report_date
        FROM out_eia860__yearly_emissions_control_equipment
        WHERE plant_id_eia IN ($plants)
        QUALIFY report_date = max(report_date) OVER (PARTITION BY plant_id_eia)
        ORDER BY plant_id_eia, emission_control_id_pudl
        """,
    ),
    "cooling_system": (
        "_core_eia860__cooling_equipment",
        """
        SELECT plant_id_eia, cooling_id_eia, cooling_type_1, cooling_status_code,
            report_date
        FROM _core_eia860__cooling_equipment WHERE plant_id_eia IN ($plants)
        QUALIFY row_number() OVER (
            PARTITION BY plant_id_eia, cooling_id_eia ORDER BY report_date DESC) = 1
        ORDER BY plant_id_eia, cooling_id_eia
        """,
    ),
}

# Words in company names that say little about which company it is.
FILLER = frozenset(
    [
        "the",
        "of",
        "and",
        "a",
        "inc",
        "incorporated",
        "llc",
        "lp",
        "ltd",
        "co",
        "corp",
        "corporation",
        "company",
    ]
)


def words(text: str) -> list[str]:
    """The words of a name, without punctuation, case or company endings."""
    text = re.sub(r"['’.]", "", text.lower().replace("_", " "))
    found = re.findall(r"[a-z0-9]+", text)
    return [word for word in found if word not in FILLER] or found


def squash(text: str) -> str:
    """The letters and digits of a text, run together."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def joined(text: str) -> bool:
    """Whether a name has an "and" in it."""
    return bool(re.search(r"&|\band\b", text.lower()))


def initials(text: str) -> set[str]:
    """What a name might be shortened to, such as PGE for Pacific Gas & Electric Co."""
    found = re.findall(r"[a-z0-9]+", re.sub(r"['’.]", "", text.lower()))
    main = [w for w in found if w not in FILLER]
    return {"".join(w[0] for w in found), "".join(w[0] for w in main)}


@dataclass(frozen=True)
class Entity:
    """One thing that PUDL has data about."""

    kind: str
    names: tuple[str, ...]
    ids: dict[str, tuple[str, ...]]
    state: str | None = None
    note: str | None = None
    # How much it still reports. Only comparable within a kind.
    active: int = 0

    def is_in(self, state: str) -> bool:
        """Whether it is based in a state, or its note says it does business there."""
        return state in (
            self.state or "",
            *re.findall(r"\b[A-Z]{2}\b", self.note or ""),
        )


@dataclass
class Found:
    """What a search turned up."""

    # The best matches of each kind, and how many there were of it in all.
    matches: dict[str, tuple[list[Entity], int]] = field(default_factory=dict)
    exact: bool = True


@dataclass
class Directory:
    """Everything that can be looked up, read from PUDL's tables as needed."""

    database: Database
    catalog: Catalog
    _entities: dict[str, list[Entity]] = field(default_factory=dict)

    def kinds(self) -> list[str]:
        """The kinds whose tables this copy of PUDL has."""
        return [k for k, v in KINDS.items() if self.has(v.tables)]

    def has(self, tables: Iterable[str]) -> bool:
        """Whether all of these tables are in the descriptor."""
        return all(table in self.catalog.tables for table in tables)

    def load(self, kind: str, query: str = "") -> list[Entity]:
        """Everything of a kind, or for the largest, what shares a word."""
        entry = KINDS[kind]
        if entry.on_request:
            word = max(words(query), key=len, default="")
            return self.read(kind, entry.sql.replace("$word", literal(word)))
        # Two threads may both read a kind the first time, which does no harm.
        if kind not in self._entities:
            self._entities[kind] = self.read(kind, entry.sql)
        return self._entities[kind]

    def read(self, kind: str, sql: str) -> list[Entity]:
        """The entities that a query gives."""
        entities = []
        for names, ids, state, note, *active in self.database.run(sql, ALL_ROWS).rows:
            kept = {
                key: tuple(dict.fromkeys(str(v) for v in values if v is not None))
                for key, values in ids.items()
                if values
            }
            entities.append(
                Entity(
                    kind,
                    tuple(dict.fromkeys(" ".join(n.split()) for n in names if n)),
                    {key: values for key, values in kept.items() if values},
                    state,
                    note,
                    *active,
                )
            )
        return entities

    def codes(self, query: str) -> list[tuple[str, str, str]]:
        """The codes that match, each with its meaning and the table it is in."""
        wanted = set(words(query))
        found = []
        for table in self.catalog.tables.values():
            columns = {column.name for column in table.columns}
            if "__codes_" not in table.name or "code" not in columns:
                continue
            text = [c for c in ("label", "description") if c in columns]
            sql = (
                f"SELECT code::VARCHAR, concat_ws(': ', {', '.join(text) or 'NULL'}) "
                f"FROM {identifier(table.name)}"
            )
            for code, meaning in self.database.run(sql, ALL_ROWS).rows:
                if squash(code) == squash(query) or wanted <= set(words(meaning)):
                    found.append((code, meaning, table.name))
        return found

    def find(
        self, query: str, kinds: list[str], state: str | None, limit: int
    ) -> Found:
        """What matches a name, code or ID, grouped by kind, best first."""
        # At once, because each may need to read several tables from S3.
        with ThreadPoolExecutor(8) as workers:
            loaded = list(workers.map(lambda kind: self.load(kind, query), kinds))
        pool = [
            entity
            for entities in loaded
            for entity in entities
            if not state or entity.is_in(state.upper())
        ]
        scores = {i: s for i, e in enumerate(pool) if (s := score(query, e))}
        found = Found()
        if not scores:
            found.exact = False
            scores = nearest(query, pool)

        def order(i: int) -> tuple[Any, ...]:
            # A name with every word of the query is no better for being shorter,
            # so put those that still report, and are linked to more data, first.
            entity, match = pool[i], scores[i]
            rank = int(match) if found.exact else match
            return -rank, -entity.active, -match, -len(entity.ids), entity.names

        for i in sorted(scores, key=order):
            entity = pool[i]
            best, count = found.matches.get(entity.kind, ([], 0))
            found.matches[entity.kind] = (
                [*best, entity] if len(best) < limit else best,
                count + 1,
            )
        return found

    def plants(self, query: str, state: str | None, limit: int) -> Found:
        """The plants that a name fits, or the one with an EIA ID."""
        same = [
            entity
            for entity in self.load("plant")
            if query.strip() in entity.ids.get("plant_id_eia", ())
        ]
        if same:
            return Found({"plant": (same, len(same))})
        return self.find(query, ["plant"], state, limit)

    def units(self, kind: str, plants: list[str]) -> tuple[list[str], list[Any]]:
        """The parts of a kind at some plants, given the plants' EIA IDs."""
        sql = UNITS[kind][1].replace("$plants", ", ".join(plants))
        result = self.database.run(sql, 200)
        return result.columns, result.rows


def score(query: str, entity: Entity) -> float:
    """How well an entity matches, or 0 if it lacks any of the query's words."""
    wanted, whole = words(query), squash(query)
    if any(squash(v) == whole for values in entity.ids.values() for v in values):
        return 3
    best = 0.0
    for name in entity.names:
        have = words(name)
        if whole and squash(name) == whole or have == wanted:
            return 2
        share = len(wanted) / max(len(have), 1)
        short = 2 <= len(whole) <= 6 and whole in initials(name)
        # PG&E is not Portland General Electric.
        if short and KINDS[entity.kind].initials and (joined(name) or "&" not in query):
            best = max(best, 1.5)
        elif set(wanted) <= set(have):
            best = max(best, 1 + share / 2)
        elif all(any(h.startswith(w) for h in have) for w in wanted if len(w) > 2) and (
            max(map(len, wanted), default=0) > 2
        ):
            best = max(best, share / 2)
    return best


def nearest(query: str, pool: list[Entity]) -> dict[int, float]:
    """Scores for the names that come closest, when none has every word."""
    names = [[words(name) for name in entity.names] for entity in pool]
    common = Counter(w for of in names for w in {w for name in of for w in name})
    # Only a word that no name has is likely to be a misspelling.
    alike = {
        word: {word}
        if word in common
        else {word, *difflib.get_close_matches(word, common, n=5, cutoff=0.82)}
        for word in words(query)
        if len(word) > 2
    }
    # A word that many names share, such as "energy", says little on its own.
    weight = {
        word: 1 / (1 + min((common[w] for w in like if w in common), default=0)) ** 0.5
        for word, like in alike.items()
    }
    total = sum(weight.values())
    scores = {}
    for i, of in enumerate(names):
        best = max(
            (sum(weight[w] for w, a in alike.items() if a & set(name)) for name in of),
            default=0,
        )
        if total and best / total >= 0.55:
            scores[i] = best / total
    return scores
