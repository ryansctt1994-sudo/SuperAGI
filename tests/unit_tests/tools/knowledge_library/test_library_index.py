import os

import pytest

from superagi.tools.knowledge_library import library_index as li


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "lib"
    write(str(root / "opt" / "bnb" / "SKILL.md"),
          "---\nname: quantizing-models-bitsandbytes\ndescription: Quantize LLMs to 8-bit or 4-bit.\n"
          "version: 1.0.0\ntags: [Quantization, Optimization]\n---\n# Bitsandbytes\nUse load_in_4bit.\n")
    write(str(root / "eng" / "security.md"),
          "---\nname: Security Engineer\ndescription: Threat modeling and secure code review.\ncolor: red\n---\n"
          "You review code for vulnerabilities.\n")
    write(str(root / "eng" / "backend.md"),
          "---\nname: Backend Architect\ndescription: Designs scalable APIs.\ncolor: blue\n---\nBody A\n")
    write(str(root / "mem" / "backend.md"),
          "---\nname: Backend Architect\ndescription: Backend architect with memory.\ncolor: blue\n---\nBody B\n")
    write(str(root / "README.md"), "# Library readme without frontmatter\n")
    write(str(root / "broken.md"), "---\nname: Broken\ndescription: Default perspective: oops\n---\n")
    write(str(root / "notes.txt"), "---\nname: Not markdown\ndescription: ignored\n---\n")
    write(str(root / ".git" / "x.md"), "---\nname: In git\ndescription: should be skipped\n---\n")
    return str(root)


def test_parse_paths_splits_commas_and_pathsep():
    assert li.parse_paths(f"/a, /b{os.pathsep}/c") == ["/a", "/b", "/c"]
    assert li.parse_paths("") == []
    assert li.parse_paths(None) == []


def test_build_index_keeps_only_valid_frontmatter(library):
    docs = li.build_index([library])
    names = sorted(d.name for d in docs)
    # README (no frontmatter), broken YAML, .txt and .git content are all skipped
    assert names == ["Backend Architect", "Backend Architect", "Security Engineer", "quantizing-models-bitsandbytes"]
    by_name = {d.name: d for d in docs}
    assert by_name["quantizing-models-bitsandbytes"].kind == "skill"
    assert by_name["quantizing-models-bitsandbytes"].tags == ["Quantization", "Optimization"]
    assert by_name["quantizing-models-bitsandbytes"].id == "lib/opt/bnb/SKILL.md"
    assert by_name["Security Engineer"].kind == "persona"


def test_build_index_ignores_missing_directories(library, tmp_path):
    assert len(li.build_index([str(tmp_path / "nope"), library])) == 4


def test_search_ranks_name_and_tag_matches_first(library):
    docs = li.build_index([library])
    results = li.search(docs, "quantize a model to 4-bit")
    assert results[0][1].name == "quantizing-models-bitsandbytes"
    assert li.search(docs, "secure code review", kind="persona")[0][1].name == "Security Engineer"
    assert li.search(docs, "quantization", kind="persona") == []
    assert li.search(docs, "   ") == []


def test_name_match_outranks_description_only_match(tmp_path):
    root = tmp_path / "lib"
    write(str(root / "a.md"), "---\nname: Vector Search\ndescription: Fast retrieval.\n---\n")
    write(str(root / "b.md"), "---\nname: Data Helper\ndescription: Helps with vector search.\n---\n")
    # word order differs from the name so the exact-phrase bonus does not apply
    results = li.search(li.build_index([str(root)]), "search vector")
    assert [d.name for _, d in results] == ["Vector Search", "Data Helper"]


def test_search_respects_limit(library):
    docs = li.build_index([library])
    assert len(li.search(docs, "backend", limit=1)) == 1


def test_find_by_id_suffix_and_name(library):
    docs = li.build_index([library])
    assert [d.name for d in li.find(docs, "lib/eng/security.md")] == ["Security Engineer"]
    assert [d.name for d in li.find(docs, "eng/security.md")] == ["Security Engineer"]
    assert [d.name for d in li.find(docs, "security engineer")] == ["Security Engineer"]
    assert len(li.find(docs, "Backend Architect")) == 2
    assert li.find(docs, "") == []


def test_read_body_strips_frontmatter_and_truncates(library):
    doc = li.find(li.build_index([library]), "eng/security.md")[0]
    assert li.read_body(doc, 1000) == ("You review code for vulnerabilities.", False)
    body, truncated = li.read_body(doc, 10)
    assert truncated and body == "You review"


def test_index_from_config_errors(library, tmp_path):
    assert "not configured" in li.index_from_config(None)[1]
    assert "None of the" in li.index_from_config(str(tmp_path / "missing"))[1]
    empty = tmp_path / "empty"
    empty.mkdir()
    assert "No markdown documents" in li.index_from_config(str(empty))[1]
    docs, error = li.index_from_config(library)
    assert error is None and len(docs) == 4
