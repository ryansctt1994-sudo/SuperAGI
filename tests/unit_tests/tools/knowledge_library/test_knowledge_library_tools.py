import os
from unittest.mock import Mock, patch

import pytest

from superagi.llms.base_llm import BaseLlm
from superagi.tools.knowledge_library import read_library_doc
from superagi.tools.knowledge_library.consult_expert import ConsultExpertTool, MAX_EXPERTS
from superagi.tools.knowledge_library.read_library_doc import ReadLibraryDocTool
from superagi.tools.knowledge_library.search_library import SearchLibraryTool


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "lib"
    write(str(root / "opt" / "SKILL.md"),
          "---\nname: quantizing-models\ndescription: Quantize LLMs to 4-bit.\ntags: [Quantization]\n---\nSkill body\n")
    write(str(root / "eng" / "security.md"),
          "---\nname: Security Engineer\ndescription: Secure code review and threat modeling.\ncolor: red\n---\n"
          "SECURITY PROFILE\n")
    write(str(root / "eng" / "backend.md"),
          "---\nname: Backend Architect\ndescription: Designs scalable backend APIs.\ncolor: blue\n---\nBACKEND PROFILE\n")
    write(str(root / "mem" / "backend.md"),
          "---\nname: Backend Architect\ndescription: Backend architect with memory.\ncolor: blue\n---\nOther\n")
    return str(root)


def configured(tool_cls, value):
    return patch.object(tool_cls, "get_tool_config", return_value=value)


def make_llm(*contents):
    llm = Mock(spec=BaseLlm)
    llm.chat_completion.side_effect = [{"content": c} if isinstance(c, str) else c for c in contents]
    return llm


# --- SearchKnowledgeLibrary ---------------------------------------------------

def test_search_returns_ranked_matches_with_ids(library):
    with configured(SearchLibraryTool, library):
        out = SearchLibraryTool()._execute(query="quantize to 4-bit")
    assert out.startswith("Library matches:\n1. quantizing-models [skill] (id: lib/opt/SKILL.md)")


def test_search_kind_filter_and_validation(library):
    with configured(SearchLibraryTool, library):
        tool = SearchLibraryTool()
        assert "Security Engineer" in tool._execute(query="code review", kind="persona")
        assert "Unknown kind" in tool._execute(query="x", kind="spell")
        assert "No library entries matched" in tool._execute(query="zzzz")


def test_search_reports_missing_config():
    with configured(SearchLibraryTool, None):
        assert "SKILLS_LIBRARY_PATH is not configured" in SearchLibraryTool()._execute(query="x")


# --- ReadKnowledgeLibraryDoc --------------------------------------------------

def test_read_returns_document(library):
    with configured(ReadLibraryDocTool, library):
        out = ReadLibraryDocTool()._execute(identifier="eng/security.md")
    assert out.startswith("# Security Engineer (persona, id: lib/eng/security.md)")
    assert "SECURITY PROFILE" in out and "color: red" not in out


def test_read_asks_to_disambiguate_duplicate_names(library):
    with configured(ReadLibraryDocTool, library):
        out = ReadLibraryDocTool()._execute(identifier="Backend Architect")
    assert "matches several entries" in out
    assert "lib/eng/backend.md" in out and "lib/mem/backend.md" in out


def test_read_unknown_suggests_closest(library):
    with configured(ReadLibraryDocTool, library):
        out = ReadLibraryDocTool()._execute(identifier="security")
    assert "No library entry" in out and "Security Engineer" in out


def test_read_truncates_long_documents(library):
    with configured(ReadLibraryDocTool, library), patch.object(read_library_doc, "MAX_DOC_CHARS", 8):
        out = ReadLibraryDocTool()._execute(identifier="eng/security.md")
    assert "SECURITY" in out and "PROFILE" not in out and "[Truncated at 8 characters" in out


# --- ConsultExperts -----------------------------------------------------------

