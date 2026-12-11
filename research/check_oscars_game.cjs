"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { createGraph, solve, exclusion, isGoal } = require("../js/paths.js");
const graph = createGraph(require("./oscars-output/graph.json"));
const { challenges } = require("./oscars-output/challenges.json");
const { A_game: study } = require("./oscars-output/study.json");

const filmById = new Map(graph.films.map((film, index) => [film.id, index]));
const get = id => graph.byId.get(id);

function verify(route, start, target, mode, bounds) {
  let actor = start;
  let year = null;
  for (const move of route) {
    const film = graph.films[move.film];
    assert.equal(move.from, actor);
    assert.notEqual(move.to, actor);
    assert(film.cast.includes(actor) && film.cast.includes(move.to));
    assert.equal(exclusion(film, mode, bounds, year), "");
    actor = move.to;
    year = film.year;
  }
  assert(isGoal(actor, year, target, bounds));
}

test("25 заданий совпадают с Python в обоих режимах, с окнами и без них", () => {
  assert.equal(challenges.length, 25);
  for (const task of challenges) {
    const start = get(task.start), target = get(task.target);
    const temporal = solve(graph, start, target, "temporal", task.bounds);
    const boundedFree = solve(graph, start, target, "free", task.bounds);
    const free = solve(graph, start, target, "free");
    const context = `${task.start_name} → ${task.target_name}`;
    assert.equal(temporal?.length, task.temporal_steps, context);
    assert.equal(boundedFree?.length, task.bounded_free_steps, context);
    assert.equal(free?.length, task.free_steps, context);
    verify(temporal, start, target, "temporal", task.bounds);
    verify(boundedFree, start, target, "free", task.bounds);
    for (const option of task.routes) {
      const fixture = option.map(step => ({ film: filmById.get(step.film), from: get(step.actor), to: get(step.to) }));
      assert.equal(fixture.length, temporal.length);
      verify(fixture, start, target, "temporal", task.bounds);
    }
  }
});

test("даты и связки редакционных примеров подтверждаются графом", () => {
  const from = get("nm0001076"), to = get("nm0004266");
  const journey = [
    ["tt0019993", "nm0790454", 1929], ["tt0035537", "nm0002048", 1942],
    ["tt0079875", "nm0000658", 1979], ["tt33612209", "nm0004266", 2026],
  ];
  function check(steps, a, b, mode, bounds) {
    let source = a;
    const route = steps.map(([film, actor, year]) => {
      const move = { film: filmById.get(film), from: source, to: get(actor) };
      source = move.to;
      assert.equal(graph.films[move.film].year, year);
      return move;
    });
    verify(route, a, b, mode, bounds);
    assert.equal(solve(graph, a, b, mode, bounds).length, route.length);
  }
  check(journey, from, to, "temporal", [1929, 1929, 2026, 2026]);
  const nicholson = get("nm0000197");
  check([["tt0443536", "nm0000335", 2005], ["tt0116996", "nm0000197", 1996]], to, nicholson, "free", graph.bounds);
  check([["tt0458352", "nm0001804", 2006], ["tt0425210", "nm0000151", 2006],
    ["tt0825232", "nm0000197", 2007]], to, nicholson, "temporal", graph.bounds);
  assert.equal(study.pairs, 993012);
  assert.equal(study.distances.free.reached, 987042);
  assert.equal(study.distances.temporal.reached, 785688);
  assert.equal(study.differences.longer, 118963);
  assert.equal(study.differences.same, 666725);
  assert.equal(study.differences.temporal_lost, 201354);
});

test("год состояния сохраняет обход и позволяет вернуться из тупика", () => {
  const fixture = createGraph({
    schema: 1, years: [1929, 2026],
    actors: ["s", "a", "b", "t", "x"].map(id => [id, id, null]),
    films: [
      ["f1", "f1", 1950, [0, 1]], ["f2", "f2", 1930, [0, 2]],
      ["f3", "f3", 1940, [2, 1]], ["f4", "f4", 1945, [1, 3]],
    ],
  });
  assert.equal(solve(fixture, 0, 3, "free").length, 2);
  assert.equal(solve(fixture, 0, 3, "temporal").length, 3);
  assert.equal(solve(fixture, 1, 3, "temporal", fixture.bounds, 1950), null);
  assert.equal(solve(fixture, 0, 4, "free"), null);
  assert.equal(solve(fixture, 0, 3, "temporal", [1930, 1930, 1945, 1945]).length, 3);
  assert.equal(solve(fixture, 0, 3, "temporal", [1929, 1930, 1950, 2026]), null);
  assert.equal(exclusion(fixture.films[3], "temporal", fixture.bounds, 1950), "Раньше текущего года");
});
