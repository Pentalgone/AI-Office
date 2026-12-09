from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.main as main_module
from app.db.database import Base
from app.db.models import Agent, Task, TaskAssignment, TaskRun


def test_enqueue_task_run_is_idempotent_while_pending():
    test_engine = create_engine("sqlite://")
    Base.metadata.create_all(test_engine)
    TestSession = sessionmaker(bind=test_engine)

    with TestSession() as db:
        director = Agent(name="Director", role="director", status="idle")
        worker = Agent(name="Analyst", role="analyst", status="idle")
        db.add_all([director, worker])
        db.flush()

        root = Task(title="Основная задача", status="pending", priority="normal")
        db.add(root)
        db.flush()

        child = Task(
            title="Подзадача",
            parent_task_id=root.id,
            status="pending",
            priority="normal",
        )
        db.add(child)
        db.flush()

        db.add(
            TaskAssignment(
                task_id=child.id,
                agent_id=worker.id,
                assigned_by_agent_id=director.id,
                status="pending",
            )
        )
        db.commit()

        first = main_module.enqueue_ai_task_run(root.id, db)
        second = main_module.enqueue_ai_task_run(root.id, db)

        assert first.id == second.id
        assert first.status == "pending"
        assert db.query(TaskRun).filter(TaskRun.task_id == root.id).count() == 1

        fetched = main_module.get_ai_task_run(first.id, db)
        assert fetched.status == "pending"

    test_engine.dispose()



def test_new_run_resumes_failed_branches_without_duplicating_work():
    test_engine = create_engine("sqlite://")
    Base.metadata.create_all(test_engine)
    TestSession = sessionmaker(bind=test_engine)

    with TestSession() as db:
        director = Agent(name="Director", role="director", status="idle")
        analyst = Agent(name="Analyst", role="analyst", status="idle")
        secretary = Agent(name="Secretary", role="secretary", status="idle")
        db.add_all([director, analyst, secretary])
        db.flush()

        root = Task(
            title="Основная задача",
            status="in_progress",
            priority="normal",
        )
        db.add(root)
        db.flush()
        child_ids = []
        assignment_ids = []

        for title, agent, status in (
            ("Успешная ветка", analyst, "completed"),
            ("Повтор после ошибки", analyst, "failed"),
            ("Доработка отчёта", secretary, "revision_requested"),
        ):
            child = Task(
                title=title,
                parent_task_id=root.id,
                status="completed" if status == "completed" else "in_progress",
                priority="normal",
            )
            db.add(child)
            db.flush()
            assignment = TaskAssignment(
                task_id=child.id,
                agent_id=agent.id,
                assigned_by_agent_id=director.id,
                status=status,
                result="Сохранённый результат" if status == "completed" else None,
            )
            db.add(assignment)
            db.flush()
            child_ids.append(child.id)
            assignment_ids.append(assignment.id)

        previous_run = TaskRun(
            task_id=root.id,
            status="needs_attention",
            error="Предыдущий запуск остановлен",
        )
        db.add(previous_run)
        db.commit()

        root_id = root.id
        previous_run_id = previous_run.id

        new_run = main_module.enqueue_ai_task_run(root_id, db)

        assert new_run.id != previous_run_id
        assert new_run.status == "pending"
        assert db.get(TaskRun, previous_run_id).status == "needs_attention"
        assert db.query(Task).filter(Task.parent_task_id == root_id).count() == 3
        assert db.query(TaskAssignment).count() == 3
        assert [
            db.get(TaskAssignment, assignment_id).status
            for assignment_id in assignment_ids
        ] == ["completed", "failed", "revision_requested"]

    test_engine.dispose()
