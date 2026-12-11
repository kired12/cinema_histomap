"""Подготовить локальную выборку актёрских номинаций и наблюдаемые кредиты."""
import argparse
import csv
import gzip
import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "research/oscars-output"
BASE = ROOT / "data/raw"
PREMIERE = 1929
CATEGORIES = {
    "ACTOR IN A LEADING ROLE", "ACTRESS IN A LEADING ROLE",
    "ACTOR IN A SUPPORTING ROLE", "ACTRESS IN A SUPPORTING ROLE",
}
SOURCE = "https://github.com/whorwhey/oscar-db/tree/bc4faa1f1208de33debe16d7d91627f60fcf2f70"


def normalized(value):
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return "".join(char for char in decomposed if char.isalnum())


def ceremony_year(number):
    # Две церемонии в 1930-м; в 1933-м церемонии не было.
    if number <= 6:
        return (1929, 1930, 1930, 1931, 1932, 1934)[number - 1]
    return 1928 + number


def tsv(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        next(stream)
        for line in stream:
            yield line.rstrip("\r\n").split("\t")


def original_titles(tsv_path):
    result = {}
    with tsv_path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            if row["Class"] != "Acting":
                continue
            for film, title in zip(row["FilmId"].split("|"), row["Film"].split("|"), strict=True):
                key = row["Ceremony"], row["CanonicalCategory"], row["Name"], film
                if key in result:
                    raise ValueError(f"Дублирующийся фильм в источнике: {key}")
                result[key] = title
    return result


def read_nominations(database, source_tsv, addition):
    sql = """
        SELECT n.nomination_id, n.ceremony, y.year_label AS season,
               c.source_name AS category, n.raw_category, n.official_name AS academy_name,
               p.person_id AS person_key, p.name AS candidate_name, p.imdb_id AS candidate_actor,
               f.title AS academy_film, f.imdb_id AS candidate_film,
               f.release_year AS candidate_release, n.is_winner, n.note
        FROM nominations n
        JOIN categories c USING(category_id) JOIN ceremonies y USING(ceremony)
        LEFT JOIN nomination_people np USING(nomination_id) LEFT JOIN people p USING(person_id)
        LEFT JOIN nomination_films nf USING(nomination_id) LEFT JOIN films f USING(film_id)
        WHERE n.ceremony BETWEEN 1 AND 98 AND c.class = 'Acting'
        ORDER BY n.ceremony, c.source_name, n.nomination_id, f.film_id
    """
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(row) for row in db.execute(sql)]
    official_titles = original_titles(source_tsv)
    for row in rows:
        key = str(row["ceremony"]), row["category"], row["academy_name"], row["candidate_film"]
        row["candidate_title"] = row["academy_film"]
        row["academy_film"] = official_titles.pop(key)
        row["source"] = SOURCE
        row["official_reference"] = f"https://www.oscars.org/oscars/ceremonies/{ceremony_year(row['ceremony'])}"
        if row["ceremony"] == 2:
            row["official_reference"] = "https://www.oscars.org/oscars/ceremonies/1930"
        elif row["ceremony"] in (3, 4, 5):
            row["official_reference"] = f"https://www.oscars.org/oscars/ceremonies/{row['ceremony'] + 1928}"
    if official_titles:
        raise ValueError("Есть актёрские номинации источника без пары в Oscar DB.")
    if addition:
        with addition.open(encoding="utf-8", newline="") as handle:
            extra = list(csv.DictReader(handle))
        for row in extra:
            for field in ("ceremony", "candidate_release", "is_winner"):
                row[field] = int(row[field]) if row[field] else None
            if (row["ceremony"] != 99 or str(row["season"]) != "2026" or
                    not row["source"] or not row["official_reference"]):
                raise ValueError("Добавление должно содержать официальные записи 99-й церемонии.")
        rows.extend(extra)
    for row in rows:
        if row["category"] not in CATEGORIES or not row["person_key"] or not row["academy_name"]:
            raise ValueError(f"Неожиданная запись: {row}")
        row["ceremony_year"] = ceremony_year(row["ceremony"])
        unofficial = "not an official nomination" in (row["note"] or "").lower()
        row["status"] = (
            "award_without_nomination" if unofficial and row["is_winner"] else
            "unofficial" if unofficial else "competitive"
        )
    return rows


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def integer(value):
    return int(value) if value and value.isdigit() else None


