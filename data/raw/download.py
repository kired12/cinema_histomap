# Загрузка и проверка IMDb Non-Commercial Datasets.
import argparse
import gzip
import hashlib
from http.client import HTTPException
import json
from pathlib import Path
import re
import sys
import tempfile
from urllib.request import Request, urlopen
from zlib import error as ZlibError


BASE_URL = "https://datasets.imdbws.com/"
RAW_DIR = Path(__file__).resolve().parent
SNAPSHOT = "2026-12-09"
TIMEOUT = 60

# Заголовок, размер gzip в байтах, число строк данных и SHA-256 снимка CLEAN.
FILES = {
    "name.basics.tsv.gz": (
        "nconst primaryName birthYear deathYear primaryProfession knownForTitles",
        314236353, 15880527, "27b069f57923a381055bc413aef6a433c830da8e9c35a18cc4c61859332d6946",
    ),
    "title.basics.tsv.gz": (
        "tconst titleType primaryTitle originalTitle isAdult startYear endYear runtimeMinutes genres",
        231928543, 13056306, "3ec5f0924a5066676ee5bb98f2a67674f4078f596427bbbeed96d0d67e62109c",
    ),
    "title.principals.tsv.gz": (
        "tconst ordering nconst category job characters",
        794633737, 103331805, "aa8a49f889e648179f1e027766eb39cb24db6dc5a680210d8c74a2b1715391b9",
    ),
    "title.ratings.tsv.gz": (
        "tconst averageRating numVotes",
        8802100, 1741866, "d550fc97c30691c6a6f3fc1b6dab43120b944c4d2c9cb098f04789d697eae914",
    ),
    "title.akas.tsv.gz": (
        "titleId ordering title region language types attributes isOriginalTitle",
        527331862, 60952220, "d822a857b221129bf1906e61c4d62f8c63925b32ff76946fbaee4a2651bd1f8d",
    ),
}


def equal(name, field, expected, actual):
    if actual != expected:
        raise ValueError(f"{name}: {field}, ожидалось {expected!r}, получено {actual!r}")


def inspect_archive(path, name, size, expected_rows=None, expected_hash=None):
    equal(name, "размер, байт", size, path.stat().st_size)
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if expected_hash is not None:
        equal(name, "SHA-256", expected_hash, digest)
    header = FILES[name][0].replace(" ", "\t").encode()
    with gzip.open(path, "rb") as stream:
        equal(name, "заголовок TSV", header, stream.readline().rstrip(b"\r\n"))
        # Читаем до конца, чтобы gzip проверил контрольную сумму и длину.
        records = 0
        last_byte = b"\n"
        while block := stream.read(1024 * 1024):
            records += block.count(b"\n")
            last_byte = block[-1:]
        records += last_byte != b"\n"
    if records == 0:
        raise ValueError(f"{name}: архив не содержит строк данных")
    if expected_rows is not None:
        equal(name, "строки TSV", expected_rows, records)
    return {"size_bytes": size, "rows": records, "sha256": digest}


def request(name, method="GET", etag=None):
    headers = {"Accept-Encoding": "identity", "User-Agent": "Cinema-Histomap/1.0"}
    if etag:
        headers["If-Match"] = etag
    return urlopen(Request(BASE_URL + name, method=method, headers=headers), timeout=TIMEOUT)


def version(headers, name):
    run_date = headers.get("x-amz-meta-run-date", "")
    etag = headers.get("ETag", "")
    length = headers.get("Content-Length", "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", run_date) or not etag or not length.isdecimal():
        raise ValueError(f"{name}: IMDb не вернул дату снимка, ETag или размер")
    return run_date, etag, int(length)


def download(name, target, size, expected_version=None):
    etag = expected_version[1] if expected_version else None
    with request(name, etag=etag) as source:
        if expected_version:
            equal(name, "версия файла", expected_version, version(source.headers, name))
        advertised = source.headers.get("Content-Length")
        if advertised is not None:
            equal(name, "размер на сервере", size, int(advertised))
        written = 0
        with target.open("xb") as output:
            while block := source.read(1024 * 1024):
                written += len(block)
                if written > size:
                    raise ValueError(f"{name}: сервер прислал больше {size} байт")
                output.write(block)
    equal(name, "скачано байт", size, written)


def pinned():
    missing = []
    for name, (_, size, records, digest) in FILES.items():
        path = RAW_DIR / name
        if not path.exists():
            missing.append(name)
            continue
        inspect_archive(path, name, size, records, digest)
        print(f"Проверен {name}", flush=True)

    for name in missing:
        _, size, records, digest = FILES[name]
        with tempfile.TemporaryDirectory(prefix=".download-", dir=RAW_DIR) as directory:
            archive = Path(directory) / name
            download(name, archive, size)
            inspect_archive(archive, name, size, records, digest)
            # Создаём итоговое имя без перезаписи файла, появившегося параллельно.
            (RAW_DIR / name).hardlink_to(archive)
        print(f"Скачан и проверен {name}", flush=True)


def latest():
    versions = {}
    for name in FILES:
        with request(name, method="HEAD") as response:
            versions[name] = version(response.headers, name)
    dates = {meta[0] for meta in versions.values()}
    if len(dates) != 1:
        raise ValueError(f"IMDb отдаёт файлы разных снимков: {', '.join(sorted(dates))}")
    run_date = dates.pop()
    snapshots = RAW_DIR / "snapshots"
    snapshots.mkdir(exist_ok=True)
    target = snapshots / run_date
    if target.exists():
        manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
        equal(target.name, "дата снимка", run_date, manifest["snapshot"])
        for name, (_, etag, size) in versions.items():
            previous = manifest["files"][name]
            equal(name, "ETag", etag, previous["etag"])
            inspect_archive(target / name, name, size, previous["rows"], previous["sha256"])
        print(f"Проверен снимок {target}", flush=True)
        return

    with tempfile.TemporaryDirectory(prefix=".download-", dir=snapshots) as directory:
        staged = Path(directory) / run_date
        staged.mkdir()
        files = {}
        for name, meta in versions.items():
            archive = staged / name
            download(name, archive, meta[2], expected_version=meta)
            files[name] = {"etag": meta[1], **inspect_archive(archive, name, meta[2])}
            print(f"Скачан и проверен {name}", flush=True)
        for name, expected in versions.items():
            with request(name, method="HEAD") as response:
                equal(name, "версия после загрузки", expected, version(response.headers, name))
        manifest = {"snapshot": run_date, "source": BASE_URL, "files": files}
        (staged / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        staged.rename(target)
    print(f"Готов снимок {target}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Загрузка и проверка IMDb Non-Commercial Datasets.")
    parser.add_argument("--latest", action="store_true", help="скачать свежий снимок в snapshots")
    args = parser.parse_args()
    try:
        if args.latest:
            latest()
        else:
            pinned()
    except (OSError, EOFError, ValueError, KeyError, HTTPException, ZlibError) as error:
        print(f"Ошибка загрузки или проверки: {error}", file=sys.stderr)
        if not args.latest:
            print(f"Сайт IMDb обновляется ежедневно. Снимок {SNAPSHOT} может быть недоступен. "
                  "Для свежей версии предусмотрен --latest.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
