# Сборка CSV из архивов IMDb. Одна строка соответствует паре актёр — фильм.
import argparse
from pathlib import Path
import sys
import tempfile

import duckdb


CLEAN_DIR = Path(__file__).resolve().parent
RAW_DIR = CLEAN_DIR.parent / "raw"
OUTPUT = CLEAN_DIR / "clean.csv"


def literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def raw_table(path):
    if not path.is_file():
        raise FileNotFoundError(f"{path}. Сначала запустите data/raw/download.py")
    return (f"read_csv({literal(path)}, delim='\t', header=true, all_varchar=true, "
            r"nullstr='\N', quote='', escape='', sample_size=1)")


def prepare_credits(db, raw_dir, scratch):
    titles = raw_table(raw_dir / "title.basics.tsv.gz")
    credits = raw_table(raw_dir / "title.principals.tsv.gz")
    db.execute(f"""
        CREATE VIEW movies AS
        SELECT tconst, primaryTitle, originalTitle, startYear::INTEGER AS release_year,
               runtimeMinutes::INTEGER AS runtime_minutes, string_split(genres, ',') AS genres
        FROM {titles} WHERE titleType = 'movie' AND startYear::INTEGER <= 2026
    """)
    # Числовая часть movie_id используется только для распределения по порциям.
    # Каждая пара попадает ровно в одну порцию и обрабатывается со всеми кредитами.
    selected = scratch / "selected"
    db.execute(f"""
        COPY (
            SELECT c.nconst AS actor_id, c.tconst AS movie_id, c.ordering::INTEGER AS ordering,
                   c.category, c.job, c.characters,
                   substring(c.tconst, 3)::BIGINT // 1000000 AS bucket
            FROM {credits} c JOIN movies m USING (tconst)
            WHERE c.category IN ('actor', 'actress')
        ) TO {literal(selected)} (FORMAT PARQUET, COMPRESSION ZSTD, PARTITION_BY (bucket))
    """)
    parts = sorted(selected.glob("bucket=*"))
    if not parts:
        raise ValueError("После фильтрации не осталось актёрских кредитов")
    source = f"read_parquet({literal(selected / '*/*.parquet')}, hive_partitioning=false)"
    selected_n = db.execute(f"SELECT count(*) FROM {source}").fetchone()[0]
    pairs = scratch / "pairs"
    pairs.mkdir()
    for part in parts:
        source = literal(part / "*.parquet")
        target = literal(pairs / (part.name + ".parquet"))
        db.execute(f"""
            COPY (
                WITH parsed AS (
                    SELECT *, try_cast(try_cast(characters AS JSON) AS VARCHAR[]) AS names
                    FROM read_parquet({source}, hive_partitioning=false)
                )
                SELECT actor_id, movie_id, list_sort(list(DISTINCT category)) AS role_category,
                       CASE WHEN count(names) > 0
                            THEN list_sort(list_distinct(flatten(list(names)
                                           FILTER (WHERE names IS NOT NULL)))) END AS characters,
                       list(struct_pack(ordering := ordering, category := category,
                                        job := job, characters_json := characters) ORDER BY ordering)
                            AS credit_details
                FROM parsed GROUP BY actor_id, movie_id
            ) TO {target} (FORMAT PARQUET, COMPRESSION ZSTD)
        """)
    db.execute(f"CREATE VIEW pairs AS SELECT * FROM read_parquet("
               f"{literal(pairs / '*.parquet')}, hive_partitioning=false)")
    return selected_n


def export_csv(db, raw_dir, scratch, csv_path):
    names = raw_table(raw_dir / "name.basics.tsv.gz")
    ratings = raw_table(raw_dir / "title.ratings.tsv.gz")
    joined = literal(scratch / "joined.parquet")
    db.execute(f"""
        COPY (
            SELECT p.actor_id, n.primaryName AS actor_name, n.birthYear::INTEGER AS birth_year,
                   n.deathYear::INTEGER AS death_year, p.movie_id, m.primaryTitle AS movie_title,
                   m.originalTitle AS original_title, m.release_year, to_json(m.genres) AS genres,
                   m.runtime_minutes, to_json(p.role_category) AS role_category,
                   to_json(p.characters) AS characters, r.averageRating::DECIMAL(3,1) AS rating,
                   r.numVotes::BIGINT AS num_votes, to_json(p.credit_details) AS credit_details
            FROM pairs p JOIN movies m ON p.movie_id = m.tconst
            LEFT JOIN {names} n ON p.actor_id = n.nconst
            LEFT JOIN {ratings} r ON p.movie_id = r.tconst
        ) TO {joined} (FORMAT PARQUET, COMPRESSION ZSTD)
    """)
    db.execute(f"""
        COPY (
            SELECT * FROM read_parquet({joined})
            ORDER BY release_year, movie_id, actor_id
        ) TO {literal(csv_path)} (FORMAT CSV, HEADER true, DELIMITER ',', NULL '')
    """)


