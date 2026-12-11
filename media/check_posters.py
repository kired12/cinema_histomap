"""Проверить прямые ссылки афиш в текущем графе и записать отчёт CSV."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from io import BytesIO
import json
from pathlib import Path
from threading import Lock
import time
from urllib.parse import urlsplit

from PIL import Image, UnidentifiedImageError
import requests


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "research/oscars-output"
CATALOG = ROOT / "media/catalog/films.json"
MAX_IMAGE_BYTES = 12 * 1024 * 1024


def check_poster(session, url):
    if not url:
        return "missing", ""
    address = urlsplit(url)
    if address.scheme != "https" or not address.hostname or address.username is not None:
        return "invalid", "Ожидается HTTPS-ссылка на изображение"
    try:
        # Keep the body in memory and mirror the site's no-referrer request.
        with session.get(url, timeout=(8, 15), stream=True) as response:
            if response.status_code != 200:
                return "unavailable", f"HTTP {response.status_code}"
            if urlsplit(response.url).scheme != "https":
                return "unavailable", "Перенаправление за пределы HTTPS"
            mime = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if not mime.startswith("image/"):
                return "invalid", mime or "Ответ без Content-Type"
            body = BytesIO()
            for chunk in response.iter_content(chunk_size=65536):
                body.write(chunk)
                if body.tell() > MAX_IMAGE_BYTES:
                    return "invalid", "Ответ превышает 12 МиБ"
        body.seek(0)
        with Image.open(body) as image:
            image.load()
            return "ok", f"{image.width}×{image.height}"
    except requests.RequestException as error:
        return "unavailable", type(error).__name__
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return "invalid", "Изображение не декодируется"


def check_urls(urls, pace):
    with requests.Session() as session:
        session.headers.update({
            "User-Agent": "SvyazanyKinoEducational/6.1 (https://oscars.kired.media/pages/about.html)",
            "Accept": "image/*",
        })
        results = {}
        for url in urls:
            pace()
            results[url] = check_poster(session, url)
        return results


def check_local(path):
    if not path:
        return ""
    filename = ROOT / path
    if not filename.resolve().is_relative_to(ROOT / "media/movies") or not filename.is_file():
        return "missing"
    try:
        with Image.open(filename) as image:
            image.load()
        return "ok"
    except (OSError, ValueError, Image.DecompressionBombError):
        return "invalid"


def write_report(path, films, checked):
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["imdb_id", "title", "poster_url", "status", "detail", "local_path", "local_status"])
        for imdb_id, title, url, local, local_status in films:
            status, detail = checked.get(url, ("unchecked" if url else "missing", ""))
            writer.writerow([imdb_id, title, url, status, detail, local, local_status])
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    parser.add_argument("--report", type=Path, default=OUTPUT / "poster-audit.csv")
    parser.add_argument("--workers", type=int, choices=range(1, 25), default=4, metavar="1–24")
    parser.add_argument("--resume", action="store_true", help="использовать успешные проверки из отчёта для тех же ссылок")
    args = parser.parse_args()
    graph = json.loads((OUTPUT / "graph.json").read_text(encoding="utf-8"))
    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
    films = []
    for imdb_id, title, *_ in graph["films"]:
        record = catalog.get(imdb_id, {})
        local = record.get("local") or ""
        films.append((imdb_id, title, record.get("url") or "", local, check_local(local)))
    checked = {}
    if args.resume and args.report.exists():
        with args.report.open(encoding="utf-8", newline="") as stream:
            checked = {
                row["poster_url"]: ("ok", row["detail"])
                for row in csv.DictReader(stream) if row["status"] == "ok"
            }
    urls = list(dict.fromkeys(url for _, _, url, _, _ in films if url and url not in checked))
    if urls:
        lock = Lock()
        next_request = 0.0

        def pace():
            nonlocal next_request
            with lock:
                now = time.monotonic()
                scheduled = max(now, next_request)
                next_request = scheduled + 0.05
            time.sleep(max(0, scheduled - time.monotonic()))

        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            for start in range(0, len(urls), 400):
                batch = urls[start:start + 400]
                partitions = [batch[i::args.workers] for i in range(args.workers)]
                jobs = [executor.submit(check_urls, part, pace) for part in partitions if part]
                for job in jobs:
                    checked.update(job.result())
                write_report(args.report, films, checked)
                print(f"Проверено новых ссылок: {min(start+400, len(urls))}/{len(urls)}.", flush=True)
    write_report(args.report, films, checked)
    counts = Counter(checked[url][0] if url else "missing" for _, _, url, _, _ in films)
    available = sum(local_status == "ok" or checked.get(url, ("", ""))[0] == "ok"
                    for _, _, url, _, local_status in films)
    print(f"Всего: {len(graph['films'])}. Работают: {counts['ok']}. "
          f"Без ссылки: {counts['missing']}. С ошибкой: {counts['invalid'] + counts['unavailable']}.")
    print(f"Доступны на сайте с учётом локальных файлов: {available}/{len(films)}.")
    print(args.report)
    return int(available != len(films))


if __name__ == "__main__":
    raise SystemExit(main())
