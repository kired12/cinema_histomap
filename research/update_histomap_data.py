# Обновление встроенного снимка Cinema Histomap из проверенных результатов.
import csv
import json
import re
from collections import defaultdict
from pathlib import Path


RESEARCH = Path(__file__).resolve().parent
ROOT = RESEARCH.parent
DATA_BLOCK = re.compile(r'(<script id="data" type="application/json">\s*)(.*?)(\s*</script>)', re.S)
FIRST, LAST = 1929, 2026

SCENARIOS = {
    1: ("Общие годы", "overlap"),
    2: ("Интервал без общих лет", "interval"),
    3: ("Связь через Vikram", "film"),
    4: ("26 совместных фильмов", "film"),
    5: ("Мост Харви Кейтеля", "network"),
    6: ("Цепочка через век", "route"),
    7: ("Возвращение на экран", "years"),
    8: ("Серия высокого AII", "years"),
    9: ("Сосуществование поколений", "years"),
}
ARCHIVE = re.compile(r"\b(?:archiv[ea](?:l)? (?:footage|video|sound|recording)|self pictures|"
                     r"stock footage|previously recorded)\b", re.I)


def records(path):
    with path.open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def integer(value):
    return int(value) if value else None


def require(condition, message):
    if not condition:
        raise ValueError(message)


