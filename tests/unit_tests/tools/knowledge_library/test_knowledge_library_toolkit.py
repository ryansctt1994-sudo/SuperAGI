from superagi.helper.tool_helper import get_classes_in_file
from superagi.tools.base_tool import BaseTool, BaseToolkit
from superagi.tools.knowledge_library.knowledge_library_toolkit import KnowledgeLibraryToolkit
from superagi.types.key_type import ToolConfigKeyType

TOOLKIT_FILE = "superagi/tools/knowledge_library/knowledge_library_toolkit.py"


def test_toolkit_exposes_tools_and_config_key():
    toolkit = KnowledgeLibraryToolkit()
    assert [t.name for t in toolkit.get_tools()] == [
        "SearchKnowledgeLibrary", "ReadKnowledgeLibraryDoc", "ConsultExperts"]
    (key,) = toolkit.get_env_keys()
    assert key.key == "SKILLS_LIBRARY_PATH"
    assert key.key_type == ToolConfigKeyType.STRING and key.is_required and not key.is_secret


def test_toolkit_is_found_by_registration_discovery():
    # get_classes_in_file swallows instantiation errors, so a broken toolkit would silently
    # disappear from registration. Assert discovery really finds it and its tools.
    toolkits = get_classes_in_file(file_path=TOOLKIT_FILE, clazz=BaseToolkit)
    assert [t["toolkit_name"] for t in toolkits] == ["Knowledge Library Toolkit"]
    assert len(toolkits[0]["toolkit_tools"]) == 3
    tools = get_classes_in_file(file_path=TOOLKIT_FILE, clazz=BaseTool)
    assert sorted(t["tool_name"] for t in tools) == [
        "ConsultExperts", "ReadKnowledgeLibraryDoc", "SearchKnowledgeLibrary"]
