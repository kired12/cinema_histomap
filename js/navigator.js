"use strict";

const $ = id => document.getElementById(id);
const number = new Intl.NumberFormat("ru");
const percent = new Intl.NumberFormat("ru", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const normal = value => value.toLocaleLowerCase("ru").replace(/ё/g, "е")
  .normalize("NFD").replace(/\p{M}/gu, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim();

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function press(container, attribute, value) {
  for (const button of $(container).querySelectorAll(`[data-${attribute}]`)) {
    button.setAttribute("aria-pressed", String(button.dataset[attribute] === value));
  }
}

function ending(n, forms) {
  const last = n % 10, lastTwo = n % 100;
  const form = lastTwo >= 11 && lastTwo <= 14 ? 2 : last === 1 ? 0 : last >= 2 && last <= 4 ? 1 : 2;
  return `${number.format(n)} ${forms[form]}`;
}

const stepsText = n => ending(n, ["шаг", "шага", "шагов"]);
const yearsText = n => ending(n, ["год", "года", "лет"]);
const filmsText = n => ending(n, ["фильм", "фильма", "фильмов"]);

const actorLabels = {
  nm0000001: "Фред Астер", nm0000008: "Марлон Брандо", nm0000010: "Джеймс Кэгни",
  nm0000012: "Бетт Дейвис", nm0000020: "Генри Фонда", nm0000022: "Кларк Гейбл",
  nm0000030: "Одри Хепбёрн", nm0000031: "Кэтрин Хепбёрн", nm0000335: "Гленн Клоуз",
  nm0000059: "Лоренс Оливье", nm0000071: "Джеймс Стюарт",
  nm0000072: "Элизабет Тейлор", nm0000078: "Джон Уэйн", nm0000093: "Брэд Питт",
  nm0000110: "Кеннет Брана", nm0000134: "Роберт Де Ниро", nm0000138: "Леонардо Ди Каприо",
  nm0000146: "Рэйф Файнс", nm0000148: "Харрисон Форд", nm0000151: "Морган Фримен",
  nm0000158: "Том Хэнкс", nm0000197: "Джек Николсон", nm0000209: "Тим Роббинс",
  nm0000210: "Джулия Робертс", nm0000243: "Дензел Вашингтон", nm0000257: "Алан Алда",
  nm0000404: "Джейн Фонда", nm0000658: "Мерил Стрип", nm0000701: "Кейт Уинслет",
  nm0000706: "Мишель Йео", nm0000849: "Хавьер Бардем", nm0000949: "Кейт Бланшетт",
  nm0001076: "Джоан Кроуфорд", nm0001590: "Чезз Пальминтери", nm0001627: "Сидни Пуатье",
  nm0001800: "Рип Торн", nm0001804: "Стэнли Туччи", nm0002048: "Мелвин Дуглас",
  nm0004266: "Энн Хэтэуэй", nm0205626: "Виола Дэвис", nm0267812: "Вера Фармига",
  nm0310980: "Джанет Гейнор", nm0364455: "Барбара Харрис", nm0609944: "Вагнер Моура",
  nm0702841: "Ке Хюи Куан", nm0753314: "Марк Райлэнс", nm0790454: "Норма Ширер",
  nm0841797: "Глория Свенсон", nm1289434: "Эмили Блант", nm1297015: "Эмма Стоун",
  nm1469236: "Оливия Колман", nm1519680: "Сирша Ронан", nm1706767: "Джона Хилл",
  nm2225369: "Дженнифер Лоуренс", nm2257207: "Дэниел Калуя", nm3154303: "Тимоти Шаламе",
  nm0000201: "Мишель Пфайффер", nm0000980: "Джим Бродбент",
  nm0330143: "Декстер Гордон", nm0436706: "Ида Каминьска", nm0545376: "Колетт Маршан",
};
const portraits = {
  nm0001076: "crawford-small", nm0004266: "hathaway-small", nm0790454: "shearer",
  nm0002048: "douglas", nm0000658: "streep", nm0000146: "fiennes", nm1519680: "ronan",
  nm0000949: "blanchett", nm0000197: "nicholson", nm0267812: "farmiga",
};

function colorURL(name){
  const key=name.replace(/-small$/, "");
  return window.__LOCAL_COLOR_PORTRAITS__?.[key];
}
function useColor(img, name){
  const url=colorURL(name); if(!url)return;
  const photo=new Image(); photo.referrerPolicy="no-referrer";
  photo.onload=()=>{ const picture=img.closest("picture"); if(picture)picture.querySelectorAll("source").forEach(s=>s.remove()); img.src=url; };
  photo.src=url;
}
for(const img of document.querySelectorAll(".cover-photo img,.cast-portrait img,.finale-cast img[data-portrait]")){
  ActorMedia.watchImage(img, img.closest(".cover-photo") || img);
  const name=img.dataset.portrait || img.getAttribute("src")?.split("/").pop().replace(/\.webp$/,""); if(name)useColor(img,name);
}

function filmFallback(poster, id, title) {
  poster.classList.remove("media-loading");
  poster.classList.add("is-missing");
  const link=el("a",title,"film-fallback");
  link.href=`https://www.imdb.com/title/${id}/`;
  link.target="_blank";
  link.rel="noopener noreferrer";
  poster.replaceChildren(link);
}

function showFilmPoster(poster, id, title) {
  const film = ActorMedia.film(id);
  const local = /^media\/movies\/[\w.-]+\.(?:jpg|jpeg|png|webp)$/i.test(film?.local || "") ? film.local : "";
  const remote = /^https:\/\//i.test(film?.url || "") ? film.url : "";
  const sources = [local, remote].filter(Boolean);
  if (!sources.length) {
    filmFallback(poster, id, title);
    return;
  }
  const image = el("img");
  image.alt = `Афиша «${title}»`;
  image.loading = "lazy";
  image.decoding = "async";
  image.referrerPolicy = "no-referrer";
  function loadNext() {
    const source = sources.shift();
    if (!source) {
      filmFallback(poster, id, title);
      return;
    }
    ActorMedia.watchImage(image, poster, source);
    image.addEventListener("error", loadNext, { once: true });
  }
  poster.replaceChildren(image);
  loadNext();
}

window.ActorMedia.ready.then(() => {
  for (const article of document.querySelectorAll("[data-poster-id]")) {
    showFilmPoster(article.querySelector(".poster"), article.dataset.posterId,
      article.querySelector("figcaption b").textContent);
  }
});

const releaseFrames = [...document.querySelectorAll(".reel-frame")];
const releaseLinks = [...document.querySelectorAll(".release-ruler a")];
if ("IntersectionObserver" in window) {
  document.documentElement.classList.add("has-route-observer");
  const active = new IntersectionObserver(records => {
    for (const record of records) {
      if (!record.isIntersecting) continue;
      releaseFrames.forEach(frame => frame.classList.toggle("is-current", frame === record.target));
      releaseLinks.forEach(link => {
        if (link.hash === `#${record.target.id}`) link.setAttribute("aria-current", "step");
        else link.removeAttribute("aria-current");
      });
    }
  }, { rootMargin: "-32% 0px -42% 0px" });
  releaseFrames.forEach(frame => active.observe(frame));
}


// A single comparison, with the denominator fixed to all directed pairs.
const reachDots = $("reach-dots");
const dots = Array.from({length:40}, () => el("span", undefined, "reach-dot"));
reachDots.replaceChildren(...dots);
let reachMode = "free";
function updateReach(mode) {
  reachMode = mode;
  const value = mode === "temporal" ? 79.12 : 99.40;
  press("reach-mode", "mode", mode);
  $("reach-number").replaceChildren(document.createTextNode(percent.format(value)), el("span", "%"));
  $("reach-label").textContent = mode === "temporal" ? "пар связаны через фильмы в порядке их выхода" : "пар номинантов связаны через фильмы";
  const count = value * dots.length / 100;
  dots.forEach((dot,i)=>dot.style.setProperty("--fill",`${100*Math.max(0,Math.min(1,count-i))}%`));
}
$("reach-mode").addEventListener("click", e=>{const b=e.target.closest("[data-mode]");if(b)updateReach(b.dataset.mode);});
updateReach("free");

let personalObserver;
let graph, challenges = [], start, target, mode = "free", editing = "start", generation = 0, animationTimer = null, pending = null, searches = 0;
const params = new URLSearchParams(location.search);
function closeSearch(){const d=$("search-stage");if(d.open)d.close();document.documentElement.classList.remove("search-open");}
$("search-stage").addEventListener("cancel",e=>{e.preventDefault();if(pending)showResult(pending.route,pending.stamp);});
const preferred = ["nm0000146","nm1519680","nm0001076","nm0004266","nm0000658","nm0000949","nm0000197","nm0000138","nm0000093","nm3154303","nm0000030","nm0000080","nm1297015","nm0000151"];
let namesIndex = {};
const displayName = i=>namesIndex[graph.actors[i].id]?.name || actorLabels[graph.actors[i].id] || graph.actors[i].name;
const initials = name=>name.trim().split(/\s+/).slice(0,2).map(part=>part[0]).join("").toUpperCase();
const mediaURL = name=>window.__OSCARS_MEDIA__?.[name] || `media/catalog/editorial/${name}.webp`;
function actorSources(i){
  const id=graph.actors[i].id, editorial=portraits[id], item=ActorMedia.index(id);
  return [...new Set([editorial&&colorURL(editorial),editorial&&mediaURL(editorial),item?.local,item?.url].filter(Boolean))];
}
function filmSources(f){const item=ActorMedia.film(f.id);return [item?.local,item?.url].filter(Boolean);}

function tile(i) {
  const actor = graph.actors[i], name = displayName(i), box = el("div",undefined,"portrait-tile");
  box.append(el("span", initials(name), "initials"));
  if(portraits[actor.id]) {
    const img = el("img"); img.alt = ""; img.loading = "lazy"; img.decoding = "async";
    img.addEventListener("error",()=>img.remove(),{once:true});
    ActorMedia.watchImage(img, box, mediaURL(portraits[actor.id]));
    box.append(img); useColor(img,portraits[actor.id]);
  }
  if(window.ActorMedia) ActorMedia.observe(box,actor.id,!!portraits[actor.id]);
  return box;
}
function pickButton(i, side) {
  const b = el("button",undefined,"pick-button"); b.type="button";
  b.setAttribute("aria-label",`Изменить ${side === "start" ? "первого" : "второго"} актёра: ${displayName(i)}`);
  const label=el("span",undefined,"pick-label");
  label.innerHTML='<svg class="control-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10" cy="7" r="3"/><path d="M3 20v-2a7 7 0 0 1 11-5.7M19 11v8m-4-4h8"/></svg><span>Изменить актёра</span>';
  b.append(tile(i),el("span",displayName(i),"pick-name"),label);
  b.onclick=()=>openPicker(side); return b;
}
function renderPicks() { $("pick-start").replaceChildren(pickButton(start,"start")); $("pick-target").replaceChildren(pickButton(target,"target")); }
function setStatus(text) { $("nav-status").textContent=text; }
function invalidate() {
  personalObserver?.disconnect();personalObserver=null;
  generation++; clearTimeout(animationTimer); pending=null; if(window.cancelCinema)window.cancelCinema();
  closeSearch(); $("route-output").hidden=true; $("route-result").hidden=true;
  $("route-span").hidden=true; $("route-span").replaceChildren(); $("route-chain").hidden=true; $("route-chain").replaceChildren(); $("chooser").classList.remove("has-result","long-result");
  $("route-result").replaceChildren(); setStatus("");
}
function setMode(next) { if(next===mode)return; mode=next; invalidate(); press("nav-mode","mode",mode); }
$("nav-mode").addEventListener("click",e=>{const b=e.target.closest("[data-mode]");if(b)setMode(b.dataset.mode);});
function openPicker(side) {
  if(!graph)return; editing=side; $("actor-search").value="";
  $("dialog-title").textContent=side==="start"?"От кого начать?":"Кого найти?";
  renderOptions(""); $("actor-dialog").showModal(); $("actor-search").focus();
}
function renderOptions(query) {
  const key=normal(query), other=editing==="start"?target:start;
  const indices=graph.actors.map((a,i)=>i);
  const all=key ? indices.filter(i=>{
    const actor=graph.actors[i], names=[displayName(i),actor.name,...(namesIndex[actor.id]?.aliases||[])];
    return names.some(name=>normal(name).includes(key));
  }) : [...preferred.map(id=>graph.byId.get(id)).filter(i=>i!==undefined),...indices.sort((a,b)=>displayName(a).localeCompare(displayName(b),"ru"))];
  const matches=[...new Set(all)].filter(i=>i!==other);
  if(key)matches.sort((a,b)=>{const aFirst=normal(displayName(a)).startsWith(key)||normal(graph.actors[a].name).startsWith(key);const bFirst=normal(displayName(b)).startsWith(key)||normal(graph.actors[b].name).startsWith(key);return Number(bFirst)-Number(aFirst)||displayName(a).localeCompare(displayName(b),"ru");});
  const visible=matches;
  $("actor-search-note").textContent=key?(matches.length?(matches.length>visible.length?"Уточните имя":""):"Совпадений нет. Попробуйте оригинальное написание."):"";
  $("actor-options").replaceChildren(...visible.map(i=>{
    const a=graph.actors[i], b=el("button",undefined,"actor-option"), label=el("span",displayName(i),"actor-option-name");
    b.type="button"; if(displayName(i)!==a.name)label.append(el("small",a.name));
    b.append(tile(i),label);
    b.onclick=()=>{if(editing==="start")start=i;else target=i;invalidate();renderPicks();$("actor-dialog").close();$(editing==="start"?"pick-start":"pick-target").querySelector("button").focus();}; return b;
  }));
}
$("actor-search").addEventListener("input",e=>renderOptions(e.target.value));
$("dialog-close").onclick=()=>$("actor-dialog").close();
$("actor-dialog").addEventListener("click",e=>{if(e.target===$("actor-dialog")){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close();}});
$("random-pair").onclick=()=>{
  if(!graph||!challenges.length)return;
  const usable=challenges.filter(c=>graph.byId.has(c.start)&&graph.byId.has(c.target)&&!(graph.byId.get(c.start)===start&&graph.byId.get(c.target)===target));
  if(!usable.length)return;
  const c=usable[Math.floor(Math.random()*usable.length)];start=graph.byId.get(c.start);target=graph.byId.get(c.target);invalidate();renderPicks();findRoute();
};
function svg(tag, attrs={}, text) { const n=document.createElementNS("http://www.w3.org/2000/svg",tag);Object.entries(attrs).forEach(([k,v])=>n.setAttribute(k,v));if(text!==undefined)n.textContent=text;return n; }
// Show an actual local subgraph surrounding the shortest path, not fake BFS counters.
function renderSearchGraph(route, from, to) { return cinematicRoute($("search-graph"),route,from,to,graph,displayName,initials,portraits,mediaURL,colorURL,searches,actorSources); }
function castNode(i) {
  const box=el("div",undefined,"cast-portrait");box.append(tile(i));const a=el("a",displayName(i));a.href=`https://www.imdb.com/name/${graph.actors[i].id}/`;a.target="_blank";a.rel="noopener noreferrer";box.append(a);return box;
}
function routeFrame(move) {
  const f=graph.films[move.film], frame=el("article",undefined,"reel-frame result-frame"), film=el("figure",undefined,"reel-film"), poster=el("div",undefined,"poster");
  film.append(el("span",String(f.year),"reel-year"));
  const title=f.localTitle||f.title;
  if(f.id==="tt0019993")poster.classList.add("poster--wide");
  showFilmPoster(poster,f.id,title);
  const caption=el("figcaption"), a=el("a",title);a.href=`https://www.imdb.com/title/${f.id}/`;a.target="_blank";a.rel="noopener noreferrer";const b=el("b");b.append(a);caption.append(b);if(f.localTitle&&f.localTitle!==f.title)caption.append(el("i",f.title));
  film.append(poster,caption);frame.append(film);return frame;
}
function resultLink() { const url=new URL("https://oscars.kired.media/");url.searchParams.set("from",graph.actors[start].id);url.searchParams.set("to",graph.actors[target].id);url.searchParams.set("mode",mode);url.hash="play";return url; }
function setAddress() { try{if(!window.__OSCARS_GRAPH__&&location.protocol!=="file:")history.replaceState(null,"",resultLink().pathname+resultLink().search+resultLink().hash);}catch(_){} }
function showResult(route, stamp) {
  if(stamp!==generation)return;
  clearTimeout(animationTimer);if(window.cancelCinema)window.cancelCinema();closeSearch();const output=$("route-result");output.hidden=false;output.replaceChildren();
  $("route-output").hidden=false;
  if(route===null){const msg=el("div",undefined,"empty-result");msg.append(el("h3","Маршрут не найден"),el("p",mode==="temporal"?"В этой сети нет связи в выбранном направлении при хронологическом порядке фильмов. Попробуйте выбрать актёров в обратном порядке или разрешить любые годы.":"В этой исследуемой сети нет цепочки между выбранными людьми. Попробуйте другую пару."));output.append(msg);setStatus("Маршрут не найден.");setAddress();return;}
  if(!route.length){output.append(el("p","Выбран один и тот же актёр."));setStatus("");return;}
  const years=route.map(m=>graph.films[m.film].year), min=Math.min(...years),max=Math.max(...years);
  const chain=$("route-chain");chain.replaceChildren();
  const side=el("aside",undefined,"reel-nav"), ruler=el("nav",undefined,"release-ruler personal-ruler"), frames=el("div",undefined,"reel-frames");
  ruler.setAttribute("aria-label","Годы фильмов в порядке маршрута");side.append(ruler);
  route.forEach((move,i)=>{
    const frame=routeFrame(move);frame.id=`personal-film-${i+1}`;
    frame.prepend(castNode(move.from));frame.append(castNode(move.to));frames.append(frame);
    const year=el("a",String(years[i]));year.href=`#${frame.id}`;year.title=`Фильм ${i+1}: ${graph.films[move.film].localTitle||graph.films[move.film].title}`;
    year.style.setProperty("--at",`${route.length===1?0:i/(route.length-1)*100}%`);ruler.append(year);
  });
  ruler.style.setProperty("--ruler-steps",route.length);chain.append(side,frames);
  if("IntersectionObserver" in window){
    const active=new IntersectionObserver(records=>{for(const r of records){if(!r.isIntersecting)continue;for(const link of ruler.children){if(link.hash===`#${r.target.id}`)link.setAttribute("aria-current","step");else link.removeAttribute("aria-current");}}},{rootMargin:"-30% 0px -40% 0px"});
    frames.querySelectorAll("article").forEach(frame=>active.observe(frame));personalObserver=active;
  }
  chain.hidden=false; $("route-span").hidden=false;
  $("chooser").classList.add("has-result");
  const span=$("route-span");span.replaceChildren(el("span",filmsText(route.length),"span-count"),el("strong",yearsText(max-min),"span-years"),el("span",min===max?String(min):`${min} — ${max}`,"span-range"));
  const share=el("button","Создать карточку ↗","share-trigger");share.type="button";share.onclick=()=>openShare(route);output.append(share);
  setStatus("");setAddress();
  $("route-span").scrollIntoView({block:"start",behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"});
}
let shareObjectURL;
async function openShare(route){
  const dialog=$("share-dialog"), note=$("share-note"), preview=$("share-preview"), download=$("share-download");
  const href=resultLink().href, stamp=generation;$("share-link").textContent="Копировать ссылку";
  note.textContent="Готовим изображение…";preview.hidden=true;download.hidden=true;
  if(shareObjectURL){URL.revokeObjectURL(shareObjectURL);shareObjectURL=null;}
  dialog.showModal();
  try{
    const people=[start,...route.map(m=>m.to)].map(i=>({name:displayName(i),sources:actorSources(i)}));
    const films=route.map(m=>{const f=graph.films[m.film];return {title:f.localTitle||f.title,year:f.year,sources:filmSources(f)};});
    const blob=await CinemaCard.make({people,films,mode,href});
    if(stamp!==generation||!dialog.open)return;
    shareObjectURL=URL.createObjectURL(blob);preview.src=shareObjectURL;preview.hidden=false;download.href=shareObjectURL;download.hidden=false;note.textContent="";
  }catch(e){note.textContent="Не удалось создать изображение. Попробуйте ещё раз.";console.warn(e);}
}
$("share-close").onclick=()=>$("share-dialog").close();
$("share-link").onclick=async()=>{try{await navigator.clipboard.writeText(resultLink().href);$("share-link").textContent="Ссылка скопирована";}catch(_){$("share-note").textContent=resultLink().href;}};
function findRoute() {
  if(!graph)return;invalidate();const stamp=generation;
  if(start===target){setStatus("Выберите двух разных актёров.");return;}
  $("route-output").hidden=false;setStatus("");
  requestAnimationFrame(()=>{
    if(stamp!==generation)return;
    let route;try{route=OscarPaths.solve(graph,start,target,mode);}catch(err){setStatus("Не удалось построить маршрут. Попробуйте ещё раз.");$("route-output").hidden=true;return;}
    pending={route,stamp};searches++;
    if(!route?.length||matchMedia("(prefers-reduced-motion: reduce)").matches){showResult(route,stamp);return;}
    $("search-stage").showModal();document.documentElement.classList.add("search-open");$("search-caption").textContent="Ищем связь…";
    const duration=renderSearchGraph(route,start,target);
    animationTimer=setTimeout(()=>{if(stamp!==generation)return;$("search-caption").textContent="Связь найдена";animationTimer=setTimeout(()=>showResult(route,stamp),250);},duration);
  });
}
$("find-route").onclick=findRoute;
$("skip-animation").onclick=()=>{if(pending)showResult(pending.route,pending.stamp);};
async function init() {
  try {
    let raw=window.__OSCARS_GRAPH__, tasks=window.__OSCARS_CHALLENGES__;
    if(!raw){const r=await fetch("research/oscars-output/graph.json");if(!r.ok)throw Error("graph");raw=await r.json();}
    if(!tasks){try{const r=await fetch("research/oscars-output/challenges.json");if(r.ok)tasks=await r.json();}catch(_) {}}
    namesIndex=window.__OSCARS_NAMES__||await fetch("media/catalog/names.json").then(r=>r.ok?r.json():{}).catch(()=>({}));
    await window.ActorMedia?.ready;
    graph=OscarPaths.createGraph(raw);challenges=tasks?.challenges||[];
    const defaultStart=graph.byId.get("nm0000146"),defaultTarget=graph.byId.get("nm1519680");
    start=graph.byId.get(params.get("from"))??defaultStart??0;target=graph.byId.get(params.get("to"))??defaultTarget??1;
    if(start===target)target=target===0?1:0;
    mode=params.get("mode")==="temporal"?"temporal":"free";press("nav-mode","mode",mode);renderPicks();
    $("find-route").disabled=false;$("random-pair").disabled=!challenges.length;setStatus("");
    if(params.has("from")&&params.has("to"))findRoute();
  }catch(err){setStatus("Граф недоступен. Для локального просмотра запустите python3 tools/preview.py из каталога проекта.");console.warn(err);}
}
init();
