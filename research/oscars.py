"""Двудольная сеть, кратчайшие пути, расчёты и локальный игровой экспорт."""
import argparse
import csv
import gzip
import heapq
import itertools
import json
import random
import statistics
import unittest
from array import array
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "research/oscars-output"
LIFE = {"prebirth", "posthumous", "inconsistent_life"}
GAME = LIFE | {"documentary", "archive_or_compilation_hint"}


@dataclass(frozen=True)
class Bounds:
    first_min: int = 0
    first_max: int = 9999
    last_min: int = 0
    last_max: int = 9999

    def start(self, year):
        return self.first_min <= year <= self.first_max

    def end(self, year):
        return self.last_min <= year <= self.last_max


class Network:
    def __init__(self, actors, films, exclude=(), last=9999):
        self.actors = actors
        self.films = {}
        self.by_actor = {actor: [] for actor in actors}
        self.adj = {actor: {} for actor in actors}
        by_year = defaultdict(lambda: defaultdict(dict))
        for film, metadata in sorted(films.items(), key=lambda item: (item[1]["year"], item[0])):
            year = metadata["year"]
            if year > last:
                continue
            cast = [a for a, flags in sorted(metadata["cast"].items())
                    if a in actors and not set(flags).intersection(exclude)]
            if len(cast) < 2:
                continue
            self.films[film] = {**metadata, "cast": cast}
            for actor in cast:
                self.by_actor[actor].append((year, film))
            for a, b in itertools.combinations(cast, 2):
                self.adj[a].setdefault(b, film)
                self.adj[b].setdefault(a, film)
                by_year[year][a].setdefault(b, film)
                by_year[year][b].setdefault(a, film)
        self.by_year = sorted(by_year.items())

    def routes(self, start, target, mode="temporal", bounds=Bounds(), limit=3,
               previous_year=None):
        """BFS по состояниям, с DAG предшественников для равных оптимумов."""
        if start not in self.actors or target not in self.actors:
            return []
        if start == target and bounds == Bounds():
            return [()]
        initial = start, previous_year, False
        queue = deque([initial])
        depth = {initial: 0}
        parents = defaultdict(list)
        goals = []
        best = None
        while queue:
            state = queue.popleft()
            actor, previous, _ = state
            length = depth[state]
            if best is not None and length + 1 > best:
                break
            for year, film in self.by_actor[actor]:
                if year > bounds.last_max and mode != "free":
                    break
                if length == 0 and previous_year is None and not bounds.start(year):
                    continue
                if previous is not None and (
                    (mode == "temporal" and year < previous) or
                    (mode == "strict" and year <= previous)
                ):
                    continue
                for other in self.films[film]["cast"]:
                    if other == actor:
                        continue
                    step = actor, film, other
                    # Вход в цель и продолжение из неё — разные операции:
                    # ранний заход сам по себе не завершает задание с границами.
                    if other == target and bounds.end(year):
                        best = length + 1
                        goals.append((state, step))
                        continue
                    following = other, None if mode == "free" else year, True
                    if following not in depth:
                        depth[following] = length + 1
                        queue.append(following)
                    if depth[following] == length + 1:
                        parents[following].append((state, step))

        def backtrack(state):
            if state == initial:
                yield ()
                return
            for parent, step in parents[state]:
                for prefix in backtrack(parent):
                    yield prefix + (step,)

        return list(itertools.islice(
            (prefix + (step,) for state, step in goals for prefix in backtrack(state)), limit
        ))

    def static(self, start, centrality=None):
        """BFS проекции с восстановлением фильма, Brandes по простому графу."""
        order = [start]
        distance = {start: 0}
        path = {start: ()}
        if centrality is not None:
            sigma = Counter({start: 1})
            predecessors = defaultdict(list)
        for actor in order:
            next_distance = distance[actor] + 1
            for other, film in self.adj[actor].items():
                if other not in distance:
                    distance[other] = next_distance
                    path[other] = path[actor] + ((actor, film, other),)
                    order.append(other)
                if centrality is not None and distance[other] == next_distance:
                    sigma[other] += sigma[actor]
                    predecessors[other].append(actor)
        if centrality is not None:
            dependencies = Counter()
            for other in reversed(order):
                for actor in predecessors[other]:
                    dependencies[actor] += sigma[actor] / sigma[other] * (1 + dependencies[other])
                if other != start:
                    centrality[other] += dependencies[other] / 2
        return distance, path

    def temporal(self, start, strict=False):
        """Точный проход по годам, хранящий лучший маршрут на каждой границе года."""
        distance, path = {start: 0}, {start: ()}
        for _, neighborhood in self.by_year:
            seeds = [(distance[a], a) for a in neighborhood if a in distance]
            if strict:
                incoming = [(cost, a, path[a]) for cost, a in seeds]
                for cost, actor, prefix in incoming:
                    for other, film in neighborhood[actor].items():
                        if cost + 1 < distance.get(other, float("inf")):
                            distance[other] = cost + 1
                            path[other] = prefix + ((actor, film, other),)
                continue
            heapq.heapify(seeds)
            while seeds:
                cost, actor = heapq.heappop(seeds)
                if cost != distance[actor]:
                    continue
                for other, film in neighborhood[actor].items():
                    if cost + 1 < distance.get(other, float("inf")):
                        distance[other] = cost + 1
                        path[other] = path[actor] + ((actor, film, other),)
                        heapq.heappush(seeds, (cost + 1, other))
        return distance, path

    def components(self):
        missing = set(self.actors)
        sizes = []
        while missing:
            connected, _ = self.static(min(missing))
            missing.difference_update(connected)
            sizes.append(len(connected))
        return sorted(sizes, reverse=True)

    def verify(self, path, start, target, mode="temporal", bounds=Bounds()):
        current = start
        years = []
        for actor, film, other in path:
            meta = self.films[film]
            assert current == actor and actor != other
            assert actor in meta["cast"] and other in meta["cast"]
            current = other
            years.append(meta["year"])
        assert current == target and years and bounds.start(years[0]) and bounds.end(years[-1])
        if mode == "temporal":
            assert years == sorted(years)
        if mode == "strict":
            assert years == sorted(set(years))

    def encode(self, route):
        return [dict(actor=a, film=f, to=b, movie=self.films[f]["title"], year=self.films[f]["year"],
                     actor_name=self.actors[a]["name"], to_name=self.actors[b]["name"])
                for a, f, b in route]