def match_nominations(rows, raw, clean, out, overrides):
    override_ids = {}
    if overrides:
        with overrides.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if not row["evidence"].strip() or not row["actor_id"]:
                    raise ValueError(f"Решение ручной проверки без ссылки или IMDb ID: {row}")
                key = str(row["person_key"])
                if key in override_ids:
                    raise ValueError(f"Дублирующееся ручное решение: {key}")
                override_ids[key] = row
    actor_candidates = {row["candidate_actor"] for row in rows}
    actor_candidates.update(row["actor_id"] for row in override_ids.values())
    film_candidates = {row["candidate_film"] for row in rows}
    names = {normalized(row["academy_name"]) for row in rows}
    name_ids = defaultdict(set)
    people = {}
    for actor, name, born, died, profession, known in tsv(raw / "name.basics.tsv.gz"):
        if actor in actor_candidates or normalized(name) in names:
            people[actor] = (name, integer(born), integer(died))
            name_ids[normalized(name)].add(actor)
    titles = {}
    for film, kind, primary, original, adult, year, end, runtime, genres in tsv(raw / "title.basics.tsv.gz"):
        if film in film_candidates:
            titles[film] = {normalized(primary), normalized(original)}, integer(year)
    for film, order, title, region, language, kind, attributes, original in tsv(raw / "title.akas.tsv.gz"):
        if film in titles:
            titles[film][0].add(normalized(title))
    nominated_credits = set()
    with clean.open(encoding="utf-8", newline="") as handle:
        for actor, _, _, _, film, *_ in csv.reader(handle):
            if film in film_candidates and actor in people:
                nominated_credits.add((actor, film))

    decisions = defaultdict(list)
    for row in rows:
        actor, film = row["candidate_actor"], row["candidate_film"]
        key = str(row["person_key"])
        name = normalized(row["academy_name"])
        metadata = people.get(actor)
        title = titles.get(film)
        official_title_match = bool(title and normalized(row["academy_film"] or "") in title[0])
        curated_title_match = bool(title and normalized(row.get("candidate_title") or "") in title[0])
        title_ok = bool((official_title_match or curated_title_match) and
                        title[1] and title[1] == row["candidate_release"])
        row["film_match_method"] = (
            "academy_title_year" if title_ok and official_title_match else
            "curated_alias_year" if title_ok else "review"
        )
        row["film_id"] = film if title_ok else ""
        row["film_release"] = title[1] if title_ok else None
        match = ()
        if key in override_ids:
            decision = override_ids[key]
            if decision["actor_id"] not in people:
                raise ValueError(f"IMDb ID ручной проверки отсутствует: {decision}")
            match = decision["actor_id"], "manual", decision["evidence"]
        elif metadata:
            imdb_name, born, died = metadata
            release = row["film_release"]
            life_ok = not ((born and died and died < born) or
                           (release and born and release < born) or
                           (release and died and release > died + 3))
            credited = title_ok and (actor, film) in nominated_credits
            if life_ok and credited and (
                name == normalized(imdb_name) or name not in name_ids
            ):
                match = actor, "nomination_film_credit", film
            elif (life_ok and name_ids[name] == {actor} and
                  (born and born <= row["ceremony_year"])):
                match = actor, "unique_name_and_life", "Oscar DB ID, IMDb unique normalized name, birth year"
        if match:
            decisions[key].append(match)

    order = {"manual": 0, "nomination_film_credit": 1, "unique_name_and_life": 2}
    for row in rows:
        options = decisions[str(row["person_key"])]
        if len({option[0] for option in options}) == 1:
            actor, method, evidence = min(options, key=lambda match: order[match[1]])
            row.update(actor_id=actor, actor_name=people[actor][0], match_status="verified",
                       match_method=method, evidence=evidence)
        else:
            row.update(actor_id="", actor_name="", match_status="review",
                       match_method="", evidence="")
    actor_keys = defaultdict(set)
    for row in rows:
        if row["actor_id"]:
            actor_keys[row["actor_id"]].add(str(row["person_key"]))
    for row in rows:
        if len(actor_keys[row["actor_id"]]) > 1:
            row.update(actor_id="", actor_name="", match_status="review_identity_merge",
                       match_method="", evidence="")
    write_csv(out / "nominations.csv", rows)
    keep = [r for r in rows if r["status"] != "unofficial"]
    if {r["ceremony"] for r in keep} != set(range(1, max(r["ceremony"] for r in keep) + 1)):
        raise ValueError("Пропущена церемония.")
    events = defaultdict(list)
    for row in keep:
        events[row["nomination_id"]].append(row)
    nomination_events = {
        (r["ceremony"], r["category"], str(r["person_key"]),
         str(r["nomination_id"]) if r["ceremony"] not in (1, 3) else "")
        for r in keep if r["status"] == "competitive"
    }
    distinct = lambda records: {str(r["person_key"]) for r in records}
    report = dict(
        raw_source_rows=len(rows), unofficial_rows=len(rows) - len(keep),
        eligible_person_keys=len(distinct(keep)),
        competitive_nomination_events=len(nomination_events),
        eligible_events_per_source=len(events),
        awarded_people=len(distinct(r for r in keep if r["is_winner"])),
        award_events=len({(r["ceremony"], r["category"], str(r["person_key"]))
                          for r in keep if r["is_winner"]}),
        winner_film_rows=sum(r["is_winner"] == 1 for r in keep),
        unresolved_people=len(distinct(r for r in keep if not r["actor_id"])),
        unresolved_film_rows=sum(not r["film_id"] for r in keep),
        match_methods=dict(Counter(
            method for _, method in {(r["actor_id"], r["match_method"]) for r in keep if r["actor_id"]}
        )),
    )
    return keep, people, report


