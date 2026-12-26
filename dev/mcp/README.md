# Prototype PUDL MCP server

A small [MCP](https://modelcontextprotocol.io) server that lets an agent find, understand and query PUDL's data without a terminal, as in a chat app.
It is an experiment, and is not distributed with the skills.

It has five read-only tools:

| Tool             | What it does                                                                              |
| ---------------- | ----------------------------------------------------------------------------------------- |
| `search_pudl`    | Finds tables about a topic, with the columns that match                                   |
| `describe_table` | Explains a table: its rows, dates, warnings, links to other tables, and columns           |
| `column_values`  | Lists a column's values with how many rows have each                                      |
| `read_guide`     | Gives a short guide on a topic, such as joining tables, from the `pudl` skill             |
| `query`          | Runs one DuckDB `SELECT`, and repeats the warnings for the tables it used with the result |

## Running it

```sh
pixi run -e mcp pudl-mcp                          # PUDL's nightly build, from S3
pixi run -e mcp pudl-mcp --data <directory>       # a local copy of the Parquet files
pixi run -e mcp pudl-mcp --http                   # serve http://127.0.0.1:8765/mcp
```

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
- `proposed_metadata.json` holds wording we are trying out before proposing it for PUDL's metadata. The server applies it to every table of a type, or with total rows. Move it to PUDL if it helps, then delete it here.
- `read_guide` reads sections of the `pudl` skill's reference files. `guides.py` only lists which ones.
- The tools' own descriptions, in `server.py`, say how to use the tools and what an answer should include.

## Safety

DuckDB can read only the tables' own directory or S3 prefix, and its settings are locked.
Each call runs one `SELECT`, with limits on time, memory and the size of the result.

That is enough for a local prototype but not for a public server, which would also need rate limits, process isolation and read-only storage.
