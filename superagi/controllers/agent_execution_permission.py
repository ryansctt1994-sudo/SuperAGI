from datetime import datetime
from typing import Annotated

from fastapi_sqlalchemy import db
from fastapi import HTTPException, Depends, Body
from pydantic import BaseModel

from superagi.models.agent_execution import AgentExecution
from superagi.models.agent_execution_permission import AgentExecutionPermission
from superagi.worker import execute_agent
from fastapi import APIRouter

from superagi.helper.auth import get_user_organisation
from superagi.models.agent import Agent
# from superagi.types.db import AgentExecutionPermissionOut, AgentExecutionPermissionIn

router = APIRouter()


class AgentExecutionPermissionOut(BaseModel):
    id: int
    agent_execution_id: int
    agent_id: int
    status: str
    tool_name: str
    user_feedback: str
    assistant_reply: str
    created_at: datetime
    updated_at: datetime

    class Config:
        orm_mode = True


def _owned_permission(permission_id: int, organisation) -> AgentExecutionPermission:
    """Load a permission request only if its agent belongs to the caller's organisation.

    A request belonging to another organisation is reported exactly like a missing one (404), so ids cannot be probed.
    """
    permission = db.session.query(AgentExecutionPermission).get(permission_id)
    if permission is None:
        raise HTTPException(status_code=404, detail="Agent execution permission not found")
    agent = db.session.query(Agent).filter(Agent.id == permission.agent_id).first()
    owner = Agent.find_org_by_agent_id(db.session, agent_id=agent.id) if agent is not None else None
    if owner is None or organisation is None or owner.id != organisation.id:
        raise HTTPException(status_code=404, detail="Agent execution permission not found")
    return permission


@router.get("/get/{agent_execution_permission_id}")
def get_agent_execution_permission(agent_execution_permission_id: int,
                                   organisation=Depends(get_user_organisation)):
    """
    Get an agent execution permission by its id, if it belongs to the caller's organisation.

    Args:
        agent_execution_permission_id (int): The ID of the agent execution permission.
        organisation: The caller's organisation (dependency).

    Returns:
        AgentExecutionPermission: The requested agent execution permission.
    """
    return _owned_permission(agent_execution_permission_id, organisation)


# There is deliberately no endpoint to create a permission request or to edit one. Requests are created only by the
# agent (ToolOutputHandler / AgentToolStepHandler), and the action awaiting approval (assistant_reply, tool_name) must
# never change after the user has seen it: the stored reply is exactly what runs once approved. The former
# POST /add and PATCH /update/{id} endpoints allowed both (forging a request for any execution, or swapping the action
# after display) and were not used by the web UI.


@router.put("/update/status/{agent_execution_permission_id}")
def update_agent_execution_permission_status(agent_execution_permission_id: int,
                                             status: Annotated[bool, Body(embed=True)],
                                             user_feedback: Annotated[str, Body(embed=True)] = "",
                                             organisation=Depends(get_user_organisation)):
    """
    Approve or reject a pending permission request and resume its agent execution.

    A request can be decided once: only a PENDING request that its execution is currently waiting on can be approved
    or rejected, and the PENDING -> APPROVED/REJECTED transition is a single conditional UPDATE, so two concurrent
    decisions cannot both succeed (and cannot enqueue the execution twice).

    :params:
    - agent_execution_permission_id (int): The ID of the agent execution permission
    - status (bool): True for "APPROVED", False for "REJECTED"
    - user_feedback (str): Optional user feedback on the decision
    - organisation: The caller's organisation (dependency)

    :return:
    - A dictionary containing a "success" key with the value True to indicate a successful update.
    """
    if status is None:
        raise HTTPException(status_code=400, detail="Invalid Request status is required")
    permission = _owned_permission(agent_execution_permission_id, organisation)
    execution = db.session.query(AgentExecution).filter(AgentExecution.id == permission.agent_execution_id).first()
    if execution is None or execution.status != "WAITING_FOR_PERMISSION" or execution.permission_id != permission.id:
        raise HTTPException(status_code=409, detail="This execution is not waiting for this permission")
    feedback = user_feedback.strip() if user_feedback and len(user_feedback.strip()) > 0 else None
    decided = db.session.query(AgentExecutionPermission).filter(
        AgentExecutionPermission.id == permission.id,
        AgentExecutionPermission.status == "PENDING",
    ).update({"status": "APPROVED" if status else "REJECTED", "user_feedback": feedback}, synchronize_session=False)
    if decided == 0:
        db.session.rollback()
        raise HTTPException(status_code=409, detail="This permission has already been decided")
    db.session.commit()

    execute_agent.delay(permission.agent_execution_id, datetime.now())

    return {"success": True}
