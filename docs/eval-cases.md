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

Check the route only when the user asked for one ("using only DuckDB") or when a side effect matters that the answer would not show, such as installing packages or using the network when the user said they are offline.

Prefer deterministic `checks` wherever a correct answer must contain something specific.
`expected_output` and `assertions` describe the rest, for people reading transcripts and for a [model to grade](running-evals.md#grading-answers-with-a-model).
Write each assertion as one observable statement about the answer that a judge could check without knowing the data, such as "Names the table that holds hourly generation".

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
| `checks`               | no       | Deterministic checks, listed below; a case that runs needs at least one                                               |
| `catalyst-cooperative` | no       | Our own fields, listed below                                                                                          |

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

| Field             | Meaning                                                                                                        |
| ----------------- | -------------------------------------------------------------------------------------------------------------- |
| `references`      | Reference files (in the skill's `references/` directory) the case exercises; a diagnostic, not a requirement   |
| `network`         | `true` if the case needs network access; it runs only with `-T network=true`, in a sandbox with network access |
| `answer_query`    | A DuckDB SQL query that computes the value the answer must contain, described below                            |
| `tool_preference` | An ungraded note on tool use, for reviewers                                                                    |
| `issue`           | The number of the GitHub issue the case was submitted in                                                       |
| `tags`            | Lowercase, hyphenated labels for grouping cases                                                                |

### Answer queries

A network case's correct answer can change as the data does, such as a table's row count in PUDL's nightly outputs.
Rather than store the answer, give a DuckDB SQL query that computes it, much as a dbt data test is a query of the data:

```yaml
catalyst-cooperative:
  network: true
  answer_query: |-
    SELECT sum(num_rows)
    FROM parquet_file_metadata('https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/nightly/out_eia923__generation.parquet')
```

The query runs on your machine, not in the sandbox, when the eval starts, so the agent can neither see it nor affect it.
It must return exactly one non-null value, or the eval stops with an error naming the case.
The value counts as one more check, which passes when the final answer contains it: a whole number may be written with thousands separators, and any other value must appear as DuckDB prints it.
The log records the value in each sample's metadata as `query_answer`.
Keep the query fast, such as reading a Parquet file's metadata rather than its data.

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
