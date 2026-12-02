import re
from urllib.parse import urlparse, urlunparse

from app.services.web_search import read_urls


URL_PATTERN = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


def extract_urls(text: str | None) -> list[str]:
    """Extract unique HTTP(S) URLs while removing common trailing punctuation."""
    if not text:
        return []
    found = []
    for match in URL_PATTERN.findall(text):
        url = match.rstrip(".,;:!?)]}")
        if url not in found:
            found.append(url)
    return found[:10]


def check_required_report_elements(
    task_title: str | None,
    task_description: str | None,
    instructions: str | None,
    report: str | None,
) -> list[str]:
    """Enforce explicit, mechanically checkable requirements from the task."""
    request_text = " ".join(
        part or "" for part in (task_title, task_description, instructions)
    ).casefold()
    report_text = report or ""
    issues = []

    requires_direct_url = (
        ("прям" in request_text and "ссыл" in request_text)
        or "прямой url" in request_text
        or "direct link" in request_text
        or "direct url" in request_text
    )
    if requires_direct_url and not extract_urls(report_text):
        issues.append(
            "В задании прямо потребованы прямые ссылки на источники, "
            "но в отчёте нет ни одного URL (http:// или https://)."
        )

    return issues


def _url_key(url: str) -> str:
    """Normalize harmless URL differences for provenance matching."""
    try:
        parsed = urlparse(url.strip())
        path = parsed.path.rstrip("/") or "/"
        return urlunparse((
            parsed.scheme.lower(), parsed.netloc.lower(), path,
            parsed.params, parsed.query, "",
        ))
    except Exception:
        return url.strip()


def research_requested(*parts: str | None) -> bool:
    text = " ".join(part or "" for part in parts).casefold()
    markers = (
        "источник", "источники", "публикац", "научн", "исследован",
        "литератур", "доказательств", "проверить информацию", "найти информацию",
        "преимуществ", "недостатк", "сравн", "обзор рынка", "аналитическ",
        "статистик", "медицинск", "клиническ",
    )
    return any(marker in text for marker in markers)


def classify_fetch_status(item: dict) -> str:
    status = str(item.get("fetch_status") or "unknown")
    if status == "read" and (item.get("content") or "").strip():
        if item.get("source_origin") == "URL из отчёта сотрудника":
            return "reported_url_page_read_not_independently_discovered"
        return "page_read_claims_not_independently_verified"
    if status.startswith("http_"):
        return status
    if status in {"rejected_url", "rejected_host", "redirect_limit", "not_html", "empty"}:
        return status
    return "unavailable_or_unverified"


async def verify_report_sources(
    report: str,
    available_sources: list[dict] | None = None,
) -> list[dict]:
    """Audit cited URLs against materials actually available to the employee."""
    urls = extract_urls(report)
    if not urls:
        return []

    if available_sources is not None:
        known = {}
        for source in available_sources:
            for candidate in (source.get("url"), source.get("final_url")):
                if candidate:
                    known[_url_key(candidate)] = source

        audited = []
        for url in urls:
            source = known.get(_url_key(url))
            if source is None:
                audited.append({
                    "url": url,
                    "status": "not_in_research_context",
                    "page_title": "",
                    "source_origin": "",
                    "details": "Этой ссылки не было среди материалов, реально полученных поиском или переданных сотрудниками.",
                })
                continue
            audited.append({
                "url": source.get("final_url") or source.get("url") or url,
                "status": classify_fetch_status(source),
                "page_title": source.get("page_title") or source.get("title") or "",
                "source_origin": source.get("source_origin") or "Переданный материал",
                "details": (source.get("content") or "")[:500],
            })
        return audited

    try:
        pages = await read_urls(urls)
    except Exception as error:
        return [{"url": url, "status": "verification_error", "details": str(error)[:200]} for url in urls]

    by_url = {}
    for page in pages:
        original = page.get("url", "")
        by_url[_url_key(original)] = {
            "url": page.get("final_url") or original,
            "status": classify_fetch_status(page),
            "page_title": page.get("page_title") or page.get("title") or "",
            "details": (page.get("content") or "")[:500],
        }

    return [by_url.get(_url_key(url), {
        "url": url, "status": "not_checked", "page_title": "",
        "details": "Проверка страницы не вернула результата.",
    }) for url in urls]


def format_source_audit(sources: list[dict]) -> str:
    if not sources:
        return "В отчёте не обнаружено URL-источников."
    lines = [
        "| URL | Происхождение | Технический статус | Заголовок страницы | Фрагмент полученного текста |",
        "|---|---|---|---|---|",
    ]
    for source in sources:
        url = str(source.get("url", "")).replace("|", "%7C")
        title = str(source.get("page_title", "")).replace("|", "/").replace("\n", " ")[:180]
        origin = str(source.get("source_origin", "не установлено")).replace("|", "/")
        status = str(source.get("status", "unknown"))
        excerpt = re.sub(r"\s+", " ", str(source.get("details", "")))
        excerpt = excerpt.replace("|", "/").replace("\n", " ")[:350]
        lines.append(f"| {url} | {origin} | {status} | {title} | {excerpt or 'Текст не получен'} |")
    lines.append(
        "\n**Важно:** технические статусы не подтверждают достоверность публикации или утверждений. Статус «page_read_claims_not_independently_verified» означает "
        "только получение текста страницы, а не проверку достоверности публикации или утверждений. "
        "Статус «reported_url_page_read_not_independently_discovered» означает, что "
        "ссылка была взята из отчёта сотрудника и лишь технически открыта; она не "
        "является независимо найденным источником. Статус «not_in_research_context» "
        "означает, что ссылка отсутствовала в фактических материалах исследования."
    )
    return "\n".join(lines)
