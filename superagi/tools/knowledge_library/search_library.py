from typing import Optional, Type

from pydantic import BaseModel, Field

from superagi.tools.base_tool import BaseTool
from superagi.tools.knowledge_library import library_index


class SearchLibrarySchema(BaseModel):
    query: str = Field(
        ..., description="What you need help with, e.g. 'quantize a model to 4-bit' or 'security code review'.")
    kind: Optional[str] = Field(
        None, description="Optional filter: 'skill' for technical playbooks, 'persona' for expert roles.")
    limit: int = Field(5, description="Maximum number of results (1-20).")


class SearchLibraryTool(BaseTool):
    """Search the configured skill/persona library by name, tags and description."""
    name: str = "SearchKnowledgeLibrary"
    description: str = (
        "Search a library of expert skill playbooks and agent personas. Returns matching entries "
        "with their id. Use ReadKnowledgeLibraryDoc with an id to read the full document."
    )
    args_schema: Type[SearchLibrarySchema] = SearchLibrarySchema

    class Config:
        arbitrary_types_allowed = True

    def _execute(self, query: str, kind: Optional[str] = None, limit: int = 5) -> str:
        docs, error = library_index.index_from_config(self.get_tool_config(library_index.CONFIG_KEY))
        if error:
            return error
        kind = kind.strip().lower() if kind else None
        if kind not in (None, "skill", "persona", "doc"):
            return f"Unknown kind {kind!r}; use 'skill', 'persona' or leave it empty."
        limit = min(max(int(limit), 1), 20)
        results = library_index.search(docs, query, limit=limit, kind=kind)
        if not results:
            return f"No library entries matched {query!r}."
        lines = [f"{i}. {library_index.describe(doc)}" for i, (_, doc) in enumerate(results, 1)]
        return "Library matches:\n" + "\n".join(lines)