ARCHIVE = re.compile(r"archive (?:footage|sound)|archival footage|voice archive|compilation", re.I)


def screen_graph(rows, people, clean, last, report):
    actors = {}
    for row in rows:
        if not (actor := row["actor_id"]):
            continue
        name, birth, death = people[actor]
        person = actors.setdefault(actor, dict(name=name, birth=birth, death=death,
                                              first_nomination=None, winner=False, first=None,
                                              last=None, movies=0))
        if row["status"] == "competitive" and person["first_nomination"] is None:
            person["first_nomination"] = row["ceremony_year"]
        person["winner"] |= row["is_winner"] == 1
    films = {}
    audit = Counter()
    with clean.open(encoding="utf-8", newline="") as handle:
        for record in csv.DictReader(handle):
            actor, film = record["actor_id"], record["movie_id"]
            if actor not in actors:
                continue
            person = actors[actor]
            year = int(record["release_year"])
            if year > last:
                continue
            person["first"] = min(person["first"] or year, year)
            person["last"] = max(person["last"] or year, year)
            person["movies"] += 1
            if year < PREMIERE:
                continue
            born, died = person["birth"], person["death"]
            flags = []
            if born and died and died < born:
                flags.append("inconsistent_life")
            if born and year < born:
                flags.append("prebirth")
            if died and year > died:
                flags.append("posthumous")
            if not born:
                flags.append("unknown_birth")
            if not died:
                flags.append("unknown_death_or_living")
            genres = json.loads(record["genres"]) if record["genres"] else []
            if "Documentary" in genres:
                flags.append("documentary")
            if ARCHIVE.search(record["credit_details"] + record["movie_title"]):
                flags.append("archive_or_compilation_hint")
            entry = films.setdefault(film, dict(
                title=record["movie_title"], original=record["original_title"], year=year,
                genres=genres, minutes=integer(record["runtime_minutes"]),
                votes=integer(record["num_votes"]),
                rating=float(record["rating"]) if record["rating"] else None,
                cast={}, aliases={},
            ))
            if actor in entry["cast"]:
                raise ValueError(f"Повтор пары актёр–фильм: {actor}, {film}")
            entry["cast"][actor] = flags
            audit.update(flags)
    report.update(mapped_actors=len(actors), screen_pairs=sum(len(f["cast"]) for f in films.values()),
                  screen_movies=len(films), flags=dict(audit))
    return actors, films


