from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base
from app.db.models import Agent, AgentCapability
from app.main import build_agent_registry_context


def test_secretary_context_contains_real_employee_registry_and_skills():
    test_engine = create_engine("sqlite://")
    Base.metadata.create_all(test_engine)
    TestSession = sessionmaker(bind=test_engine)

    with TestSession() as db:
        analyst = Agent(name="Analyst", role="analyst", status="idle")
        secretary = Agent(name="Secretary", role="secretary", status="working")
        db.add_all([analyst, secretary])
        db.flush()
        db.add(
            AgentCapability(
                agent_id=analyst.id,
                skill_code="data_analysis",
                skill_name="Анализ данных",
                level=5,
            )
        )
        db.commit()

        context = build_agent_registry_context(db)

        assert "ID 1: Analyst" in context
        assert "Анализ данных (data_analysis, уровень 5)" in context
        assert "ID 2: Secretary" in context
        assert "статус: working" in context

    test_engine.dispose()