def make_payload():
    actors = {}
    years = defaultdict(dict)
    for row in records(RESEARCH / "selected_actors.csv"):
        key = row["actor_id"]
        require(key not in actors and re.fullmatch(r"nm\d+", key), f"Неверный ID актёра: {key}")
        actors[key] = dict(id=key, name=row["actor_name"], gen=int(row["first_year"]) // 10 * 10,
                           first=int(row["first_year"]), last=int(row["last_year"]),
                           born=integer(row["birth_year"]), died=integer(row["death_year"]),
                           active=int(row["active_years"]), films=int(row["career_films"]),
                           releaseFirst=int(row["release_first_year"]), releaseLast=int(row["release_last_year"]),
                           releases=int(row["release_films"]),
                           periods=[[p["period_start"], p["period_end"], p["rank"]]
                                    for p in json.loads(row["period_ranks"])])
    require(len(actors) == 91, "Состав выборки отличается от ожидаемых 91 актёра.")

    for row in records(RESEARCH / "actor_year.csv"):
        actor, year = row["actor_id"], int(row["release_year"])
        require(actor in actors and year not in years[actor], f"Неверная строка AII: {actor}, {year}")
        eligible = row["has_eligible_credit"] == "true"
        require(bool(row["aii"]) == eligible, f"Непоследовательный допуск AII: {actor}, {year}")
        scores = [float(row[k]) for k in ("aii", "activity", "attention", "quality")] if eligible else [None] * 4
        require(not eligible or 0 <= scores[0] <= 100, f"AII вне допустимой шкалы: {actor}, {year}")
        years[actor][year] = [*scores, int(row["num_films"]), int(row["release_films"]),
                              int(row["posthumous_films"]), row["missing_rating_components"] == "true"]

    for key, actor in actors.items():
        valid = [y for y, row in years[key].items() if row[0] is not None]
        require((min(valid), max(valid), len(valid)) == (actor["first"], actor["last"], actor["active"]),
                f"Границы траектории не совпали: {key}")
        require(any(FIRST <= y <= LAST and years[key][y][0] > 0 for y in valid),
                f"Нет положительного AII в окне карты: {key}")
        actor["years"] = [[y, *row] for y, row in sorted(years[key].items())]

    movies, edges, known_pairs = {}, [], set()
    for row in records(RESEARCH / "connections.csv"):
        a, b = row["actor_a_id"], row["actor_b_id"]
        require(a in actors and b in actors and a < b and (a, b) not in known_pairs,
                f"Неверная пара: {a}, {b}")
        known_pairs.add((a, b))
        common_years = {y for y in years[a].keys() & years[b].keys()
                        if years[a][y][0] is not None and years[b][y][0] is not None}
        require(common_years == set(json.loads(row["common_active_years"])), f"Разные общие годы: {a}, {b}")
        shared = json.loads(row["shared_movies"])
        shared_ids = []
        for film in shared:
            key, year = film["movie_id"], film["release_year"]
            require(re.fullmatch(r"tt\d+", key) and year in common_years,
                    f"Фильм вне совместных допустимых наблюдений: {key}")
            item = dict(id=key, year=year, title=film["title"])
            require(movies.setdefault(key, item) == item, f"Несогласованный фильм: {key}")
            shared_ids.append(key)
        require(len(set(shared_ids)) == len(shared_ids) == int(row["shared_total_count"]),
                f"Повтор совместного фильма: {a}, {b}")
        if shared_ids:
            edges.append([a, b, shared_ids])
    require(len(known_pairs) == len(actors) * (len(actors) - 1) // 2, "Неполный набор пар")

    insights = []
    markdown = (RESEARCH / "insights.md").read_text(encoding="utf-8")
    headings = list(re.finditer(r"^### \d+\. (.*?)(?: · в повествование (\d+))?\s*$", markdown, re.M))
    audit_ids = set()
    for index, match in enumerate(headings):
        if not match[2]:
            continue
        n = int(match[2])
        stop = headings[index + 1].start() if index + 1 < len(headings) else len(markdown)
        evidence = markdown[match.end():stop].strip().split("\n\n- **Расчёт.**", 1)[0].replace("**", "")
        ids = list(dict.fromkeys(re.findall(r"`(nm\d+)`", evidence)))
        films = list(dict.fromkeys(re.findall(r"`(tt\d+)`", evidence)))
        require(all(a in actors for a in ids), f"Неизвестный актёр в наблюдении {n}")
        audit_ids.update(films)
        label, kind = SCENARIOS[n]
        insights.append(dict(id=n, label=label, kind=kind, heading=match[1], evidence=evidence,
                             actors=ids, films=films))
    insights.sort(key=lambda i: i["id"])
    require([i["id"] for i in insights] == list(SCENARIOS), "Не найдены девять наблюдений")
    route = insights[5]
    edge_lookup = {(a, b): films for a, b, films in edges}
    require(len(route["actors"]) == 8 and len(route["films"]) == 7, "Неверная длина маршрута")
    for a, b, key in zip(route["actors"], route["actors"][1:], route["films"]):
        require(key in edge_lookup.get(tuple(sorted((a, b))), []), f"Неподтверждённое звено: {key}")

    clean = ROOT / "data/clean/clean.csv"
    audit = None
    if clean.is_file() and clean.stat().st_size:
        mentions = {}
        participants = defaultdict(set)
        for insight in insights:
            for key in insight["films"]:
                participants[key].update(insight["actors"])
        for row in records(clean):
            key, actor = row["movie_id"], row["actor_id"]
            if key not in audit_ids or actor not in participants[key]:
                continue
            year = int(row["release_year"])
            item = movies.setdefault(key, dict(id=key, year=year, title=row["movie_title"]))
            require(item["year"] == year, f"Год фильма не совпал: {key}")
            item["documentary"] = "Documentary" in json.loads(row["genres"] or "[]")
            relevant = year in years[actor] and years[actor][year][0] is not None
            if relevant and ARCHIVE.search(row["credit_details"] or ""):
                mentions.setdefault(key, set()).add(actor)
        for key, ids in mentions.items():
            movies[key]["archive"] = sorted(ids)
        require(audit_ids <= movies.keys(), "Не все фильмы наблюдений найдены в CLEAN")
        audit = dict(total=len(audit_ids), documentary=sum(bool(movies[k].get("documentary")) for k in audit_ids),
                     archive=len(mentions))

    return dict(first=FIRST, last=LAST, actors=sorted(actors.values(), key=lambda a: (a["gen"], a["first"], a["id"])),
                films=movies, edges=edges, insights=insights, audit=audit)


def update_page():
    output = ROOT / "index.html"
    page = output.read_text(encoding="utf-8")
    blocks = list(DATA_BLOCK.finditer(page))
    require(len(blocks) == 1, "В index.html должен быть один блок данных")
    block = blocks[0]
    previous = json.loads(block[2])
    data = make_payload()

    if data["audit"] is None and previous.get("audit") is not None:
        require(previous["insights"] == data["insights"],
                "Для сверки изменённых наблюдений требуется локальный data/clean/clean.csv")
        for insight in data["insights"]:
            for key in insight["films"]:
                prior = previous["films"][key]
                current = data["films"].setdefault(key, prior)
                require(current["year"] == prior["year"], f"Изменился год проверенного фильма: {key}")
                for field in ("documentary", "archive"):
                    if field in prior:
                        current[field] = prior[field]
        data["audit"] = previous["audit"]

    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    # Keep the byte sequence of the existing snapshot if the records agree.
    if data == previous:
        print(f"{output.name}: встроенный снимок актуален ({len(data['actors'])} актёр)")
        return
    updated = page[:block.start(2)] + payload + page[block.end(2):]
    temporary = output.with_suffix(".html.tmp")
    temporary.write_text(updated, encoding="utf-8")
    temporary.replace(output)
    print(f"{output.name}: обновлено {len(data['actors'])} актёрских траекторий")


if __name__ == "__main__":
    update_page()
