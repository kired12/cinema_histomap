# Содержательный анализ опубликованной методики AII и выбранной совокупности актёров.
import csv
import hashlib
import json
import math
import re
import statistics as stats
import tempfile
from collections import Counter, defaultdict, deque
from itertools import combinations
from pathlib import Path

import duckdb


RESEARCH = Path(__file__).resolve().parent
PROJECT = RESEARCH.parent
FIRST, LAST = 1929, 2026
CLEAN_SHA = "881b558c0a3c2102a9a0333fbdba15f300e5ad17cb6a9f5f827865a540b888ae"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load():
    source = PROJECT / "data/clean/clean.csv"
    require(source.is_file() and source.stat().st_size, "Сначала соберите data/clean/clean.csv")
    require(digest(source) == CLEAN_SHA, "Снимок CLEAN отличается от снимка выбранного AII")
    actors = {}
    selected = read_csv(RESEARCH / "selected_actors.csv")
    for row in selected:
        actor = row["actor_id"]
        require(re.fullmatch(r"nm\d+", actor) and actor not in actors, f"Некорректный actor_id {actor}")
        for key in ("first_year", "last_year", "birth_year", "death_year", "active_years", "career_films", "career_span_years", "best_rank"):
            row[key] = int(row[key]) if row[key] else None
        row["generation"] = row["first_year"] // 10 * 10
        actors[actor] = row
    require(len(actors) == 91, "Изменился состав исследованной выборки")

    annual, release_rows = {a: {} for a in actors}, {}
    for row in read_csv(RESEARCH / "actor_year.csv"):
        key = row["actor_id"], int(row["release_year"])
        actor, year = key
        require(actor in actors and key not in release_rows, f"Некорректная строка actor_year: {key}")
        row["eligible"] = row["has_eligible_credit"] == "true"
        require(bool(row["aii"]) == row["eligible"], f"Пропуск AII не соответствует допуску: {key}")
        release_rows[key] = row
        if row["eligible"]:
            aii = float(row["aii"])
            formula = 100 * sum(float(row[field]) * weight
                                for field, weight in (("activity", .4), ("attention", .4), ("quality", .2)))
            require(0 <= aii <= 100 and abs(aii - formula) < 1e-6, f"Некорректный AII: {key}")
            annual[actor][year] = aii

    credits = defaultdict(list)
    films = {}
    akas = PROJECT / "data/raw/title.akas.tsv.gz"
    with duckdb.connect() as db:
        db.execute("SET memory_limit='2GB'; SET threads=3")
        eligible_input = db.execute("""
            SELECT actor_id, movie_id, movie_title, original_title, release_year::INTEGER,
                   birth_year::INTEGER, death_year::INTEGER, rating IS NOT NULL
            FROM read_csv(?, header=true, all_varchar=true)
            WHERE actor_id IN (SELECT unnest(?::VARCHAR[]))
            ORDER BY actor_id, release_year, movie_id
        """, [str(source), sorted(actors)]).fetchall()
        counts = defaultdict(Counter)
        keys = set()
        for actor, movie, title, original, year, born, died, rated in eligible_input:
            require(re.fullmatch(r"tt\d+", movie) and (actor, movie) not in keys, f"Некорректный кредит: {actor}, {movie}")
            keys.add((actor, movie))
            require((born, died) == (actors[actor]["birth_year"], actors[actor]["death_year"]),
                    f"Разные годы жизни: {actor}")
            count = counts[actor, year]
            count["release_films"] += 1
            if born is not None and died is not None and born > died:
                count["conflicted_films"] += 1
            elif born is not None and year < born:
                count["prebirth_films"] += 1
            elif died is not None and year > died:
                count["posthumous_films"] += 1
            else:
                count["num_films"] += 1
                count["rated_films"] += rated
                info = (year, title, original)
                require(films.setdefault(movie, info) == info, f"Разные метаданные фильма: {movie}")
                credits[actor, year].append(movie)

        require(counts.keys() == release_rows.keys(), "Хронология actor_year расходится с CLEAN")
        for key, counts_by_type in counts.items():
            for field in ("num_films", "release_films", "prebirth_films", "posthumous_films",
                          "conflicted_films", "rated_films"):
                require(counts_by_type[field] == int(release_rows[key][field]), f"Расхождение {field}: {key}")
        for actor, row in actors.items():
            active = annual[actor]
            require((min(active), max(active), len(active)) ==
                    (row["first_year"], row["last_year"], row["active_years"]), f"Границы траектории: {actor}")
            require(sum(len(credits[actor, y]) for y in active) == row["career_films"], f"Фильмография: {actor}")

        # Сводка полей title.akas применяется только как описание локализационной разметки.
        region_counts = {}
        language_counts = {}
        if akas.is_file():
            akas_sha = "d822a857b221129bf1906e61c4d62f8c63925b32ff76946fbaee4a2651bd1f8d"
            require(digest(akas) == akas_sha, "Архив title.akas отличается от снимка CLEAN")
            db.execute("""
                CREATE TEMP TABLE localizations AS
                SELECT titleId, region, language
                FROM read_csv(?, delim='\t', header=true, all_varchar=true,
                              nullstr='\\N', quote='', escape='', sample_size=1)
                WHERE titleId IN (SELECT unnest(?::VARCHAR[]))
            """, [str(akas), sorted(m for m, f in films.items() if FIRST <= f[0] <= LAST)])
            region_counts = dict(db.execute("SELECT titleId, count(DISTINCT region) FROM localizations GROUP BY 1").fetchall())
            language_counts = dict(db.execute("SELECT titleId, count(DISTINCT language) FROM localizations GROUP BY 1").fetchall())
    return actors, annual, credits, films, region_counts, language_counts


def top_by_year(annual, share=None, limit=None, start=FIRST, end=LAST):
    by_year = defaultdict(list)
    for actor, trajectory in annual.items():
        for year, value in trajectory.items():
            if start <= year <= end:
                by_year[year].append((value, actor))
    result = {}
    for year, values in sorted(by_year.items()):
        ranked = sorted(values, key=lambda x: (-x[0], x[1]))
        cut = min(limit or math.ceil(len(ranked) * share), len(ranked))
        result[year] = ({actor for value, actor in ranked if value >= ranked[cut - 1][0]}
                        if share else {actor for _, actor in ranked[:cut]})
    return result


