import pytest

from app.db.models import Agent, TaskAssignment
from app.main import sync_agent_status
from app.services.dispatcher import mark_agent_working


class FakeQuery:
    def __init__(self, model, agent, assignments):
        self.model = model
        self.agent = agent
        self.assignments = assignments
        self.agent_id = None
        self.statuses = None

    def filter(self, *conditions):
        # sync_agent_status applies one filter for the agent lookup and
        # two filters for the assignment lookup. The fake only needs to
        # return the prepared records for this focused unit test.
        if self.model is TaskAssignment:
            self.agent_id = self.agent.id
            self.statuses = {
                "pending",
                "in_progress",
                "submitted",
                "revision_requested",
            }
        return self

    def first(self):
        return self.agent

    def count(self):
        return sum(
            1
            for assignment in self.assignments
            if assignment.agent_id == self.agent_id
            and assignment.status in self.statuses
        )


class FakeDB:
    def __init__(self, agent, assignments):
        self.agent = agent
        self.assignments = assignments

    def query(self, model):
        return FakeQuery(model, self.agent, self.assignments)


@pytest.mark.parametrize(
    "assignment_status",
    ["pending", "in_progress", "submitted", "revision_requested"],
)
def test_sync_agent_status_marks_reserved_agent_working(assignment_status):
    agent = Agent(id=2, name="Secretary", role="Secretary", status="idle")
    assignment = TaskAssignment(
        id=1, task_id=10, agent_id=2, status=assignment_status
    )

    sync_agent_status(FakeDB(agent, [assignment]), agent.id)

    assert agent.status == "working"


@pytest.mark.parametrize("assignment_status", ["completed", "cancelled", "failed"])
def test_sync_agent_status_ignores_inactive_assignments(assignment_status):
    agent = Agent(id=3, name="Analyst", role="Analyst", status="working")
    assignment = TaskAssignment(
        id=2, task_id=11, agent_id=3, status=assignment_status
    )

    sync_agent_status(FakeDB(agent, [assignment]), agent.id)

    assert agent.status == "idle"


def test_sync_agent_status_preserves_offline_agent():
    agent = Agent(id=4, name="Developer", role="Developer", status="offline")

    sync_agent_status(FakeDB(agent, []), agent.id)

    assert agent.status == "offline"



class FakeAgentQuery:
    def __init__(self, agent):
        self.agent = agent

    def filter(self, *conditions):
        return self

    def first(self):
        return self.agent


class FakeAgentDB:
    def __init__(self, agent):
        self.agent = agent

    def query(self, model):
        assert model is Agent
        return FakeAgentQuery(self.agent)


def test_mark_agent_working_reserves_agent_immediately():
    agent = Agent(id=5, name="Tester", role="Tester", status="idle")

    mark_agent_working(FakeAgentDB(agent), agent.id)

    assert agent.status == "working"


def test_mark_agent_working_preserves_offline_agent():
    agent = Agent(id=6, name="Developer", role="Developer", status="offline")

    mark_agent_working(FakeAgentDB(agent), agent.id)

    assert agent.status == "offline"
