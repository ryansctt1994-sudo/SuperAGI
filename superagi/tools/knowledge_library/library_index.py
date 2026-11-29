"""Index and search a library of markdown documents that carry YAML frontmatter.

Built for skill and agent-persona collections such as AI-Research-SKILLs
(``SKILL.md`` files) and agency-agents (persona files): any ``.md`` file whose
frontmatter is a mapping with a string ``name`` and ``description`` is indexed.
Files without such frontmatter (READMEs, reference docs) are skipped.

This module has no SuperAGI dependencies so it can be tested in isolation.
"""
import os
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import yaml

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
_FRONTMATTER = re.compile(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", re.DOTALL)
_WORD = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how", "in",
    "is", "it", "of", "on", "or", "that", "the", "this", "to", "use", "using",
    "what", "when", "with", "you", "your",
}
_SUFFIXES = ("ization", "ation", "ions", "ion", "ing", "ers", "er", "es", "ed", "s")


@dataclass
class LibraryDoc:
    id: str            # "<library dir name>/<path relative to it>"
    name: str
    description: str
    kind: str          # "skill", "persona" or "doc"
    path: str
    tags: List[str] = field(default_factory=list)


def parse_paths(value) -> List[str]:
    """Split a configured path value on commas and os.pathsep."""
    if not value:
        return []
    parts = re.split("[,%s]" % re.escape(os.pathsep), str(value))
    return [os.path.expanduser(p.strip()) for p in parts if p.strip()]


def split_frontmatter(text: str) -> Tuple[Optional[dict], str]:
    """Return (frontmatter mapping or None, body)."""
    match = _FRONTMATTER.match(text)
    if not match:
        return None, text
    try:
        data = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return None, text
    if not isinstance(data, dict):
        return None, text
    return data, text[match.end():]


def _kind(path: str, meta: dict) -> str:
    if os.path.basename(path) == "SKILL.md":
        return "skill"
    if any(key in meta for key in ("color", "emoji", "vibe")):
        return "persona"
    return "doc"


def _tags(meta: dict) -> List[str]:
    tags = meta.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",")]
    return [str(t) for t in tags if str(t).strip()] if isinstance(tags, list) else []


def build_index(roots: List[str]) -> List[LibraryDoc]:
    """Walk each root directory and index every markdown file with valid frontmatter."""
    docs: List[LibraryDoc] = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        label = os.path.basename(os.path.normpath(root))
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            for filename in sorted(filenames):
                if not filename.endswith(".md"):
                    continue
                path = os.path.join(dirpath, filename)
                try:
                    with open(path, encoding="utf-8") as f:
                        meta, _ = split_frontmatter(f.read())
                except (OSError, UnicodeDecodeError):
                    continue
                if not meta:
                    continue
                name, description = meta.get("name"), meta.get("description")
                if not isinstance(name, str) or not isinstance(description, str):
                    continue
                if not name.strip() or not description.strip():
                    continue
                rel = os.path.relpath(path, root).replace(os.sep, "/")
                docs.append(LibraryDoc(
                    id=f"{label}/{rel}", name=name.strip(), description=" ".join(description.split()),
                    kind=_kind(path, meta), path=path, tags=_tags(meta),
                ))
    return docs


def _stem(word: str) -> str:
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    if word.endswith("e") and len(word) > 4:
        word = word[:-1]
    return word


def _terms(text: str) -> set:
    return {_stem(w) for w in _WORD.findall(text.lower()) if len(w) > 1 and w not in _STOPWORDS}


def search(docs: List[LibraryDoc], query: str, limit: int = 5, kind: Optional[str] = None) -> List[Tuple[int, LibraryDoc]]:
    """Rank docs against a query. Name matches weigh 3, tags 2, description 1."""
    query_terms = _terms(query)
    phrase = query.strip().lower()
    if not query_terms and not phrase:
        return []
    scored = []
    for doc in docs:
        if kind and doc.kind != kind:
            continue
        name_terms = _terms(doc.name) | _terms(os.path.basename(os.path.dirname(doc.path)))
        tag_terms = _terms(" ".join(doc.tags))
        desc_terms = _terms(doc.description)
        score = sum(3 * (t in name_terms) + 2 * (t in tag_terms) + (t in desc_terms) for t in query_terms)
        if phrase and phrase in doc.name.lower():
            score += 5
        if score > 0:
            scored.append((score, doc))
    scored.sort(key=lambda item: (-item[0], item[1].name.lower(), item[1].id))
    return scored[: max(1, int(limit))]


def find(docs: List[LibraryDoc], identifier: str) -> List[LibraryDoc]:
    """Look a doc up by id, id suffix (e.g. "specialized/zk-steward.md") or name. Case-insensitive."""
    key = identifier.strip().lower()
    if not key:
        return []
    by_id = [d for d in docs if d.id.lower() == key]
    if by_id:
        return by_id
    by_suffix = [d for d in docs if d.id.lower().endswith("/" + key.lstrip("/"))]
    if by_suffix:
        return by_suffix
    return [d for d in docs if d.name.lower() == key]


def read_body(doc: LibraryDoc, max_chars: int) -> Tuple[str, bool]:
    """Return (markdown body without frontmatter, truncated?)."""
    with open(doc.path, encoding="utf-8") as f:
        _, body = split_frontmatter(f.read())
    body = body.strip()
    if len(body) > max_chars:
        return body[:max_chars].rstrip(), True
    return body, False


def describe(doc: LibraryDoc) -> str:
    tags = f" | tags: {', '.join(doc.tags)}" if doc.tags else ""
    return f"{doc.name} [{doc.kind}] (id: {doc.id}) - {doc.description}{tags}"


CONFIG_KEY = "SKILLS_LIBRARY_PATH"


def index_from_config(value) -> Tuple[List[LibraryDoc], Optional[str]]:
    """Build the index from the configured path value. Returns (docs, error message or None)."""
    roots = parse_paths(value)
    if not roots:
        return [], (f"{CONFIG_KEY} is not configured. Set it to one or more library directories "
                    f"(comma-separated), e.g. a checkout of AI-Research-SKILLs or agency-agents.")
    missing = [r for r in roots if not os.path.isdir(r)]
    if len(missing) == len(roots):
        return [], f"None of the {CONFIG_KEY} directories exist: {', '.join(missing)}"
    docs = build_index(roots)
    if not docs:
        return [], (f"No markdown documents with `name` and `description` frontmatter were found "
                    f"under: {', '.join(r for r in roots if r not in missing)}")
    return docs, None
