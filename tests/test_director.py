import pytest

from app.services.director import AIDirector


def test_validate_review_accepts_approval():
    assert AIDirector._validate_review({
        "decision": "approve",
        "feedback": "Отчёт соответствует поручению.",
    }) == {
        "decision": "approve",
        "feedback": "Отчёт соответствует поручению.",
    }


def test_validate_review_requires_feedback_for_revision():
    with pytest.raises(ValueError, match="нужны замечания"):
        AIDirector._validate_review({
            "decision": "request_changes",
            "feedback": "   ",
        })


def test_validate_review_rejects_unknown_decision():
    with pytest.raises(ValueError, match="неизвестное решение"):
        AIDirector._validate_review({
            "decision": "maybe",
            "feedback": "Неопределённый ответ.",
        })


def test_parse_json_response_accepts_fenced_json():
    result = AIDirector._parse_json_response(
        'Ответ:\n```json\n{"decision":"approve","feedback":"Готово"}\n```'
    )
    assert result == {"decision": "approve", "feedback": "Готово"}


def test_final_report_rejects_missing_explicit_direct_links():
    import asyncio

    class FakeLLM:
        async def chat(self, agent_role, message):
            return "В итоговом документе перечислены источники без URL."

    # Не вызываем __init__: тест использует FakeLLM и не должен требовать
    # реальный GigaChat API key.
    director = AIDirector.__new__(AIDirector)
    director.llm = FakeLLM()

    with pytest.raises(ValueError, match="обязательную проверку требований"):
        asyncio.run(
            director.create_final_report(
                task_title="Обзор научных публикаций",
                task_description="Для каждой публикации предоставить прямую ссылку.",
                reports=[{"result": "Источник: статья 2024 года"}],
            )
        )


def test_final_report_keeps_explicit_direct_link_requirement():
    import asyncio

    class FakeLLM:
        async def chat(self, agent_role, message):
            return "Источник: статья 2024 года https://example.org/article"

    # Не вызываем __init__: тест использует FakeLLM и не должен требовать
    # реальный GigaChat API key.
    director = AIDirector.__new__(AIDirector)
    director.llm = FakeLLM()

    result = asyncio.run(
        director.create_final_report(
            task_title="Обзор научных публикаций",
            task_description="Для каждой публикации предоставить прямую ссылку.",
            reports=[{"result": "Источник: статья 2024 года https://example.org/article"}],
        )
    )

    assert "https://example.org/article" in result
