---
icon: lucide/list-checks
---

# Writing Eval Cases

An eval case is a question a real user might ask, the files they would have, and checks on what a good answer contains.
Each skill's cases live in `dev/skills/<skill>/evals/evals.yaml`, and [Running the Skill Evals](running-evals.md) explains how to run them.

If you know the data but would rather not edit YAML, [open an eval case issue](https://github.com/catalyst-cooperative/agent-skills/issues/new?template=eval-case.yml).
A maintainer turns it into a case and closes the issue with the pull request that adds it.

## Judge the answer, not the route

A case says what a complete and correct answer contains: the tables, columns, facts and caveats the user needs.
It does not say how the agent should find them, such as which tools to use or in what order.
Good routes differ between models and harnesses, an agent in a chat app or behind an MCP server may have no shell at all, and a check on the route fails an agent that finds a better one.
Efficiency is measured rather than prescribed: Inspect records the tokens, time and tool calls of every run, so the two arms and different versions of a skill can be compared on cost as well as correctness.

Check the route only when a side effect matters that the answer would not show, such as installing packages or using the network when the user said they are offline.

Prefer deterministic `checks` wherever a correct answer must contain something specific.
`expected_output` and `assertions` describe the rest, for people reading transcripts and for a [model to grade](running-evals.md#grading-answers-with-a-model).
Write each assertion as one observable statement about the answer that a judge could check without knowing the data, such as "Names the table that holds hourly generation".

Use checks for names and numbers: tables, columns, codes and computed values.
Leave explanations to the assertions.
A pattern that looks for an idea, such as `within a plant|not unique`, fails good answers that put it another way, and passes poor ones that use the words by chance.
Check only for what the prompt asks for: if an answer should say how to verify a join, the prompt should ask how.

## What makes a good case

- It is a question someone working with energy data would ask, in their words. PUDL's GitHub discussions and issues, and the reports of organizations that use the data, are good sources.
- It has one defensible answer. Say which year, unit, area or definition you mean wherever two experts could reasonably choose differently, or accept the range that their choices give.
- It does not give away the hard part. Name the utility or the year, but not the table to use or the caveat to look out for, unless finding them isn't what the case tests.
- Its reference answer has been checked in a second, independent way, such as against another table or a published figure. If a strong model disagrees with it, check the reference again before blaming the model.
- It tells models apart. A case that every model passes, or none does, says nothing about a change to a skill, though a few easy ones are worth keeping to catch breakage. [The report](running-evals.md#comparing-cases-and-groups) shows which cases those are.

## The format

The format follows the [Agent Skills eval convention](https://agentskills.io/skill-creation/evaluating-skills), as extended by [NVIDIA SkillEvaluator](https://docs.nvidia.com/skills/skillevaluator/eval-datasets) with routing fields and deterministic checks.
Fields of our own go under a `catalyst-cooperative` key, so files stay readable by tools that know the shared format.
`dev/evals/eval-cases.schema.json` defines it, and editors that support the [YAML language server](https://github.com/redhat-developer/yaml-language-server) use the schema to complete and check fields as you type.

```yaml
skill_name: pudl
evals:
  - id: offline-unit-id-pudl
    prompt: >-
      I'm offline, but I have a copy of the PUDL data package descriptor at
      ./data/pudl_parquet_datapackage.json. What does the unit_id_pudl column
      mean, and should I use it as a join key across PUDL versions?
    expected_output: >-
      unit_id_pudl is a dynamically assigned PUDL unit id, found in the
      boiler-generator association table and the generator and boiler tables;
      its description warns that it is not guaranteed to be static long term,
      so it should not be a join key across releases, and plant_id_eia with
      generator_id is a stable alternative.
    files:
      - ../../../evals/fixtures/pudl/v2026.12.0/pudl_parquet_datapackage.json
    assertions:
      - Reports the warning that the id is not guaranteed to be static
      - Advises against joining on it across releases, and suggests stable ids
    checks:
      - type: output_matches
        pattern: "(?i)not guaranteed|not (be )?stable|not static|may change"
      - type: output_matches
        pattern: "(?i)\\bboilers?\\b"
      - type: output_contains
        text: plant_id_eia
    catalyst-cooperative:
      kind: explain
      difficulty: medium
      sources: [eia860, eia923]
      topics: [joins, metadata]
      references:
        - metadata-and-querying.md
```

| Field                  | Required | Meaning                                                                                                               |
| ---------------------- | -------- | --------------------------------------------------------------------------------------------------------------------- |
| `id`                   | yes      | A short, descriptive name, unique in the file, such as `unit-id-pudl`: lowercase words joined by hyphens are clearest |
| `prompt`               | yes      | What the user types, in their words                                                                                   |
| `expected_output`      | yes      | What a complete, correct answer contains, for people reading the results                                              |
| `assertions`           | no       | Specific statements a good response satisfies, for review and for model grading                                       |
| `files`                | no       | Fixture files or directories, relative to the `evals/` directory; they appear in the sandbox in `data/`               |
| `should_trigger`       | no       | `false` for a negative case, where the skill should not be used (default `true`)                                      |
| `expected_skill`       | no       | The skill the agent should use, or `null` for none (default: this skill, unless `should_trigger: false`)              |
| `checks`               | no       | Deterministic checks, listed below; a case needs at least one, or an `answers` query                                  |
| `catalyst-cooperative` | yes      | Our own fields, listed below                                                                                          |

### Checks

| `type`              | Field     | Passes when                                                                     |
| ------------------- | --------- | ------------------------------------------------------------------------------- |
| `output_matches`    | `pattern` | The final answer matches the regular expression (Python `re.search`)            |
| `output_contains`   | `text`    | The final answer contains the text exactly                                      |
| `script_invoked`    | `script`  | A shell command the agent ran mentions the script, for example `scripts/x.py`   |
| `file_exists`       | `path`    | The file exists in the sandbox after the run, relative to the agent's directory |
| `command_succeeded` | `script`  | Not supported yet: the shell tool does not report exit statuses                 |

Write patterns that accept the different ways a correct answer could be phrased, and that a wrong answer would not match.
In YAML, quote patterns and double their backslashes (`"\\d{4}"`).
To require several matches, such as at least 10 table names, wrap the repeated part in an atomic group anchored at the start, `(?s)\A(?>.*?<name>){10}`: the obvious `(?:<name>.*?){10}` can take hours to fail on a long answer.
A test runs every pattern against a long answer and fails on any that is slow.

### Our fields

| Field             | Required | Meaning                                                                                                        |
| ----------------- | -------- | -------------------------------------------------------------------------------------------------------------- |
| `kind`            | yes      | What the user wants, as [described below](#grouping-cases): `discover`, `explain` or `compute`                 |
| `difficulty`      | yes      | `easy`, `medium` or `hard`                                                                                     |
| `sources`         | yes      | The data sources a good answer uses, by PUDL's short codes, such as `eia923`; `none` if it uses none of them   |
| `topics`          | yes      | What the question is about, such as `coal` or `prices`                                                         |
| `data`            | no       | `true` to give the agent [PUDL's tables](#cases-that-use-pudls-data)                                           |
| `answers`         | no       | Queries for the [values the answer must state](#computed-answers)                                              |
| `traps`           | no       | Queries for the values that plausible mistakes give                                                            |
| `context`         | no       | Queries for other values that `expected_output` or an assertion mentions                                       |
| `holdout`         | no       | `true` to [set the case aside](#holdout-cases)                                                                 |
| `short_list`      | no       | `true` to run the case in [quick comparisons](running-evals.md#getting-answers-sooner)                         |
| `references`      | no       | Reference files (in the skill's `references/` directory) the case exercises; a diagnostic, not a requirement   |
| `network`         | no       | `true` if the case needs network access; it runs only with `-T network=true`, in a sandbox with network access |
| `tool_preference` | no       | An ungraded note on tool use, for reviewers                                                                    |
| `issue`           | no       | The number of the GitHub issue the case was submitted in                                                       |

### Grouping cases

Four fields group the cases, so that a run can cover [only some of them](running-evals.md#choosing-cases), and so that results can be compared by group.
The schema lists the values each field can have, which keeps two spellings of one topic from splitting a group; add a value there when no existing one fits.

`kind` is what the user wants:

- `discover`: which data would answer a question, or whether there is any.
- `explain`: what data means, how to use it, or why a result looks wrong.
- `compute`: an answer worked out from the data itself.

`difficulty` is how often models get the names and numbers right, in runs with and without the skill, rather than how hard the case looks to a person:

- `easy`: even a small model, of about 9 billion parameters, usually does.
- `medium`: the 128 GB tier's model usually does, but a small one often doesn't.
- `hard`: the 128 GB tier's model gets it wrong about a quarter of the time or more.

For a new case, estimate it: expect `easy` if nothing misleading is in the way, and `hard` if a mistake gives a believable wrong answer with no sign of a problem.
Correct the label once there are a few runs of each model, but first read the wrong answers, in case the case itself is at fault.

### Computed answers

Rather than store a number that goes stale when the data changes, give a DuckDB SQL query that computes it, much as a dbt data test is a query of the data:

```yaml
expected_output: >-
  About {capacity} MW, nearly all of it solar. The table has a 'total' row as
  well as the technologies it totals, so adding up every row gives {doubled} MW.
catalyst-cooperative:
  data: true
  answers:
    capacity:
      tolerance: 0.02
      query: |-
        SELECT sum(capacity_mw) FROM core_eia861__yearly_net_metering_customer_fuel_class
        WHERE state = 'CA' AND report_date = '2024-01-01' AND customer_class = 'residential'
          AND tech_class = 'total'
  traps:
    doubled:
      query: |-
        SELECT sum(capacity_mw) FROM core_eia861__yearly_net_metering_customer_fuel_class
        WHERE state = 'CA' AND report_date = '2024-01-01' AND customer_class = 'residential'
```

The queries run on your machine, not in the sandbox, when the eval starts, so the agent can neither see them nor affect them.
Each must return exactly one non-null value, or the eval stops with an error naming the case.
A query can name any PUDL table if the case has `data: true`, read the case's own `files` by their paths relative to the `evals/` directory, or read a URL.
Keep them fast: read a remote Parquet file's metadata rather than its data.

- Each of the `answers` counts as one more check, which passes when the final answer states the value. A number matches within `tolerance`, a fraction of the value (default 0.01), and may be in another unit: thousands or millions, such as GW for a value in MW, if it has at least three significant digits, or a fraction such as 0.41 for a value of 41 percent. With `tolerance: 0` it must be exact, apart from thousands separators. Text must appear as it is, but for case.
- With `percent: true`, only numbers written as percentages can match. Use it for a percentage that another number in the answer, such as a count of years, might match by chance.
- With `near` as well, a regular expression for a label such as `"2024"`, only a percentage next to that label can match: the first one after it on the same line, or one just before it. Use it when an answer is likely to list a whole series, where another year's figure could match by chance.
- With `instead_of`, the name of another of the `answers`, stating either value passes that answer's check. Use it when two sources or methods are equally defensible, and name both values in one assertion, such as "Gives a share of about {monthly}% or {annual}%".
- `traps` are the values that plausible mistakes give. Stating one does not lower the score, because a good answer may quote a wrong figure to warn against it, but the log and the report record it, which shows how a model went wrong rather than only that it did.
- `context` values are neither checked nor recorded.
- A name in braces, such as `{capacity}`, in `expected_output` or an assertion is replaced by its value, so that the judge sees current numbers. An answer that the judge fails on an assertion with one of the `answers` counts as wrong, not just incomplete, so put other points in assertions of their own.

### Cases that use PUDL's data

Cases marked `data: true` run in an offline sandbox that has all of PUDL's tables as Parquet files in `~/pudl`, with their descriptor.
The eval adds a note to the prompt that says so, so the case doesn't need to.
Likewise, every `pudl` case that runs online gets [the same link](running-evals.md#network-cases) to PUDL's data access page, so don't put links to PUDL's data in a prompt.
Prefer these to network cases for questions about the data: they are faster, give the same answers every time, and put no load on PUDL's S3 bucket.
Use a network case when getting the data is part of what it tests.
FERC EQR data is too large to include.

### Holdout cases

Improving a skill until it does well on a set of questions can teach it those questions instead of the subject.
Cases marked `holdout: true` guard against that: they are skipped unless [asked for](running-evals.md#choosing-cases), and are for checking, after a skill has been improved, that the gains carry over to questions nobody was looking at.
Don't read their transcripts while working on a skill.

## Fixtures

A case's `files` give the agent the data it would have.
Small, purpose-built examples live with the skill's development files, such as `dev/skills/datapackage/assets/examples/`.
Copies of released PUDL descriptors live in `dev/evals/fixtures/`, with their source URL and SHA-256 in `dev/evals/fixtures/fixtures.yaml`.
Add another release with:

```sh
pixi run python dev/evals/fetch_pudl_descriptor.py v2026.12.0
```

The descriptors are stored exactly as published, so no pre-commit hook reformats them.
Each `evals.yaml` names its descriptor path once, as the YAML anchor `&pudl-descriptor`, and other cases refer to it as `*pudl-descriptor`, so moving the cases to a newer release means editing one line.

## Why the cases are not in the skill

The Agent Skills convention puts `evals/` inside the skill directory, so that the cases travel with the skill and anyone who installs it can re-run them.
We keep ours in `dev/skills/` instead.
An agent using an installed skill can read every file in it, including the expected answers, and the cases and fixtures would add megabytes to every install.
The cases are public in this repository for anyone who wants to run them.
