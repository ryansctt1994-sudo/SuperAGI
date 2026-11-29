from typing import List, Optional, Type

from pydantic import BaseModel, Field

from superagi.lib.logger import logger
from superagi.llms.base_llm import BaseLlm
from superagi.tools.base_tool import BaseTool
from superagi.tools.knowledge_library import library_index

MAX_EXPERTS = 3
PERSONA_CHARS = 6000

EXPERT_FRAME = (
    "Answer the user's task in character as the expert described below. Stay within that "
    "expert's domain, be concrete, and say plainly when something is outside it.\n\n"
    "--- Expert profile ---\n{profile}"
)

SYNTHESIS_PROMPT = (
    "You moderate a panel of experts who each answered the same task independently. Write a "
    "synthesis that (1) states where they agree, (2) names any real disagreement or trade-off and "
    "which expert raised it, and (3) ends with one recommended course of action. Be concise and do "
    "not add claims that none of the experts made."
)


class ConsultExpertSchema(BaseModel):
    task: str = Field(..., description="The question or task to put to the experts.")
    experts: List[str] = Field(
        default=[],
        description=f"Up to {MAX_EXPERTS} persona ids or names from SearchKnowledgeLibrary. "
                    "Leave empty to pick the best-matching personas automatically.",
    )


class ConsultExpertTool(BaseTool):
    """Answer a task from one or more library personas, then synthesize their views."""
    llm: Optional[BaseLlm] = None
    name: str = "ConsultExperts"
    description: str = (
        "Get answers to a task from expert personas in the knowledge library (for example a Security "
        f"Engineer and a Backend Architect). With more than one expert (max {MAX_EXPERTS}) the answers "
        "are combined into a synthesis of agreements, disagreements and a recommendation."
    )
    args_schema: Type[ConsultExpertSchema] = ConsultExpertSchema

    class Config:
        arbitrary_types_allowed = True

    def _execute(self, task: str, experts: Optional[List[str]] = None) -> str:
        if self.llm is None:
            return "ConsultExperts needs an LLM, but none is configured for this agent."
        docs, error = library_index.index_from_config(self.get_tool_config(library_index.CONFIG_KEY))
        if error:
            return error

        experts = [e for e in (experts or []) if str(e).strip()]
        if len(experts) > MAX_EXPERTS:
            return f"At most {MAX_EXPERTS} experts can be consulted at once; got {len(experts)}."
        if experts:
            panel, problems = [], []
            for ident in experts:
                found = [d for d in library_index.find(docs, ident) if d.kind == "persona"]
                if len(found) == 1:
                    panel.append(found[0])
                elif not found:
                    problems.append(f"{ident!r}: no persona with that id or name")
                else:
                    problems.append(f"{ident!r}: ambiguous, use one of " + ", ".join(d.id for d in found))
            if problems:  # resolve everything before spending any LLM calls
                return "Could not resolve experts:\n- " + "\n- ".join(problems)
        else:
            panel = [doc for _, doc in library_index.search(docs, task, limit=MAX_EXPERTS, kind="persona")]
            if not panel:
                return "No persona in the library matches this task; name experts explicitly."

        answers, failures = [], []
        for doc in panel:
            profile, _ = library_index.read_body(doc, PERSONA_CHARS)
            messages = [
                {"role": "system", "content": EXPERT_FRAME.format(profile=f"{doc.name}: {doc.description}\n\n{profile}")},
                {"role": "user", "content": task},
            ]
            content = self._complete(messages)
            if content is None:
                failures.append(doc.name)
            else:
                answers.append((doc, content))

        if not answers:
            return "All expert consultations failed: " + ", ".join(failures)

        sections = [f"### {doc.name} (id: {doc.id})\n{content}" for doc, content in answers]
        output = "## Expert perspectives\n\n" + "\n\n".join(sections)
        if failures:
            output += "\n\n(Consultation failed for: " + ", ".join(failures) + ")"
        if len(answers) > 1:
            synthesis = self._complete([
                {"role": "system", "content": SYNTHESIS_PROMPT},
                {"role": "user", "content": f"Task:\n{task}\n\n" + "\n\n".join(sections)},
            ])
            output += "\n\n## Synthesis\n\n" + (synthesis if synthesis is not None else "(Synthesis step failed.)")
        return output

    def _complete(self, messages) -> Optional[str]:
        """Return the completion text, or None if the LLM reported an error."""
        try:
            result = self.llm.chat_completion(messages, max_tokens=self.max_token_limit)
        except Exception as e:
            logger.error(f"ConsultExperts LLM call failed: {e}")
            return None
        if not isinstance(result, dict) or "error" in result or not result.get("content"):
            logger.error(f"ConsultExperts LLM returned no content: {result}")
            return None
        return result["content"]
