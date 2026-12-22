---
icon: lucide/check
---

# Agent Skill Evals

## What are we evaluating?

In general the outcome of skill evaluations will be a function of multiple factors, including:

- The underlying model (e.g. Claude Sonnet, DeepSeek, Qwen), which determines the fundamental capabilities and limitations of the agent
- The agent harness (e.g. Claude Code, Pi), which determines how the model interacts with tools, files, web search, and the environment
- The skill definition, which provides dynamic model context including code snippets and workflow outlines
- Other contextual factors like the specific prompt given to the agent, the agent's prior interactions in the conversation, and other files or information available to the agent in the environment.

With the `datapackage` and `pudl` skills in particular, the outcome will also depend on:

- The metadata, data, and associated documentation being queried, which may vary in quality and quantity.
    For datapackages in general, we will have no control over this input, and should use both ideal and real-world examples for testing.
    For PUDL in particular, we control the metadata, data, and documentation, and so can choose to either make changes to the skill, or the input to try and improve outcomes.

When we're evaluating skill performance we want to be intentional about the state of the other factors we can control.
In some cases (e.g. choice of model and harness) we'll want to test a handful of common configurations.
In others (e.g. context leakage from outside the conversation) we'll want to try and minimize the impact and collect actual user feedback from the real world.

## Context Leakage

- We don't want to accidentally provide the agent with too much context or information from outside of the skill that real world users would not have.
- For example, an adjacent checkout of the PUDL repo with all of our documentation in it, or the development files that exist in the `agent-skills` repo but which won't be distributed with the skill when it's installed by users.
- To avoid context leakage from outside the repo, we can run the evals inside a containerized sandbox.
- To avoid context leakage from previous interactions, we can reset the agent's state between evals.
- To avoid context leakage from development files in the `agent-skills` repo, we can remove those files from the skill definition directory.
- To more robustly avoid context leakage from elsewhere in the `agent-skills` repo entirely and see what a real-world install looks like, we can get the skill to where it's installable with `npx skills add` and install it into the sandbox.

## Model / Harness Configurations

We evaluate against three configurations that span cost, openness, and capability.
Each uses a medium thinking level, so that differences between them come from the model and harness rather than from how long they are allowed to think.
"Current" means the newest version available on the day of the evaluation, so the table below records what we actually ran.

| Configuration             | Model                                                                                                                       | Harness     | Thinking |
| ------------------------- | --------------------------------------------------------------------------------------------------------------------------- | ----------- | -------- |
| **Mid-level proprietary** | The current Claude Sonnet (Claude Sonnet 5.5 as of 2026-12)                                                                 | Claude Code | medium   |
| **High-end open stack**   | The most capable open-weight DeepSeek (DeepSeek V4.1 Flash 1214 as of 2026-12)                                              | Pi          | medium   |
| **Local open stack**      | The most capable Qwen open model that runs through oMLX on an Apple M5 Max with 128 GB of RAM (Qwen4 35B A3B as of 2026-12) | Pi          | medium   |

- The mid-level proprietary configuration is the closest to what analysts who aren't software developers use today, and it is the baseline the other two are compared with.
- The high-end open stack shows what a capable open-weight model can do without a vendor lock-in, at a much lower price per run.
- The local open stack shows what is possible with nothing leaving the user's machine.
    It is the cheapest to run, but its absolute performance may not predict what users with larger models see.
- Record the exact model identifiers, provider, harness version, and thinking level with every result, since model names and defaults change faster than this page does.

## Baselines

Comparing a model against itself is more informative than comparing models against each other, so every configuration runs each eval twice:

- **Without the skills:** no `catalyst-cooperative` skills are installed or discoverable, and the agent has only its own knowledge and tools.
- **With the skills:** the skills as defined on the revision under test are available to the agent.

The difference between the two shows what the skills add for that model.
Run each combination several times, because a single run varies by tens of percent in tokens and time.

## How good is good enough?

- We need to evaluate whether the skill is working **well enough** for us to feel comfortable deploying and publicizing it.
- Whether it works well enough will probably depend strongly on the capabilities of the model being used.
- We also need to know if changes we make improve or degrade performance relative to a previous baseline.
- The directional change in performance might be discernible even with a smaller or less capable model whose absolute performance isn't great.