def test_consult_single_expert_uses_profile_and_skips_synthesis(library):
    llm = make_llm("Rotate the keys.")
    with configured(ConsultExpertTool, library):
        out = ConsultExpertTool(llm=llm)._execute(task="Review our auth", experts=["eng/security.md"])
    assert llm.chat_completion.call_count == 1
    messages = llm.chat_completion.call_args[0][0]
    assert "SECURITY PROFILE" in messages[0]["content"] and messages[1] == {"role": "user", "content": "Review our auth"}
    assert "### Security Engineer" in out and "Rotate the keys." in out and "## Synthesis" not in out


def test_consult_panel_synthesizes(library):
    llm = make_llm("Use mTLS.", "Use a gateway.", "Both agree on a gateway with mTLS.")
    with configured(ConsultExpertTool, library):
        out = ConsultExpertTool(llm=llm)._execute(
            task="Secure our API", experts=["eng/security.md", "eng/backend.md"])
    assert llm.chat_completion.call_count == 3
    synthesis_messages = llm.chat_completion.call_args_list[2][0][0]
    assert "Use mTLS." in synthesis_messages[1]["content"] and "Use a gateway." in synthesis_messages[1]["content"]
    assert out.index("## Synthesis") > out.index("Use a gateway.")
    assert out.endswith("Both agree on a gateway with mTLS.")


def test_consult_resolves_all_experts_before_calling_llm(library):
    llm = make_llm("unused")
    with configured(ConsultExpertTool, library):
        tool = ConsultExpertTool(llm=llm)
        ambiguous = tool._execute(task="t", experts=["eng/security.md", "Backend Architect"])
        unknown = tool._execute(task="t", experts=["Nobody"])
        not_persona = tool._execute(task="t", experts=["opt/SKILL.md"])
    assert "ambiguous" in ambiguous and "lib/mem/backend.md" in ambiguous
    assert "no persona" in unknown and "no persona" in not_persona
    llm.chat_completion.assert_not_called()


def test_consult_limits_panel_size(library):
    llm = make_llm()
    with configured(ConsultExpertTool, library):
        out = ConsultExpertTool(llm=llm)._execute(task="t", experts=["a"] * (MAX_EXPERTS + 1))
    assert f"At most {MAX_EXPERTS} experts" in out
    llm.chat_completion.assert_not_called()


def test_consult_auto_selects_matching_personas(library):
    llm = make_llm("Threat model first.")
    with configured(ConsultExpertTool, library):
        out = ConsultExpertTool(llm=llm)._execute(task="threat modeling for our service")
    assert "### Security Engineer" in out


def test_consult_reports_llm_errors_without_crashing(library):
    error = {"error": "ERROR_OPENAI", "message": "rate limited"}
    llm = make_llm(error, "Use a gateway.")
    with configured(ConsultExpertTool, library):
        out = ConsultExpertTool(llm=llm)._execute(
            task="Secure our API", experts=["eng/security.md", "eng/backend.md"])
    # one answer survived, so no synthesis call and the failure is named
    assert llm.chat_completion.call_count == 2
    assert "Use a gateway." in out and "Consultation failed for: Security Engineer" in out
    assert "## Synthesis" not in out


def test_consult_all_failures_and_failed_synthesis(library):
    llm = make_llm({"error": "x", "message": "down"})
    with configured(ConsultExpertTool, library):
        assert "All expert consultations failed" in ConsultExpertTool(llm=llm)._execute(
            task="t", experts=["eng/security.md"])
    llm = make_llm("A", "B", {"error": "x", "message": "down"})
    with configured(ConsultExpertTool, library):
        out = ConsultExpertTool(llm=llm)._execute(task="t", experts=["eng/security.md", "eng/backend.md"])
    assert "(Synthesis step failed.)" in out


def test_consult_survives_llm_exceptions(library):
    llm = make_llm(ConnectionError("network down"), "Use a gateway.")
    with configured(ConsultExpertTool, library):
        out = ConsultExpertTool(llm=llm)._execute(
            task="Secure our API", experts=["eng/security.md", "eng/backend.md"])
    assert "Use a gateway." in out and "Consultation failed for: Security Engineer" in out


def test_consult_without_llm():
    assert "needs an LLM" in ConsultExpertTool()._execute(task="t")