def audit_raw_credits(raw, actors, last):
    films = defaultdict(Counter)
    nonacting = Counter()
    for film, _, person, category, job, characters in tsv(raw / "title.principals.tsv.gz"):
        if person not in actors:
            continue
        if category in {"actor", "actress"}:
            films[film][person] += 1
        else:
            nonacting[category] += 1
    counts = Counter()
    for film, kind, _, _, _, year, *_ in tsv(raw / "title.basics.tsv.gz"):
        if film not in films:
            continue
        credit = films.pop(film)
        if kind != "movie":
            continue
        release = integer(year)
        if release is None:
            counts["movie_pairs_missing_release"] += len(credit)
        elif 1929 <= release <= last:
            counts["in_period_movie_pairs"] += len(credit)
            counts["in_period_duplicate_principal_rows"] += sum(credit.values()) - len(credit)
    return dict(counts, nonacting_categories=dict(nonacting),
                pairs_title_missing_in_basics=sum(len(cast) for cast in films.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True, help="Локальный Oscar DB, только чтение")
    parser.add_argument("--source-tsv", type=Path, help="TSV с написанием Академии из Oscar DB")
    parser.add_argument("--append", type=Path, help="Дополнительный CSV 99-й церемонии")
    parser.add_argument("--audit-raw", action="store_true", help="Проверить пропуски и дубли до очистки")
    parser.add_argument("--overrides", type=Path, help="CSV person_key,actor_id,evidence")
    parser.add_argument("--raw", type=Path, default=BASE)
    parser.add_argument("--clean", type=Path, default=ROOT / "data/clean/clean.csv")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--last-year", type=int, default=2026)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    records = read_nominations(args.db, args.source_tsv or args.db.parent / "data/oscars.tsv", args.append)
    rows, people, report = match_nominations(records, args.raw, args.clean, args.out, args.overrides)
    actors, films = screen_graph(rows, people, args.clean, args.last_year, report)
    if args.audit_raw:
        report["raw_credits"] = audit_raw_credits(args.raw, actors, args.last_year)
        if report["raw_credits"].get("in_period_movie_pairs") != report["screen_pairs"]:
            raise ValueError("Снимок IMDb и очищенный CSV дают разные числа актёрских кредитов.")
    shared = {f for f, m in films.items() if len(m["cast"]) > 1}
    for film, order, title, region, language, kind, attributes, original in tsv(args.raw / "title.akas.tsv.gz"):
        if film in shared and region in {"RU", "US", "GB"}:
            aliases = films[film]["aliases"]
            if region not in aliases or int(order) < aliases[region][0]:
                aliases[region] = int(order), title
    for metadata in films.values():
        metadata["aliases"] = {region: data[1] for region, data in metadata["aliases"].items()}
    with gzip.open(args.out / "screen.json.gz", "wt", encoding="utf-8") as handle:
        json.dump(dict(actors=actors, films=films, audit=report, years=[PREMIERE, args.last_year]),
                  handle, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
