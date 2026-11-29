from typing import Type

from pydantic import BaseModel, Field

from superagi.tools.base_tool import BaseTool
from superagi.tools.knowledge_library import library_index

MAX_DOC_CHARS = 12000


class ReadLibraryDocSchema(BaseModel):
    identifier: str = Field(..., description="The id from SearchKnowledgeLibrary results, or an exact entry name.")


class ReadLibraryDocTool(BaseTool):
    """Return the full markdown of one library entry."""
    name: str = "ReadKnowledgeLibraryDoc"
    description: str = (
        "Read the full guidance of one skill playbook or agent persona from the knowledge library. "
        "Input is an id (preferred) or exact name from SearchKnowledgeLibrary."
    )
    args_schema: Type[ReadLibraryDocSchema] = ReadLibraryDocSchema

    class Config:
        arbitrary_types_allowed = True

    def _execute(self, identifier: str) -> str:
        docs, error = library_index.index_from_config(self.get_tool_config(library_index.CONFIG_KEY))
        if error:
            return error
        matches = library_index.find(docs, identifier)
        if not matches:
            close = library_index.search(docs, identifier, limit=3)
            hint = "".join(f"\n- {library_index.describe(d)}" for _, d in close)
            return f"No library entry with id or name {identifier!r}." + (f" Closest matches:{hint}" if hint else "")
        if len(matches) > 1:
            options = "".join(f"\n- {d.id}" for d in matches)
            return f"{identifier!r} matches several entries; call again with one of these ids:{options}"
        doc = matches[0]
        body, truncated = library_index.read_body(doc, MAX_DOC_CHARS)
        note = f"\n\n[Truncated at {MAX_DOC_CHARS} characters; full file: {doc.id}]" if truncated else ""
        return f"# {doc.name} ({doc.kind}, id: {doc.id})\n{doc.description}\n\n{body}{note}"
