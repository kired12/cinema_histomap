/* Поиск минимального числа фильмов в статическом и временном графах. */
(function (root) {
  "use strict";

  function createGraph(data) {
    if (data.schema !== 1 || !Array.isArray(data.actors) || !Array.isArray(data.films)) {
      throw new Error("Не удалось прочитать игровой граф.");
    }

    const actors = data.actors.map(([id, name, nomination]) => ({ id, name, nomination, films: [] }));
    const byId = new Map(actors.map((actor, index) => [actor.id, index]));
    const films = data.films.map(([id, title, year, cast, localTitle], index) => {
      for (const actor of cast) actors[actor].films.push(index);
      return { id, title, year, cast, localTitle };
    });
    const [first, last] = data.years;
    return { actors, byId, films, years: data.years, snapshot: data.imdb_snapshot, bounds: [first, last, first, last] };
  }

  function exclusion(film, mode, bounds, year) {
    const [firstMin, firstMax, , lastMax] = bounds;
    if (year === null && (film.year < firstMin || film.year > firstMax)) {
      return "Вне окна первого фильма";
    }
    if (mode === "temporal" && year !== null && film.year < year) {
      return "Раньше текущего года";
    }
    if (mode === "temporal" && film.year > lastMax) {
      return "Позже крайнего года задания";
    }
    return "";
  }

  function isGoal(actor, year, target, bounds) {
    return actor === target && (year === null || (year >= bounds[2] && year <= bounds[3]));
  }

  function solve(graph, start, target, mode, bounds = graph.bounds, previousYear = null) {
    if (!graph.actors[start] || !graph.actors[target]) return null;
    if (start === target && (previousYear !== null ? isGoal(start, previousYear, target, bounds) :
      bounds.every((value, index) => value === graph.bounds[index]))) return [];

    const [first, last] = graph.years;
    const stride = last - first + 1;
    const seen = new Uint8Array(graph.actors.length * (mode === "temporal" ? stride : 1));
    const states = [{ actor: start, year: previousYear, parent: -1, film: -1 }];
    for (let cursor = 0; cursor < states.length; cursor++) {
      const current = states[cursor];
      for (const filmIndex of graph.actors[current.actor].films) {
        const film = graph.films[filmIndex];
        if (exclusion(film, mode, bounds, current.year)) continue;
        for (const actor of film.cast) {
          if (actor === current.actor) continue;
          if (isGoal(actor, film.year, target, bounds)) {
            const route = [{ film: filmIndex, from: current.actor, to: actor }];
            for (let i = cursor; states[i].parent !== -1; i = states[i].parent) {
              const { parent, film: via, actor: next } = states[i];
              route.push({ film: via, from: states[parent].actor, to: next });
            }
            return route.reverse();
          }
          // В свободном режиме достаточно актёра. Начальное состояние с
          // особым окном первого фильма остаётся отдельным от повторного входа.
          const key = mode === "temporal" ? actor * stride + film.year - first : actor;
          if (seen[key]) continue;
          seen[key] = 1;
          states.push({ actor, year: film.year, parent: cursor, film: filmIndex });
        }
      }
    }
    return null;
  }

  const paths = { createGraph, solve, exclusion, isGoal };
  if (typeof module !== "undefined" && module.exports) module.exports = paths;
  else root.OscarPaths = paths;
})(globalThis);