def group_by_year(actors, annual):
    totals = defaultdict(Counter)
    count = defaultdict(Counter)
    for actor, trajectory in annual.items():
        generation = actors[actor]["generation"]
        for year, aii in trajectory.items():
            if FIRST <= year <= LAST:
                totals[year][generation] += aii
                count[year][generation] += 1
    shares = {year: {gen: aii / counts.total() for gen, aii in counts.items()}
              for year, counts in sorted(totals.items())}
    return shares, count


def consecutive(years):
    blocks = []
    for year in sorted(years):
        if not blocks or year > blocks[-1][-1] + 1:
            blocks.append([])
        blocks[-1].append(year)
    return blocks


def high_years(annual, share, start=FIRST, end=LAST):
    result = defaultdict(set)
    for year, top in top_by_year(annual, share=share, start=start, end=end).items():
        for actor in top:
            result[actor].add(year)
    return result


def lifespan_pairs(actors, annual, high, credits):
    by_movie = defaultdict(set)
    for (actor, _), movies in credits.items():
        for movie in movies:
            by_movie[movie].add(actor)
    shared = defaultdict(list)
    for movie, cast in by_movie.items():
        for pair in combinations(sorted(cast), 2):
            shared[pair].append(movie)

    results = {}
    for a, b in combinations(sorted(actors), 2):
        start = max(actors[a]["first_year"], actors[b]["first_year"])
        end = min(actors[a]["last_year"], actors[b]["last_year"])
        active = sorted(set(annual[a]) & set(annual[b]))
        first_common = [y for y in active if FIRST <= y <= LAST]
        require(not active or (start <= min(active) and max(active) <= end), f"Пересечение вне интервала: {a}, {b}")
        best = max(first_common, key=lambda y: (min(annual[a][y], annual[b][y]), -y), default=None)
        results[a, b] = dict(start=start if end >= start else None, end=end if end >= start else None,
                             span=max(0, end - start + 1), active=active, display=first_common,
                             high=sorted(high[a] & high[b]),
                             debut_gap=abs(actors[a]["first_year"] - actors[b]["first_year"]),
                             generation_gap=abs(actors[a]["generation"] - actors[b]["generation"]),
                             shared=sorted(shared[a, b]), evidence=best)
    return results, by_movie


def network(actors, pairs, films, end=LAST, minimum=1):
    graph = {actor: set() for actor in actors}
    edges = {}
    for (a, b), item in pairs.items():
        movies = sorted((m for m in item["shared"] if FIRST <= films[m][0] <= end),
                        key=lambda m: (films[m][0], m))
        if len(movies) >= minimum:
            graph[a].add(b)
            graph[b].add(a)
            edges[a, b] = movies
    return graph, edges


def centrality(graph):
    # Алгоритм Брандеса для неориентированного графа без весов.
    result = dict.fromkeys(graph, 0.0)
    for source in sorted(graph):
        order, queue = [], deque([source])
        previous = defaultdict(list)
        count = Counter({source: 1})
        distance = {source: 0}
        while queue:
            node = queue.popleft()
            order.append(node)
            for neighbor in sorted(graph[node]):
                if neighbor not in distance:
                    distance[neighbor] = distance[node] + 1
                    queue.append(neighbor)
                if distance[neighbor] == distance[node] + 1:
                    count[neighbor] += count[node]
                    previous[neighbor].append(node)
        dependency = Counter()
        for node in reversed(order):
            for predecessor in previous[node]:
                dependency[predecessor] += count[predecessor] / count[node] * (1 + dependency[node])
            if node != source:
                result[node] += dependency[node]
    maximum = (len(graph) - 1) * (len(graph) - 2)
    return {actor: value / maximum for actor, value in result.items()}


def bridges(actors, graph, edges):
    between = centrality(graph)
    result = {}
    for actor, connected in graph.items():
        generation = actors[actor]["generation"]
        cross = [other for other in connected if actors[other]["generation"] != generation]
        genres = {actors[other]["generation"] for other in cross}
        titles = {m for other in cross for m in edges[tuple(sorted((actor, other)))]}
        result[actor] = (len(connected), len(genres), len(titles),
                         max((abs(generation - other) for other in genres), default=0), between[actor])
    return result


def shortest_paths(graph, source):
    paths = {source: [source]}
    queue = deque([source])
    while queue:
        node = queue.popleft()
        for other in sorted(graph[node]):
            if other not in paths:
                paths[other] = paths[node] + [other]
                queue.append(other)
    return paths


def components(graph):
    unvisited = set(graph)
    result = []
    while unvisited:
        group = set(shortest_paths(graph, min(unvisited)))
        unvisited -= group
        result.append(group)
    return sorted(result, key=lambda group: (-len(group), min(group)))


def rank(values):
    result = [0.0] * len(values)
    order = sorted(range(len(values)), key=values.__getitem__)
    start = 0
    while start < len(order):
        stop = start + 1
        while stop < len(order) and values[order[stop]] == values[order[start]]:
            stop += 1
        for index in order[start:stop]:
            result[index] = (start + stop - 1) / 2
        start = stop
    return result


def rho(x, y):
    return stats.correlation(rank(x), rank(y))


def compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def quantify_generations(actors, annual):
    shares, active = group_by_year(actors, annual)
    leaders = top_by_year(annual, limit=10)
    flow = []
    for year in range(FIRST + 1, LAST + 1):
        previous, current = shares[year - 1], shares[year]
        distance = sum(abs(previous.get(g, 0) - current.get(g, 0))
                       for g in previous.keys() | current.keys()) / 2
        flow.append((year, distance, len(leaders[year - 1] & leaders[year])))
    groups, rank_rows = [], []
    for generation in sorted({record["generation"] for record in actors.values()}):
        members = [actor for actor in actors if actors[actor]["generation"] == generation]
        appearances = {year: (cohorts[generation], shares[year][generation])
                       for year, cohorts in active.items() if cohorts[generation]}
        cohort_years = sorted(appearances)
        peak = max(cohort_years, key=lambda y: (appearances[y][1], -y))
        year_count = max(appearances[y][0] for y in cohort_years)
        horizon = max(LAST - actors[actor]["first_year"] + 1 for actor in members)
        groups.append((generation, len(members), min(actors[a]["first_year"] for a in members),
                       max(actors[a]["last_year"] for a in members), len(cohort_years),
                       year_count, peak, appearances[peak][1], horizon))
        rank_rows.append((generation, sum(bool(set(top) & set(members)) for top in leaders.values())))
    cohort_overlap = []
    for a, b in combinations([row[0] for row in groups], 2):
        together = [year for year, cohorts in active.items() if cohorts[a] and cohorts[b]]
        if together:
            cohort_overlap.append((a, b, tuple(together)))
    strength = {year: max(share, key=lambda g: (share[g], -g)) for year, share in shares.items()}
    segments = []
    for year, winner in strength.items():
        if segments and segments[-1][2] == winner:
            segments[-1] = (segments[-1][0], year, winner)
        else:
            segments.append((year, year, winner))
    return groups, rank_rows, cohort_overlap, flow, segments, active


def dominance(actors, annual):
    rows = []
    for end, follow in ((2026, 20), (2025, 20), (2025, 15)):
        for share in (.25, .10):
            # В этой проверке отсечение применяется к наблюдениям, AII остаётся исходным.
            high = high_years(annual, share, end=end)
            spans = [
                (actor, row["first_year"], max(
                    map(len, consecutive(y for y in high[actor] if row["first_year"] <= y < row["first_year"] + follow)),
                    default=0,
                ))
                for actor, row in actors.items() if FIRST <= row["first_year"] <= end - follow + 1
            ]
            cohorts = [
                [duration for _, start, duration in spans if left <= start <= right]
                for left, right in ((FIRST, 1959), (1960, 1979), (1980, LAST))
            ]
            require(all(len(s) > 1 for s in cohorts), "Недостаточно актёров с одинаковым окном наблюдения")
            rows.append((end, follow, share, *(f"{stats.median(s):g} ({len(s)})".replace(".", ",") for s in cohorts),
                         rho([s[1] for s in spans], [s[2] for s in spans])))
    return rows


def trajectory_details(actors, annual, high, stricter):
    details = {}
    for actor, trajectory in annual.items():
        years = sorted(trajectory)
        display = [year for year in years if FIRST <= year <= LAST]
        transitions = [(y0, y1, trajectory[y1] - trajectory[y0])
                       for y0, y1 in zip(display, display[1:]) if y1 == y0 + 1]
        gaps = [(y0, y1, y1 - y0 - 1) for y0, y1 in zip(display, display[1:]) if y1 - y0 > 1]
        peaks = [max(group, key=lambda y: (trajectory[y], -y)) for group in consecutive(high[actor])
                 if any(y in stricter[actor] for y in group)]
        # Каждый следующий пик отделён как минимум тремя календарными годами от предыдущего.
        separated = []
        for year in peaks:
            if not separated or year - separated[-1] >= 3:
                separated.append(year)
        peaks = separated
        long_runs = consecutive(high[actor])
        display_runs = [row for row in long_runs if row[-1] <= 2025] + [
            [y for y in row if y <= 2025] for row in long_runs if row[-1] == 2026
        ]
        details[actor] = dict(
            span=years[-1] - years[0] + 1,
            years=len(years), peak=max(display, key=lambda y: (trajectory[y], -y)),
            run=max(long_runs, key=lambda r: (len(r), -r[0]), default=[]),
            run_no2026=max(map(len, display_runs), default=0),
            strict_run=max(map(len, consecutive(stricter[actor])), default=0),
            rise=max(transitions, key=lambda row: (row[2], -row[0]), default=None),
            fall=min(transitions, key=lambda row: (row[2], row[0]), default=None),
            gap=max(gaps, key=lambda row: (row[2], -row[0]), default=None),
            peaks=peaks,
            periods=json.loads(actors[actor]["period_ranks"]),
        )
    return details


def correlation_rows(actors, metrics):
    columns = ("Соседи", "Другие поколения", "Межпоколенческие фильмы", "Дальность", "Посредничество")
    rows = []
    ids = sorted(actors)
    spans = [actors[a]["career_span_years"] for a in ids]
    active = [actors[a]["active_years"] for a in ids]
    films = [actors[a]["career_films"] for a in ids]
    for i, label in enumerate(columns):
        values = [metrics[a][i] for a in ids]
        rows.append((label, rho(values, spans), rho(values, active), rho(values, films)))
    return rows


def connections(path, actors, pairs, films, credits):
    columns = ("actor_a_id", "actor_b_id", "generation_a", "generation_b", "debut_gap_years",
               "generation_gap_years", "interval_start", "interval_end", "interval_years",
               "common_active_count", "common_active_years", "common_display_count", "common_display_years",
               "common_high_aii_count", "common_high_aii_years", "evidence_year",
               "evidence_a_movie_id", "evidence_b_movie_id", "shared_total_count", "shared_display_count", "shared_movies")
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(columns)
        for (a, b), item in pairs.items():
            shared = sorted(item["shared"], key=lambda m: (films[m][0], m))
            year = item["evidence"]
            evidence = [min(credits[i, year]) if year is not None else "" for i in (a, b)]
            writer.writerow((
                a, b, actors[a]["generation"], actors[b]["generation"], item["debut_gap"],
                item["generation_gap"], item["start"], item["end"], item["span"],
                len(item["active"]), compact(item["active"]), len(item["display"]), compact(item["display"]),
                len(item["high"]), compact(item["high"]), year, *evidence, len(shared),
                sum(FIRST <= films[m][0] <= LAST for m in shared),
                compact([dict(movie_id=m, release_year=films[m][0], title=films[m][1]) for m in shared]),
            ))


