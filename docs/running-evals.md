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

#### DeepSeek through OpenRouter

The hosted model we compare against is DeepSeek V4.1 Flash through [OpenRouter](https://openrouter.ai/), with its settings in `dev/evals/models/openrouter-deepseek-flash.yaml`.
Pass the file with `--run-config` in place of `--model`:

```sh
pixi run -e evals eval --run-config dev/evals/models/openrouter-deepseek-flash.yaml
```

It sets both the model being evaluated and the [judge](#grading-answers-with-a-model).
A `--model-role grader=...` option replaces the judge and leaves the evaluated model alone.

OpenRouter sends each request to the cheapest of the many providers that serve the model, and they run it at different [precisions](https://openrouter.ai/docs/guides/routing/provider-selection).
DeepSeek releases its weights in FP8, with the mixture-of-experts layers in FP4.
A provider that reports `fp8` most likely serves the weights as released, while one that reports `fp4` may have reduced the rest of the model too, which costs accuracy.
So the file keeps the cheapest provider that reports `fp8` or higher, and leaves out providers that report no precision.
Which provider that is can change from day to day; the provider of each response is in the log's model calls.
The precision is what each provider reports to OpenRouter.

To use another OpenRouter model with the same filter, copy the file and change the model names.

#### Qwen4 through OpenRouter

`openrouter-qwen4.yaml` runs the model of the 128 GB tier on OpenRouter, for quick feedback while working on a skill:

```sh
pixi run -e evals eval-models openrouter-qwen4 --arm with_skills -- -T short_list=true -T network=true -T data=remote --epochs 3
```

It runs 15 cases at once, so a run takes little longer than its slowest case.
Compare its results only with other hosted runs, since the providers run the model at other precisions and speeds than a local server does.

## Running an eval

```sh
pixi run -e evals eval                                # datapackage, with the skill
pixi run -e evals eval -T arm=without_skills          # the same cases, without it
pixi run -e evals eval -T skill=datapackage -T cases=example-average-rainfall
pixi run -e evals eval --model openai-api/local/<other-model-id>
```

Arguments after `eval` go to [`inspect eval`](https://inspect.aisi.org.uk/options.html).
The task takes these arguments, each passed with `-T`:

- `skill`: the skill to evaluate (default `datapackage`).
- `arm`: `with_skills` (default), `without_skills`, or `mcp`.
    The `mcp` arm is for `pudl` cases only.
    It gives the agent the tools of the prototype MCP server in `dev/mcp`, and no shell, skill or sandbox, much like a chat app.
- `network`: `true` to run the cases marked `network: true` as well (default `false`). Asking for one of them by id without it is an error.
- `data`: `local` (default) or `remote`: where cases that use [PUDL's data](#pudls-data) get it.
- `judge`: `true` (default) to [grade answers with a model](#grading-answers-with-a-model) as well, or `false`. The default judge needs an OpenRouter key.
- `cases`, `short_list`, `kind`, `difficulty`, `sources`, `topics` and `holdout`: which cases to run, described next.

### Choosing cases

By default, a run covers every case that needs no network access and isn't a [holdout](eval-cases.md#holdout-cases).
To run some of them, give their ids, or the [groups](eval-cases.md#grouping-cases) they belong to:

```sh
pixi run -e evals eval -T skill=pudl -T cases=ercot-peak-hour,net-metered-capacity
pixi run -e evals eval -T skill=pudl -T kind=compute -T difficulty=medium,hard
pixi run -e evals eval -T skill=pudl -T sources=ferc1
pixi run -e evals eval -T skill=pudl -T holdout=only
```

A case must match every group argument given, and any one of the values in each.
`holdout` is `skip` (default), `include` or `only`.
`short_list=true` runs only the [short list](#getting-answers-sooner).

## PUDL's data

Most of the `pudl` cases answer questions from PUDL's tables, which the sandbox mounts read-only from `dev/evals/data/pudl`.
They come from one fixed release of PUDL, and the agent and the judge are told that it is a fixed day soon after that release.
That keeps "this year" and the right answers the same however long ago the release was, and makes runs comparable.
Both are set in `dev/evals/release.py`, and each log records them.

Put the tables there once:

```sh
pixi run -e evals prepare-pudl-data                          # a download, about 12 GB
pixi run -e evals prepare-pudl-data --from-dir <directory>   # or from a copy of the release you have
```

The second makes copies that take no more disk space where the file system supports it.
An eval won't start with tables from any other build.

To move to a newer release:

1. Change the release and the day in `dev/evals/release.py`.
1. Add the release's descriptor to the [fixtures](eval-cases.md#fixtures), and update the release's name in the cases.
1. Run `prepare-pudl-data --force`. The correct answers are computed from the tables, so they follow.
1. Review the cases that name a year, or that ask about the latest data.

Compare results only between runs that used the same release.

## Network cases

Some questions can only be answered from PUDL's published data, such as how many rows a table has, or what a join between two tables returns.
Their cases are marked `network: true` and run only when you ask for them:

```sh
pixi run -e evals eval -T network=true                     # every datapackage case
pixi run -e evals eval -T skill=pudl -T network=true -T cases=generation-from-s3
pixi run -e evals eval -T skill=pudl -T network=true -T data=remote
```

With `data=remote`, the cases that use PUDL's data are network cases too.
The correct answers are still computed from the tables in `dev/evals/data/pudl`, and the agent is pointed to the same release.

Every `pudl` case that runs online ends with the same link to PUDL's [data access page](https://docs.catalyst.coop/pudl/en/v2026.12.0/data_access.html) for the release, since a user who asks about PUDL can usually point to something of ours.
Finding the right table and reading it are still up to the agent.

Each network case runs in its own sandbox from `dev/evals/sandbox/compose-online.yaml`, the same image as the offline sandbox but with unrestricted network access; the other cases still run offline.
An allowlist of the hosts the skills use may replace unrestricted access later.

The `datapackage` network cases read real data packages, each pinned to a commit so that it doesn't change.
The `pudl` ones ask for the fixed release, though the skill and PUDL's own pages mostly link to the nightly build.
Other websites show what they say now, so a case shouldn't depend on one that changes.
A case whose correct answer depends on the data gives a [query](eval-cases.md#computed-answers) that computes it from the data when the eval starts, rather than storing a number.

Limits are short, so that a slow approach fails quickly instead of holding up a run: each shell command may take 60 seconds, and each sample 10 minutes of working time.
Each sample may also use 2 million tokens, which bounds what a sample costs on a paid model.
There is no limit on the number of messages: models that make several tool calls in one turn use messages much faster than others, and a message limit would cut them off for working that way.
Working time leaves out time spent waiting for a connection to the model, so samples queued behind each other are not cut short, but it does include time a model server spends on other samples' requests while it works on several at once; with a local server, set `--max-connections` to match it.
A sample that runs out of time is scored on what it did by then, which usually fails its checks.
So that this is fair, no network case should need a slow operation, such as downloading a whole large table, to be answered well.

### Watching for skill leaks

The `without_skills` arm is only a baseline while agents can't find the skills on their own, but the skills are public, and PUDL's README links to them.
Networked runs of that arm therefore have one more score, `skill_leak`, which is 1 for a sample if:

- a shell command named this repository or its documentation site, whether or not the command worked, or
- the tool outputs hold several long lines from the skills' files, wherever they came from, such as a fork.

The eval also prints a warning for each such sample.
Any `skill_leak` above 0 means that sample is no longer a fair baseline, and that it's time to restrict what the online sandbox can reach.
Seeing a link to the repository in a page is not a leak, but the score's metadata counts those as `pointers_seen`.
A leak in other words, such as a summary of a skill on another site, goes unnoticed.

To check logs written without this score, add it without running the eval again:

```sh
pixi run -e evals inspect score --scorer dev/evals/skill_evals.py@skill_leak --action append <log file>
```

## Reading the results

Inspect prints a summary when the run ends, and writes a log to `logs/`.
Open the logs in a browser with:

```sh
pixi run -e evals inspect view
pixi run -e evals inspect view --log-dir <dir>   # logs written with --log-dir
```

It opens no window of its own: it prints a local address, `http://127.0.0.1:7575`, to open in your browser, and runs until you stop it with Ctrl-C.
It shows the logs in `logs/` under the directory you run it from, so run it from the repository root, or pass `--log-dir` for logs written elsewhere.
Starting it stops any other `inspect view` already using the same port; pass `--port` to run two at once.

The log viewer shows each sample's transcript (every message, tool call, and tool output), its scores and their explanations, and the tokens and time it used.

Two scores measure the quality of a run, and two are diagnostics that help explain it; others are added when a [model grades the answers](#grading-answers-with-a-model) (`rubric`) or to [watch for skill leaks](#watching-for-skill-leaks) (`skill_leak`):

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

These scores are computed from the transcript, the final answer, or the sandbox, with no model involved.

## Grading answers with a model

Deterministic checks can only test for something specific, such as a table name or a number.
For the rest of a good answer, a model can judge it against the case's `assertions`:

```sh
pixi run -e evals eval                                                  # the default judge
pixi run -e evals eval --model-role grader=openai-api/local/<model-id>  # another judge
pixi run -e evals eval -T judge=false                                   # no judge
```

The judge is the model bound to the `grader` role, or, without one, [DeepSeek V4.1 Flash through OpenRouter](#deepseek-through-openrouter), which needs `OPENROUTER_API_KEY`.
It is the default because it costs very little, about a cent or two to grade every case once, and is a different model from the ones we mostly evaluate.
It sees the question, the case's `expected_output`, the shell commands the agent ran, the final answer, and the assertions, and gives a verdict on each assertion.
The commands help it tell a figure that was looked up from one that was guessed; it is told not to grade the route.
The `rubric` score is the fraction of assertions met; a case with no assertions is judged on whether the answer matches its `expected_output`.
The judge is also told how close each figure must be, from the `tolerance` of the case's `answers`.
The `figures_right` score is 0 if the judge fails any assertion that gives one of those answers, and otherwise 1.
It catches an answer that settles on a wrong figure but has the right one somewhere in it, which passes `case_checks`.
Each field of the judge's prompt is wrapped in markers holding a random code, so that an answer cannot pass itself off as the judge's instructions.
The judge runs at temperature 0.
If its reply is empty or not the JSON it was asked for, it is asked again, up to three times in all.
If none of the replies can be read, the score is 0, with the replies kept in the score's metadata.

### Checking the judge

A judge is a model too, and can be wrong.
A model judging its own answers may be lenient with them, so prefer a different, stronger grader when the results matter.

The deterministic checks are the nearest thing to ground truth the evals have: they test little, but when one fails, you can see why.
`judge-agreement` sets the judge's scores beside theirs, sample by sample, to point you at the samples worth reading:

```sh
pixi run -e evals judge-agreement logs/<log>.eval
```

For each sample scored both ways, it prints the `case_checks` score and the `rubric` score.
It counts a sample as passing a score only when that score is 1: every check passed, or every assertion was met.
Each sample then falls in one of four groups:

|                | Judge passes it          | Judge fails it          |
| -------------- | ------------------------ | ----------------------- |
| Checks pass it | Agree                    | Only the checks pass it |
| Checks fail it | Only the judge passes it | Agree                   |

```text
judge 1 (rubric): openai-api/local/<model-id>

sample                                   epoch checks  judge 1
hourly-tables-pandas                         1   1.00     0.75  <- disagree
list-tables                                  1   0.75     1.00  <- disagree
row-counts                                   1   1.00     1.00
...

checks and judge 1: agree on 20 of 25
  both pass: 14, neither passes: 6, only the checks pass: 3, only the judge passes: 2
```

A disagreement does not mean either score is wrong, because checks and assertions usually test different things:

- **Only the checks pass it:** the answer has the specific facts the checks look for, but the judge found an assertion it misses, such as a warning the user needed. Often the judge is right, and the case may need another check; sometimes the judge is too strict.
- **Only the judge passes it:** either a check is too strict, rejecting a correct answer phrased in a way its pattern did not expect, or the judge is too lenient.

To tell which, open the sample in `inspect view`: the `case_checks` explanation lists the checks that failed, and the `rubric` explanation lists the assertions the judge failed, each with its reason.

Agreement is a way to find samples worth reading, not a measure of the judge's accuracy, which would need answers graded by people.
Use it when you try a new judge model or change the cases: read the samples in the disagreeing groups, and fix whichever of the checks, the assertions or the judge is at fault.

### Comparing judges

To try another judge on answers you already have, re-score a log rather than running the agents again.
`--action append` keeps the log's scores and adds the new judge's as `rubric1` (a third would be `rubric2`), so write the result to a new file:

```sh
pixi run -e evals inspect score logs/<log>.eval --scorer dev/evals/skill_evals.py@rubric \
    --model-role grader=<model> --action append --output-file logs/<log>-judged.eval
pixi run -e evals judge-agreement logs/<log>-judged.eval
```

Don't use `--action overwrite` with `--scorer`: it replaces every score in the log, including `case_checks`, not only the judge's.

`inspect score` takes no `--run-config`, so a role needs the provider's settings spelled out, as here for the default judge:

```sh
--model-role "grader={model: openrouter/deepseek/deepseek-v4.1-flash-1214, extra_body: {provider: {quantizations: [fp8, fp16, bf16, fp32]}}}"
```

With several judges in a log, `judge-agreement` gives each a column, labeled with its grader model, compares each with the checks, and counts how often the judges agree with each other.
To see why two judges differ on a sample, compare their `rubric` explanations in `inspect view`.

Judging costs one more model call per sample, which a hosted grader charges for.
In a run of all 25 cases on a local Qwen4 model, judging its own answers, the judge used about 3% of the run's tokens but about 18% of its model time, since each judging call starts a new conversation and writes out its reasoning.

## Comparing models

If every model passes every case, the evals can't show where performance breaks down.
So we also run them on smaller open-weight models, chosen by how much memory they need.
Each memory tier has a run config in `dev/evals/models/`, from `local-16gb.yaml` to `local-128gb.yaml`, which names the model and its sampling settings.
The names describe the tier rather than the model, so commands stay the same when a better model replaces the one in a tier.
At present every tier runs Qwen4 35B, at different precisions, which shows what quantizing it costs.
The tiers are for comparing models, not for choosing one to deploy, and the smallest needs a computer with more memory than its name says.
A config without `local-` in its name, such as `openrouter-deepseek-flash.yaml`, is not a tier, and runs only when you name it.
One of those, `qwen3.5-9b.yaml`, is a smaller and weaker model than any in the tiers, for seeing which cases and skills depend on a capable model.

Run every tier, with and without each skill, or name the models you want:

```sh
pixi run -e evals eval-models                                  # every local tier
pixi run -e evals eval-models local-16gb local-32gb --skill pudl
pixi run -e evals eval-models qwen3.5-9b                       # a weaker model
pixi run -e evals eval-models --dry-run                        # print the commands only
pixi run -e evals eval-models local-16gb -- -T network=true --epochs 5
```

Models run one after another, smallest first.
Running several at once on one computer saves little time, since they share its GPU, and it slows each of them down, so their times can't be compared and slow samples may hit the [time limit](#network-cases).
Options after `--` go to every `inspect eval`.
Each model's logs go to a directory of their own under `logs/models-<time>/`; pass that directory to `inspect view --log-dir` to see them together.

The [default judge](#grading-answers-with-a-model) grades every model's answers, so their scores can be compared.
To use another, name any config, and to do without, pass `-- -T judge=false`:

```sh
pixi run -e evals eval-models --judge local-128gb
```

A model that judges its own answers is loaded only once, but may be lenient with itself.
A different local judge must fit in memory along with the model it grades, or the server has to swap between them.
Apart from the judge, `eval-models` uses a hosted model only if you name one.

### Reading the results

`eval-results` prints the results of an eval, always in the same format, as Markdown:

```sh
pixi run -e evals eval-results logs/new
pixi run -e evals eval-results logs/new --before logs/old --title "Do the new tools help?" --names "Five tools" "Nine tools"
```

With `--before`, it compares the eval with an earlier one, using only the cases that both have.
The report has:

- **What was tested**, what it is compared with, and which settings were the same for both.
- **A scorecard:** the answers that passed, the tokens the model read, the time it took and, on OpenRouter, what it cost.
- **The cases** that changed or did not always pass, with a dot for each run. Those that always passed share one line.
- **What went wrong** in each answer that did not pass, in the judge's words.

Each run has one of four outcomes, and only the first is a pass:

- 🟢 complete: it passed every automatic check, and met every point that the judge looks for.
- 🟡 right, but incomplete: its figures are right and it passed every check, but it missed a point.
- 🔴 wrong: it failed a check, or the judge says that a figure the case computes is wrong.
- ⚫ no answer: an error or a limit ended it.

A change is marked ✅ better or ❌ worse only if chance would give one as large less than 5% of the time.
Otherwise it is marked ❓.
With three runs of a case, only going from none passing to all of them, or back, is a clear change.

### Watching a run

Leave this open in a terminal to see the progress of any eval running on your computer:

```sh
pixi run -e evals eval-watch
```

It shows how many runs have finished, how each one went, what is still running, and roughly how long is left.
For models on OpenRouter, it also shows what the finished runs cost, including the judge, and what the whole eval is likely to.
When an eval ends, it keeps the results on screen until the next one starts.
Pass `--metadata title="Do the new tools help?"` to an eval to show that as its title, here and in its results.

### Comparing cases and groups

To compare models across logs, by case or by group, give the report the logs or the directories that hold them:

```sh
pixi run -e evals eval-report logs/some-run
pixi run -e evals eval-report logs/some-run --by difficulty
pixi run -e evals eval-report logs/some-run --by sources --score rubric
```

It prints a Markdown table with a column for each model and arm.
Each cell has the mean score and the share of samples that were perfect.
The table of cases also says how well each separates the models, from the difference between the best and worst means, and which are `saturated` (every sample perfect) or `unsolved` (none was), along with the [traps](eval-cases.md#computed-answers) that answers stated.
Inspect's own summary and log viewer show the scores by kind and difficulty too.

### Getting the local models

Each config's `weights` entry is the Hugging Face repository to download.
The builds are in MLX format, for Apple Silicon.
The configs use the server settings from [A local model](#a-local-model), and expect the server to list each model under its repository's name, without the organization.
Some servers name a model after the directory that holds it, so download it to a directory with that name:

```sh
hf download <organization>/<name> --local-dir <your server's model directory>/<name>
```

If your server lists a model under another id, or you run another format of it such as GGUF, pass a copy of the config with that id.

### Changing the model in a tier

1. Edit the tier's file: the model id, everything under `metadata`, and the sampling settings its model card recommends for tool use.
    `weights_gb` is the memory the weights take when the model is loaded.
    Aim for about 60% of the tier's memory or less, to leave room for the model's context.
1. Run `pixi run -e evals test-evals`, which checks that the file is complete and that the weights are smaller than the tier's memory.
1. Run one case with `pixi run -e evals eval-models <tier> --skill datapackage --arm with_skills -- -T cases=example-average-rainfall`, and check in the log that the model calls tools.

A model in a tier should have a standard open license such as MIT or Apache 2.0, and call tools reliably.
Prefer a faster model when two do about equally well: a slow one makes evals take much longer, and can run out of time on cases it could otherwise answer.
Leave room for the conversation as well as the weights, since some models need several times as much memory for it as others of the same size.
Inspect copies `metadata` into each log, so older results still say which model produced them.

To add a model instead of replacing one, add a config file to `dev/evals/models/`.
If its name starts with `local-`, `eval-models` runs it by default, and the tests expect it to be a memory tier.
Otherwise, `eval-models` runs it only when you give its name, such as `eval-models openrouter-deepseek-flash`.

## Checking when the skills trigger

A skill helps only if the agent uses it, and an agent decides that mostly from the `description` in the skill's frontmatter.
A separate task checks that decision alone:

```sh
pixi run -e evals eval-triggers --run-config dev/evals/models/local-16gb.yaml --epochs 2
pixi run -e evals eval-triggers --run-config dev/evals/models/local-16gb.yaml -T holdout=only --epochs 5
```

Each sample is one turn: the agent gets a prompt, a shell and both skills, and is scored on which skill it calls first.
Nothing is executed, so it needs no Docker, no data and no network, and takes a second or two per sample.
The prompts are those of the eval cases, without the notes on where to find PUDL's data, plus those in `dev/evals/trigger-prompts.yaml`.
Many of the extra prompts should trigger neither skill, but resemble ones that should; without them, a description that always triggers would score best.

- `right_skill` is 1 if the agent chose a right skill, or none when none is right. The summary gives its mean for each skill and for the prompts that need none.
- `skill_call_failed` is 1 if the agent called a skill as if it were a tool of that name, which fails. Small models do this often. It is a mistake in using the tool, so a better description won't fix it.

An agent that opens a file first and calls the skill on a later turn scores 0 here, so these rates are lower than `skill_invoked` in a full run.

To improve a description, edit it, run the task, and compare the scores for both skills and for the prompts that need none.
Fix the idea behind the misses rather than adding words from the prompts that failed.
Leave the [holdout](eval-cases.md#holdout-cases) prompts until you have chosen a version, then compare it with the original on those.
The Agent Skills guide to [optimizing descriptions](https://agentskills.io/skill-creation/optimizing-descriptions) has more advice.

## Getting answers sooner

Running every case on two local models, with and without the skills, took about eight hours on a fast laptop, nearly all of it spent waiting for the models.
Run the smallest set that answers your question:

- After changing only a skill's `description`, use the [trigger task](#checking-when-the-skills-trigger), which takes minutes.
- After changing a skill's content, run only the `with_skills` arm. The baseline without the skill doesn't change with the skill, and takes at least as long, so reuse its logs until the cases, the model or the data change.
- Run the short list, below, for several epochs. That says more than one epoch of every case, most of which a given model nearly always passes or nearly always fails.
- If a change is about one subject, run the cases on that subject instead, chosen by `topics` or `sources`.
- Use the 16 GB tier's model while working on the skills, as it needs the least memory, and compare the scores and the tokens. Tokens measure how much work an answer takes on any computer; times don't.
- Run everything only before a release, or to choose new cases for the short list.

The short list is the 15 cases marked `short_list: true`, the ones that have told models and arms apart best for the time they take:

```sh
pixi run -e evals eval-models local-16gb --arm with_skills -- -T short_list=true -T network=true -T data=remote --epochs 3
```

One epoch of it with the skills takes the 16 GB or the 128 GB tier's model about 11 minutes on a fast laptop.
[Hosted Qwen4](#qwen4-through-openrouter) takes 2 or 3, for about 6 cents.
It covers each kind of question and most of the common data sources, and goes from cases that only the smallest model gets wrong to ones that the largest does.
It leaves out holdouts, and says little about how a model does overall, as its cases are not typical ones.
When every model gets one of its cases right, replace it.

Lowering the limits saves little, because many right answers take a long time to reach.
Raising `max_connections` may not help a local server either: measure its requests per minute at a few settings first.

## Expect results to vary between runs

The same model, case and arm can behave very differently from one run to the next.
In early runs of the `datapackage` case `example-average-rainfall` on a local Qwen4 model, the agent made anywhere from 1 to 9 tool calls and used from about 3,000 to 36,000 tokens, while giving correct answers every time.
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
