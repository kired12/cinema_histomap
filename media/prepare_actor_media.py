"""Prepare Russian names and permitted Commons portraits. Optional TMDB media (token in env).
Run from any directory. Downloads only when --download is supplied; --retry-missing rechecks completed gaps.
"""
import argparse
import email.utils
import fcntl
import html
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import unquote, urlsplit

import requests


ROOT = Path(__file__).resolve().parents[1]
C = ROOT / 'media/catalog'
CLOCK = C / 'request-state.json'
AGENT = 'SvyazanyKinoEducational/6.0 (contact: https://oscars.kired.media/pages/about.html)'
IMAGE_HOSTS = {'upload.wikimedia.org', 'thumb.wikimedia.org', 'image.tmdb.org'}
HTTP = requests.Session()
clock = {}


def read(path, default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def save(path, data):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def media_host(url):
    parsed = urlsplit(url)
    return parsed.scheme == 'https' and parsed.hostname in IMAGE_HOSTS


def defer(host, seconds):
    clock[host] = max(clock.get(host, 0), time.time() + seconds)
    save(CLOCK, clock)


def retry_delay(value, attempt):
    try:
        return max(65, float(value))
    except ValueError:
        try:
            return max(65, email.utils.parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            return 65 * (attempt + 1)


def request(url, params=None, binary=False, token=None):
    host = urlsplit(url).hostname
    gap = 65 if host == 'query.wikidata.org' else 1.2
    if binary and host in IMAGE_HOSTS:
        gap = 0.6
    headers = {'User-Agent': AGENT, 'Accept': 'image/*' if binary else 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    for attempt in range(3):
        wait = max(0, clock.get(host, 0) - time.time())
        if wait > 2:
            print(f'{host}: ожидание {wait:.0f} с по лимиту API', flush=True)
        time.sleep(wait)
        defer(host, gap)
        try:
            with HTTP.get(url, params=params, headers=headers, timeout=(15, 55), stream=binary) as response:
                if response.status_code in {429, 502, 503, 504}:
                    defer(host, retry_delay(response.headers.get('Retry-After', ''), attempt))
                    if attempt < 2:
                        continue
                response.raise_for_status()
                if binary:
                    if not response.headers.get('Content-Type', '').startswith('image/'):
                        raise ValueError('Ответ не является изображением')
                    body = bytearray()
                    for block in response.iter_content(chunk_size=65536):
                        body.extend(block)
                        if len(body) > 1_000_000:
                            raise ValueError('Миниатюра превышает 1 МБ')
                    if len(body) <= 200:
                        raise ValueError('Ответ слишком мал для миниатюры')
                    return body
                data = response.json()
                if data.get('error', {}).get('code') == 'maxlag':
                    defer(host, retry_delay(response.headers.get('Retry-After', ''), attempt))
                    continue
                if 'error' in data:
                    raise ValueError(str(data['error']))
                return data
        except (requests.Timeout, requests.ConnectionError):
            defer(host, 65 * (attempt + 1))
            if attempt == 2:
                raise
    raise RuntimeError('Сервис не выполнил запрос после трёх попыток')


def clean(value):
    return html.unescape(re.sub(r'<[^>]+>', '', value or '')).strip()


def norm(title):
    return title.replace('_', ' ').casefold()


def commons_images(files):
    images = {}
    files = list(dict.fromkeys(files))
    for pos in range(0, len(files), 35):
        batch = files[pos:pos + 35]
        result = request('https://commons.wikimedia.org/w/api.php', {
            'action': 'query', 'format': 'json', 'maxlag': 5,
            'prop': 'imageinfo', 'iiprop': 'url|extmetadata',
            'iiurlwidth': 330,
            'iiextmetadatafilter': 'Artist|LicenseShortName|LicenseUrl|Copyrighted|Restrictions',
            'titles': '|'.join('File:' + name for name in batch),
        })
        query = result.get('query', {})
        renamed = {norm(row['from']): norm(row['to']) for row in query.get('normalized', [])}
        pages = {norm(page['title']): page for page in query.get('pages', {}).values()}
        for name in batch:
            key = norm('File:' + name)
            entries = pages.get(renamed.get(key, key), {}).get('imageinfo', [])
            if not entries:
                continue
            item = entries[0]
            meta = {key: value.get('value', '') for key, value in item.get('extmetadata', {}).items()}
            license_name = meta.get('LicenseShortName', '')
            url = item.get('thumburl', '')
            license_pattern = r'(?:CC BY(?:-SA)? [0-9.]+(?: [A-Z]{2,3})?|CC0(?: [0-9.]+)?|Public domain|PD)'
            if not re.fullmatch(license_pattern, license_name, re.I) or not media_host(url):
                continue
            images[name] = {
                'status': 'found', 'url': url, 'source': item['descriptionurl'],
                'author': clean(meta.get('Artist')) or None, 'license': license_name,
                'licenseURL': meta.get('LicenseUrl', ''), 'file': name,
            }
            if meta.get('Restrictions'):
                images[name]['restrictions'] = clean(meta['Restrictions'])
    return images


def resolve(ids, *, films=False):
    values = ' '.join(json.dumps(item) for item in ids)
    if films:
        query = f"""
            SELECT DISTINCT ?id ?person ?image WHERE {{
              VALUES ?id {{ {values} }}
              ?person wdt:P345 ?id.
              OPTIONAL {{ ?person wdt:P3383 ?image. }}
            }}
        """
    else:
        query = f"""
            SELECT DISTINCT ?id ?person ?ru ?article ?image WHERE {{
              VALUES ?id {{ {values} }}
              ?person wdt:P345 ?id; wdt:P31 wd:Q5.
              OPTIONAL {{ ?person rdfs:label ?ru. FILTER(LANG(?ru)="ru") }}
              OPTIONAL {{ ?article schema:about ?person; schema:isPartOf <https://ru.wikipedia.org/> . }}
              OPTIONAL {{ ?person wdt:P18 ?image. }}
            }}
        """
    data = request('https://query.wikidata.org/sparql', {'query': query, 'format': 'json'})
    people, files, labels, articles = {}, {}, {}, {}
    for row in data['results']['bindings']:
        imdb_id = row['id']['value']
        qid = row['person']['value'].replace('http:', 'https:')
        people.setdefault(imdb_id, set()).add(qid)
        if 'ru' in row:
            labels[imdb_id] = row['ru']['value']
        if 'article' in row:
            articles[imdb_id] = row['article']['value']
        url = row.get('image', {}).get('value', '')
        file = unquote(url.partition('/Special:FilePath/')[2])
        if re.search(r'\.(jpe?g|png|webp|tiff?)$', file, re.I):
            files.setdefault(imdb_id, []).append(file)
    unique = {key: next(iter(matches)) for key, matches in people.items() if len(matches) == 1}
    images = commons_images(name for key in unique for name in files.get(key, []))
    records = {}
    for key in ids:
        options = sorted(set(files.get(key, [])), key=str.casefold)
        media = next((images[name] for name in options if name in images), None)
        if key not in unique:
            records[key] = {'status': 'no_unique_match', 'wikidata': None}
        elif media is None:
            reason = 'no_eligible_image' if options else 'no_commons_file'
            records[key] = {'status': reason, 'wikidata': unique[key]}
        else:
            records[key] = {**media, 'wikidata': unique[key]}
    return records, {
        key: {'name': labels[key], 'status': 'wikidata_ru', 'source': unique[key],
              **({'ru_article': articles[key]} if key in articles else {})}
        for key in labels
        if key in unique and re.search('[А-Яа-яЁё]', labels[key])
    }


def download(index, path, folder):
    folder.mkdir(parents=True, exist_ok=True)
    for imdb_id, item in index.items():
        url = item.get('url', '')
        if not media_host(url) or item.get('local') and (ROOT / item['local']).is_file():
            continue
        extension = Path(urlsplit(url).path).suffix.lower()
        target = folder / (imdb_id + (extension if extension in {'.jpeg', '.png', '.webp'} else '.jpg'))
        try:
            body = request(url, binary=True)
        except requests.HTTPError as error:
            status = error.response.status_code
            if status not in {400, 403, 404, 410}:
                raise
            item['download_issue'] = f'HTTP {status}'
        except ValueError as error:
            item['download_issue'] = str(error)
        else:
            temporary = target.with_suffix('.tmp')
            temporary.write_bytes(body)
            temporary.replace(target)
            item['local'] = target.relative_to(ROOT).as_posix()
            item.pop('download_issue', None)
            print(f'{imdb_id}: миниатюра сохранена', flush=True)
        save(path, index)


def tmdb_fill(ids, index, path, kind, token, names=None):
    results = 'person_results' if kind == 'person' else 'movie_results'
    image_field = 'profile_path' if kind == 'person' else 'poster_path'
    width = 'w185' if kind == 'person' else 'w342'
    for imdb_id in ids:
        item = index.setdefault(imdb_id, {})
        need_image = not item.get('local') and (not item.get('url') or item.get('download_issue'))
        need_name = names is not None and names[imdb_id]['status'] in {
            'provisional', 'no_russian_source', 'no_unique_match',
        }
        if item.get('tmdb_checked') or not (need_image or need_name):
            continue
        data = request('https://api.themoviedb.org/3/find/' + imdb_id, {
            'external_source': 'imdb_id', 'language': 'ru-RU',
        }, token=token)
        rows = data.get(results, [])
        if len(rows) == 1:
            row = rows[0]
            filename = row.get(image_field) or ''
            source = f'https://www.themoviedb.org/{kind}/{row["id"]}'
            if need_image and re.fullmatch(r'/[A-Za-z0-9_.-]+', filename):
                item.update({
                    'status': 'found', 'url': 'https://image.tmdb.org/t/p/' + width + filename,
                    'source': source, 'license': 'TMDB — условия использования, права на публикацию нужно проверить',
                    'provider': 'tmdb', 'author': None,
                })
                for key in ('download_issue', 'licenseURL', 'file', 'restrictions'):
                    item.pop(key, None)
            if need_name and re.search('[А-Яа-яЁё]', row.get('name', '')):
                names[imdb_id].update(name=row['name'], status='tmdb_ru', source=source)
                save(C / 'names.json', names)
        if not item.get('status'):
            item['status'] = 'no_tmdb_image'
        item['tmdb_checked'] = True
        save(path, index)
        print(f'{imdb_id}: TMDB проверен', flush=True)


def priority_films(graph, limit):
    output = ROOT / 'research/oscars-output'
    tasks_path, study_path = output / 'challenges.json', output / 'study.json'
    if not tasks_path.is_file() or not study_path.is_file():
        raise FileNotFoundError('Для отбора фильмов нужны challenges.json и study.json.')
    tasks = read(tasks_path, {})['challenges']
    study = read(study_path, {})['A_game']
    films = {row[0] for row in graph['films']}
    chosen = ['tt0019993', 'tt0035537', 'tt0079875', 'tt33612209']
    chosen.extend(
        step['film'] for task in tasks for route in task['routes'] for step in route
    )
    chosen.extend(row['film'] for row in study['films'])
    chosen.extend(row[0] for row in sorted(graph['films'], key=lambda row: -len(row[3])))
    return list(dict.fromkeys(film for film in chosen if film in films))[:limit]


def run(args, token):
    graph_path = ROOT / 'research/oscars-output/graph.json'
    if not graph_path.is_file():
        raise FileNotFoundError('Сначала подготовьте research/oscars-output/graph.json по инструкции в README.md.')
    graph = read(graph_path, {})
    ids = [row[0] for row in graph['actors']]
    actor_path, film_path, name_path = (C / f'{name}.json' for name in ('actors', 'films', 'names'))
    actors, films, names = (read(path, {}) for path in (actor_path, film_path, name_path))
    for actor, original, *_ in graph['actors']:
        names.setdefault(actor, {'name': original, 'original': original, 'status': 'provisional'})
    if not args.skip_wikidata:
        todo = [
            actor for actor in ids
            if not actors.get(actor, {}).get('commons_checked')
            or args.retry_missing and not actors[actor].get('url') and not actors[actor].get('local')
        ]
        for pos in range(0, len(todo), args.batch_size):
            batch = todo[pos:pos + args.batch_size]
            found, labels = resolve(batch)
            for actor, record in found.items():
                entry = actors.setdefault(actor, {})
                if not entry.get('local') and (record.get('url') or not entry.get('url')):
                    entry.update(record)
                entry['commons_checked'] = True
                name = names[actor]
                if name.get('status') == 'manual_verified':
                    continue
                label = labels.get(actor)
                if label is None:
                    name.update(status='no_russian_source' if record['wikidata'] else 'no_unique_match',
                                source=record['wikidata'])
                    continue
                parts = label['name'].split(', ')
                spelling = ' '.join(reversed(parts)) if len(parts) == 2 else label['name']
                if name['status'] in {'editorial', 'review_conflict'} and spelling != name['name']:
                    name.update(label, name=name['name'], status='review_conflict', wikidata_label=spelling)
                else:
                    name.update(label, name=spelling)
                    name.pop('wikidata_label', None)
            save(actor_path, actors)
            save(name_path, names)
            print(f'Участники: {min(pos + len(batch), len(todo))}/{len(todo)}', flush=True)
    if args.films:
        selected = priority_films(graph, args.film_limit)
        if not args.skip_wikidata:
            todo = [film for film in selected if not films.get(film, {}).get('local')
                    and (not films.get(film, {}).get('commons_checked') or args.retry_missing)]
            for pos in range(0, len(todo), args.batch_size):
                batch = todo[pos:pos + args.batch_size]
                found, _ = resolve(batch, films=True)
                for film, record in found.items():
                    entry = films.setdefault(film, {})
                    if record.get('url') or not entry.get('url'):
                        entry.update(record)
                    entry['commons_checked'] = True
                save(film_path, films)
                print(f'Фильмы: {min(pos + len(batch), len(todo))}/{len(todo)}', flush=True)
        if args.tmdb:
            tmdb_fill(selected, films, film_path, 'movie', token)
    if args.tmdb:
        tmdb_fill(ids, actors, actor_path, 'person', token, names)
    if args.download:
        download(actors, actor_path, C / 'people')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--download', action='store_true', help='сохранить локальные миниатюры')
    parser.add_argument('--retry-missing', action='store_true', help='снова проверить пропуски')
    parser.add_argument('--tmdb', action='store_true', help='дополнить через TMDB_READ_TOKEN')
    parser.add_argument('--films', action='store_true', help='проверить постеры приоритетных фильмов')
    parser.add_argument('--film-limit', type=int, default=200)
    parser.add_argument('--batch-size', type=int, default=250, choices=range(1, 251), metavar='1–250')
    parser.add_argument('--skip-wikidata', action='store_true')
    args = parser.parse_args()
    if args.film_limit < 1:
        parser.error('--film-limit должен быть положительным')
    token = os.environ.get('TMDB_READ_TOKEN')
    if args.tmdb and not token:
        parser.error('Задайте собственный TMDB_READ_TOKEN в окружении')
    try:
        with (C / 'request.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            clock.update(read(CLOCK, {}))
            return run(args, token)
    except BlockingIOError:
        print('Загрузчик уже запущен.')
        return 1
    except (OSError, ValueError, RuntimeError) as error:
        print('Загрузка прервана, прогресс сохранён:', error, flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
