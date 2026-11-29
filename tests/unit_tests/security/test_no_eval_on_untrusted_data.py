"""Regression tests: SuperAGI must never eval() data it did not write itself.

The parsed values come from LLM replies (task lists), Redis (completed tasks), the database (agent and execution
configuration, set through the API) and marketplace templates. eval() on any of these runs arbitrary Python on the
server, so a prompt-injected web page, a crafted template or an API caller could execute code. ast.literal_eval
accepts the same literals (lists, dicts, strings, numbers, booleans, None) and nothing else.
"""
import ast
import os
import pathlib
from unittest.mock import MagicMock, patch

import pytest

from superagi.agent.output_handler import ReplaceTaskOutputHandler, TaskOutputHandler
from superagi.agent.queue_step_handler import QueueStepHandler
from superagi.agent.task_queue import TaskQueue
from superagi.models.agent import Agent
from superagi.models.agent_execution_config import AgentExecutionConfiguration
from superagi.models.agent_template import AgentTemplate

SUPERAGI = pathlib.Path(__file__).resolve().parents[3] / "superagi"
MARKER = "SUPERAGI_EVAL_INJECTION_MARKER"
# Would set an environment variable if evaluated; a literal parser must refuse it before anything runs.
PAYLOAD = f"['task', __import__('os').environ.__setitem__('{MARKER}', '1')]"


@pytest.fixture(autouse=True)
def clean_marker():
    os.environ.pop(MARKER, None)
    yield
    assert MARKER not in os.environ, "the injected expression was executed"
    os.environ.pop(MARKER, None)


def test_no_builtin_eval_or_exec_call_anywhere_in_superagi():
    offenders = []
    for path in SUPERAGI.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec"):
                offenders.append(f"{path.relative_to(SUPERAGI.parent)}:{node.lineno}")
    assert offenders == [], offenders


@pytest.mark.parametrize("handler_cls", [TaskOutputHandler, ReplaceTaskOutputHandler])
def test_task_output_handlers_refuse_code_in_an_llm_reply(handler_cls):
    with patch("superagi.agent.output_handler.TaskQueue"), patch("superagi.agent.output_handler.AgentExecution"):
        handler = handler_cls(1, {"agent_id": 1})
        with pytest.raises((ValueError, SyntaxError)):
            handler.handle(MagicMock(), PAYLOAD)


@pytest.mark.parametrize("handler_cls", [TaskOutputHandler, ReplaceTaskOutputHandler])
@pytest.mark.parametrize("reply", ['["first task", "second task"]', "['first task', 'second task']"])
def test_task_output_handlers_still_accept_json_and_python_style_lists(handler_cls, reply):
    with patch("superagi.agent.output_handler.TaskQueue") as tq, \
            patch("superagi.agent.output_handler.AgentExecution"):
        tq.return_value.get_tasks.return_value = []
        handler_cls(1, {"agent_id": 1}).handle(MagicMock(), reply)
        added = [c.args[0] for c in tq.return_value.add_task.call_args_list]
        assert sorted(added) == ["first task", "second task"]


def test_queue_step_handler_refuses_code_in_an_llm_reply():
    handler = QueueStepHandler(MagicMock(), MagicMock(), 1, 1)
    with pytest.raises((ValueError, SyntaxError)):
        handler._process_reply(MagicMock(), PAYLOAD)


def test_queue_step_handler_still_accepts_a_task_list():
    queue = MagicMock()
    QueueStepHandler(MagicMock(), MagicMock(), 1, 1)._process_reply(queue, 'Here: [["a", "b"], ["c", "d"]]')
    assert [c.args[0] for c in queue.add_task.call_args_list] == ["a", "b", "c", "d"]


def test_task_queue_refuses_code_stored_in_redis():
    with patch("superagi.agent.task_queue.redis") as r:
        db = r.Redis.from_url.return_value
        db.lrange.return_value = [PAYLOAD]
        db.lindex.return_value = PAYLOAD
        q = TaskQueue("x")
        with pytest.raises((ValueError, SyntaxError)):
            q.get_completed_tasks()
        with pytest.raises((ValueError, SyntaxError)):
            q.get_last_task_details()


def test_task_queue_still_reads_what_it_writes():
    with patch("superagi.agent.task_queue.redis") as r:
        db = r.Redis.from_url.return_value
        stored = str({"task": "t'1\"", "response": "done"})  # complete_task stores str(dict)
        db.lrange.return_value = [stored]
        db.lindex.return_value = stored
        q = TaskQueue("x")
        assert q.get_completed_tasks() == [{"task": "t'1\"", "response": "done"}]
        assert q.get_last_task_details() == {"task": "t'1\"", "response": "done"}


@pytest.mark.parametrize("model,key", [
    (Agent, "goal"), (Agent, "constraints"), (Agent, "instruction"), (Agent, "is_deleted"),
    (AgentTemplate, "goal"), (AgentTemplate, "constraints"), (AgentTemplate, "instruction"), (AgentTemplate, "tools"),
    (AgentExecutionConfiguration, "goal"), (AgentExecutionConfiguration, "instruction"),
    (AgentExecutionConfiguration, "tools"),
])
def test_configuration_values_from_the_database_are_never_executed(model, key):
    with pytest.raises((ValueError, SyntaxError)):
        model.eval_agent_config(key, PAYLOAD)


def test_configuration_values_still_parse():
    assert Agent.eval_agent_config("goal", "['g1', 'g2']") == ["g1", "g2"]
    assert Agent.eval_agent_config("is_deleted", "False") is False
    assert AgentTemplate.eval_agent_config("tools", "['a', 'b']") == ["a", "b"]
    assert AgentExecutionConfiguration.eval_agent_config("goal", '["g"]') == ["g"]