def verify_csv(db, csv_path, selected_n, pinned):
    db.execute(f"CREATE VIEW exported AS SELECT * FROM read_csv("
               f"{literal(csv_path)}, delim=',', header=true, all_varchar=true)")
    columns = [column[0] for column in db.execute("DESCRIBE exported").fetchall()]
    expected_columns = [
        "actor_id", "actor_name", "birth_year", "death_year", "movie_id", "movie_title",
        "original_title", "release_year", "genres", "runtime_minutes", "role_category",
        "characters", "rating", "num_votes", "credit_details",
    ]
    n, unique, first, last, credits, invalid = db.execute("""
        SELECT count(*), count(DISTINCT (actor_id, movie_id)),
               min(release_year::INTEGER), max(release_year::INTEGER),
               sum(json_array_length(credit_details)),
               count(*) FILTER (WHERE actor_id IS NULL OR movie_id IS NULL OR release_year IS NULL
                                 OR rating::DOUBLE NOT BETWEEN 1 AND 10 OR num_votes::BIGINT <= 0
                                 OR NOT list_has_all(['actor', 'actress'], role_category::JSON::VARCHAR[]))
        FROM exported
    """).fetchone()
    pair_n = db.execute("SELECT count(*) FROM pairs").fetchone()[0]
    if columns != expected_columns or n != pair_n or n != unique or credits != selected_n:
        raise ValueError("При экспорте изменилась схема, число уникальных пар или число кредитов")
    if invalid or last > 2026:
        raise ValueError("В CSV найдены некорректные ключи, категории, годы или рейтинги")
    if pinned and (n, first, last, credits) != (3913208, 1894, 2026, 3978874):
        raise ValueError("Результат не совпал с контрольными значениями снимка 09.12.2026")
    return n, len(columns)


def main():
    parser = argparse.ArgumentParser(
        description="Сборка CSV из архивов IMDb. Одна строка соответствует паре актёр — фильм."
    )
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR, help="папка с архивами IMDb")
    parser.add_argument("--output", type=Path, help="итоговый файл CSV")
    args = parser.parse_args()
    raw_dir = args.raw_dir.resolve()
    pinned = raw_dir == RAW_DIR.resolve()
    output = args.output.resolve() if args.output else OUTPUT
    if not pinned and args.output is None:
        parser.error("для альтернативного снимка укажите отдельный файл через --output")
    if output.suffix.lower() != ".csv":
        parser.error("--output должен иметь расширение .csv")

    try:
        with (
            tempfile.TemporaryDirectory(prefix="histomap-csv-") as directory,
            tempfile.TemporaryDirectory(prefix=".build-", dir=output.parent) as stage,
            duckdb.connect() as db,
        ):
            scratch = Path(directory)
            db.execute("SET memory_limit = '3GB'; SET threads = 3; SET preserve_insertion_order = false")
            db.execute("SET temp_directory = " + literal(scratch / "spill"))
            print("Отбор и объединение актёрских кредитов…", flush=True)
            selected_n = prepare_credits(db, raw_dir, scratch)
            csv_path = Path(stage) / output.name
            print(f"Экспорт {selected_n:,} исходных кредитов…", flush=True)
            export_csv(db, raw_dir, scratch, csv_path)
            print("Повторное чтение и проверка CSV…", flush=True)
            rows, columns = verify_csv(db, csv_path, selected_n, pinned)
            size = csv_path.stat().st_size
            csv_path.replace(output)
    except (OSError, ValueError, duckdb.Error) as error:
        print(f"Ошибка сборки CSV: {error}", file=sys.stderr)
        return 1
    print(f"{output}: {rows:,} уникальных пар, {columns} столбцов, {size:,} байт")
    return 0


if __name__ == "__main__":
    sys.exit(main())