def decade(year):
    return str(year // 10 * 10) if year else "unknown"


def summarize(net, detailed=False, cohorts=False):
    totals = {key: Counter() for key in ("free", "temporal", "strict")}
    differences = Counter()
    centrality = Counter()
    bridge = {mode: (Counter(), Counter()) for mode in ("free", "temporal")}
    groups = {key: defaultdict(Counter) for key in ("first", "first_nomination")}
    spans = Counter()
    far_pair = {}
    indices = sorted(net.actors)
    for start in indices:
        ordinary, static_paths = net.static(start, centrality if detailed else None)
        temporal, time_paths = net.temporal(start)
        strict, _ = net.temporal(start, strict=True)
        for mode, distances in zip(totals, (ordinary, temporal, strict)):
            totals[mode].update(distances.values())
            totals[mode][0] -= 1
        static_max = max(ordinary.values())
        temporal_max = max(temporal.values())
        for mode, maximum, paths in (("free", static_max, static_paths),
                                     ("temporal", temporal_max, time_paths)):
            if maximum and maximum > far_pair.get(mode, {}).get("steps", 0):
                far_pair[mode] = dict(steps=maximum, route=net.encode(next(
                    path for path in paths.values() if len(path) == maximum)))
        for target in indices:
            if start == target:
                continue
            sd, td, strict_d = ordinary.get(target), temporal.get(target), strict.get(target)
            if sd is None:
                differences["static_unreachable"] += 1
                assert td is None and strict_d is None
            elif td is None:
                differences["temporal_lost"] += 1
                assert strict_d is None
            else:
                assert td >= sd
                assert strict_d is None or strict_d >= td
                differences["same" if sd == td else "longer"] += 1
                differences["strict_lost"] += strict_d is None
                differences["strict_longer"] += strict_d is not None and strict_d > td
            if detailed or cohorts:
                for key in groups:
                    pair = f"{decade(net.actors[start][key])}→{decade(net.actors[target][key])}"
                    cell = groups[key][pair]
                    cell["pairs"] += 1
                    cell["free"] += sd is not None
                    cell["temporal"] += td is not None
                    cell["free_hops"] += sd or 0
                    cell["temporal_hops"] += td or 0
            if detailed:
                for mode, route in (("free", static_paths.get(target)),
                                    ("temporal", time_paths.get(target))):
                    if route:
                        people, films = bridge[mode]
                        films.update(f for _, f, _ in route)
                        people.update(a for a, _, _ in route[1:])
                if td is not None:
                    route = time_paths[target]
                    spans[net.films[route[-1][1]]["year"] - net.films[route[0][1]]["year"]] += 1

    n = len(net.actors)
    denominator = n * (n - 1)
    summary = dict(actors=n, link_movies=len(net.films), pairs=denominator,
                   incidences=sum(map(len, net.by_actor.values())),
                   edges=sum(map(len, net.adj.values())) // 2, components=net.components(),
                   distances=dict(), differences=differences, far_pair=far_pair)
    for mode, histogram in totals.items():
        del histogram[0]
        reached = sum(histogram.values())
        summary["distances"][mode] = dict(
            distribution=histogram, reached=reached, unreachable=denominator - reached,
            median=statistics.median(sorted(histogram.elements())) if reached else None,
        )
    if detailed or cohorts:
        summary["groups"] = groups
    if detailed:
        def score(actor):
            info = net.actors[actor]
            return dict(
                actor=actor, name=info["name"], neighbors=len(net.adj[actor]),
                link_films=len(net.by_actor[actor]), films=info["movies"],
                generations=len({decade(net.actors[a]["first"]) for a in net.adj[actor]} - {"unknown"}),
                span=(info["last"] - info["first"]) if info["first"] else None,
                brandes=round(centrality[actor], 2), static_uses=bridge["free"][0][actor],
                temporal_uses=bridge["temporal"][0][actor],
            )

        film_rank = sorted(net.films, key=lambda f: (-bridge["temporal"][1][f], f))
        people = [score(actor) for actor in indices]
        summary.update(span_histogram=spans, bridges=people,
                       films=[dict(film=f, year=net.films[f]["year"], title=net.films[f]["title"],
                                   cast=len(net.films[f]["cast"]),
                                   generations=len({decade(net.actors[a]["first"])
                                                    for a in net.films[f]["cast"]}),
                                   temporal_uses=bridge["temporal"][1][f],
                                   static_uses=bridge["free"][1][f])
                              for f in film_rank],
                       route_span_max=max(spans, default=None))
        film_removal = []
        for film in film_rank[:3]:
            reduced = Network(net.actors, {f: {**v, "cast": dict.fromkeys(v["cast"], ())}
                                           for f, v in net.films.items() if f != film})
            sizes = reduced.components()
            film_removal.append(dict(film=film, largest=sizes[0],
                                     static_pairs=sum(s * (s - 1) for s in sizes),
                                     temporal_pairs=sum(len(reduced.temporal(a)[0]) - 1
                                                        for a in indices)))
        summary["film_removal"] = film_removal
        ages = [a["first_nomination"] - a["birth"] for a in net.actors.values()
                if a["first_nomination"] and a["birth"] and a["first_nomination"] >= a["birth"]]
        summary["first_nomination_age"] = dict(n=len(ages), median=statistics.median(ages))
        for field in ("span", "films"):
            summary[f"brandes_spearman_{field}"] = spearman([
                (a["brandes"], a[field]) for a in people if a[field] is not None
            ])
    return summary


def spearman(pairs):
    def ranks(values):
        averages = {}
        for value, group in itertools.groupby(enumerate(sorted(values), start=1), key=lambda x: x[1]):
            averages[value] = statistics.mean(i for i, _ in group)
        return [averages[value] for value in values]

    first, second = zip(*pairs)
    return statistics.correlation(ranks(first), ranks(second))


def expanded(clean, nominees, films, last, seed=20270121, sample_size=40):
    """C: точная структура и выборка источников для распределений расстояний."""
    import numpy as np
    from scipy.sparse import coo_matrix, csr_matrix
    from scipy.sparse.csgraph import connected_components, dijkstra

    actor_index = {a: i for i, a in enumerate(sorted(nominees))}
    film_index, years = {}, []
    actor_column, movie_column = array("i"), array("i")
    with clean.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        actor_field, film_field, year_field = map(header.index, ("actor_id", "movie_id", "release_year"))
        for row in reader:
            year = int(row[year_field])
            if not 1929 <= year <= last:
                continue
            actor, film = row[actor_field], row[film_field]
            actor_index.setdefault(actor, len(actor_index))
            if film not in film_index:
                film_index[film] = len(years)
                years.append(year)
            actor_column.append(actor_index[actor])
            movie_column.append(film_index[film])
    n, m = len(actor_index), len(film_index)
    actor_ids = np.asarray(actor_column)
    movie_ids = np.asarray(movie_column)
    credits = coo_matrix((np.ones(len(actor_ids), dtype=bool), (actor_ids, movie_ids)), shape=(n, m))
    credits = credits.tocsr()
    projection = credits @ credits.T
    projection.setdiag(False)
    projection.eliminate_zeros()
    component_count, labels = connected_components(projection, directed=False)
    sizes = np.bincount(labels)
    endpoints = len(nominees)
    endpoint_sizes = np.bincount(labels[:endpoints])
    exact_reached = int(np.sum(endpoint_sizes * (endpoint_sizes - 1)))
    counts = dict(actors=n, link_movies=int(np.sum(credits.getnnz(axis=0) > 1)),
                  incidences=len(actor_ids), edges=projection.nnz // 2, components=component_count,
                  largest=int(sizes.max()), exact_static_reached=exact_reached,
                  endpoint_pairs=endpoints * (endpoints - 1))
    sources = sorted(random.Random(seed).sample(range(endpoints), min(endpoints, sample_size)))
    counts.update(seed=seed, sampled_sources=[sorted(nominees)[i] for i in sources],
                  sampled_pairs=len(sources) * (endpoints - 1))
    static = np.array([dijkstra(projection, indices=i, unweighted=True)[:endpoints].copy()
                       for i in sources])
    del projection, credits
    # Для каждого года локальный граф и виртуальный источник. Вес его рёбер —
    # уже известное расстояние до актёра с начала маршрута, плюс единица.
    # Плюс единица избегает неоднозначности нулевого веса в sparse API.
    temporal = np.full((len(sources), n), np.inf)
    temporal[np.arange(len(sources)), sources] = 0
    release = np.asarray(years)[movie_ids]
    chronology = np.argsort(release, kind="stable")
    _, starts = np.unique(release[chronology], return_index=True)
    for indices in np.split(chronology, starts[1:]):
        participants, local_actors = np.unique(actor_ids[indices], return_inverse=True)
        local_films = np.unique(movie_ids[indices], return_inverse=True)[1]
        local_size = len(participants)
        incidence = csr_matrix((np.ones(len(indices), dtype=bool), (local_actors, local_films)),
                               shape=(local_size, int(local_films.max()) + 1))
        yearly = (incidence @ incidence.T).astype(float)
        yearly.setdiag(0)
        yearly.eliminate_zeros()
        for distances in temporal:
            earlier = distances[participants]
            entries = np.flatnonzero(np.isfinite(earlier))
            if not len(entries):
                continue
            seeded = csr_matrix(
                (np.concatenate((yearly.data, earlier[entries] + 1)),
                 np.concatenate((yearly.indices, entries)),
                 np.append(yearly.indptr, yearly.nnz + len(entries))),
                shape=(local_size + 1, local_size + 1),
            )
            later = dijkstra(seeded, indices=local_size)[:-1] - 1
            distances[participants] = np.minimum(earlier, later)
    temporal = temporal[:, :endpoints]
    assert np.all(temporal >= static)
    groups = defaultdict(Counter)
    ordered = [nominees[a] for a in sorted(nominees)]
    for row, src in enumerate(sources):
        for dst, actor in enumerate(ordered):
            if src == dst:
                continue
            key = f"{decade(ordered[src]['first'])}→{decade(actor['first'])}"
            groups[key]["pairs"] += 1
            groups[key]["static"] += bool(np.isfinite(static[row, dst]))
            groups[key]["temporal"] += bool(np.isfinite(temporal[row, dst]))
    for mode, matrix in (("free", static), ("temporal", temporal)):
        reached = matrix[np.isfinite(matrix) & (matrix > 0)].astype(int).tolist()
        counts[mode] = dict(distribution=Counter(reached), reached=len(reached),
                            unreachable=counts["sampled_pairs"] - len(reached))
    counts["groups"] = groups
    same_sources_graph = Network(nominees, films)
    source_ids = counts["sampled_sources"]
    counts["A_all_same_sources"] = dict(
        free=sum(len(same_sources_graph.static(a)[0]) - 1 for a in source_ids),
        temporal=sum(len(same_sources_graph.temporal(a)[0]) - 1 for a in source_ids),
    )
    return counts


# Редакторская подборка. Границы даны только там, где эпоха — часть задания.
CURATION = [
    ("nm0000138", "nm0000093", Bounds()),  # Leonardo DiCaprio → Brad Pitt
    ("nm0000151", "nm0000209", Bounds()),  # Morgan Freeman → Tim Robbins
    ("nm0000146", "nm1519680", Bounds()),  # Ralph Fiennes → Saoirse Ronan
    ("nm0000658", "nm0004266", Bounds()),  # Meryl Streep → Anne Hathaway
    ("nm1297015", "nm1469236", Bounds()),  # Emma Stone → Olivia Colman
    ("nm0004266", "nm0000197", Bounds()),  # Anne Hathaway → Jack Nicholson
    ("nm0000008", "nm0000138", Bounds()),  # Marlon Brando → Leonardo DiCaprio
    ("nm0000078", "nm0000148", Bounds()),  # John Wayne → Harrison Ford
    ("nm0000030", "nm0000210", Bounds()),  # Audrey Hepburn → Julia Roberts
    ("nm0000072", "nm0000243", Bounds()),  # Elizabeth Taylor → Denzel Washington
    ("nm0000071", "nm0000158", Bounds()),  # James Stewart → Tom Hanks
    ("nm0000012", "nm0000658", Bounds(1929, 1955, 1980, 2026)),  # Bette Davis → Meryl Streep
    ("nm0001076", "nm0004266", Bounds(1929, 1929, 2026, 2026)),  # Joan Crawford → Anne Hathaway
    ("nm0000031", "nm0000701", Bounds(1929, 1950, 1995, 2026)),  # Katharine Hepburn → Kate Winslet
    ("nm0841797", "nm3154303", Bounds(1929, 1953, 2017, 2026)),  # Gloria Swanson → Timothée Chalamet
    ("nm0310980", "nm1297015", Bounds(1929, 1940, 2016, 2026)),  # Janet Gaynor → Emma Stone
    ("nm0001076", "nm0000706", Bounds(1929, 1940, 2000, 2026)),  # Joan Crawford → Michelle Yeoh
    ("nm0000010", "nm0000134", Bounds(1929, 1945, 1985, 2026)),  # James Cagney → Robert De Niro
    ("nm0000022", "nm0000243", Bounds(1929, 1947, 1990, 2026)),  # Clark Gable → Denzel Washington
    ("nm0000059", "nm0000849", Bounds(1929, 1950, 1992, 2026)),  # Laurence Olivier → Javier Bardem
    ("nm0000020", "nm0000404", Bounds()),  # Henry Fonda → Jane Fonda
    ("nm0000706", "nm0702841", Bounds()),  # Michelle Yeoh → Ke Huy Quan
    ("nm0000243", "nm0205626", Bounds()),  # Denzel Washington → Viola Davis
    ("nm0001627", "nm2257207", Bounds(1950, 1970, 2015, 2026)),  # Sidney Poitier → Daniel Kaluuya
    ("nm0000001", "nm0609944", Bounds(1930, 1950, 2010, 2026)),  # Fred Astaire → Wagner Moura
]


def make_challenges(net, years):
    challenges, rejected = [], []
    for a, b, bounds in CURATION:
        if a not in net.actors or b not in net.actors:
            rejected.append([a, b, "identity"])
            continue
        origin, target = net.actors[a]["name"], net.actors[b]["name"]
        conventional, _ = net.static(a)
        options = net.routes(a, b, bounds=bounds)
        if not options:
            rejected.append([origin, target, "unreachable"])
            continue
        best = len(options[0])
        free_bounded = net.routes(a, b, mode="free", bounds=bounds, limit=1)
        for option in options:
            assert len(option) == best
            net.verify(option, a, b, bounds=bounds)
        if bounds == Bounds():
            assert net.temporal(a)[0][b] == best
        if free_bounded:
            net.verify(free_bounded[0], a, b, mode="free", bounds=bounds)
        difficulty = ("вводное" if best == 1 else "среднее" if best <= 3 and bounds == Bounds()
                      else "сложное")
        challenges.append(dict(
            start=a, target=b, start_name=origin, target_name=target,
            start_nomination=net.actors[a]["first_nomination"], target_nomination=net.actors[b]["first_nomination"],
            bounds=[bounds.first_min or years[0], min(bounds.first_max, years[1]),
                    bounds.last_min or years[0], min(bounds.last_max, years[1])],
            free_steps=conventional[b], bounded_free_steps=len(free_bounded[0]) if free_bounded else None,
            temporal_steps=best, difficulty=difficulty,
            reason=f"{best} переходов" + (" и два окна релизов" if bounds != Bounds()
                                           else " вместо двух в свободном режиме"
                                           if best == 3 and conventional[b] == 2 else ""),
            routes=[net.encode(option) for option in options],
        ))
    return dict(challenges=challenges, rejected=rejected)


def new_nominee_challenges(net, last_year):
    """Кандидаты специального задания после подтверждённого расширения выборки."""
    starts = [a for a, metadata in net.actors.items()
              if (metadata["first_nomination"] or 9999) <= 1939 and net.by_actor[a]]
    new_actors = [a for a, metadata in net.actors.items() if metadata["first_nomination"] == 2027]
    bounds = Bounds(1929, 1945, 2017, last_year)
    options = []
    for target in new_actors:
        for actor in starts:
            paths = net.routes(actor, target, bounds=bounds, limit=1)
            if paths and 2 <= len(paths[0]) <= 5:
                net.verify(paths[0], actor, target, bounds=bounds)
                options.append(dict(start=actor, target=target, steps=len(paths[0]),
                                    route=net.encode(paths[0]), bounds=[1929, 1945, 2017, last_year]))
                break
    return options


def browser_export(net, years, sample):
    actors = sorted(net.actors)
    index = {actor: i for i, actor in enumerate(actors)}
    return dict(
        schema=1, imdb_snapshot=sample, years=years,
        actors=[[a, net.actors[a]["name"], net.actors[a]["first_nomination"]] for a in actors],
        films=[[f, m["title"], m["year"], [index[a] for a in m["cast"]],
                m.get("aliases", {}).get("RU")] for f, m in net.films.items()],
    )


class PathsTest(unittest.TestCase):
    @staticmethod
    def network(edges):
        return Network(dict.fromkeys("sabcdefxt", {}), {
            f"f{i}": dict(year=year, title=f"film {i}", cast=dict.fromkeys(cast, ()))
            for i, (year, cast) in enumerate(edges)
        })

    def test_same_year_and_ties(self):
        net = self.network([(1930, "sa"), (1930, "at"), (1930, "sb"), (1930, "bt")])
        self.assertEqual(len(net.routes("s", "t")), 2)
        self.assertFalse(net.routes("s", "t", mode="strict"))
        self.assertNotIn("x", net.temporal("s")[0])

    def test_multiple_years(self):
        net = self.network([(1950, "sa"), (1930, "sb"), (1940, "ba"), (1945, "at")])
        self.assertEqual(net.static("s")[0]["t"], 2)
        self.assertEqual(net.temporal("s")[0]["t"], 3)
        self.assertEqual(len(net.routes("s", "t")[0]), 3)
        self.assertEqual(len(net.routes("t", "s")[0]), 2)

    def test_bounds_and_resume(self):
        net = self.network([(1929, "sa"), (2026, "at"), (1950, "st"), (1960, "st")])
        bounds = Bounds(1929, 1929, 2026, 2026)
        self.assertEqual(len(net.routes("s", "t", bounds=bounds)[0]), 2)
        self.assertFalse(net.routes("s", "t", bounds=Bounds(1930, 1939, 2026, 2026)))
        self.assertFalse(net.routes("s", "t", previous_year=2026))
        self.assertEqual(len(net.routes("a", "t", bounds=bounds, previous_year=1929)[0]), 1)
        self.assertFalse(net.routes("s", "t", bounds=Bounds(1929, 1929, 2027, 2027)))
        self.assertEqual(net.routes("s", "s"), [()])

    def test_no_temporal_equivalent(self):
        net = self.network([(1950, "sa"), (1940, "at")])
        self.assertTrue(net.routes("s", "t", mode="free"))
        self.assertFalse(net.routes("s", "t"))
        self.assertTrue(net.routes("t", "s"))

    def test_random_against_independent_algorithms(self):
        randomizer = random.Random(20270121)
        for _ in range(25):
            net = self.network([
                (randomizer.randint(1929, 1933), randomizer.sample("sabcet", randomizer.randint(2, 4)))
                for _ in range(14)
            ])
            for a in net.actors:
                for mode in ("free", "temporal", "strict"):
                    d, _ = net.static(a) if mode == "free" else net.temporal(a, strict=mode == "strict")
                    for b in net.actors:
                        routes = net.routes(a, b, mode=mode)
                        self.assertEqual(len(routes[0]) if routes else None, d.get(b))


def write_json(path, obj):
    with path.open("w", encoding="utf-8") as handle:
        json.dump(obj, handle, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--clean", type=Path, default=ROOT / "data/clean/clean.csv")
    parser.add_argument("--expanded", action="store_true", help="Рассчитать вариант C с SciPy")
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--sample-id", default="IMDb 2026-12-09")
    args = parser.parse_args()
    if args.test:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(PathsTest)
        raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
    with gzip.open(args.out / "screen.json.gz", "rt", encoding="utf-8") as handle:
        screen = json.load(handle)
    actors, films = screen["actors"], screen["films"]
    if args.expanded:
        result = expanded(args.clean, actors, films, screen["years"][1])
        write_json(args.out / "expanded.json", result)
        return
    study = {"audit": screen["audit"], "sample": args.sample_id}
    winners = {a: p for a, p in actors.items() if p["winner"]}
    for name, members, filter_flags, last, detailed in (
        ("A_all", actors, (), 9999, False),
        ("A_life", actors, LIFE, 9999, False),
        ("A_game", actors, GAME, 9999, True),
        ("A_before_2026", actors, GAME, 2025, False),
        ("B_winners", winners, GAME, 9999, False),
    ):
        net = Network(members, films, exclude=filter_flags, last=last)
        study[name] = summarize(net, detailed=detailed, cohorts=name == "B_winners")
        print(name, study[name]["actors"], study[name]["distances"], flush=True)
        if name == "A_game":
            challenges = make_challenges(net, screen["years"])
            if any(a["first_nomination"] == 2027 for a in actors.values()):
                challenges["announcement_candidates"] = new_nominee_challenges(net, screen["years"][1])
            write_json(args.out / "challenges.json", challenges)
            write_json(args.out / "graph.json", browser_export(net, screen["years"], args.sample_id))
    write_json(args.out / "study.json", study)


if __name__ == "__main__":
    main()
