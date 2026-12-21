# Unitree R1 Documentation Search

[![PyPI](https://img.shields.io/pypi/v/unitree-r1-docs)](https://pypi.org/project/unitree-r1-docs/)
[![Python](https://img.shields.io/pypi/pyversions/unitree-r1-docs)](https://pypi.org/project/unitree-r1-docs/)
[![License: MIT](https://img.shields.io/pypi/l/unitree-r1-docs)](https://github.com/epereez/Unitree_R1_Documentation/blob/main/LICENSE)

**One search box for everything about the Unitree R1 humanoid**: the official support
site, the SDK examples, the GitHub READMEs, the source code and the GitHub issues where
people report problems and get fixes. Use it from a local web page, the terminal, or
**your AI assistant via MCP** (Claude, Codex, Cursor, VS Code). Chinese-only content can be translated to English, and
everything runs on your own computer.

> Unofficial community project. Not affiliated with Unitree Robotics. All indexed
> content belongs to Unitree Robotics and its authors; results always link to the original.

```
$ r1docs search how do I backup the jetson

1. Backup and Recovery  [support]
   EDU Expansion Module > Backup and Recovery > … > System Recovery
   https://support.unitree.com/home/en/R1_developer/Backup%20and%20Recovery
     After the system backup is complete, you will need to restore it, which is the
     reverse process of the procedure above. bash # nx.img.bz2 is the image name …

2. Backup and Recovery  [support]
   EDU Expansion Module > Backup and Recovery > … > System Backup
   …
```

## Why

R1 information is spread across:

- three doc spaces on support.unitree.com (R1, R1-A, R1-A-D), plus R1 pages inside shared ones
  (teleoperation, RL, dexterous hands),
- a dozen GitHub repositories (`unitree_sdk2`, `unitree_sdk2_python`, `unitree_rl_mjlab`,
  `xr_teleoperate`, `unitree_mujoco`, …),
- GitHub issues, where many of the real answers are,
- Chinese pages that are sometimes newer than the English ones.

The support site's own search only matches article titles. This tool searches the full text of
all of it.

## Install

Python 3.9 or newer, on Windows, macOS or Linux. The core has **no dependencies**.

```bash
pip install unitree-r1-docs
```

(`pipx install unitree-r1-docs` works too and keeps it isolated.) Optional extras:
`pip install "unitree-r1-docs[semantic]"` for search by meaning, `[translate]` for Chinese →
English translation. To try unreleased changes, install from GitHub:
`pip install git+https://github.com/epereez/Unitree_R1_Documentation`.

## Use

```bash
r1docs update            # download everything and build the index (a few minutes)
r1docs serve             # open http://localhost:8765 in your browser
r1docs search arm sdk dds example
r1docs search "L2+B" --source support
r1docs search wave hand not working --source issue
```

Or skip the crawl and download the prebuilt index (a few MB, seconds instead of minutes),
when the project has published one:

```bash
r1docs download
```

It includes semantic search when it was built with it; install the `[semantic]` extra
(below) to use that part.

Run `r1docs update` again any time. Only pages and files that changed are downloaded again.

In the web page, **Show full section** expands a result in place. Click a title (or
**Open document**) to read the whole document without leaving the search: it scrolls to the
section that matched, highlights your words, and lets you jump between matches with ↑ ↓.
Code files open with line numbers. **Original ↗** is always there when you need the source.

| Command | What it does |
|---|---|
| `update` | `collect` + `build` |
| `collect [--sources support,github,issues] [--all-repos]` | download or refresh raw documents |
| `build [--translate] [--semantic]` | clean, chunk, optionally translate and embed, and index |
| `search QUERY [-k N] [--source …] [--mode auto/keyword/hybrid] [--json]` | search from the terminal |
| `serve [--port 8765]` | local web UI and JSON API (`/api/search?q=`) |
| `mcp [--no-semantic]` | MCP server for AI assistants (stdio) |
| `stats` | what is indexed and where it is stored |
| `download [--tag …] [--url …]` | download the prebuilt index (from the `index-latest` release) |
| `pack [-o file]` | zip your index for publishing |

Filters for `--source`: `support`, `github-doc`, `github-code`, `issue`.

### Chinese → English translation (optional)

```bash
pip install "unitree-r1-docs[translate]"
r1docs build --translate
```

This uses [Helsinki-NLP/opus-mt-zh-en](https://huggingface.co/Helsinki-NLP/opus-mt-zh-en)
offline. It runs on CPU; it uses an NVIDIA GPU only if your PyTorch has CUDA support (on
Windows, `pip` installs a CPU-only PyTorch, so install a CUDA build from
[pytorch.org](https://pytorch.org/get-started/locally/) first if you want that). Only Chinese text is translated; code and identifiers around it are
left untouched (`// 0 为阻尼模式` becomes `// 0 is damping mode`). Translations are cached, so
rebuilding is fast. Without translation, Chinese queries still work, because Chinese text is
indexed as character pairs.

### Search by meaning (optional)

Keyword search can't connect *"restore the jetson"* with a page titled *"Docking Station
System Recovery"*, because they share no words. Semantic search embeds every section with a
small model ([BAAI/bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) via
[fastembed](https://github.com/qdrant/fastembed), ONNX, no PyTorch, runs on CPU) and merges
both rankings with reciprocal rank fusion, so exact matches like error codes and function names
still come first.

```bash
pip install "unitree-r1-docs[semantic]"
r1docs build --semantic     # downloads the model once; later builds only embed changed sections
```

Searches then use both automatically. Results found only through meaning are labeled
*matched by meaning*, and the web page has a toggle to turn it off. If you skip `--translate`,
use a multilingual model: `--embed-model sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`.

### GitHub rate limits

Without a token, GitHub allows 60 API calls per hour. That is enough for the default set of
repositories, but not for `--all-repos` or for many issue comments. A token
(no scopes needed) raises the limit to 5,000:

```bash
# macOS / Linux
export GITHUB_TOKEN=ghp_…
# Windows PowerShell
$env:GITHUB_TOKEN = "ghp_…"
```

## Use it from your AI assistant (MCP)

`r1docs mcp` runs a [Model Context Protocol](https://modelcontextprotocol.io) server, so
Claude, Codex, Cursor, VS Code and other MCP clients can search the R1 docs themselves. Ask
*"how do I back up the R1's Jetson?"* or *"write a script that makes the R1 wave using the
Python SDK"*. The assistant searches, reads the relevant pages and SDK examples, answers,
and cites the original URLs.

Build the index first (`r1docs update`), then add the server to your client.

**Claude Code**

```bash
claude mcp add r1docs -- r1docs mcp
```

**Claude Desktop**: Settings → Developer → Edit Config (`claude_desktop_config.json`), then
restart Claude Desktop:

```json
{
  "mcpServers": {
    "r1docs": { "command": "r1docs", "args": ["mcp"] }
  }
}
```

**Codex** (CLI, IDE extension and ChatGPT desktop app share one config):

```bash
codex mcp add r1docs -- r1docs mcp
```

or add this to `~/.codex/config.toml` (`%USERPROFILE%\.codex\config.toml` on Windows):

```toml
[mcp_servers.r1docs]
command = "r1docs"
args = ["mcp"]
```

Check it with `codex mcp list`, or `/mcp` inside Codex.

**Cursor** (`.cursor/mcp.json`, same shape as Claude Desktop) and **VS Code**
(`.vscode/mcp.json`):

```json
{
  "servers": {
    "r1docs": { "type": "stdio", "command": "r1docs", "args": ["mcp"] }
  }
}
```

If the client can't find `r1docs` (common on Windows, where apps don't always see the same
PATH as your terminal), use the full path from `where.exe r1docs` (Windows; plain `where`
means something else in PowerShell) or `which r1docs` (macOS/Linux). In JSON, write Windows
backslashes doubled: `"C:\\Users\\you\\…\\Scripts\\r1docs.exe"`; in Codex's TOML, use single
quotes: `command = 'C:\Users\you\…\Scripts\r1docs.exe'`. Or run it through Python:
`"command": "python", "args": ["-m", "r1docs", "mcp"]`.

The server offers three read-only tools:

| Tool | What the assistant gets |
|---|---|
| `search_r1_docs(query, sources?, limit?)` | best-matching sections with full text, source URL, and IDs |
| `read_r1_document(doc_id, section_id?)` | a whole page or source file, in parts if it's long |
| `r1_docs_info()` | what's indexed and when it was last updated |

Semantic search is used automatically if you built it (`--no-semantic` turns it off for a
faster start). The server needs no extra packages and works with clients on either MCP
generation: the current per-request protocol (2026-07-28) and the older `initialize`
handshake (2024-11-05 to 2025-11-25). It has been tested with the official MCP Python
SDK 1.x and 2.x.

## How it works

```
collect ──► raw/*.jsonl ──► normalize ──► chunks.jsonl.gz ──► BM25F index ──► CLI / web UI / MCP
 support.unitree.com JSON API      clean HTML/Markdown,       title words weigh
 GitHub trees + raw files          split by heading,          3× body words,
 GitHub issue search               translate zh → en          synonyms expand queries
```

1. **Collect.** The support site is a JavaScript app. The text of every page is served as
   Markdown from `doc-cdn.unitree.com`. The list of pages comes from
   `robot-api.unitree.com`, but that API refuses non-browser clients (HTTP 567), so `r1docs`
   ships the R1 page list in `src/r1docs/data/support_manifest.json` and uses it whenever the
   API says no ([how to refresh it](https://github.com/epereez/Unitree_R1_Documentation/blob/main/CONTRIBUTING.md)). Re-runs use ETag / If-Modified-Since,
   so unchanged pages cost a tiny 304 response. If a Unitree server refuses access, the tool
   stops and keeps its cached copy instead of retrying or working around it.
   GitHub content comes from the trees API plus `raw.githubusercontent.com`.
   Only files whose path is about the R1 (`example/r1/…`, `unitree_r1/…`) and docs that mention
   it are kept. The **R1-7A robotic arm** and the **R1 shoulder button** on controllers
   ("R1+X") are recognised and excluded.
2. **Normalize.** Inline `<style>` blocks, `!!! note` admonitions, HTML tables and images are
   turned into plain text. Pages are split at headings (shell comments inside code blocks
   aren't mistaken for headings) and every chunk keeps its breadcrumb, for example
   `EDU Expansion Module > Backup and Recovery > System Backup`. A Chinese page is indexed
   alongside the English one when it was updated later.
3. **Index.** [BM25](https://en.wikipedia.org/wiki/Okapi_BM25) is TF-IDF with saturation
   and length normalisation. "F" means words in titles and headings count 3× more. The
   tokenizer keeps robotics tokens intact: `R1`, `Dex3-1`, `192.168.123.164`, `L2+B`,
   `rt/lowcmd`, `0x200`. It also splits code identifiers (`r1_loco_client` → `r1 loco client`).
   Queries are expanded with R1 synonyms (`jetson` ≈ `orin`/`backpack`/`docking`,
   `backup` ≈ `image`/`dd`/`restore`) at reduced weight. Edit `src/r1docs/synonyms.py` to add
   more. With `--semantic`, embedding similarity is fused in as a second ranking.

Data lives in a per-user folder: `%LOCALAPPDATA%\r1docs` on Windows,
`~/Library/Application Support/r1docs` on macOS, `~/.local/share/r1docs` on Linux. Override it
with `--data-dir` or `R1DOCS_HOME`.

## Publishing a prebuilt index (maintainers)

`r1docs download` fetches
`https://github.com/<owner>/<repo>/releases/download/index-latest/r1docs-index.zip`. The
repository must be public. To publish or refresh it:

```bash
r1docs update --semantic          # add --translate if you installed that extra
r1docs pack                       # writes r1docs-index.zip in the current folder
```

Then upload `r1docs-index.zip` to a release tagged `index-latest`:

- **On github.com:** Releases → *Draft a new release* → choose tag → type `index-latest` →
  *Create new tag* → attach `r1docs-index.zip` → untick *Set as the latest release* →
  *Publish*. To refresh it later, edit that release, delete the old file and attach the new one.
- **With the GitHub CLI:** `gh release create index-latest r1docs-index.zip --latest=false`
  the first time, then `gh release upload index-latest r1docs-index.zip --clobber`.
- **Automatically:** run the *build index* workflow (`.github/workflows/build-index.yml`) from
  the Actions tab. It does all of the above on GitHub's servers, including translation, and
  can be scheduled weekly.

The tag stays the same, so code releases (v0.2.0, …) never interfere with downloads.
The archive holds text from Unitree's documentation, so make sure you're comfortable
redistributing it, ideally with Unitree's OK.

## Releasing a new version (maintainers)

Bump `__version__` in `src/r1docs/__init__.py` and `version` in `pyproject.toml`, commit, then
push a matching tag: `git tag v0.2.0 && git push origin v0.2.0`. The *publish to PyPI* workflow
(`.github/workflows/publish.yml`) runs the tests, builds and uploads it.

## Adding sources

Everything to crawl is listed in [`src/r1docs/config.py`](https://github.com/epereez/Unitree_R1_Documentation/blob/main/src/r1docs/config.py):
doc spaces (`SUPPORT_SPACES_FULL`, `SUPPORT_SPACES_FILTERED`) and repositories
(`GITHUB_REPOS`). A new kind of source is a module in `src/r1docs/collectors/` that returns
records, plus a `*_chunks` function in `normalize.py`.

## Troubleshooting

- **`r1docs` not found (Windows):** use `python -m r1docs …`, or add Python's `Scripts`
  folder to PATH.
- **SSL certificate errors (macOS python.org builds):** run *Install Certificates.command* from
  your Python folder, or `pip install certifi`.
- **"page-list API refused automated access":** expected. The bundled page list is used
  instead; nothing to do.
- **A support page is missing:** it was probably added after the bundled page list was made.
  Refresh the list ([CONTRIBUTING.md](https://github.com/epereez/Unitree_R1_Documentation/blob/main/CONTRIBUTING.md)) or open an issue.
- **"doc-cdn.unitree.com refused access":** Unitree has closed the page server to scripts too.
  Your existing index keeps working; please open an issue.

## Development

```bash
pip install -e ".[dev]"
pytest
```

Tests run offline against recorded API responses. See [CONTRIBUTING.md](https://github.com/epereez/Unitree_R1_Documentation/blob/main/CONTRIBUTING.md).

## License

MIT for the code (see [LICENSE](https://github.com/epereez/Unitree_R1_Documentation/blob/main/LICENSE)).
The MIT license covers this software only. Documentation, code and images collected from
Unitree Robotics' websites and repositories remain the property of their owners and are
subject to their own terms.
