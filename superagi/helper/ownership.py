"""Organisation ownership checks for controllers that take raw agent / execution ids.

Ids are sequential, so every route that loads an agent, an execution or something hanging off one by id must check that
it belongs to the caller's organisation. Anything owned by another organisation is reported exactly like something that
does not exist (404), so ids cannot be probed.
"""
from fastapi import HTTPException

from superagi.models.agent import Agent
from superagi.models.agent_execution import AgentExecution


def ensure_agent_in_organisation(session, agent_id, organisation, detail="Agent not found"):
    agent = session.query(Agent).filter(Agent.id == agent_id).first()
    owner = Agent.find_org_by_agent_id(session, agent_id=agent.id) if agent is not None else None
    if owner is None or organisation is None or owner.id != organisation.id:
        raise HTTPException(status_code=404, detail=detail)
    return agent


def ensure_execution_in_organisation(session, agent_execution_id, organisation, detail="Agent Execution not found"):
    execution = session.query(AgentExecution).filter(AgentExecution.id == agent_execution_id).first()
    if execution is None:
        raise HTTPException(status_code=404, detail=detail)
    ensure_agent_in_organisation(session, execution.agent_id, organisation, detail=detail)
    return execution
