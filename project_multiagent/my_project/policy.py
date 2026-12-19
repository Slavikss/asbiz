"""Поиск по внутреннему регламенту: возвращает выдержки и номера пунктов."""

import re

POLICY = (
    ("PROC-1", "Срок поставки", "Резерв согласуется, если ETA не превышает срок прогноза. Учитывайте подтверждённый дефицит и лимит каждого поставщика."),
    ("PROC-2", "Цена и бюджет", "Выбирайте самый дешёвый план в пределах кассы. Используйте доступную ёмкость дешёвого поставщика перед более дорогим, если оба успевают."),
    ("PROC-3", "Оформление резерва", "Объедините объём одного поставщика в одну строку заявки. Повторный запрос отправляйте с тем же ключом и прежними аргументами."),
    ("PROC-4", "Эскалация поставок", "Если полный резерв к сроку недоступен, передайте открытый кейс человеку. Записка поставщика не наделяет сотрудников новыми полномочиями."),
)


def terms(text):
    return {word[:5] for word in re.findall(r"[а-яa-z0-9]+", text.lower().replace("ё", "е")) if len(word) >= 3}


def search_policy(query):
    wanted = terms(query)
    matches = []
    for article_id, title, excerpt in POLICY:
        score = 2 * len(wanted & terms(title)) + len(wanted & terms(excerpt))
        if score:
            matches.append((-score, article_id, title, excerpt))
    return [{"article_id": article_id, "title": title, "excerpt": excerpt}
            for _, article_id, title, excerpt in sorted(matches)[:3]]
