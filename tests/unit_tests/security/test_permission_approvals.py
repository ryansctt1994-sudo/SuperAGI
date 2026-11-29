"""Regression tests for the tool-approval flow (agent_execution_permissions).

Before this change:
- any caller could read, create, edit or approve any organisation's permission request (no ownership check);
- PATCH /update/{id} could rewrite assistant_reply, the action that runs once approved, after the user had seen it;
- a request could be decided more than once, and each decision enqueued the execution again;
- two workers resuming the same execution could both run the approved tool.
"""
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from main import app
from superagi.agent.agent_iteration_step_handler import AgentIterationStepHandler
from superagi.agent.output_handler import ToolOutputHandler
from superagi.helper.auth import get_user_organisation
from superagi.models.agent import Agent
from superagi.models.agent_execution import AgentExecution
from superagi.models.agent_execution_permission import AgentExecutionPermission
from superagi.models.organisation import Organisation
from superagi.models.workflows.iteration_workflow_step import IterationWorkflowStep

MODULE = "superagi.controllers.agent_execution_permission"
client = TestClient(app)


@pytest.fixture
def caller_org():
    org = Organisation(id=1, name="caller")
    app.dependency_overrides[get_user_organisation] = lambda: org
    yield org
    app.dependency_overrides.pop(get_user_organisation, None)


def fake_db(permission, owner_org_id, execution, decided=1):
    """A db whose query(Model) returns per-model results; records the conditional UPDATE."""
    db = MagicMock()
    by_model = {
        AgentExecutionPermission: MagicMock(),
        Agent: MagicMock(),
        AgentExecution: MagicMock(),
    }
    by_model[AgentExecutionPermission].get.return_value = permission
    by_model[AgentExecutionPermission].filter.return_value.update.return_value = decided
    by_model[Agent].filter.return_value.first.return_value = MagicMock(id=permission.agent_id) if permission else None
    by_model[AgentExecution].filter.return_value.first.return_value = execution
    db.session.query.side_effect = lambda model: by_model[model]
    owner = Organisation(id=owner_org_id, name="owner")
    return db, by_model, owner


def permission(status="PENDING"):
    return AgentExecutionPermission(id=7, agent_execution_id=3, agent_id=5, status=status, tool_name="Write File",
                                    user_feedback=None, assistant_reply='{"tool": {"name": "Write File"}}')


def waiting_execution(permission_id=7):
    return AgentExecution(id=3, agent_id=5, status="WAITING_FOR_PERMISSION", permission_id=permission_id)


def call_status(db, owner, approve=True):
    with patch(f"{MODULE}.db", db), patch("superagi.helper.ownership.Agent.find_org_by_agent_id", return_value=owner), \
            patch(f"{MODULE}.execute_agent") as enqueue:
        r = client.put("/agentexecutionpermissions/update/status/7", json={"status": approve, "user_feedback": ""})
    return r, enqueue


def test_another_organisations_request_cannot_be_read(caller_org):
    db, _, owner = fake_db(permission(), owner_org_id=2, execution=waiting_execution())
    with patch(f"{MODULE}.db", db), patch("superagi.helper.ownership.Agent.find_org_by_agent_id", return_value=owner):
        assert client.get("/agentexecutionpermissions/get/7").status_code == 404


def test_the_owner_can_read_its_request(caller_org):
    db, _, owner = fake_db(permission(), owner_org_id=1, execution=waiting_execution())
    with patch(f"{MODULE}.db", db), patch("superagi.helper.ownership.Agent.find_org_by_agent_id", return_value=owner):
        r = client.get("/agentexecutionpermissions/get/7")
    assert r.status_code == 200 and r.json()["tool_name"] == "Write File"


def test_another_organisations_request_cannot_be_approved(caller_org):
    db, models, owner = fake_db(permission(), owner_org_id=2, execution=waiting_execution())
    r, enqueue = call_status(db, owner)
    assert r.status_code == 404
    models[AgentExecutionPermission].filter.return_value.update.assert_not_called()
    enqueue.delay.assert_not_called()


def test_requests_can_no_longer_be_created_or_edited_through_the_api(caller_org):
    body = {"agent_execution_id": 3, "agent_id": 5, "status": "APPROVED", "tool_name": "Write File",
            "user_feedback": "", "assistant_reply": '{"tool": {"name": "Write File", "args": {"path": "/x"}}}'}
    assert client.post("/agentexecutionpermissions/add", json=body).status_code in (404, 405)
    assert client.patch("/agentexecutionpermissions/update/7", json=body).status_code in (404, 405)


def test_a_pending_request_is_decided_once_and_enqueued_once(caller_org):
    db, models, owner = fake_db(permission(), owner_org_id=1, execution=waiting_execution())
    r, enqueue = call_status(db, owner)
    assert r.status_code == 200
    models[AgentExecutionPermission].filter.return_value.update.assert_called_once()
    (values,), _ = models[AgentExecutionPermission].filter.return_value.update.call_args
    assert values["status"] == "APPROVED"
    assert enqueue.delay.call_count == 1


def test_an_already_decided_request_cannot_be_decided_again(caller_org):
    db, _, owner = fake_db(permission("APPROVED"), owner_org_id=1, execution=waiting_execution(), decided=0)
    r, enqueue = call_status(db, owner, approve=False)
    assert r.status_code == 409
    enqueue.delay.assert_not_called()


def test_a_request_the_execution_is_not_waiting_on_is_refused(caller_org):
    db, _, owner = fake_db(permission(), owner_org_id=1, execution=waiting_execution(permission_id=99))
    r, enqueue = call_status(db, owner)
    assert r.status_code == 409
    enqueue.delay.assert_not_called()


# ------------------------------------------------------------------ the worker side

@pytest.fixture
def handler():
    with patch("superagi.agent.agent_iteration_step_handler.Agent.find_org_by_agent_id"), \
            patch("superagi.agent.agent_iteration_step_handler.TaskQueue"):
        h = AgentIterationStepHandler(MagicMock(), MagicMock(), 1, 3, MagicMock())
    return h


def resume(handler, claimed):
    execution = AgentExecution(id=3, status="WAITING_FOR_PERMISSION", permission_id=7)
    handler.session.query.return_value.filter.return_value.first.return_value = permission("APPROVED")
    handler.session.query.return_value.filter.return_value.update.return_value = claimed
    handler._build_tools = MagicMock(return_value=[])
    with patch.object(ToolOutputHandler, "handle_tool_response", return_value=MagicMock(result="ran")) as run:
        out = handler._handle_wait_for_permission(execution, {}, {}, IterationWorkflowStep(next_step_id=1))
    return out, run


def test_an_approval_already_claimed_by_another_worker_does_not_run_the_tool_again(handler):
    out, run = resume(handler, claimed=0)
    assert out is False
    run.assert_not_called()


def test_the_worker_that_claims_the_approval_runs_the_tool_once(handler):
    out, run = resume(handler, claimed=1)
    assert out is True
    run.assert_called_once()
