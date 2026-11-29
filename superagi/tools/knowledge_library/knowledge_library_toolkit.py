from abc import ABC
from typing import List

from superagi.tools.base_tool import BaseTool, BaseToolkit, ToolConfiguration
from superagi.tools.knowledge_library.consult_expert import ConsultExpertTool
from superagi.tools.knowledge_library.library_index import CONFIG_KEY
from superagi.tools.knowledge_library.read_library_doc import ReadLibraryDocTool
from superagi.tools.knowledge_library.search_library import SearchLibraryTool
from superagi.types.key_type import ToolConfigKeyType


class KnowledgeLibraryToolkit(BaseToolkit, ABC):
    name: str = "Knowledge Library Toolkit"
    description: str = (
        "Search and read a library of expert skill playbooks and agent personas, and consult "
        "personas as an expert panel"
    )

    def get_tools(self) -> List[BaseTool]:
        return [SearchLibraryTool(), ReadLibraryDocTool(), ConsultExpertTool()]

    def get_env_keys(self) -> List[ToolConfiguration]:
        return [
            ToolConfiguration(key=CONFIG_KEY, key_type=ToolConfigKeyType.STRING, is_required=True, is_secret=False),
        ]
