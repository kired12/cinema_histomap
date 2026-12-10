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

    report_tables = []

    def show(headers, records):
        report_tables.append(table(headers, records))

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
        CREATE TEMP TABLE screen_credits AS
        SELECT actor_id, actor_name, movie_id, release_year::INTEGER AS yr,
               rating::DOUBLE AS rating, num_votes::BIGINT AS votes,
               birth_year::INTEGER AS birth_year, death_year::INTEGER AS death_year,
               movie_title, characters
        FROM {csv}
    """)
    counts = one("""
        SELECT count(*), count(DISTINCT (actor_id, movie_id)), count(DISTINCT actor_id),
               count(DISTINCT movie_id), min(yr), max(yr),
               count(*) FILTER (WHERE rating IS NULL), count(DISTINCT actor_id) FILTER (WHERE actor_name IS NULL),
               count(*) FILTER (WHERE actor_id IS NULL OR movie_id IS NULL OR yr IS NULL
                                 OR (rating IS NULL) <> (votes IS NULL)
                                 OR rating NOT BETWEEN 1 AND 10 OR votes <= 0)
        FROM screen_credits
    """)
    assert (counts[:7] == (3913208, 3913208, 1313065, 507625, 1894, 2026, 1223215)
            and counts[-1] == 0), counts
    assert not one("""
        SELECT count(*) FROM (
            SELECT movie_id FROM screen_credits GROUP BY movie_id
            HAVING count(DISTINCT (yr, rating, votes)) <> 1
        )
    """)[0]
    db.execute("""
        CREATE TEMP TABLE films AS
        SELECT movie_id, min(yr) AS yr, min(rating) AS rating, min(votes) AS votes
        FROM screen_credits GROUP BY movie_id
    """)
    # Релизная шкала сохраняется целиком. Биографические противоречия отделяем от годового прокси активности.
    assert not one("""
        SELECT count(*) FROM (
            SELECT actor_id FROM screen_credits GROUP BY actor_id
            HAVING count(DISTINCT (birth_year, death_year)) <> 1
        )
    """)[0]
    db.execute("""
        CREATE VIEW flagged AS
        SELECT *,
               coalesce(birth_year > death_year, false) AS inconsistent_life_years,
               coalesce(yr < birth_year, false) AND NOT inconsistent_life_years AS before_birth,
               coalesce(yr > death_year, false) AND NOT inconsistent_life_years AS after_death
        FROM screen_credits;
        CREATE VIEW credits_without_prebirth AS
        SELECT * FROM flagged WHERE NOT before_birth AND NOT inconsistent_life_years;
        CREATE VIEW credits AS SELECT * FROM credits_without_prebirth WHERE NOT after_death;
        CREATE TEMP TABLE careers AS
        SELECT actor_id, min(actor_name) AS actor_name, min(birth_year) AS birth_year, min(death_year) AS death_year,
               min(yr) AS release_first_year, max(yr) AS release_last_year,
               count(DISTINCT yr) AS release_active_years, count(*) AS release_films,
               min(yr) FILTER (WHERE eligible) AS first_year, max(yr) FILTER (WHERE eligible) AS last_year,
               count(DISTINCT yr) FILTER (WHERE eligible) AS active_years,
               count(*) FILTER (WHERE eligible) AS career_films
        FROM (
            SELECT *, NOT (before_birth OR after_death OR inconsistent_life_years) AS eligible FROM flagged
        ) GROUP BY actor_id;
        CREATE TEMP TABLE release_gaps AS
        WITH years AS (SELECT DISTINCT actor_id, yr FROM screen_credits), gaps AS (
            SELECT actor_id, yr - lag(yr) OVER (PARTITION BY actor_id ORDER BY yr) - 1 AS gap FROM years
        )
        SELECT actor_id, max(gap) AS release_gap_years FROM gaps GROUP BY actor_id;
        CREATE TEMP TABLE activity_gaps AS
        WITH years AS (SELECT DISTINCT actor_id, yr FROM credits), gaps AS (
            SELECT actor_id, yr - lag(yr) OVER (PARTITION BY actor_id ORDER BY yr) - 1 AS gap FROM years
        )
        SELECT actor_id, max(gap) AS activity_gap_years FROM gaps GROUP BY actor_id;
        CREATE TEMP TABLE release_actor_year AS
        SELECT actor_id, yr, count(*) AS release_films,
               count(*) FILTER (WHERE before_birth) AS prebirth_films,
               count(*) FILTER (WHERE after_death) AS posthumous_films,
               count(*) FILTER (WHERE inconsistent_life_years) AS conflicted_films
        FROM flagged GROUP BY actor_id, yr;
    """)
    audit = rows("""
        SELECT label, n, actors FROM (
            SELECT 1 AS pos, 'Релиз до рождения' AS label, count(*) AS n, count(DISTINCT actor_id) AS actors
            FROM flagged WHERE before_birth
            UNION ALL SELECT 2, 'Релиз после смерти', count(*), count(DISTINCT actor_id) FROM flagged WHERE after_death
            UNION ALL SELECT 3, 'Рождение позже смерти', count(*), count(DISTINCT actor_id)
            FROM flagged WHERE inconsistent_life_years
            UNION ALL SELECT 4, 'Нет года рождения', count(*), count(DISTINCT actor_id)
            FROM flagged WHERE birth_year IS NULL
            UNION ALL SELECT 5, 'Нет года смерти', count(*), count(DISTINCT actor_id) FROM flagged WHERE death_year IS NULL
            UNION ALL SELECT 6, 'Оба года отсутствуют', count(*), count(DISTINCT actor_id)
            FROM flagged WHERE birth_year IS NULL AND death_year IS NULL
        ) ORDER BY pos
    """)
    issues = rows("""
        SELECT 'Первый допустимый релиз в возрасте 0–9 лет',
               count(*) FILTER (WHERE first_year - birth_year BETWEEN 0 AND 9)
        FROM careers
        UNION ALL SELECT 'Релизный интервал от 75 лет', count(*) FROM careers
        WHERE release_last_year - release_first_year + 1 >= 75
        UNION ALL SELECT 'Допустимый интервал от 75 лет', count(*) FROM careers
        WHERE last_year - first_year + 1 >= 75
        UNION ALL SELECT 'Релизный пробел от 15 лет', count(*) FROM release_gaps WHERE release_gap_years >= 15
        UNION ALL SELECT 'Допустимый пробел от 15 лет', count(*) FROM activity_gaps WHERE activity_gap_years >= 15
        UNION ALL SELECT 'Изменились границы или исчезли все допустимые релизы', count(*) FROM careers
        WHERE first_year IS DISTINCT FROM release_first_year OR last_year IS DISTINCT FROM release_last_year
        UNION ALL SELECT 'Нет допустимых релизов', count(*) FROM careers WHERE first_year IS NULL
        ORDER BY 1
    """)
    intervals = one("""
        SELECT max(release_last_year - release_first_year + 1), max(last_year - first_year + 1),
               count(*) FILTER (WHERE active_years > 0),
               count(*) FILTER (WHERE active_years > 0 AND birth_year IS NULL AND death_year IS NULL)
        FROM careers
    """)
    examples = rows("""
        WITH kinds AS (
            SELECT CASE WHEN inconsistent_life_years THEN 'Противоречие лет жизни'
                        WHEN before_birth THEN 'Релиз до рождения'
                        WHEN after_death THEN 'Релиз после смерти'
                        WHEN yr - birth_year BETWEEN 0 AND 9 THEN 'Ранний релиз' END AS reason,
                   actor_id, actor_name, movie_id, movie_title, yr, birth_year, death_year,
                   left(characters, 80) AS role_details
            FROM flagged
        ), examples AS (
            SELECT *, row_number() OVER (PARTITION BY reason, actor_id
                ORDER BY CASE WHEN reason = 'Релиз после смерти' THEN yr END DESC NULLS LAST, yr, movie_id) AS actor_row
            FROM kinds WHERE reason IS NOT NULL
        )
        SELECT reason, actor_id, actor_name, movie_id, movie_title, yr, birth_year, death_year, role_details
        FROM examples WHERE actor_row = 1
        QUALIFY row_number() OVER (PARTITION BY reason
            ORDER BY CASE reason WHEN 'Релиз после смерти' THEN death_year - yr
                     WHEN 'Релиз до рождения' THEN yr - birth_year ELSE yr - birth_year END, actor_id) <= 3
        ORDER BY reason, yr, actor_id
    """)
    long_examples = rows("""
        SELECT actor_name, actor_id, birth_year, death_year, release_first_year, release_last_year, first_year, last_year
        FROM careers ORDER BY release_last_year - release_first_year DESC, actor_id LIMIT 10
    """)
    case_examples = rows("""
        SELECT actor_name, actor_id, movie_title, movie_id, yr, birth_year, death_year, left(characters, 80)
        FROM flagged
        WHERE (actor_id, movie_id) IN (
            ('nm0932346', 'tt39209294'), ('nm0787123', 'tt26470327'),
            ('nm0681726', 'tt0011801'), ('nm5787531', 'tt2649084')
        ) ORDER BY actor_id
    """)
    eligible_pairs = one("SELECT count(*) FROM credits")[0]
    assert eligible_pairs == counts[0] - sum(r[1] for r in audit[:3])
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
        FROM spans p JOIN screen_credits c ON c.yr BETWEEN p.start_year AND p.end_year
        JOIN title_counts f USING (start_year) GROUP BY ALL ORDER BY 1
    """)
    annual = rows("""
        WITH actors AS (SELECT yr, count(DISTINCT actor_id) AS actors FROM screen_credits GROUP BY 1)
        SELECT yr, count(*), max(actors), count(rating), 100.0 * count(rating) / count(*)
        FROM films JOIN actors USING (yr) GROUP BY 1 ORDER BY 1
    """)
    career_eda = rows("""
        SELECT 'Интервал, лет', min(release_last_year-release_first_year+1),
               quantile_cont(release_last_year-release_first_year+1, 0.5), quantile_cont(release_last_year-release_first_year+1, 0.95),
               quantile_cont(release_last_year-release_first_year+1, 0.99), max(release_last_year-release_first_year+1)
        FROM careers
        UNION ALL SELECT 'Активных лет', min(release_active_years), quantile_cont(release_active_years, 0.5),
               quantile_cont(release_active_years, 0.95), quantile_cont(release_active_years, 0.99), max(release_active_years)
        FROM careers
        ORDER BY 1
    """)
    film_eda = rows("""
        SELECT 'Рейтинг', min(rating), quantile_cont(rating, 0.5), quantile_cont(rating, 0.95),
               quantile_cont(rating, 0.99), max(rating) FROM films
        UNION ALL SELECT 'Голоса', min(votes), quantile_cont(votes, 0.5), quantile_cont(votes, 0.95),
               quantile_cont(votes, 0.99), max(votes) FROM films
        ORDER BY 1
    """)
    show(["С", "По", "Фильмов", "Уникальных актёров", "С рейтингом", "С рейтингом, %"], period_eda)
    show(["Год", "Фильмов", "Активных актёров", "С рейтингом", "С рейтингом, %"], annual)
    show(["Показатель", "Мин.", "Медиана", "P95", "P99", "Макс."], career_eda + film_eda)

    eda_tables, report_tables = report_tables, []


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

    chosen_weight = (0.4, 0.4, 0.2)

    def prepare_components(relation, diagnostics):
        db.execute(f"""
            CREATE OR REPLACE TEMP TABLE calibration_films AS
            SELECT f.* FROM films f SEMI JOIN {relation} c USING (movie_id)
        """)
        vote_prior = one("SELECT median(votes) FROM calibration_films")[0]
        db.execute(f"""
            CREATE OR REPLACE TEMP TABLE film_components AS
            WITH annual AS (
                SELECT yr, avg(rating::DECIMAL(3,1)) AS yr_rating,
                       quantile_cont(ln(1 + votes), 0.99) AS cap99
                FROM calibration_films WHERE votes IS NOT NULL GROUP BY yr
            )
            SELECT f.movie_id, f.rating, ln(1 + f.votes) AS log_votes,
                   CASE WHEN votes IS NOT NULL THEN least(ln(1 + f.votes), a.cap99) END AS capped,
                   CASE WHEN f.rating IS NOT NULL
                        THEN a.yr_rating + f.votes / (f.votes + {vote_prior}) * (f.rating - a.yr_rating)
                   END AS adjusted,
                   hash('rating-mask-v1' || f.movie_id) % 5 <> 0 AS keep_rated
            FROM calibration_films f LEFT JOIN annual a USING (yr);

            CREATE OR REPLACE TEMP TABLE features AS
            SELECT c.actor_id, c.yr, count(*)::INTEGER AS num_films,
                   count(f.rating)::INTEGER AS rated_films,
                   avg(f.capped::DECIMAL(18,9)) AS att, avg(f.adjusted::DECIMAL(18,9)) AS qual, avg(f.log_votes::DECIMAL(18,9)) AS att_uncapped,
                   sum(f.log_votes::DECIMAL(18,9)) AS att_sum, median(f.rating) AS qual_median,
                   avg(f.capped::DECIMAL(18,9)) FILTER (WHERE f.keep_rated) AS att_mask,
                   avg(f.adjusted::DECIMAL(18,9)) FILTER (WHERE f.keep_rated) AS qual_mask
            FROM {relation} c JOIN film_components f USING (movie_id) GROUP BY c.actor_id, c.yr
        """)
        metrics = {"num_films": "activity", "att": "attention", "qual": "quality",
                   "att_uncapped": "attention_uncapped", "att_sum": "attention_sum",
                   "qual_median": "quality_median", "att_mask": "attention_mask", "qual_mask": "quality_mask"}
        if not diagnostics:
            metrics = dict(list(metrics.items())[:3])
        percentiles = []
        for raw, component in metrics.items():
            percentiles.append(f"""
                CASE WHEN {raw} IS NOT NULL THEN coalesce(
                    (rank() OVER (PARTITION BY yr ORDER BY {raw} NULLS LAST)
                     + (count(*) OVER (PARTITION BY yr, {raw}) - 1) / 2.0 - 1)
                    / nullif(count({raw}) OVER (PARTITION BY yr) - 1, 0), 0.5)
                END AS {component}
            """)
        db.execute(f"CREATE OR REPLACE TEMP TABLE ranked AS SELECT actor_id, yr, {', '.join(percentiles)} FROM features")
        return vote_prior

    def baseline_scores(relation, target):
        prepare_components(relation, diagnostics=False)
        db.execute(f"""
            CREATE TEMP TABLE {target} AS
            SELECT actor_id, yr, {aii(chosen_weight)} AS aii FROM ranked
        """)

    baseline_scores("screen_credits", "old_scores")
    baseline_scores("credits_without_prebirth", "with_posthumous_scores")
    db.execute("CREATE VIEW credits_without_2026 AS SELECT * FROM credits WHERE yr < 2026")
    baseline_scores("credits_without_2026", "scores_without_2026")
    vote_prior = prepare_components("credits", diagnostics=True)
    feature_stats = one("""
        SELECT count(*), count(*) FILTER (WHERE rated_films = 0), sum(num_films), max(num_films),
               count(*) FILTER (WHERE yr BETWEEN 1929 AND 2026)
        FROM features
    """)
    assert feature_stats[2] == eligible_pairs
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

    robust_scale = []
    for raw, component in (("num_films", "activity"), ("att", "attention"), ("qual", "quality")):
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
    show(["Вариант", "Веса, %", "Топ-10 со стартом", "При маскировании", "Без P99", "Средняя устойчивость"],
         weight_diagnostics)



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


    diagnostic_tables, report_tables = report_tables, []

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


    def baseline_tops(relation, cutoff=2026):
        return rows(f"""
            WITH aggregate AS (
                SELECT p.start_year AS period, actor_id, count(*) AS active,
                       sum(aii)/(least(p.end_year, {cutoff})-p.start_year+1) AS score
                FROM {relation} s JOIN periods p ON s.yr BETWEEN p.start_year AND p.end_year
                GROUP BY 1, p.end_year, actor_id
            )
            SELECT period, actor_id, row_number() OVER (
                PARTITION BY period ORDER BY round(score, 10) DESC, active DESC, actor_id
            ) AS place
            FROM aggregate QUALIFY place <= 10 ORDER BY period, place
        """)

    old_tops = baseline_tops("old_scores")
    posthumous_tops = baseline_tops("with_posthumous_scores")
    without_2026 = period_sets(baseline_tops("scores_without_2026", 2025))
    overlap_2026 = len(chosen[2020] & without_2026[2020])
    overlap_2026_union = len(scenario_sets[10] & set.union(*without_2026.values()))
    old_sets, posthumous_sets = period_sets(old_tops), period_sets(posthumous_tops)
    old_union, posthumous_union = set.union(*old_sets.values()), set.union(*posthumous_sets.values())
    new_union = scenario_sets[10]
    labels = dict(rows(
        "SELECT actor_id, actor_name FROM careers WHERE actor_id IN (SELECT unnest(?::VARCHAR[]))",
        [sorted(old_union | new_union)],
    ))
    old_leaders = {p: labels.get(a) or a for p, a, r in old_tops if r == 1}
    new_leaders = {p: labels.get(a) or a for p, a, r in max_tops if r == 1}
    old_ids = {p: a for p, a, r in old_tops if r == 1}
    new_ids = {p: a for p, a, r in max_tops if r == 1}
    leaders_changed = sum(old_ids[p] != new_ids[p] for p in old_ids)
    era_changes = [
        (f"{p}–{end}", old_leaders[p], new_leaders[p], len(old_sets[p] & chosen[p]),
         len(posthumous_sets[p] & chosen[p]), len(without_2026[p] & chosen[p]))
        for p, end in periods
    ]
    lost_gained = [
        ("Добавлены", "; ".join(f"{labels.get(a) or a} ({a})" for a in sorted(new_union - old_union)) or "—"),
        ("Выбыли", "; ".join(f"{labels.get(a) or a} ({a})" for a in sorted(old_union - new_union)) or "—"),
    ]

    def score_delta(relation):
        return one(f"""
            WITH delta AS (
                SELECT o.aii AS previous, s.aii AS updated, abs(o.aii - s.aii) AS d
                FROM {relation} o FULL JOIN scores s USING (actor_id, yr)
            )
            SELECT count(d), count(*) FILTER (WHERE updated IS NULL),
                   count(*) FILTER (WHERE d > 1e-8), count(*) FILTER (WHERE d >= 1),
                   median(d), quantile_cont(d, .95), max(d)
            FROM delta
        """)

    deltas = [
        ("Исходная модель → скорректированная", *score_delta("old_scores")),
        ("С посмертными → без посмертных после прочих поправок", *score_delta("with_posthumous_scores")),
    ]
    delta_examples = rows("""
        SELECT s.actor_id, c.actor_name, s.yr, round(o.aii, 3), round(s.aii, 3),
               round(s.aii - o.aii, 3), y.prebirth_films, y.posthumous_films
        FROM old_scores o JOIN scores s USING (actor_id, yr)
        JOIN careers c USING (actor_id) JOIN release_actor_year y USING (actor_id, yr)
        WHERE s.yr BETWEEN 1929 AND 2026
        ORDER BY abs(s.aii - o.aii) DESC, s.actor_id, s.yr LIMIT 8
    """)
    assert deltas[0][1] == feature_stats[0]
    assert deltas[0][2] == one("SELECT count(*) FROM old_scores")[0] - feature_stats[0]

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
               c.birth_year, c.death_year, c.release_first_year, c.release_last_year, c.release_active_years,
               c.release_films, c.release_last_year - c.release_first_year + 1 AS release_span_years,
               c.first_year - c.birth_year AS age_at_first_eligible_release,
               rg.release_gap_years, ag.activity_gap_years,
               q.best_rank, q.qualifying_periods, q.period_ranks,
               'top_10_observed_aii_per_calendar_year' AS selection_reason
        FROM qualifying q JOIN careers c USING (actor_id)
        LEFT JOIN release_gaps rg USING (actor_id) LEFT JOIN activity_gaps ag USING (actor_id);
        CREATE VIEW final_actor_year AS
        SELECT y.actor_id, a.actor_name, y.yr AS release_year,
               y.yr BETWEEN 1929 AND 2026 AS in_display_window,
               coalesce(s.num_films, 0) AS num_films, coalesce(s.rated_films, 0) AS rated_films, round(s.attention_raw, 8) AS mean_capped_log_votes,
               round(s.quality_raw, 8) AS mean_adjusted_rating,
               round(s.activity, 8) AS activity, round(s.attention, 8) AS attention,
               round(s.quality, 8) AS quality, s.missing_rating_components,
               round(s.aii, 8) AS aii,
               y.release_films, y.prebirth_films, y.posthumous_films, y.conflicted_films,
               s.yr IS NOT NULL AS has_eligible_credit
        FROM release_actor_year y JOIN final_selection a USING (actor_id)
        LEFT JOIN scores s ON s.actor_id = y.actor_id AND s.yr = y.yr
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
    assert annual_stats[0] == one("SELECT sum(release_active_years) FROM final_selection")[0]
    assert one("SELECT count(*) FROM final_actor_year WHERE has_eligible_credit")[0] == one(
        "SELECT sum(active_years) FROM final_selection"
    )[0]
    assert one("""
        SELECT count(*) FROM final_actor_year
        WHERE num_films <> release_films - prebirth_films - posthumous_films - conflicted_films
           OR has_eligible_credit <> (aii IS NOT NULL)
    """)[0] == 0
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

    def ru(number):
        return f"{number:,}".replace(",", " ")

    def pct(number):
        return f"{100 * number:.1f}".replace(".", ",") + "%"

    def details(title, tables):
        return f"<details>\n<summary>{title}</summary>\n\n" + "\n\n".join(tables) + "\n\n</details>"

    grade = {r[0]: r[1:] for r in film_eda}
    rating_median = f"{grade['Рейтинг'][1]:.1f}".replace(".", ",")
    _, votes_median, _, votes_p99, votes_max = grade["Голоса"]
    votes_p99 = f"{votes_p99:,.1f}".replace(",", " ").replace(".", ",")
    year_audit = [r for r in annual if r[0] in (2025, 2026)]
    primary_selection = next(r for r in selection_stats if r[0] == 10)
    comparable, removed, changed, changed_one, _, _, _ = deltas[0][1:]
    strict_years = one("SELECT count(*) FROM final_actor_year WHERE has_eligible_credit")[0]
    early_strict = one("""
        SELECT count(*) FROM final_actor_year WHERE has_eligible_credit AND NOT in_display_window
    """)[0]
    selected_exclusions = one("""
        SELECT sum(prebirth_films), sum(posthumous_films), sum(conflicted_films),
               count(*) FILTER (WHERE NOT has_eligible_credit)
        FROM final_actor_year
    """)
    mask_result = next(r[4] for r in diagnostics if r[0] == "Маскирование оценённых фильмов")
    sample_head = ["ID", "Имя", "Год", "AII до", "AII после", "Разница", "Релизов до рождения", "После смерти"]
    gaps_samples = rows("""
        SELECT c.actor_id, c.actor_name, c.birth_year, c.death_year,
               c.age_at_first_eligible_release, c.release_gap_years, c.activity_gap_years
        FROM final_selection c ORDER BY c.activity_gap_years DESC NULLS LAST, c.actor_id LIMIT 5
    """)
    selected_cases = rows("""
        SELECT a.actor_name, f.actor_id, f.movie_title, f.movie_id, f.yr, f.birth_year, f.death_year,
               a.release_first_year, a.release_last_year, a.first_year, a.last_year
        FROM flagged f JOIN final_selection a USING (actor_id)
        WHERE f.before_birth OR f.after_death OR f.inconsistent_life_years
        ORDER BY f.actor_name, f.actor_id, f.yr, f.movie_id
    """)
    report = f"""# CINEMA HISTOMAP · аудит карьер и индекс AII

После аудита в объединении топ-10 из десяти периодов **{selected_stats[0]} человек**. В CSV с годами сохранено {ru(annual_stats[0])} строк релизной хронологии. Для {ru(strict_years)} строк рассчитан AII, в том числе для {early_strict} до 1929 года.

## Проверка входа и статистики

Повторно проверены {ru(counts[0])} уникальных пар, {ru(counts[2])} актёров и {ru(counts[3])} фильмов за {counts[4]}–{counts[5]} годы. У {ru(counts[6])} пар отсутствуют рейтинги и голоса. Для статистик фильма каждый `movie_id` учитывается один раз.

Медиана рейтинга — **{rating_median}**. Медиана числа голосов — **{ru(int(votes_median))}**, P99 — **{votes_p99}**, максимум — **{ru(int(votes_max))}**. Эти значения и таблицы получены одним расчётом. Выраженная асимметрия числа голосов учитывается логарифмированием.

{table(["Год", "Фильмов", "Актёров с релизами", "Фильмов с рейтингом", "Покрытие, %"], year_audit)}

{details("Исходный снимок по периодам и годам, распределения", eda_tables)}

## Карьерные траектории

В **релизную хронологию** входят все наблюдения IMDb. Для **приближения прижизненной активности** используем релизы, год которых совместим с известными годами жизни. Релизы до рождения и после смерти исключаются только из AII и границ этого приближения. При противоречии лет жизни все кредиты соответствующего ID временно исключаем из AII. Релиз в год рождения или смерти оставляем, поскольку сравнение опирается на год. При отсутствующей границе применяем вторую известную границу. Если обе неизвестны, наблюдение остаётся в расчёте с явно видимыми пропусками в биографии.

{table(["Проверка", "Кредитов", "Уникальных актёров"], audit)}

Первые три строки таблицы взаимоисключающие. Для AII осталось {ru(eligible_pairs)} кредитов и {ru(intervals[2])} актёров. У {ru(intervals[3])} из них отсутствуют обе границы жизни. Максимальный интервал релизов равен **{intervals[0]} годам**, максимальный интервал после проверки известных границ — **{intervals[1]} годам**. У Antônio Ramos и G.E. Rainey обе границы отсутствуют, поэтому длинные интервалы остаются неразрешёнными. Необычно ранние релизы, длинные интервалы и пробелы отмечаются для проверки без исключения. Пробел считается как число календарных лет между двумя соседними наблюдаемыми годами.

{table(["Диагностика", "Актёров"], issues)}

**Проверенные примеры.** В релизе *Silent Sherlock: Three Classic Cases* год выпуска позже смерти Hubert Willis, что удлиняет исходный интервал. В кредите Ernest Shackleton в *Shackletons Cabin* прямо указано *Self pictures*. У Lupu Pick релиз *Tötet nicht mehr* датирован в снимке позже смерти. Данных для определения первоначальной даты выпуска или съёмок этой записи недостаточно. У Lea Tormis годы жизни противоречат друг другу, поэтому запись оставлена в исходной хронологии. Для этих случаев использованы только поля IMDb из текущего снимка.

{table(["Имя", "ID", "Фильм", "ID фильма", "Год", "Рождение", "Смерть", "Персонажи"], case_examples)}

{details("Длинные интервалы, спорные фильмы и пробелы выбранных актёров", [
    table(["Имя", "ID", "Рождение", "Смерть", "Начало релизов", "Конец релизов", "Начало после проверки", "Конец после проверки"], long_examples),
    table(["Причина", "ID", "Имя", "ID фильма", "Фильм", "Год", "Рождение", "Смерть", "Персонажи"], examples),
    "**Исключённые из AII фильмы выбранных актёров**\n\n" + table(
        ["Имя", "ID", "Фильм", "ID фильма", "Год", "Рождение", "Смерть",
         "Начало релизов", "Конец релизов", "Начало после проверки", "Конец после проверки"], selected_cases),
    table(["ID", "Имя", "Рождение", "Смерть", "Возраст первого допустимого релиза", "Релизный пробел", "Допустимый пробел"], gaps_samples),
])}

## Пересчёт AII

**AII = 100 × (0,40 × Activity + 0,40 × Attention + 0,20 × Quality).** Веса зафиксированы для сопоставления сценариев. Пересчитаны {ru(feature_stats[0])} наблюдений «актёр × год» для всей совокупности с допустимыми кредитами. Полностью отсутствуют оценки у {ru(feature_stats[1])} таких наблюдений. Средние, P99 и ранги пересчитываются отдельно в каждой модели по её наблюдениям.

- **Activity** — число фильмов. **Attention** — среднее `ln(1 + голоса)` после ограничения вкладов фильмов годовым P99. **Quality** — среднее рейтингов со сглаживанием к среднему фильмов года с весом `v / (v + m)`, где `v` — голоса фильма, а `m` — медиана голосов калибровочного набора. Для скорректированной модели `m = {vote_prior:g}`.
- Компоненты переводятся в средние процентильные ранги внутри года среди доступных значений. При полном отсутствии рейтингов аудиторные компоненты получают нейтральный ранг 0,5. Исходные рейтинги и голоса остаются пустыми.
- Сравнение включает прежнюю модель со всеми релизами, модель без противоречивых и дородовых записей с сохранением посмертных релизов и основную модель с исключением посмертных релизов из AII. Изменения рангов возможны и для актёров без исключённых кредитов: меняется годовая совокупность для сравнения.

Сопоставлено {ru(comparable)} актёрских лет. Число изменений AII выше допуска `1e-8` составило {ru(changed)}, число изменений от одного пункта — {ru(changed_one)}. В {ru(removed)} актёрских годах допустимых кредитов больше нет. Маскирование около пятой части оценённых фильмов сохранило в среднем {pct(mask_result)} состава периодических топ-10 скорректированной модели.

{table(["Сравнение", "Сопоставимых лет", "Без AII после", "Изменённых лет", "Разница от 1", "Медиана |Δ|", "P95 |Δ|", "Макс. |Δ|"], deltas)}

{details("Наибольшие изменения индивидуального AII и диагностические проверки", [
    table(sample_head, delta_examples), *diagnostic_tables,
])}

## Отбор актёров

В каждом периоде сумма наблюдаемых AII делится на календарную длину периода. Равный балл разрешается по числу лет с допустимым кредитом и затем по IMDb ID. По каждому из десяти периодов взят топ-10, затем актёры объединены по ID. Пиковое число одновременно активных актёров в итоговой выборке — {primary_selection[5]}.

Исходное объединение — {len(old_union)} человек, скорректированное — {len(new_union)}, совпали **{len(old_union & new_union)}**. При сохранении посмертных релизов после прочих поправок совпадают {len(posthumous_union & new_union)} из {len(new_union)} участников скорректированной выборки. Число периодов со сменой лидера — {leaders_changed}. При полном пересчёте без 2026 года, включая сглаживание рейтингов, в топе 2020–2025 годов сохраняются {overlap_2026} из 10 человек. В двух итоговых объединениях совпадают {overlap_2026_union} человек.

{table(["Период", "Лидер до проверки", "Лидер после", "Совпадение топ-10 до/после",
        "Совпадение при включении посмертных", "Совпадение без 2026"], era_changes)}

{table(["Изменение", "Актёры"], lost_gained)}

{details("Размеры и пересечения выборок для разных отсечек", report_tables)}

## Воспроизведение и хранение

```bash
python3 -m pip install duckdb==2.0.1
python3 research/research.py
```

Скрипт регенерирует этот документ и оба CSV. В `selected_actors.csv` поля `first_year`, `last_year`, `active_years` относятся к допустимым релизам, поля `release_*` — ко всем зарегистрированным релизам. `actor_year.csv` содержит обе шкалы в каждой строке. Год только с исключёнными релизами имеет пустой AII и `has_eligible_credit=false`. В выбранной совокупности в релизной хронологии сохранено {selected_exclusions[0]} дородовых и {selected_exclusions[1]} посмертных кредитов. У {selected_exclusions[3]} годовых строк нет AII.

SHA‑256 входного CSV в проверенном запуске — `{fingerprint}`. В Git можно хранить компактные производные файлы после проверки прав на их распространение. Архивы IMDb, полный `clean.csv` и временные файлы хранятся вне Git. [Условия использования IMDb](https://help.imdb.com/article/imdb/general-information/can-i-use-imdb-data-in-my-software/G5JTRESSHJBBHTGX)

## Ограничения

Годы выхода не устанавливают даты съёмок. Посмертный выпуск может быть подлинным экранным релизом, а отсутствие года смерти не устанавливает жизненный статус. Возраст по разности календарных годов приблизителен. IMDb `title.principals` охватывает основные экранные кредиты, поэтому отсутствие записи не подтверждает перерыв в работе. Рейтинги и голоса отражают дату снимка, а 2026 год представлен неполным срезом.
"""
    existing_info = output / "info.md"
    if existing_info.is_file():
        marker, section = "## Содержательное исследование\n", existing_info.read_text(encoding="utf-8")
        if marker in section:
            report += "\n" + marker + section.split(marker, 1)[1]
    (draft / "info.md").write_text(report, encoding="utf-8")
    for name in ("selected_actors.csv", "actor_year.csv", "info.md"):
        (draft / name).replace(output / name)
    stage.cleanup()
    db.close()
    temp.cleanup()
    print("CSV записаны, SHA-256 входного файла совпал.")


if __name__ == "__main__":
    main()