def markdown(headers, records):
    def cell(value):
        if isinstance(value, float):
            value = f"{value:.3f}".replace(".", ",")
        return str(value).replace("|", "&#124;").replace("\n", " ") if value is not None else "—"
    return "\n".join("| " + " | ".join(cell(v) for v in row) + " |"
                     for row in (headers, ["---"] * len(headers), *records))


def percent(value):
    return f"{100 * value:.1f}".replace(".", ",") + "%"


def number(value):
    return f"{value:,}".replace(",", " ")


def pick(options, key):
    return max(options, key=key)


def build_insights(actors, annual, credits, films, pairs, graph, edges, bridge, repeated,
                   generations, paths_data, trajectory, localization):
    bank = {}

    def actor(actor_id):
        row = actors[actor_id]
        return f"{row['actor_name'] or actor_id} (`{actor_id}`, поколение {row['generation']}-х)"

    def pair_label(pair):
        return " и ".join(map(actor, pair))

    def movie(movie_id):
        year, title, _ = films[movie_id]
        return f"«{title}» (`{movie_id}`, {year})"

    def film_in(actor_id, year):
        return movie(min(credits[actor_id, year]))

    def witnesses(pair, year):
        return f"{year}: " + " / ".join(film_in(a, year) for a in pair)

    def range_text(years):
        return ", ".join(str(a[0]) if len(a) == 1 else f"{a[0]}–{a[-1]}" for a in consecutive(years))

    def add(key, headline, evidence, method, caution, display):
        bank[key] = (headline, evidence, method, caution, display)

    cross = [(p, item) for p, item in pairs.items() if item["generation_gap"]]
    active_cross = [(p, item) for p, item in cross if item["display"]]
    distant, item = pick(active_cross, lambda x: (x[1]["generation_gap"], len(x[1]["display"]), x[1]["debut_gap"]))
    add("distant", "Семь десятилетий между поколениями, но общие годы релизов",
        f"{pair_label(distant)}. Между десятилетиями дебюта {item['generation_gap']} лет, "
        f"между первыми допустимыми релизами {item['debut_gap']}. Общие годы: {range_text(item['display'])}. "
        f"{witnesses(distant, item['evidence'])}. Совместных фильмов в наблюдаемой сети: {len(edges.get(distant, []))}.",
        "Наибольшая дистанция поколений среди пар с общим годом, затем число общих лет и точная разница дебютов.",
        "Год релиза не датирует съёмки.", "Соединить два потока засечками общих лет и показать отдельные фильмы каждого.")

    together, item = pick((x for x in active_cross if x[1]["generation_gap"] >= 20), lambda x: len(x[1]["display"]))
    add("together", "Общие годы складываются в десятилетия",
        f"У пары {pair_label(together)} допустимые релизы совпадают в {len(item['display'])} календарных годах. "
        f"Весь общий интервал: {item['start']}–{item['end']}. {witnesses(together, item['evidence'])}.",
        "Максимум пересечения множеств лет среди пар с разницей поколений минимум 20 лет.",
        "Пробелы внутри общего календарного интервала не входят в число совпавших лет.",
        "Выделить только реальные совпадения, оставив пробелы между ними.")

    empty, item = pick((x for x in cross if not x[1]["display"] and x[1]["span"]
                        and all(any(x[1]["start"] <= y <= x[1]["end"] for y in annual[a]) for a in x[0])),
                       lambda x: (x[1]["span"], x[1]["generation_gap"]))
    add("empty", "Интервалы пересекаются, годы с работами расходятся",
        f"{pair_label(empty)}. Общий интервал — {item['start']}–{item['end']} ({item['span']} лет), "
        f"общих лет с релизами в окне карты нет. Опорные фильмы в интервале: "
        + " / ".join(film_in(a, min(y for y in annual[a] if item['start'] <= y <= item['end']))
                     for a in empty) + ".",
        "Самое длинное пересечение интервалов разных поколений среди пар без общего года в окне карты.",
        "Отсутствие общего наблюдаемого года зависит от покрытия IMDb.",
        "Накладывать интервалы полупрозрачно, а релизы отмечать разными точками.")

    peaks_pair, item = pick((x for x in cross if x[1]["generation_gap"] >= 20), lambda x: len(x[1]["high"]))
    peak_year = max(item["high"], key=lambda y: (min(annual[a][y] for a in peaks_pair), -y))
    add("peaks_pair", "Пики экранной заметности совпадают через поколение",
        f"{pair_label(peaks_pair)} входят в верхний квартиль выборки в одни и те же годы "
        f"{len(item['high'])} раз ({range_text(item['high'])}). {witnesses(peaks_pair, peak_year)}.",
        "Максимум общих лет в верхнем квартиле среди пар с дистанцией поколений от 20 лет.",
        "Квартиль считается внутри выбранных активных актёров, а не всего IMDb.",
        "Подсветить только годы, в которых оба потока проходят квартильный порог.")

    repeat_pair = pick((p for p in edges if pairs[p]["generation_gap"]), lambda p: len(edges[p]))
    series = edges[repeat_pair]
    add("repeat", "Регулярное сотрудничество через границу поколений",
        f"{pair_label(repeat_pair)} делят **{len(series)} фильмов**. Первый — {movie(series[0])}, "
        f"последний — {movie(series[-1])}.",
        "Больше всего общих `movie_id` у пары разных поколений в 1929–2026 годах.",
        "Совместный кредит подтверждает фильм, но не общую сцену.",
        "Раскрыть самый плотный межпоколенческий мост в ленту из конкретных фильмов.")

    far_movie = pick((p for p in edges if p != repeat_pair),
                     lambda p: (pairs[p]["generation_gap"], pairs[p]["debut_gap"], len(edges[p])))
    add("far_movie", "Один фильм соединяет дебюты разных десятилетий",
        f"{pair_label(far_movie)}. Разница первых релизов {pairs[far_movie]['debut_gap']} лет, "
        f"дистанция поколений {pairs[far_movie]['generation_gap']}. Доказательство — {movie(edges[far_movie][0])}; "
        f"общих фильмов в сети {len(edges[far_movie])}.",
        "Максимальная дистанция поколений среди пар с общим фильмом, затем разница точных годов дебюта.",
        "Связь зафиксирована по одинаковому IMDb ID фильма.",
        "Дать клик по перемычке с годом фильма и двумя годовыми отметками дебюта.")

    lead_bridge = pick(actors, lambda a: (bridge[a][1], bridge[a][2], bridge[a][0]))
    distant_neighbors = sorted(graph[lead_bridge], key=lambda a: (actors[a]["generation"], a))
    examples = " и ".join(
        f"{actor(a)} через {movie(edges[tuple(sorted((a, lead_bridge)))][0])}"
        for a in (distant_neighbors[0], distant_neighbors[-1])
    )
    degree, cohorts, titles, span, betweenness = bridge[lead_bridge]
    tied = sum(metrics[1] == cohorts for metrics in bridge.values())
    add("bridge", "Мост к шести поколениям",
        f"{actor(lead_bridge)} связан с {degree} актёрами и {cohorts} другими поколениями через "
        f"{titles} разных межпоколенческих фильмов. Максимум поколений делят {tied} актёра. "
        f"Крайние поколения контактов: {examples}.",
        "Максимум числа других поколений среди прямых соседей, затем число разных межпоколенческих фильмов.",
        "Результат относится к сети выбранных актёров и чувствителен к числу зачтённых работ.",
        "При выборе актёра подсветить соседей по цветам поколений и показать фильмы для крайних контактов.")

    two_leader = pick(actors, lambda a: (repeated[a][1], repeated[a][4], repeated[a][0]))
    central = pick(actors, lambda a: bridge[a][4])
    witnesses_two = sorted((p for p in edges if two_leader in p and len(edges[p]) >= 2),
                           key=lambda p: (-len(edges[p]), p))[0]
    add("network_test", "Один общий фильм делает сеть заметно более связной",
        f"Лидер по посредничеству при одном общем фильме — {actor(central)} "
        f"({percent(bridge[central][4])} нормированного посредничества). При пороге два фильма "
        f"{actor(two_leader)} связан с {repeated[two_leader][1]} другими поколениями. "
        f"Подтверждённая повторная связь: {pair_label(witnesses_two)}, {movie(edges[witnesses_two][0])} "
        f"и {movie(edges[witnesses_two][1])}.",
        "Сравнение сети на одном и том же наборе актёров до и после удаления пар с единственным фильмом.",
        "Посредничество относится к кратчайшим маршрутам, а не к личным знакомствам.",
        "Дать переключатель между всеми подтверждёнными и повторными связями.")

    for key, chain, title, restriction in (
        ("chain", paths_data[0], "Отдалённые эпохи соединяет цепочка конкретных фильмов", ""),
        ("short_chain", paths_data[1], "Короткий маршрут через несколько поколений", " среди путей до трёх переходов"),
    ):
        linked_titles = [edges[tuple(sorted((a, b)))][0] for a, b in zip(chain, chain[1:])]
        generation_distance = abs(actors[chain[0]]["generation"] - actors[chain[-1]]["generation"])
        years = [films[m][0] for m in linked_titles]
        chronological = " Годы фильмов в этом маршруте возрастают." if years == sorted(set(years)) else ""
        add(key, title,
            f"Поколения крайних актёров разделяют {generation_distance} лет. "
            + " → ".join(actor(a) for a in chain) + ". Рёбра: "
            + "; ".join(movie(m) for m in linked_titles) + "." + chronological,
            f"Кратчайший путь из {len(chain)-1} переходов для достижимой пары с максимальной дистанцией поколений{restriction}.",
            "Маршрут состоит из отдельных совместных кредитов. Каждый из них подтверждён фильмом.",
            "Раскрывать маршрут пошагово и подписывать год каждого фильма.")

    longest = pick(actors, lambda a: (trajectory[a]["span"], trajectory[a]["years"]))
    first, last = min(annual[longest]), max(annual[longest])
    add("longest", "Длина карьеры и число наблюдаемых лет расходятся",
        f"{actor(longest)} имеет интервал {first}–{last} ({trajectory[longest]['span']} года), "
        f"из них {trajectory[longest]['years']} с допустимыми релизами. "
        f"От {film_in(longest, first)} до {film_in(longest, last)}.",
        "Максимум между первым и последним допустимыми годами во всей выбранной траектории.",
        "Считаем релизы. Пробелы внутри интервала не подтверждают уход из профессии.",
        "Нарисовать интервал и отдельным слоем показать годы с кредитами.")

    sustained = pick(actors, lambda a: (len(trajectory[a]["run"]), trajectory[a]["strict_run"]))
    run = trajectory[sustained]["run"]
    add("sustained", "Устойчивость лидера видна по непрерывной серии",
        f"{actor(sustained)} находится в верхнем квартиле {len(run)} лет подряд ({run[0]}–{run[-1]}). "
        f"Самая длинная серия при верхнем дециле — {trajectory[sustained]['strict_run']}, "
        f"без 2026 года квартильная серия — {trajectory[sustained]['run_no2026']}. "
        f"Края серии: {film_in(sustained, run[0])} и {film_in(sustained, run[-1])}.",
        "Максимальная непрерывная серия календарных лет с высоким AII.",
        "Ужесточение квартильного порога может менять длительность серий.",
        "Показать длинную полосу лидирования с порогами квартиля и дециля.")

    comeback = pick((a for a in actors if trajectory[a]["gap"]), lambda a: trajectory[a]["gap"][2])
    y0, y1, gap = trajectory[comeback]["gap"]
    add("comeback", "Возвращение видно между двумя зарегистрированными релизами",
        f"У {actor(comeback)} пробел в релизной хронологии между {y0} и {y1} составляет {gap} лет. "
        f"Границы разрыва — {film_in(comeback, y0)} и {film_in(comeback, y1)}.",
        "Наибольший наблюдаемый разрыв между соседними годами релизов внутри 1929–2026.",
        "Пробел в IMDb нельзя считать доказанным перерывом в работе.",
        "Соединить крайние годы пунктиром, подписать оба фильма.")

    for kind, header, sign in [
        ("rise", "Самый большой подъём за два соседних года", 1),
        ("fall", "Самый большой спад за два соседних года", -1),
    ]:
        candidate = pick((a for a in actors if trajectory[a][kind]),
                         lambda a: sign * trajectory[a][kind][2])
        y0, y1, delta = trajectory[candidate][kind]
        add(kind, header,
            f"{actor(candidate)}. AII {annual[candidate][y0]:.1f} в {y0} и {annual[candidate][y1]:.1f} "
            f"в {y1}, изменение {delta:+.1f} пункта. Примеры: {film_in(candidate, y0)} и {film_in(candidate, y1)}.",
            "Крайняя разность AII в соседних календарных годах, имеющих релизы.",
            "AII нормирован внутри каждого года. Баллы меняются вместе с годовой совокупностью.",
            "Показать перелом потока и фильм по обе стороны от него.")

    repeated_peaks = pick(actors, lambda a: (len(trajectory[a]["peaks"]), trajectory[a]["years"]))
    peaks = trajectory[repeated_peaks]["peaks"]
    require(len(peaks) >= 2, "Нет подтверждённых повторных пиков")
    add("multi_peak", "У одной карьеры бывает несколько отдельных вершин",
        f"{actor(repeated_peaks)} имеет {len(peaks)} выраженных пиков. Годы максимумов: {range_text(peaks)}. "
        f"Две опоры: {film_in(repeated_peaks, peaks[0])} и {film_in(repeated_peaks, peaks[-1])}.",
        "Квартильные серии с хотя бы одним децильным годом, локальные максимумы разделены минимум тремя годами.",
        "Число пиков зависит от выбранных порогов и полноты траектории.",
        "Поставить отметки на нескольких вершинах одного потока.")

    highest = pick(actors, lambda a: annual[a][trajectory[a]["peak"]])
    peak_year = trajectory[highest]["peak"]
    title = film_in(highest, peak_year)
    add("peak", "Наивысший годовой AII в выборке",
        f"{actor(highest)} в {peak_year} году достиг AII {annual[highest][peak_year]:.2f}. "
        f"Допустимых релизов в этом году — {len(credits[highest, peak_year])}. Один из них — {title}.",
        "Максимум AII среди всех наблюдаемых строк выборки за 1929–2026 годы.",
        "Скор рассчитан по всем фильмам данного года. Приведённый фильм подтверждает кредит.",
        "Подписать вершину потока и раскрыть список релизов этого года.")

    recurrent = pick(actors, lambda a: (len(trajectory[a]["periods"]), -actors[a]["best_rank"]))
    qualification = ", ".join(f"{r['period_start']}–{r['period_end']} (место {r['rank']})"
                              for r in trajectory[recurrent]["periods"])
    add("recurrent", "Дебютное поколение и периоды высокого влияния расходятся",
        f"{actor(recurrent)} входит в топ-10 нескольких периодов: {qualification}. "
        f"Первый допустимый релиз — {film_in(recurrent, min(annual[recurrent]))}.",
        "Максимум числа периодов отбора, затем лучшее зафиксированное место.",
        "Десятилетие дебюта определяется по первому допустимому релизу, попадание в топ — по периодическому AII.",
        "Рядом с цветом поколения показать отметки периодов отбора.")

    groups, rank_rows, overlaps, flow, segments, active = generations
    young, older, common = pick(overlaps, lambda row: len(row[2]))
    representative_year = common[len(common)//2]
    witnesses_g = [pick((a for a in actors if actors[a]["generation"] == g and representative_year in annual[a]),
                        lambda a: annual[a][representative_year]) for g in (young, older)]
    add("cohorts", "Поколения долго живут на одной шкале",
        f"Самое долгое сосуществование — у поколений {young}-х и {older}-х: **{len(common)} лет** "
        f"с допустимыми релизами участников обоих поколений. В {representative_year} году примеры — "
        + " и ".join(f"{actor(a)} с релизом {film_in(a, representative_year)}" for a in witnesses_g) + ".",
        "Пересечение годовых множеств двух поколений в окне карты.",
        "Присутствие считается по выборке и может подтверждаться разными актёрами в разные годы.",
        "Обвести область совместного присутствия двух цветовых групп.")

    highest_year, distance, retained = pick(flow, lambda r: r[1])
    lead_start = next(seg[2] for seg in segments if seg[0] <= highest_year - 1 <= seg[1])
    lead_end = next(seg[2] for seg in segments if seg[0] <= highest_year <= seg[1])
    generation_witnesses = [
        pick((a for a in actors if actors[a]["generation"] == g and y in annual[a]), lambda a: annual[a][y])
        for g, y in ((lead_start, highest_year - 1), (lead_end, highest_year))
    ]
    add("shift", "Самый заметный годовой сдвиг поколений",
        f"Переход {highest_year-1} → {highest_year} сдвигает доли поколений на {percent(distance)} по метрике "
        f"полной вариации. В годовом топ-10 остаются {retained} актёров. Представители ведущих поколений: "
        + " и ".join(actor(a) for a in generation_witnesses) + ".",
        "Максимум половины суммы модулей годовых изменений долей AII поколений.",
        "Сдвиг описывает относительные доли AII и выбранную совокупность.",
        "Дать сопоставить два соседних года и показать, какие цветовые доли изменились.")

    region_counts, language_counts = localization
    if region_counts:
        notable = pick(region_counts, lambda m: (region_counts[m], language_counts[m]))
        sample_actor = min(a for (a, y), titles in credits.items() if notable in titles)
        add("titles", "География альтернативных названий шире, чем сведения о производстве",
            f"В `title.akas` у фильма {movie(notable)} с кредитом {actor(sample_actor)} есть "
            f"{region_counts[notable]} разных непустых регионов и {language_counts[notable]} языковых кодов названий. "
            f"Оригинальное название — «{films[notable][2]}».",
            "Максимум числа уникальных кодов region на один выбранный фильм с допустимым кредитом.",
            "Регион и язык относятся к варианту названия. По ним нельзя установить страну производства или гражданство.",
            "Показать оригинальное название и число локализационных кодов без карты национальностей.")

    shortlist = ["distant", "empty", "far_movie", "repeat", "bridge", "chain", "comeback", "sustained", "cohorts"]
    return bank, shortlist


def chain_between_eras(actors, graph, max_steps=None):
    candidates = []
    for a in sorted(actors):
        for b, path in shortest_paths(graph, a).items():
            if a < b and len(path) >= 3 and (max_steps is None or len(path) - 1 <= max_steps):
                gap = abs(actors[a]["generation"] - actors[b]["generation"])
                diff = abs(actors[a]["first_year"] - actors[b]["first_year"])
                candidates.append((gap, -len(path), diff, path))
    return max(candidates)[-1]


def make_report(actors, annual, films, pairs, graph, edges, bridge, repeated, no2026,
                generations, pool, bank, shortlist, localization):
    def name(actor):
        return f"{actors[actor]['actor_name']} (`{actor}`)"

    groups, rank_rows, overlaps, flow, segments, active = generations
    rankings = dict(rank_rows)
    jointly_active = sum(bool(item["display"]) for item in pairs.values())
    overlap_without_activity = sum(bool(item["span"]) and not item["active"] for item in pairs.values())
    jointly_high = sum(bool(item["high"]) for item in pairs.values())
    jointly_before_2026 = sum(any(y < 2026 for y in item["display"]) for item in pairs.values())
    top_decile = high_years(annual, .10)
    jointly_strict = sum(bool(top_decile[a] & top_decile[b]) for a, b in pairs)
    joint_titles = {m for movies in edges.values() for m in movies}
    cross_edges = {pair for pair in edges if pairs[pair]["generation_gap"]}
    any_before_1929 = sum(any(films[m][0] < FIRST for m in item["shared"]) for item in pairs.values())
    graph_rows = []
    for label, (network_graph, network_edges, metrics) in [
        ("Все рёбра", (graph, edges, bridge)), ("Минимум два фильма", repeated),
        ("Без 2026 года", no2026),
    ]:
        lead = pick(actors, lambda a: metrics[a][4])
        graph_rows.append((label, len(network_edges), len(components(network_graph)),
                           len(components(network_graph)[0]), name(lead), metrics[lead][4]))
    graph_components = components(graph)
    bridge_rows = [(name(a), *bridge[a], repeated[2][a][1], no2026[2][a][1])
                   for a in sorted(actors, key=lambda a: (-bridge[a][1], -bridge[a][2], -bridge[a][4], a))[:10]]
    new_segments = [(a, b, g) for a, b, g in segments if a < LAST]
    historic = [row for row in flow if row[0] < LAST]
    abrupt = sum(distance >= .5 for _, distance, _ in flow)
    simultaneous = [len(cohorts) for cohorts in active.values()]
    renewal = []
    for start, end in ((1930, 1949), (1950, 1969), (1970, 1989), (1990, 2009), (2010, 2025), (2026, 2026)):
        subset = [row for row in flow if start <= row[0] <= end]
        renewal.append((f"{start}–{end}" if start != end else start, len(subset),
                        stats.median(r[2] for r in subset), stats.median(r[1] for r in subset)))
    trend_range = f"{min(row[-1] for row in pool):.3f}…{max(row[-1] for row in pool):.3f}".replace(".", ",")
    trend_supported = all(float(row[3].split()[0].replace(",", ".")) >
                          float(row[5].split()[0].replace(",", ".")) and row[-1] < 0 for row in pool)
    trend_result = "поддерживается во всех заданных проверках" if trend_supported else "не подтверждается устойчиво"
    cover_word = "поддерживается" if abrupt == 0 else "поддерживается лишь частично"
    no2026_intact = len(edges.keys() & no2026[1].keys())
    r_counts, l_counts = localization
    display_films = {m for m, f in films.items() if FIRST <= f[0] <= LAST}
    different_title = sum(bool(films[m][2]) and films[m][1] != films[m][2] for m in display_films)
    geographical_text = (
        f"Из {number(len(display_films))} фильмов выборки в окне карты у {number(different_title)} "
        f"основное название отличается от оригинального. "
    )
    if r_counts:
        geographical_text += (
            f"В `title.akas` найдено {number(len(r_counts))} этих фильмов. "
            f"У {number(sum(n >= 2 for n in r_counts.values()))} записаны хотя бы два различных непустых "
            f"кода региона, у {number(sum(n >= 2 for n in l_counts.values()))} — два разных кода языка названия. "
        )
    else:
        geographical_text += "Сводка по вариантам названий недоступна без локального `title.akas`. "
    geographical_text += (
        "Это признаки локализации названий. Гражданство, страну производства и фактическую географию "
        "проката по ним определить нельзя. Гипотеза о международной представленности производства остаётся непроверенной."
    )
    leader_episodes = markdown(["Первый год", "Последний год", "Ведущее поколение"],
                               [(a, b, f"{g}-е") for a, b, g in segments])
    summary = f"""# CINEMA HISTOMAP · содержательное исследование

В анализ вошла {len(actors)} актёрская траектория. Проверено {number(len(pairs))} пар. Банк состоит из {len(bank)} наблюдений, из них {len(shortlist)} выделены для будущего повествования. AII и выбранная совокупность взяты из проверенных CSV.

## Смена поколений

Выделено {len(groups)} поколений по десятилетиям первого допустимого релиза. В одном году присутствуют от {min(simultaneous)} до {max(simultaneous)} поколений, медиана — {stats.median(simultaneous):g}. Доля поколения считается от суммы AII активных актёров выбранной совокупности за год.

Гипотеза постепенного перехода {cover_word} по долям поколений. Медианный годовой сдвиг — **{percent(stats.median(r[1] for r in flow))}**, максимум — **{percent(max(r[1] for r in flow))}**, переходов с перераспределением хотя бы половины доли — {abrupt}. Медианный сдвиг до 2025 года включительно — {percent(stats.median(r[1] for r in historic))}. Число смен первого места по суммарному AII поколения — {len(segments)-1}, без 2026 года — {len(new_segments)-1}. Отдельный показатель обновления персон — число актёров, оставшихся в топ-10 в следующем году.

{markdown(["Поколение", "Актёров", "Первый релиз", "Последний релиз", "Лет присутствия в окне", "Пик числа активных",
            "Год пика доли AII", "Пик доли, %", "Самое длинное доступное окно, лет", "Лет в годовом топ-10"],
           [(*row[:7], 100*row[7], row[8], rankings[row[0]]) for row in groups])}

{markdown(["Период", "Годовых переходов", "Медиана оставшихся в топ-10", "Медиана сдвига, %"],
           [(era, n, retained, 100*shift) for era,n,retained,shift in renewal])}

<details>
<summary>Эпизоды лидерства поколений</summary>

{leader_episodes}

</details>

## Общие годы и совместные фильмы

У **{number(jointly_active)}** пар есть хотя бы один общий год с допустимыми релизами в окне карты, без 2026 года — у {number(jointly_before_2026)}. У **{number(overlap_without_activity)}** пар календарные интервалы пересекаются, но во всей доступной хронологии нет ни одного общего наблюдаемого года. Общее попадание в верхний квартиль хотя бы в одном году наблюдается у {number(jointly_high)} пар, в верхний дециль — у {number(jointly_strict)}. Хотя бы один совместный фильм в окне есть у **{len(edges)}** пар, всего **{len(joint_titles)}** уникальных фильмов. Межпоколенческих рёбер **{len(cross_edges)}**. У {any_before_1929} пар есть совместные фильмы до 1929 года, они сохранены отдельно от подсчёта сети карты.

Главная компонента содержит {len(graph_components[0])} актёров. Размеры всех компонент: {", ".join(str(len(c)) for c in graph_components)}. Без 2026 года сохраняются {no2026_intact} из {len(edges)} рёбер. Ребро подтверждает общий фильм по IMDb ID. По нему нельзя заключить, что актёры играли в одной сцене.

{markdown(["Сценарий", "Рёбер", "Компонент", "В крупнейшей", "Лидер посредничества", "Посредничество"], graph_rows)}

{markdown(["Актёр", "Соседей", "Других поколений", "Межпоколенческих фильмов",
            "Макс. дистанция поколений", "Посредничество", "Поколений при двух фильмах", "Поколений без 2026"],
           bridge_rows)}

{markdown(["Показатель моста", "ρ с длительностью интервала", "ρ с активными годами", "ρ с числом фильмов"],
           correlation_rows(actors, bridge))}

Корреляции описательные. Они показывают, насколько показатели моста связаны с объёмом наблюдаемой карьеры. Посредничество измерено по кратчайшим маршрутам внутри этой сети, а не всего IMDb.

## Карьерные пики и доминирование

В одинаковых 20-летних окнах от первого допустимого релиза результаты зависят от порога. Ранговая связь между годом дебюта и длиной самой длинной серии высокого AII по сценариям составляет {trend_range}. В цензурированной выборке вывод читается по сопоставимым окнам, а не по общим длинам наблюдаемых карьер.

{markdown(["Последний год", "Окно от первого релиза", "Доля лидеров",
            "Дебют 1929–1959, медиана (n)", "1960–1979, медиана (n)", "1980 и позже, медиана (n)", "ρ с годом дебюта"],
           [(end, size, percent(share), a, b, c, r) for end, size, share, a, b, c, r in pool])}

Гипотеза о сокращении периодов доминирования **{trend_result}**. В 20-летних окнах медианы для ранних и поздних дебютов совпадают при обоих порогах, а знаки корреляций различаются. Длина серий отражает относительное положение отобранных актёров.

## География названий

{geographical_text}

## Банк инсайтов

В список будущего повествования отобраны {len(shortlist)} наблюдений. Метки у заголовков отмечают этот список.
"""
    sections = []
    for index, (key, (headline, evidence, method, caution, display)) in enumerate(bank.items(), 1):
        chosen = f" · в повествование {shortlist.index(key)+1}" if key in shortlist else ""
        sections.append(f"### {index}. {headline}{chosen}\n\n{evidence}\n\n"
                        f"- **Расчёт.** {method}\n- **Ограничение.** {caution}\n- **Для Histomap.** {display}")
    return summary + "\n" + "\n\n".join(sections) + "\n"


def main():
    actors, annual, credits, films, regions, languages = load()
    high = high_years(annual, .25)
    stricter = high_years(annual, .10)
    pairs, _ = lifespan_pairs(actors, annual, high, credits)
    require(len(pairs) == math.comb(len(actors), 2), "Неполный набор пар")
    graph, edges = network(actors, pairs, films)
    bridge = bridges(actors, graph, edges)
    dense_graph, dense_edges = network(actors, pairs, films, minimum=2)
    truncated_graph, truncated_edges = network(actors, pairs, films, end=2025)
    repeated = dense_graph, dense_edges, bridges(actors, dense_graph, dense_edges)
    no2026 = truncated_graph, truncated_edges, bridges(actors, truncated_graph, truncated_edges)
    generations = quantify_generations(actors, annual)
    dominance_tests = dominance(actors, annual)
    paths = chain_between_eras(actors, graph), chain_between_eras(actors, graph, 3)
    trajectory = trajectory_details(actors, annual, high, stricter)
    bank, shortlist = build_insights(actors, annual, credits, films, pairs, graph, edges, bridge,
                                     repeated[2], generations, paths, trajectory, (regions, languages))
    require(set(shortlist) <= bank.keys() and 15 <= len(bank) <= 25, "Банк инсайтов неполон")
    report = make_report(actors, annual, films, pairs, graph, edges, bridge, repeated, no2026, generations,
                         dominance_tests, bank, shortlist, (regions, languages))
    with tempfile.TemporaryDirectory(prefix="histomap-exports-", dir=RESEARCH) as folder:
        draft = Path(folder)
        connections(draft / "connections.csv", actors, pairs, films, credits)
        (draft / "insights.md").write_text(report, encoding="utf-8")
        for filename in ("connections.csv", "insights.md"):
            (draft / filename).replace(RESEARCH / filename)
    print(f"{len(actors)} актёра, {len(pairs)} пар, {len(edges)} связей, {len(bank)} инсайтов.")


if __name__ == "__main__":
    main()
