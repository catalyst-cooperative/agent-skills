---
icon: lucide/download
---

# Installing the Skills

The `pudl` and `datapackage` skills follow the open [Agent Skills](https://agentskills.io) format, so they work in many different AI tools.
They are packaged as one plugin, `catalyst-cooperative`, that follows the open [Agent Plugins](https://agent-plugins.org) specification.
A plugin is simply a folder with a manifest and the skills inside it, and tools that read the specification, or Claude's marketplace format, can install both skills in one step.
This page helps you choose the right way to install them for the tool you already use.
You don't need to be a programmer to follow it, but the easiest routes involve typing a command or two.

## What the skills need to work well

The skills teach an agent where PUDL's data lives and how to read it.
To actually load data, the agent has to run small programs and reach the internet (PUDL's public data bucket on Amazon S3, and the PUDL documentation).
Tools that can do both, such as Claude Code, Claude Cowork, Codex, Gemini CLI, OpenCode, Pi, and the agent mode in VS Code, give the best results.
Chat websites and apps are easier to start with, but they often block internet access from uploaded skills, so the agent may only be able to answer from what the skill knows rather than load tables for you.

!!! tip "Not sure which to pick?"

    If you already pay for Claude, use [Claude Cowork or Claude Code](#claude-desktop-cowork-and-claude-code).
    Otherwise, if you are comfortable opening a terminal once, install a free coding agent and use the [one-command installer](#the-one-command-installer-for-any-coding-agent).

## Which route fits you?

| You use…                                                                   | Start here                                                                        |
| -------------------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| Claude (desktop app, Cowork, or Claude Code)                               | [Claude Desktop, Cowork, and Claude Code](#claude-desktop-cowork-and-claude-code) |
| claude.ai, ChatGPT, or Gemini in a web browser                             | [Chat websites and apps](#chat-websites-and-apps)                                 |
| A terminal or IDE agent (Codex, Gemini CLI, OpenCode, Pi, VS Code, Cursor) | [Coding agents](#coding-agents)                                                   |
| DeepSeek, Qwen, GLM, or another open-weight model                          | [Open-weight models](#open-weight-models)                                         |

## Claude Desktop, Cowork, and Claude Code

This repository is a Claude *plugin marketplace*.
You add it once, then install the `catalyst-cooperative` plugin.
It contains the `pudl` skill and the `datapackage` skill that `pudl` builds on.
In Claude Code the skills appear as `catalyst-cooperative:pudl` and `catalyst-cooperative:datapackage`.
To use only the `datapackage` skill, which works with any Frictionless Data Package, install it with [`npx skills`](#coding-agents) or upload its ZIP file instead.

### In the Claude desktop app and Cowork

1. Open **Customize** (or **Plugins** in the sidebar).
1. Choose **Add marketplace** and enter `catalyst-cooperative/agent-skills`.
1. Install **catalyst-cooperative**.

The exact labels vary between app versions.
See Anthropic's [Cowork plugins guide](https://claude.com/docs/cowork/guide/plugins) if yours looks different.
Plugins you install are saved to your account, so they also appear in chat and in Claude Code.
Team and Enterprise plans need an organization owner to enable plugins and skills first.

### In Claude Code

Run these in a Claude Code session:

```text
/plugin marketplace add catalyst-cooperative/agent-skills
/plugin install catalyst-cooperative@catalyst-cooperative-agent-skills
```

Check the install with `/skills`.
To get new versions, run `/plugin marketplace update catalyst-cooperative-agent-skills`.
Third-party marketplaces don't update automatically unless you turn that on in `/plugin`.

## Chat websites and apps

Claude (claude.ai), ChatGPT, and Gemini each let you upload a skill as a ZIP file.
Each product has its own rules about who can do this and how the skill may run:

- **Claude:** upload a skill ZIP under **Plugins** (or **Customize > Skills**), with *Code execution and file creation* turned on in Settings.
    Team and Enterprise plans may block access to PUDL's data bucket unless an administrator allows it.
    See [Use skills in Claude](https://support.claude.com/en/articles/12512180-using-skills-in-claude).
- **ChatGPT:** skills are available on some business, enterprise, and education plans.
    Upload from the sidebar under **Plugins > Skills**.
    See [Skills in ChatGPT](https://help.openai.com/en/articles/20001066-skills-in-chatgpt).
- **Gemini:** in the Gemini web app choose **Customize > Skills > Create > Upload**.
    Google says uploaded skills can't run scripts that need internet access, so the skill can explain PUDL's tables but cannot load them.
    See [Create and manage skills for Gemini Apps](https://support.google.com/gemini?p=pn_skills).

Each release of the skills includes ready-to-upload ZIP files:

- [pudl.zip](https://github.com/catalyst-cooperative/agent-skills/releases/latest/download/pudl.zip)
- [datapackage.zip](https://github.com/catalyst-cooperative/agent-skills/releases/latest/download/datapackage.zip)

Download both and upload each one, `datapackage` first, since `pudl` builds on it.
Each ZIP holds the skill folder itself (`pudl/SKILL.md`, not loose files).
Chat products don't update uploaded skills for you, so upload the new ZIP files when a new release comes out.
Every release lists SHA-256 checksums so you can confirm a download is intact.

!!! note

    Uploaded skills live in your account, and the vendors scan them.
    Review any skill before you upload it, including these.

## Coding agents

### The one-command installer for any coding agent

The open-source [`skills` installer](https://github.com/vercel-labs/skills) puts the skills in the right folder for more than 70 agents.
It needs [Node.js](https://nodejs.org) 22.20 or newer.
In a terminal:

```bash
npx skills add catalyst-cooperative/agent-skills --skill pudl --skill datapackage -g
```

It asks which agents to install for.
`-g` installs for you in every project, and leaving it off installs only into the current folder.
To skip the question, add `-a` and an agent name, for example `-a codex`.

| Agent          | Name for `-a`    | Native alternative                                                                                                                                                                                         |
| -------------- | ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Claude Code    | `claude-code`    | [Plugin marketplace](#in-claude-code)                                                                                                                                                                      |
| Codex          | `codex`          | `codex plugin marketplace add catalyst-cooperative/agent-skills`, then install from `/plugins`                                                                                                             |
| Gemini CLI     | `gemini-cli`     | `gemini skills install https://github.com/catalyst-cooperative/agent-skills.git --path plugins/catalyst-cooperative/skills/pudl`, then again with `--path plugins/catalyst-cooperative/skills/datapackage` |
| GitHub Copilot | `github-copilot` | `copilot plugin marketplace add catalyst-cooperative/agent-skills`, then `copilot plugin install catalyst-cooperative@catalyst-cooperative-agent-skills`                                                   |
| OpenCode       | `opencode`       | none; use the installer                                                                                                                                                                                    |
| Pi             | `pi`             | none; use the installer                                                                                                                                                                                    |
| Cursor         | `cursor`         | none for individual accounts; use the installer                                                                                                                                                            |

For VS Code, turn on the `chat.plugins.enabled` setting, then add `catalyst-cooperative/agent-skills` as a marketplace from **Chat: Open Customizations > Browse**.
See [Agent plugins in VS Code](https://code.visualstudio.com/docs/copilot/customization/agent-plugins).

Each agent's own documentation covers installing the agent itself and its approval prompts:

- [Claude Code quickstart](https://code.claude.com/docs/en/quickstart)
- [Codex CLI](https://learn.chatgpt.com/docs/cli)
- [Gemini CLI](https://geminicli.com/docs/get-started/installation/)
- [OpenCode skills](https://opencode.ai/docs/skills/)
- [Pi quickstart](https://docs.pi.dev/latest/quickstart)
- [Agent Skills in VS Code](https://code.visualstudio.com/docs/agent-customization/agent-skills)

!!! note "Tools change quickly"

    These products rename menus and move their documentation often.
    If a step doesn't match what you see, follow the product's own page and use the `npx skills` command above, which works the same way everywhere.

## Open-weight models

Skills are a feature of the *agent program*, not of the model behind it.
To use DeepSeek, Qwen, GLM, or a similar open-weight model with these skills, pair a coding agent from the list above with a provider that serves the model:

- The model maker's own API.
    DeepSeek, Z.ai (GLM), and Alibaba (Qwen) each publish setup pages for coding agents.
- A model gateway such as [OpenRouter](https://openrouter.ai/docs/guides/coding-agents/claude-code-integration), which serves many models under one key.
- A subscription that bundles several models, such as [OpenCode Go](https://opencode.ai/docs/go/).
- [Ollama](https://docs.ollama.com/integrations/opencode), where `ollama launch opencode` connects a coding agent to local or Ollama Cloud models.

The vendors' chat websites (chat.deepseek.com, chat.qwen.ai, chat.z.ai) do not appear to accept uploaded skills.

Vendor setup guides:

- [DeepSeek agent integrations](https://api-docs.deepseek.com/quick_start/agent_integrations/claude_code)
- [Z.ai coding tools](https://docs.z.ai/devpack/overview)
- [Alibaba Qwen Code](https://www.alibabacloud.com/help/en/model-studio/qwen-code)
- [OpenCode providers](https://opencode.ai/docs/providers/)

!!! warning "Where does your data go?"

    A coding agent sends the contents of the files and tool output it works with to the model provider.
    PUDL's data is public, but your own spreadsheets and notes may not be.
    Some providers store data in other countries, and DeepSeek's privacy policy says personal data is stored in China.
    Check your provider's terms, prefer a provider that fits your organization's rules, and don't send confidential files through any hosted model you haven't reviewed.

The largest open-weight models are far too big for a laptop.
Smaller models of about 30 billion parameters run on a well-equipped desktop but are noticeably less reliable with multi-step data work than the hosted flagship models.

## Check that it works

Start a new conversation and try:

> "What FERC Form 1 tables does PUDL have about utility income statements? Use the PUDL skill."

A working install names specific PUDL tables and cites the metadata it looked at, instead of guessing.
In Claude Code, `/skills` lists installed skills.
In Gemini CLI, `/skills list` does.
In Codex, `/skills` does.

If the agent doesn't seem to know about PUDL:

- Restart the agent or open a fresh conversation, since many tools only load skills at startup.
- Confirm that `datapackage` is installed as well, because `pudl` depends on it.
- If you installed only for the current folder, start the agent from that folder or reinstall with `-g`.
- In a chat website, check that the skill is switched on in your skills list.

## Updating and removing

- **Marketplace installs:** update from the plugin screen, or run `/plugin marketplace update catalyst-cooperative-agent-skills` in Claude Code.
- **`npx skills` installs:** run `npx skills update`, and `npx skills remove pudl datapackage` to remove them.
- **Uploaded ZIP files:** upload a new ZIP, since chat products don't update uploaded skills for you.

## More help

- [Agent Skills: what they are and which tools support them](https://agentskills.io/clients)
- [Anthropic: Use skills in Claude](https://support.claude.com/en/articles/12512180-using-skills-in-claude)
- [OpenAI: Skills in ChatGPT](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)
- [Google: Create and manage skills for Gemini Apps](https://support.google.com/gemini?p=pn_skills)
- [Agent Plugins: the open plugin specification](https://agent-plugins.org) and [Vercel's guide to it](https://vercel.com/kb/guide/agent-plugins)
- [The `skills` installer](https://github.com/vercel-labs/skills)
- [Ask a question or report a problem](https://github.com/catalyst-cooperative/agent-skills/issues)
