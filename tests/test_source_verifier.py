import asyncio

import pytest

from app.services.source_verifier import (
    classify_fetch_status,
    extract_urls,
    format_source_audit,
    research_requested,
)


def test_extract_urls_deduplicates_and_trims_punctuation():
    text = "См. https://example.org/paper. И ещё https://example.org/paper, https://example.org/other"
    assert extract_urls(text) == [
        "https://example.org/paper",
        "https://example.org/other",
    ]


def test_research_requested_detects_source_based_tasks():
    assert research_requested("Обзор преимуществ инструмента")
    assert research_requested(None, "Найти научные публикации")
    assert not research_requested("Подготовить письмо о встрече")


def test_readable_page_is_not_mislabeled_as_fact_checked():
    status = classify_fetch_status({
        "fetch_status": "read",
        "content": "Страница открылась",
    })
    assert status == "page_read_claims_not_independently_verified"


def test_unavailable_page_keeps_http_status():
    assert classify_fetch_status({"fetch_status": "http_404"}) == "http_404"


def test_audit_explains_limit_of_technical_check():
    rendered = format_source_audit([{
        "url": "https://example.org/paper",
        "status": "http_404",
        "page_title": "",
    }])
    assert "http_404" in rendered
    assert "не подтверждают достоверность" in rendered



def test_report_url_not_present_in_research_context_is_flagged():
    from app.services.source_verifier import verify_report_sources

    result = asyncio.run(verify_report_sources(
        "Источник: https://invented.example/fake-paper",
        available_sources=[{
            "url": "https://real.example/paper",
            "title": "Real paper",
            "fetch_status": "read",
            "content": "Actual page text",
            "source_origin": "Результат веб-поиска",
        }],
    ))

    assert len(result) == 1
    assert result[0]["status"] == "not_in_research_context"


def test_report_url_must_match_a_source_actually_received():
    from app.services.source_verifier import verify_report_sources

    result = asyncio.run(verify_report_sources(
        "Источник: https://real.example/paper",
        available_sources=[{
            "url": "https://real.example/paper/",
            "title": "Real paper",
            "page_title": "Real paper page",
            "fetch_status": "read",
            "content": "Actual page text",
            "source_origin": "Результат веб-поиска",
        }],
    ))

    assert result[0]["status"] == "page_read_claims_not_independently_verified"
    assert result[0]["source_origin"] == "Результат веб-поиска"


def test_report_supplied_url_is_not_mislabeled_as_independent_discovery():
    status = classify_fetch_status({
        "fetch_status": "read",
        "content": "Страница открылась",
        "source_origin": "URL из отчёта сотрудника",
    })
    assert status == "reported_url_page_read_not_independently_discovered"


def test_source_audit_includes_retrieved_excerpt_for_director_review():
    rendered = format_source_audit([{
        "url": "https://example.org/paper",
        "status": "page_read_claims_not_independently_verified",
        "page_title": "Paper title",
        "details": "The study found improved visibility during the procedure.",
    }])
    assert "Фрагмент полученного текста" in rendered
    assert "improved visibility" in rendered


def test_analyst_search_queries_prioritize_related_reports_and_remove_urls():
    from app.services.agent_executor import AgentExecutor

    queries = AgentExecutor._build_search_queries(
        task_title="Подтверждение информации из источников",
        task_description="Найти подтверждающие источники для преимуществ.",
        instructions="Проверь три исходные публикации о стоматологических ретракторах.",
        related_reports=(
            "Преимущество: улучшение обзора операционного поля. "
            "Публикация: Retractor use in dentistry. "
            "URL: https://example.org/paper"
        ),
    )

    assert len(queries) == 2
    assert "стоматологических ретракторах" in queries[0]
    assert "научные исследования" in queries[0]
    assert "dental retractor" in queries[1]
    assert "https://" not in " ".join(queries)



def test_analyst_model_policy_refusal_is_rejected_as_execution_failure():
    from app.services.agent_executor import AgentExecutor

    refusal = (
        "Как любая языковая модель, GigaChat не обладает собственным мнением. "
        "Во избежание неправильного толкования, разговоры на некоторые темы "
        "временно ограничены."
    )

    with pytest.raises(ValueError, match="отказ модели"):
        AgentExecutor._validate_result(refusal, "analyst")


def test_explicit_direct_link_requirement_blocks_report_without_urls():
    from app.services.source_verifier import check_required_report_elements

    issues = check_required_report_elements(
        task_title="Исследование научных публикаций",
        task_description="Для каждой публикации предоставить прямую ссылку.",
        instructions=None,
        report="Найдены три публикации. Названия и выводы перечислены.",
    )

    assert len(issues) == 1
    assert "нет ни одного URL" in issues[0]


def test_explicit_direct_link_requirement_passes_when_report_contains_url():
    from app.services.source_verifier import check_required_report_elements

    issues = check_required_report_elements(
        task_title="Исследование научных публикаций",
        task_description="Для каждой публикации предоставить прямую ссылку.",
        instructions=None,
        report="Публикация: https://example.org/paper",
    )

    assert issues == []


def test_direct_link_gate_does_not_apply_when_links_were_not_requested():
    from app.services.source_verifier import check_required_report_elements

    issues = check_required_report_elements(
        task_title="Подготовить краткую сводку",
        task_description="Составить краткий обзор темы.",
        instructions=None,
        report="Готовая сводка без URL.",
    )

    assert issues == []
