# Prototype PUDL MCP server

A small [MCP](https://modelcontextprotocol.io) server that lets an agent find, understand and query PUDL's data without a terminal, as in a chat app.
It is an experiment, and is not distributed with the skills.

It has nine read-only tools:

| Tool               | What it does                                                                                                                               |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `search_pudl`      | Finds tables about a topic, with the columns that match                                                                                    |
| `describe_table`   | Explains a table: its rows, dates, warnings, links to other tables, and columns                                                            |
| `column_values`    | Lists a column's values with how many rows have each                                                                                       |
| `read_guide`       | Gives a short guide on a topic, such as joining tables, from the `pudl` skill                                                              |
| `query`            | Runs one DuckDB `SELECT`, and repeats the warnings for the tables it used with the result                                                  |
| `find_entity`      | Finds the IDs of a utility, plant, balancing authority, state, county, company or other entity by its name or an ID, and what a code means |
| `lookup_ferc`      | Finds FERC accounts and schedules by number or topic, with the tables or raw files that hold their data                                    |
| `read_source_docs` | Reads PUDL's documentation on a data source or a method, a section at a time                                                               |
| `get_data_access`  | Says how to download, read, license and cite a table                                                                                       |

## Running it

```sh
pixi run -e mcp pudl-mcp                          # PUDL's nightly build, from S3
pixi run -e mcp pudl-mcp --data <directory>       # a local copy of the Parquet files
pixi run -e mcp pudl-mcp --release v2026.12.0     # one release's data, links and documentation
pixi run -e mcp pudl-mcp --http                   # serve http://127.0.0.1:8765/mcp
```

With `--today 2026-12-15`, SQL's current date is that day, which the evals use to keep "this year" from changing.

Without `--http`, the server talks over standard input and output, so a client starts it.
To add it to an app that keeps its servers in a JSON file, use the full path to this repository:

```json
{
  "mcpServers": {
    "pudl": {
      "command": "<repository>/.pixi/envs/mcp/bin/python",
      "args": ["<repository>/dev/mcp/pudl_mcp/server.py"]
    }
  }
}
```

To try the tools by hand, use MCP Inspector, which opens in a browser:

```sh
npx @modelcontextprotocol/inspector .pixi/envs/mcp/bin/python dev/mcp/pudl_mcp/server.py
```

## Testing it

```sh
pixi run -e evals test-mcp
pixi run -e evals eval -T skill=pudl -T arm=mcp -T short_list=true
```

The second command runs the PUDL eval cases with only these tools: no shell, skill or sandbox.
It leaves out the cases about a file the user has.

## Where the guidance comes from

The server should hold code, not knowledge about PUDL, so that there is one copy of each fact to maintain:

- What a table, column or warning means comes from PUDL's metadata, in the descriptor.
- `proposed_metadata.json` holds wording we are trying out before proposing it for PUDL's metadata. The server applies it to every table of a type, every table that a warning fits, such as those with total rows, or every column of a name. Move it to PUDL if it helps, then delete it here.
- `proposed-docs.md` lists changes to propose for PUDL's documentation, and for metadata that the server can't try out.
- `read_guide` reads sections of the `pudl` skill's reference files. `guides.py` only lists which ones.
- `find_entity` looks names up in PUDL's own tables. `entities.py` lists which tables and columns hold each kind of entity.
- `lookup_ferc` reads the account and schedule indexes that PUDL publishes, and gets an account's definition from the eCFR.
- `read_source_docs` reads PUDL's documentation site. `get_data_access` takes its instructions and citation from the skill, and the license from the descriptor.
- The tools' own descriptions, in `server.py`, say how to use the tools and what an answer should include.

## Safety

DuckDB can read only the tables' own directory or S3 prefix, and its settings are locked.
Each query is one `SELECT`, with limits on time, memory and the size of the result.
`lookup_ferc` and `read_source_docs` fetch pages over HTTPS, but only from PUDL's documentation, PUDL's public files and the eCFR.

That is enough for a local prototype but not for a public server, which would also need rate limits, process isolation and read-only storage.
