# Расчёт AII, сравнение методик и отбор актёров по историческим периодам.
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path

import duckdb


def main():
    root = Path(__file__).resolve().parents[1]
    source = root / "data/clean/clean.csv"
    output = root / "research"
    if not source.is_file() or source.stat().st_size == 0:
        for script in ("data/raw/download.py", "data/clean/create_csv.py"):
            subprocess.run([sys.executable, str(root / script)], cwd=root, check=True)

    def sha256(path):
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    def sql_path(path):
        return "'" + str(path).replace("'", "''") + "'"

    def table(headers, records):
        def cell(value):
            if value is None:
                return "—"
            if isinstance(value, float):
                return f"{value:.3f}"
            return str(value).replace("|", "&#124;")
        return "\n".join("| " + " | ".join(map(cell, row)) + " |"
                         for row in [headers, ["---"] * len(headers), *records])

    def show(headers, records):
        print(table(headers, records))

    fingerprint = sha256(source)
    temp = tempfile.TemporaryDirectory(prefix="histomap-research-")
    db = duckdb.connect()
    db.execute("SET memory_limit='3GB'; SET threads=3; SET preserve_insertion_order=false")
    db.execute("SET temp_directory = " + sql_path(Path(temp.name) / "spill"))

    def rows(query, params=None):
        return db.execute(query, params or []).fetchall()

    def one(query, params=None):
        return db.execute(query, params or []).fetchone()

    csv = f"read_csv({sql_path(source)}, header=true, delim=',', all_varchar=true)"
    headers = [row[0] for row in rows(f"DESCRIBE SELECT * FROM {csv}")]
    assert headers == ["actor_id", "actor_name", "birth_year", "death_year", "movie_id",
                       "movie_title", "original_title", "release_year", "genres", "runtime_minutes",
                       "role_category", "characters", "rating", "num_votes", "credit_details"]
    db.execute(f"""
        CREATE TEMP TABLE credits AS
        SELECT actor_id, actor_name, movie_id, release_year::INTEGER AS yr,
               rating::DOUBLE AS rating, num_votes::BIGINT AS votes
        FROM {csv}
    """)
    counts = one("""
        SELECT count(*), count(DISTINCT (actor_id, movie_id)), count(DISTINCT actor_id),
               count(DISTINCT movie_id), min(yr), max(yr),
               count(*) FILTER (WHERE rating IS NULL), count(DISTINCT actor_id) FILTER (WHERE actor_name IS NULL),
               count(*) FILTER (WHERE actor_id IS NULL OR movie_id IS NULL OR yr IS NULL
                                 OR (rating IS NULL) <> (votes IS NULL)
                                 OR rating NOT BETWEEN 1 AND 10 OR votes <= 0)
        FROM credits
    """)
    assert (counts[:7] == (3913208, 3913208, 1313065, 507625, 1894, 2026, 1223215)
            and counts[-1] == 0), counts
    assert not one("""
        SELECT count(*) FROM (
            SELECT movie_id FROM credits GROUP BY movie_id
            HAVING count(DISTINCT (yr, rating, votes)) <> 1
        )
    """)[0]
    db.execute("""
        CREATE TEMP TABLE films AS
        SELECT movie_id, min(yr) AS yr, min(rating) AS rating, min(votes) AS votes
        FROM credits GROUP BY movie_id;
        CREATE TEMP TABLE careers AS
        SELECT actor_id, min(actor_name) AS actor_name, min(yr) AS first_year, max(yr) AS last_year,
               count(DISTINCT yr) AS active_years, count(*) AS career_films
        FROM credits GROUP BY actor_id;
    """)
    show(["Пар", "Уникальных пар", "Актёров", "Фильмов", "Мин. год", "Макс. год",
          "Пар без рейтинга", "ID без имени", "Некорректных строк"], [counts])
    print(f"SHA-256 входного CSV {fingerprint}")


    periods = [(1929, 1939), *( (year, year + 9) for year in range(1940, 2020, 10)), (2020, 2026)]
    db.execute("CREATE TEMP TABLE periods (start_year INTEGER, end_year INTEGER)")
    db.executemany("INSERT INTO periods VALUES (?, ?)", periods)
    period_eda = rows("""
        WITH spans AS (
            SELECT * FROM periods UNION ALL SELECT 1894, 1928
        ), title_counts AS (
            SELECT p.start_year, count(*) AS movies, count(f.rating) AS rated
            FROM spans p JOIN films f ON f.yr BETWEEN p.start_year AND p.end_year GROUP BY 1
        )
        SELECT p.start_year, p.end_year, f.movies, count(DISTINCT c.actor_id), f.rated,
               100.0 * f.rated / f.movies AS rated_pct
        FROM spans p JOIN credits c ON c.yr BETWEEN p.start_year AND p.end_year
        JOIN title_counts f USING (start_year) GROUP BY ALL ORDER BY 1
    """)
    annual = rows("""
        WITH actors AS (SELECT yr, count(DISTINCT actor_id) AS actors FROM credits GROUP BY 1)
        SELECT yr, count(*), max(actors), count(rating), 100.0 * count(rating) / count(*)
        FROM films JOIN actors USING (yr) GROUP BY 1 ORDER BY 1
    """)
    career_eda = rows("""
        SELECT 'Интервал, лет', min(last_year-first_year+1),
               quantile_cont(last_year-first_year+1, 0.5), quantile_cont(last_year-first_year+1, 0.95),
               quantile_cont(last_year-first_year+1, 0.99), max(last_year-first_year+1)
        FROM careers
        UNION ALL SELECT 'Активных лет', min(active_years), quantile_cont(active_years, 0.5),
               quantile_cont(active_years, 0.95), quantile_cont(active_years, 0.99), max(active_years)
        FROM careers
    """)
    film_eda = rows("""
        SELECT 'Рейтинг', min(rating), quantile_cont(rating, 0.5), quantile_cont(rating, 0.95),
               quantile_cont(rating, 0.99), max(rating) FROM films
        UNION ALL SELECT 'Голоса', min(votes), quantile_cont(votes, 0.5), quantile_cont(votes, 0.95),
               quantile_cont(votes, 0.99), max(votes) FROM films
    """)
    show(["С", "По", "Фильмов", "Уникальных актёров", "С рейтингом", "С рейтингом, %"], period_eda)
    show(["Год", "Фильмов", "Активных актёров", "С рейтингом", "С рейтингом, %"], annual)
    show(["Показатель", "Мин.", "Медиана", "P95", "P99", "Макс."], career_eda + film_eda)


    vote_prior = one("SELECT median(votes) FROM films")[0]
    db.execute(f"""
        CREATE TEMP TABLE film_components AS
        WITH annual AS (
            SELECT yr, avg(rating::DECIMAL(3,1)) AS yr_rating,
                   quantile_cont(ln(1 + votes), 0.99) AS cap99
            FROM films WHERE votes IS NOT NULL GROUP BY yr
        )
        SELECT f.movie_id, f.rating, ln(1 + f.votes) AS log_votes,
               CASE WHEN votes IS NOT NULL THEN least(ln(1 + f.votes), a.cap99) END AS capped,
               CASE WHEN f.rating IS NOT NULL
                    THEN a.yr_rating + f.votes / (f.votes + {vote_prior}) * (f.rating - a.yr_rating)
               END AS adjusted,
               hash('rating-mask-v1' || f.movie_id) % 5 <> 0 AS keep_rated
        FROM films f LEFT JOIN annual a USING (yr);

        CREATE TEMP TABLE features AS
        SELECT c.actor_id, c.yr, count(*)::INTEGER AS num_films,
               count(f.rating)::INTEGER AS rated_films,
               avg(f.capped::DECIMAL(18,9)) AS att, avg(f.adjusted::DECIMAL(18,9)) AS qual, avg(f.log_votes::DECIMAL(18,9)) AS att_uncapped,
               sum(f.log_votes::DECIMAL(18,9)) AS att_sum, median(f.rating) AS qual_median,
               avg(f.capped::DECIMAL(18,9)) FILTER (WHERE f.keep_rated) AS att_mask,
               avg(f.adjusted::DECIMAL(18,9)) FILTER (WHERE f.keep_rated) AS qual_mask
        FROM credits c JOIN film_components f USING (movie_id) GROUP BY c.actor_id, c.yr
    """)
    feature_stats = one("""
        SELECT count(*), count(*) FILTER (WHERE rated_films = 0), sum(num_films), max(num_films),
               count(*) FILTER (WHERE yr BETWEEN 1929 AND 2026)
        FROM features
    """)
    assert feature_stats[2] == counts[0]
    mask_stats = one("SELECT count(rating), count(rating) FILTER (WHERE NOT keep_rated) FROM film_components")
    show(["Актёр × год", "Без оценённых фильмов", "Пар актёр — фильм", "Макс. фильмов в год", "Строк 1929–2026"],
         [feature_stats])
    print(f"Порог сглаживания рейтинга {vote_prior:g} голосов. Маскировано {mask_stats[1]:,} из {mask_stats[0]:,} оценённых фильмов.")


    # Связь между компонентами измеряем внутри года.
    raw_corr = rows("""
        WITH by_year AS (
            SELECT yr, corr(ln(1 + num_films), att) AS r_mean,
                   corr(ln(1 + num_films), ln(1 + att_sum)) AS r_sum,
                   corr(att, qual) AS r_quality, corr(ln(1 + num_films), qual) AS r_activity_quality,
                   corr(ln(1 + num_films), att_uncapped) AS r_uncapped
            FROM features WHERE yr >= 1929 GROUP BY yr
        )
        SELECT p.start_year, p.end_year, median(r_mean), median(r_sum), median(r_quality),
               median(r_activity_quality), median(r_uncapped)
        FROM by_year y JOIN periods p ON y.yr BETWEEN p.start_year AND p.end_year GROUP BY 1, 2 ORDER BY 1
    """)
    show(["С", "По", "Активность / среднее голосов", "Активность / сумма голосов",
          "Внимание / качество", "Активность / качество", "Активность / среднее без P99"], raw_corr)

    metrics = {"num_films": "activity", "att": "attention", "qual": "quality",
               "att_uncapped": "attention_uncapped", "att_sum": "attention_sum",
               "qual_median": "quality_median", "att_mask": "attention_mask", "qual_mask": "quality_mask"}
    percentiles = []
    for raw, component in metrics.items():
        percentiles.append(f"""
            CASE WHEN {raw} IS NOT NULL THEN coalesce(
                (rank() OVER (PARTITION BY yr ORDER BY {raw} NULLS LAST)
                 + (count(*) OVER (PARTITION BY yr, {raw}) - 1) / 2.0 - 1)
                / nullif(count({raw}) OVER (PARTITION BY yr) - 1, 0), 0.5)
            END AS {component}
        """)
    db.execute(f"CREATE TEMP TABLE ranked AS SELECT actor_id, yr, {', '.join(percentiles)} FROM features")
    robust_scale = []
    for raw, component in list(metrics.items())[:3]:
        q05 = f"quantile_cont({raw}, 0.05) OVER (PARTITION BY yr)"
        q95 = f"quantile_cont({raw}, 0.95) OVER (PARTITION BY yr)"
        robust_scale.append(f"""
            CASE WHEN {raw} IS NULL THEN NULL
                 WHEN {q95} = {q05} THEN 0.5
                 ELSE greatest(0.0, least(1.0, ({raw} - {q05}) / ({q95} - {q05})))
            END AS {component}
        """)
    db.execute(f"CREATE TEMP TABLE robust AS SELECT actor_id, yr, {', '.join(robust_scale)} FROM features")
    assert one("""
        SELECT count(*) FROM ranked
        WHERE activity NOT BETWEEN 0 AND 1 OR attention NOT BETWEEN 0 AND 1 OR quality NOT BETWEEN 0 AND 1
    """)[0] == 0


    weights = {
        "Стартовые": (0.4, 0.4, 0.2),
        "Активность": (0.5, 0.3, 0.2),
        "Внимание": (0.3, 0.5, 0.2),
        "Равные": (1/3, 1/3, 1/3),
    }

    def aii(weight, activity="activity", attention="attention", quality="quality", neutral=0.5):
        wa, wt, wq = weight
        return (f"100 * ({wa} * {activity} + {wt} * coalesce({attention}, {neutral})"
                f" + {wq} * coalesce({quality}, {neutral}))")

    def period_tops(score_table, score_column, limit=20):
        return rows(f"""
            SELECT period, actor_id, place FROM (
                SELECT period, actor_id, row_number() OVER (
                    PARTITION BY period ORDER BY round({score_column}, 10) DESC, active DESC, actor_id
                ) AS place
                FROM {score_table}
            ) WHERE place <= {limit} ORDER BY period, place
        """)

    def period_sets(top):
        result = {start: set() for start, _ in periods}
        for period, actor_id, place in top:
            result[period].add(actor_id)
        return result

    def overlap(left, right):
        return sum(len(left[p] & right[p]) / len(left[p]) for p in left) / len(left)

    weight_expressions = []
    for i, weight in enumerate(weights.values()):
        for suffix, att, qual in [
            ("base", "attention", "quality"),
            ("mask", "attention_mask", "quality_mask"),
            ("uncapped", "attention_uncapped", "quality"),
        ]:
            weight_expressions.append(f"sum({aii(weight, attention=att, quality=qual)}) AS w{i}_{suffix}")
    db.execute(f"""
        CREATE TEMP TABLE weight_periods AS
        SELECT p.start_year AS period, actor_id, count(*) AS active, {', '.join(weight_expressions)}
        FROM ranked r JOIN periods p ON r.yr BETWEEN p.start_year AND p.end_year GROUP BY 1, 2
    """)
    weight_tops = [
        {suffix: period_sets(period_tops("weight_periods", f"w{i}_{suffix}", 10))
         for suffix in ("base", "mask", "uncapped")}
        for i in range(len(weights))
    ]
    weight_diagnostics = []
    for (name, weight), tops in zip(weights.items(), weight_tops):
        masked = overlap(tops["base"], tops["mask"])
        uncapped = overlap(tops["base"], tops["uncapped"])
        reference = overlap(weight_tops[0]["base"], tops["base"])
        weight_diagnostics.append((name, " / ".join(f"{100*w:.1f}" for w in weight),
                                   reference, masked, uncapped, (masked + uncapped) / 2))
    best = max(weight_diagnostics, key=lambda row: row[-1])
    chosen_name = weight_diagnostics[0][0] if best[-1] - weight_diagnostics[0][-1] <= .02 else best[0]
    chosen_weight = weights[chosen_name]
    show(["Вариант", "Веса, %", "Топ-10 со стартом", "При маскировании", "Без P99", "Средняя устойчивость"],
         weight_diagnostics)
    print(f"Выбран вариант «{chosen_name}»")


    wa, wt, wq = chosen_weight
    db.execute(f"""
        CREATE TEMP TABLE scores AS
        SELECT r.actor_id, r.yr, f.num_films, f.rated_films, f.att AS attention_raw, f.qual AS quality_raw,
               r.activity, coalesce(r.attention, 0.5) AS attention,
               coalesce(r.quality, 0.5) AS quality, r.attention IS NULL AS missing_rating_components,
               {aii(chosen_weight, 'r.activity', 'r.attention', 'r.quality')} AS aii,
               {aii(chosen_weight, 'r.activity', 'r.attention_sum', 'r.quality')} AS sum_attention,
               {aii(chosen_weight, 'r.activity', 'r.attention_uncapped', 'r.quality')} AS uncapped,
               {aii(chosen_weight, 'r.activity', 'r.attention', 'r.quality_median')} AS median_rating,
               {aii(chosen_weight, 'b.activity', 'b.attention', 'b.quality')} AS winsor_scale,
               {aii(chosen_weight, 'r.activity', 'r.attention_mask', 'r.quality_mask')} AS masked,
               {aii(chosen_weight, 'r.activity', 'r.attention', 'r.quality', neutral=.25)} AS missing_low,
               CASE WHEN r.attention IS NULL THEN 100 * r.activity
                    ELSE {aii(chosen_weight, 'r.activity', 'r.attention', 'r.quality')}
               END AS available_only
        FROM ranked r JOIN features f USING (actor_id, yr) JOIN robust b USING (actor_id, yr)
    """)
    assert one("""
        SELECT count(*) FROM scores WHERE aii IS NULL OR aii NOT BETWEEN 0 AND 100.00000001
           OR (rated_films = 0) <> missing_rating_components
    """)[0] == 0
    assert one("SELECT count(*) FROM scores")[0] == feature_stats[0]

    diagnostic_columns = {
        "sum_attention": "Сумма логарифмов голосов",
        "uncapped": "Без P99",
        "median_rating": "Медиана исходных оценок",
        "winsor_scale": "Линейная шкала P05–P95",
        "masked": "Маскирование оценённых фильмов",
        "missing_low": "Ранг 0,25 при пропуске",
        "available_only": "Перевзвешивание по наличию",
    }
    extra_sums = ", ".join(f"sum({column}) AS {column}" for column in diagnostic_columns)
    db.execute(f"""
        CREATE TEMP TABLE period_scores AS
        SELECT p.start_year AS period, actor_id, count(*) AS active,
               sum(aii)/(p.end_year-p.start_year+1) AS score,
               count(*)::DOUBLE/(p.end_year-p.start_year+1) AS presence,
               avg(aii) AS active_average, max(aii) AS peak, list_avg(max(aii, 3)) AS top3,
               {extra_sums}
        FROM scores s JOIN periods p ON s.yr BETWEEN p.start_year AND p.end_year
        GROUP BY p.start_year, p.end_year, actor_id
    """)
    top_base = period_sets(period_tops("period_scores", "score", 10))

    def annual_tops(column):
        return rows(f"""
            SELECT yr, actor_id FROM scores WHERE yr >= 1929
            QUALIFY row_number() OVER (PARTITION BY yr ORDER BY round({column}, 10) DESC, actor_id) <= 10
        """)

    base_year_tops = set(annual_tops("aii"))
    film_year_tops = set(annual_tops("num_films"))
    film_count_overlap = len(base_year_tops & film_year_tops) / len(base_year_tops)
    activity_aii_corr = rows("""
        WITH by_year AS (
            SELECT yr, corr(ln(1 + num_films), aii) AS association
            FROM scores WHERE yr >= 1929 GROUP BY yr
        )
        SELECT p.start_year, p.end_year, median(y.association)
        FROM by_year y JOIN periods p ON y.yr BETWEEN p.start_year AND p.end_year
        GROUP BY 1, 2 ORDER BY 1
    """)
    show(["С", "По", "Медианная корреляция логарифма количества работ и AII"], activity_aii_corr)
    print(f"Пересечение годовых топ-10 AII и числа работ: {film_count_overlap:.1%}")

    diagnostics = []
    for column, label in diagnostic_columns.items():
        comparable = period_sets(period_tops("period_scores", column, 10))
        per_era = [len(top_base[p] & comparable[p]) / 10 for p, _ in periods]
        annual_other = set(annual_tops(column))
        early = {row for row in base_year_tops if row[0] <= 1959}
        modern = {row for row in base_year_tops if row[0] >= 2000}
        diagnostics.append((label, len(base_year_tops & annual_other) / len(base_year_tops),
                            len(early & annual_other) / len(early), len(modern & annual_other) / len(modern),
                            overlap(top_base, comparable), min(per_era), per_era[-1]))
    aggregation = [
        (label, overlap(top_base, period_sets(period_tops("period_scores", column, 10))))
        for column, label in [("active_average", "Средний AII в наблюдаемые годы"), ("peak", "Лучший наблюдаемый год"),
                              ("top3", "Среднее до трёх лучших наблюдаемых лет"), ("presence", "Доля лет с кредитами")]
    ]
    coverage_era = rows("""
        WITH correlations AS (
            SELECT yr, corr(activity, attention) AS r_attention,
                   corr(activity, quality) AS r_quality, corr(attention, quality) AS r_tq
            FROM scores WHERE NOT missing_rating_components GROUP BY 1
        ), coverage AS (
            SELECT p.start_year, count(*) AS n,
                   100.0 * count(*) FILTER (WHERE missing_rating_components) / count(*) AS missing,
                   avg(aii) FILTER (WHERE missing_rating_components) AS mean_missing,
                   avg(aii) FILTER (WHERE NOT missing_rating_components) AS mean_rated
            FROM scores s JOIN periods p ON s.yr BETWEEN p.start_year AND p.end_year GROUP BY 1
        )
        SELECT p.start_year, p.end_year, c.n, c.missing, c.mean_missing, c.mean_rated,
               median(r.r_attention), median(r.r_quality), median(r.r_tq)
        FROM periods p JOIN coverage c USING (start_year)
        JOIN correlations r ON r.yr BETWEEN p.start_year AND p.end_year GROUP BY ALL ORDER BY 1
    """)
    show(["Вариант", "Совпадение по годам", "По годам 1929–1959", "По годам 2000–2026",
          "По периодам", "Мин. по периоду", "2020–2026"], diagnostics)
    show(["Агрегация", "Доля совпавших в топ-10"], aggregation)
    show(["С", "По", "Актёр × год", "Без рейтингов, %", "AII без рейтингов", "AII с рейтингами",
          "Активность / внимание", "Активность / качество", "Внимание / качество"], coverage_era)


    max_tops = period_tops("period_scores", "score", 20)
    db.execute("CREATE TEMP TABLE shortlist (period INTEGER, actor_id VARCHAR, place INTEGER)")
    db.executemany("INSERT INTO shortlist VALUES (?, ?, ?)", max_tops)

    selection_stats, period_mix, scenario_sets = [], {}, {}
    for limit in (5, 10, 15, 20):
        top = period_sets([(p, a, r) for p, a, r in max_tops if r <= limit])
        unique = set.union(*top.values())
        scenarios = [len(top[a] & top[b]) for i, a in enumerate(top) for b in list(top)[i+1:]]
        active = rows("""
            WITH selected AS (SELECT DISTINCT actor_id FROM shortlist WHERE place <= ?)
            SELECT s.yr, count(t.actor_id) AS active
            FROM scores s LEFT JOIN selected t USING (actor_id)
            WHERE s.yr BETWEEN 1929 AND 2026 GROUP BY 1 ORDER BY 1
        """, [limit])
        periods_covered = sum(bool(group) for group in top.values())
        active_count = [n for _, n in active]
        concentration = rows("""
            WITH selected AS (SELECT DISTINCT actor_id FROM shortlist WHERE place <= ?),
            yearly AS (
                SELECT s.yr, count(t.actor_id) AS active,
                       sum(s.aii) FILTER (WHERE t.actor_id IS NOT NULL) AS covered_aii, sum(s.aii) AS total_aii
                FROM scores s LEFT JOIN selected t USING (actor_id) GROUP BY 1
            )
            SELECT p.start_year, p.end_year, max(y.active), median(y.active)::DOUBLE,
                   100.0 * sum(y.covered_aii) / sum(y.total_aii)
            FROM yearly y JOIN periods p ON y.yr BETWEEN p.start_year AND p.end_year GROUP BY 1, 2 ORDER BY 1
        """, [limit])
        overall = one("""
            WITH selected AS (SELECT DISTINCT actor_id FROM shortlist WHERE place <= ?)
            SELECT 100.0 * sum(s.aii) FILTER (WHERE t.actor_id IS NOT NULL) / sum(s.aii)
            FROM scores s LEFT JOIN selected t USING (actor_id) WHERE s.yr BETWEEN 1929 AND 2026
        """, [limit])[0]
        multi = sum(sum(a in group for group in top.values()) > 1 for a in unique)
        selection_stats.append((limit, len(unique), periods_covered, sum(n > 0 for n in active_count),
                                min(active_count), max(active_count), overall, multi,
                                sum(n > 0 for n in scenarios), max(scenarios)))
        period_mix[limit] = concentration
        scenario_sets[limit] = unique

    # 10 мест на период дают полезный компромисс. Количество слотов не суммируется как число людей.
    selected_n = 10
    chosen = period_sets([(p, a, r) for p, a, r in max_tops if r <= selected_n])
    without_2026 = set(a for a, in rows("""
        SELECT actor_id FROM scores WHERE yr BETWEEN 2020 AND 2025 GROUP BY actor_id
        ORDER BY round(sum(aii) / 6, 10) DESC, count(*) DESC, actor_id LIMIT 10
    """))
    overlap_2026 = len(chosen[2020] & without_2026)
    union_without_2026 = set.union(without_2026, *(s for p, s in chosen.items() if p != 2020))
    overlap_2026_union = len(scenario_sets[10] & union_without_2026)
    n_sizes = list(scenario_sets)
    intersections = [(n, *(len(scenario_sets[n] & scenario_sets[m]) for m in n_sizes)) for n in n_sizes]
    period_names = [f"{a}–{b}" for a, b in periods]
    period_intersections = [(name, *(len(chosen[a] & chosen[b]) for b, _ in periods))
                            for name, (a, _) in zip(period_names, periods)]
    show(["Топ", "Уникальных", "Периодов", "Лет с покрытием", "Мин. активных", "Макс. активных",
          "Доля AII, %", "В нескольких периодах", "Пар периодов с пересечением", "Макс. пересечение"], selection_stats)
    show(["Топ", *(f"Топ-{n}" for n in n_sizes)], intersections)
    show(["Период", *period_names], period_intersections)
    for limit, mixes in period_mix.items():
        print(f"Топ-{limit}. Присутствие объединённой выборки по периодам")
        show(["С", "По", "Пик активных", "Медиана активных", "Доля AII, %"], mixes)
    print(f"Исключение 2026: {overlap_2026}/10 в последнем топе, "
          f"{overlap_2026_union} общих актёров в итоговых объединениях.")


    db.execute("""
        CREATE TEMP TABLE final_selection AS
        WITH qualifying AS (
            SELECT t.actor_id, min(t.place) AS best_rank, count(*) AS qualifying_periods,
                   to_json(list(struct_pack(period_start := t.period, period_end := p.end_year,
                                            rank := t.place, score := round(s.score, 8),
                                            observed_years := s.active, peak_aii := round(s.peak, 8))
                                ORDER BY t.period)) AS period_ranks
            FROM shortlist t JOIN period_scores s USING (period, actor_id)
            JOIN periods p ON p.start_year = t.period
            WHERE t.place <= 10 GROUP BY t.actor_id
        )
        SELECT c.actor_id, c.actor_name, c.first_year, c.last_year, c.active_years, c.career_films,
               c.last_year - c.first_year + 1 AS career_span_years,
               q.best_rank, q.qualifying_periods, q.period_ranks,
               'top_10_observed_aii_per_calendar_year' AS selection_reason
        FROM qualifying q JOIN careers c USING (actor_id);
        CREATE VIEW final_actor_year AS
        SELECT s.actor_id, a.actor_name, s.yr AS release_year,
               s.yr BETWEEN 1929 AND 2026 AS in_display_window,
               s.num_films, s.rated_films, round(s.attention_raw, 8) AS mean_capped_log_votes,
               round(s.quality_raw, 8) AS mean_adjusted_rating,
               round(s.activity, 8) AS activity, round(s.attention, 8) AS attention,
               round(s.quality, 8) AS quality, s.missing_rating_components,
               round(s.aii, 8) AS aii
        FROM scores s JOIN final_selection a USING (actor_id)
    """)
    selected_stats = one("SELECT count(*), count(DISTINCT actor_id) FROM final_selection")
    annual_stats = one("""
        SELECT count(*), count(DISTINCT (actor_id, release_year)), count(DISTINCT actor_id),
               count(*) FILTER (WHERE NOT in_display_window), min(release_year), max(release_year)
        FROM final_actor_year
    """)
    assert selected_stats[0] == selected_stats[1] == len(scenario_sets[10])
    assert annual_stats[0] == annual_stats[1] and annual_stats[2] == selected_stats[0]
    assert len(chosen) == 10 and all(len(group) == selected_n for group in chosen.values())
    assert annual_stats[0] == one("SELECT sum(active_years) FROM final_selection")[0]
    assert sha256(source) == fingerprint

    output.mkdir(exist_ok=True)
    stage = tempfile.TemporaryDirectory(prefix="histomap-exports-", dir=output)
    draft = Path(stage.name)
    for name, view, ordering, n in [
        ("selected_actors.csv", "final_selection", "actor_id", selected_stats[0]),
        ("actor_year.csv", "final_actor_year", "actor_id, release_year", annual_stats[0]),
    ]:
        target = draft / name
        db.execute(f"COPY (SELECT * FROM {view} ORDER BY {ordering}) TO {sql_path(target)} "
                   "(FORMAT CSV, HEADER true, NULL '')")
        assert one(f"SELECT count(*) FROM read_csv({sql_path(target)}, header=true)")[0] == n
    print(f"{selected_stats[0]} актёров, {annual_stats[0]} наблюдаемых актёрских лет, "
          f"в том числе {annual_stats[3]} до 1929 года.")

    for name in ("selected_actors.csv", "actor_year.csv"):
        (draft / name).replace(output / name)
    stage.cleanup()
    db.close()
    temp.cleanup()
    print("CSV записаны, SHA-256 входного файла совпал.")


if __name__ == "__main__":
    main()
