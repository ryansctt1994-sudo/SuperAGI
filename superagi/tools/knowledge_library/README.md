# Knowledge Library Toolkit

Gives agents a searchable library of expert **skill playbooks** and **agent personas**, plus a
way to consult those personas as an expert panel.

## Tools

| Tool | What it does |
|---|---|
| `SearchKnowledgeLibrary` | Rank library entries against a query (name, tags, description). Optional `kind` filter: `skill` or `persona`. |
| `ReadKnowledgeLibraryDoc` | Return the full markdown of one entry by id (or exact name). Long entries are truncated at 12,000 characters. |
| `ConsultExperts` | Put a task to up to 3 personas through the agent's LLM, then synthesize their answers into agreements, disagreements and a recommendation. With no experts named, the best-matching personas are chosen. Uses at most 4 LLM calls. |

## Configuration

| Key | Required | Value |
|---|---|---|
| `SKILLS_LIBRARY_PATH` | yes | One or more directories, comma-separated. |

Any `.md` file under those directories whose YAML frontmatter has a string `name` and
`description` is indexed. `SKILL.md` files are treated as skills, files whose frontmatter
has `color`/`emoji`/`vibe` as personas. Other markdown is ignored. Nothing is copied into
SuperAGI: the library is read from disk on each call, so it stays in sync with its source.

Compatible libraries (both MIT licensed):

- [AI-Research-SKILLs](https://github.com/Orchestra-Research/AI-research-SKILLs): AI research
  engineering playbooks (`SKILL.md`).
- [agency-agents](https://github.com/msitarzewski/agency-agents): expert agent personas.

Example: `SKILLS_LIBRARY_PATH=/opt/libs/AI-Research-SKILLs,/opt/libs/agency-agents`
