---
icon: lucide/play
---

# Running the Skill Evals

The skill evals use [Inspect AI](https://inspect.aisi.org.uk/).
Each eval case is a prompt, some files, and checks on what the agent did and said.
An agent answers it in a Docker sandbox, either with the skill or without it, so the two can be compared.
The sandbox has no network access, except for the [network cases](#network-cases), which read PUDL's published data.

The agent is Inspect's minimal [`react()`](https://inspect.aisi.org.uk/react-agent.html) agent, with a shell and, in the `with_skills` arm, Inspect's [`skill()`](https://inspect.aisi.org.uk/tools-standard.html#sec-skill) tool.
It works with any model Inspect supports, including local and open-weight ones, and Inspect records every message and tool call.

## Setup

You need [Docker](https://docs.docker.com/get-docker/) running.
The first run builds the sandbox image from `dev/evals/sandbox/`, which takes a few minutes.
The image holds the `sandbox` pixi environment, the command-line tools we expect a skill user to have (jq, curl, the DuckDB and Polars CLIs, and Python with DuckDB, pyarrow, pandas and polars), installed as `pixi.lock` pins them, plus CA certificates and the DuckDB `httpfs` extension for reading remote data.
To change those tools, edit `[tool.pixi.feature.sandbox.dependencies]` in `pyproject.toml` and run `pixi lock`; the next run rebuilds the image.

Choose a model in a `.env` file at the root of the repository.
Inspect reads it automatically, and git ignores it, so your settings stay on your machine.

### A local model

Most local model servers (LM Studio, llama.cpp, Ollama, vLLM, oMLX, and others) offer an OpenAI-compatible API, which Inspect's [`openai-api`](https://inspect.aisi.org.uk/providers.html#openai-api) provider can use:

```sh
INSPECT_EVAL_MODEL=openai-api/local/<model-id>
LOCAL_BASE_URL=http://<host>:<port>/v1
LOCAL_API_KEY=<any-value>
```

- `<host>:<port>` is wherever your server listens; it differs between servers and setups, so check your server's settings or startup message. The models are called by Inspect on your machine, not from the sandbox, so a server on `localhost` works even though the sandbox usually has no network.
- `<model-id>` is one of the ids your server lists at `http://<host>:<port>/v1/models`.
- `local` is a name you choose. Inspect reads `<NAME>_BASE_URL` and `<NAME>_API_KEY` to match it, so you can set up several servers side by side.
- Inspect requires an API key. Local servers usually ignore it, so any value works unless yours is configured to check it.
- The model must support tool calling, and its context window must hold the skill, the references it reads, and the conversation.
- Pass `--max-connections` with the number of requests your server can work on at once, often 1 or 2. Inspect sends up to 10 by default, and a local server that queues them makes every sample slow enough to hit the [time limits](#network-cases).

Inspect also has providers of its own for some local servers, such as [Ollama and vLLM](https://inspect.aisi.org.uk/providers.html); use one of those if you prefer.

### A hosted model

Set the provider's API key and model name, for example `INSPECT_EVAL_MODEL=openrouter/<provider>/<model>` with `OPENROUTER_API_KEY`.
Hosted models cost money: check the price, and try a single case before running many.

## Running an eval

```sh
pixi run -e evals eval                                # datapackage, with the skill
pixi run -e evals eval -T arm=without_skills          # the same cases, without it
pixi run -e evals eval -T skill=datapackage -T cases=example-usage-warnings
pixi run -e evals eval --model openai-api/local/<other-model-id>
```

Arguments after `eval` go to [`inspect eval`](https://inspect.aisi.org.uk/options.html).
The task takes four arguments, each passed with `-T`:

- `skill`: the skill to evaluate (default `datapackage`).
- `arm`: `with_skills` (default) or `without_skills`.
- `cases`: comma-separated case ids. By default, every case that does not need network access, or every case if `network` is true.
- `network`: `true` to run the cases marked `network: true` as well (default `false`). Asking for one of them by id without it is an error.

## Network cases

Some questions can only be answered from PUDL's published data, such as how many rows a table has, or what a join between two tables returns.
Their cases are marked `network: true` and run only when you ask for them:

```sh
pixi run -e evals eval -T network=true                     # every datapackage case
pixi run -e evals eval -T skill=pudl -T network=true -T cases=generation-from-s3
```

Each network case runs in its own sandbox from `dev/evals/sandbox/compose-online.yaml`, the same image as the offline sandbox but with unrestricted network access; the other cases still run offline.
An allowlist of the hosts the skills use may replace unrestricted access later.

The network cases read PUDL's nightly build outputs, which is what the skills tell agents to use.
Nightly data changes, so a case's answer can change too.
A case whose correct answer depends on the data gives an [`answer_query`](eval-cases.md#answer-queries) that computes it from the data when the eval starts, rather than storing a number that would go stale.

Limits are short, so that a slow approach fails quickly instead of holding up a run: each shell command may take 60 seconds, and each sample 5 minutes of working time.
Working time leaves out time spent waiting for a connection to the model, so samples queued behind each other are not cut short, but it does include time a model server spends on other samples' requests while it works on several at once; with a local server, set `--max-connections` to match it.
A sample that runs out of time is scored on what it did by then, which usually fails its checks.
So that this is fair, no network case should need a slow operation, such as downloading a whole large table, to be answered well.

## Reading the results

Inspect prints a summary when the run ends, and writes a log to `logs/`.
Open the logs in a browser with:

```sh
pixi run -e evals inspect view
```

The log viewer shows each sample's transcript (every message, tool call, and tool output), its scores and their explanations, and the tokens and time it used.

Two scores measure the quality of a run, and two are diagnostics that help explain it:

| Score             | Kind       | Meaning                                                                                       |
| ----------------- | ---------- | --------------------------------------------------------------------------------------------- |
| `case_checks`     | Quality    | Fraction of the case's `checks` that passed                                                   |
| `skill_invoked`   | Quality    | 1 if the agent used the expected skill, or, for a case that should not trigger, used no skill |
| `tool_call_count` | Diagnostic | How many tool calls the agent made                                                            |
| `references_read` | Diagnostic | How many of the skill's reference files the agent read                                        |

`references_read` is not a goal: a correct answer that needed no reference file is as good as one that read several.
Its explanation lists the files read and which of the references the case exercises were among them, which shows whether a reference file earns its place.
It finds reads in shell commands, so it sees nothing in harnesses that deliver skill files another way.
Inspect also records the tokens and time of every sample, the other measures of cost.

Every score is computed from the transcript, the final answer, or the sandbox: no model grades the answers yet.
A case's `expected_output` and `assertions` are there for people reviewing the transcripts, and for model grading later.

## Expect results to vary between runs

The same model, case and arm can behave very differently from one run to the next.
In early runs of the `datapackage` case `example-usage-warnings` on a local Qwen4 model, the agent made anywhere from 1 to 9 tool calls and used from about 3,000 to 36,000 tokens, while giving correct answers every time.
A single run shows what an agent can do, not what it usually does.

- Run each case several times with `--epochs`, for example `pixi run -e evals eval --epochs 5`.
    Inspect combines each sample's scores across epochs with `--epochs-reducer`: `mean` (the default), `median`, `mode`, `max`, or `at_least_{n}`.
- Compare arms or skill revisions only across several epochs each, and treat small differences as noise.
- Lowering `--temperature` makes runs more alike, but less like what users see.
    Leave it at the model's default when measuring how well a skill works.
- Record the model, epochs and any sampling options with the results; Inspect saves them in each log.

## Adding a case

Cases live in `dev/skills/<skill>/evals/evals.yaml`.
[Writing Eval Cases](eval-cases.md) describes the format.
A pre-commit hook validates each file against `dev/evals/eval-cases.schema.json`, and the eval task validates them again when it loads them.

## Testing the eval code

The case loader and scorers have tests that need no model, API key, or Docker:

```sh
pixi run -e evals test-evals
```

`pixi run test` runs them too, and CI runs them on every pull request.
