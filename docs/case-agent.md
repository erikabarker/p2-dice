# One submitted question through a subscription client

The native panel invokes this command once after the operator submits a question:

```sh
printf '%s' 'What does this saved fault history establish?' | uv run --locked python -m p2_dice.case_agent /absolute/private/workbench-case.json codex overview
```

Arguments are case settings, `codex` or `claude`, and a documented module code or
`overview`. Question text comes from stdin (maximum 4096 characters); answer text
goes to stdout. Sanitized errors go to stderr, with exit 2; interruption exits 130.
There is no background agent, automatic send/retry, login flow or direct model API.
Tests use local dummy executables and never send a question to either service.

By default the bridge reads the adjacent `dashboard-data.json` canonical cache. Reopen
the local case first to refresh it. It sends selected public module facts and
compact aggregates. ECM/overview context includes up to three saved snapshots,
allowlisted P-codes, MIL and readiness in order. Responder labels are anonymous
and stable within that context; they do not identify ECM or TCM. Trips retain
missing MPG and gaps. Other modules receive only their reference and matching
imported-read count. Case names, paths, VIN, raw packets, serial/part numbers,
filenames and arbitrary cached strings are excluded. Questions are intentional
user text; obvious VIN/path/email/key/packet patterns are rejected. There is no
personal-name classifier. The panel should disclose the outgoing question and
compact case context before submission.

[Codex configuration](https://developers.openai.com/codex/config-reference/) supports
ChatGPT-only login, read-only sandboxing and disabled execution/integrations. The
bridge ignores user/project instructions, tools/MCP/apps/plugins, hooks and memory
for that invocation, uses an empty temporary directory and ephemeral history,
and verifies `codex login status` says ChatGPT, not API-key auth. The CLI does not
expose the exact plan or remaining allowance there.

[Claude CLI flags](https://code.claude.com/docs/en/cli-reference) provide safe mode,
restricted configuration, empty built-in tools, denied MCP tools and no saved
session. `--bare` is not used because it selects API-key/helper authentication.
The bridge requires first-party claude.ai auth, a reported subscription plan and
no API-key source. Unknown, unsigned-in, API-key and third-party auth are refused.
Current allowance, overage policy and answer availability remain account matters.

API/provider credentials and endpoint overrides are not forwarded. The CLI keeps
its own native auth storage; credential files are never copied. A pre-existing
Claude native OAuth environment is forwarded only to Claude. Finder fallback
paths include executable Homebrew locations and `~/.local/bin/claude`; shell
functions and aliases are never executed. Installed CLI flags must be supported;
unsupported configurations fail without silently changing route or auth method.


A component panel sends `COMPONENT:4/16` in the same third position. Only a short
factory designation present exactly once in the cached wiring index is accepted.
Its context contains the designation, fixed public reference metadata and safe
normalized descriptor terms when the index names the known factory PDF digest.
Raw descriptions and private findings are not forwarded. `component_cases` saved
findings contribute only their count. A controller-label match may add public
module documentation; it does not establish installed identity or command support.
Shared drawing pages do not establish direct wire connections. The answer can
outline what to inspect or measure and what evidence supports repair or replacement.
Stored-code history retains declared counts and explicit incomplete/mismatch
markers; final successful replies supersede interim pending for the same responder.

Claude inherits the existing USER identity because its native subscription lookup
requires it on macOS. Its value is never included in case context or printed.


## Optional owner repair brief

Set `"agent_brief": "Repair decision brief.md"` in private case settings to include
that owner-approved UTF-8 Markdown text on each explicitly submitted question.
The path must be relative and stay inside the case directory, including symlink
resolution. It is not included in the outgoing context. No brief is read or sent
when the key is absent/null; other settings fields are not forwarded.

The brief can explain repair priorities, evidence labels, actual observations and
DIY versus shop scope. It receives the same obvious VIN/email/absolute-path/key/
packet checks as questions, without a personal-name classifier. Use human evidence
labels rather than private absolute paths; linked files are not read. Keep the
brief outside the public repository. The optional brief is an explicit exception
to the default aggregate-only context, not an import of arbitrary case strings.

At most 4 KiB of UTF-8 text is shared as `owner_repair_brief.text`, with a
`truncated` boolean. If clipped, the returned answer begins with a fixed notice
that the remaining text was not shared. The existing 16 KiB total prompt limit
still applies. The native Agent panel discloses this optional sharing; account,
subscription, tool restrictions and one-question behavior remain unchanged.
