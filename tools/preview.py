"""Локальный предпросмотр сайта с разрешённым списком файлов."""
import argparse
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
PAGES = {
    "/": "index.html",
    "/pages/about.html": "pages/about.html",
    "/pages/data.html": "pages/data.html",
}
REDIRECTS = {
    "/about": "/pages/about.html", "/about/": "/pages/about.html",
    "/data": "/pages/data.html", "/data/": "/pages/data.html",
}
FILES = {
    *PAGES.values(),
    "data/info.md", "research/info.md", "research/insights.md",
    "research/oscars-output/graph.json", "research/oscars-output/challenges.json",
    "media/catalog/actors.json", "media/catalog/films.json", "media/catalog/names.json",
}
for folder, suffixes in (
    ("css", {".css"}),
    ("js", {".js"}),
    ("media/catalog/fonts", {".woff2", ".txt"}),
    ("media/catalog/editorial", {".webp"}),
    ("media/catalog/editorial/color", {".jpg", ".jpeg", ".png", ".webp"}),
):
    if (ROOT / folder).is_dir():
        FILES.update(
            path.relative_to(ROOT).as_posix()
            for path in (ROOT / folder).iterdir()
            if path.suffix in suffixes and path.is_file()
        )


class PreviewServer(ThreadingHTTPServer):
    request_queue_size = 64


class PreviewHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def send_head(self):
        path = unquote(urlsplit(self.path).path)
        if path in REDIRECTS:
            self.send_response(301)
            self.send_header("Location", REDIRECTS[path])
            self.end_headers()
            return None
        name = PAGES.get(path, path.lstrip("/"))
        if name.startswith(("media/catalog/people/", "media/movies/")):
            catalog = "films" if name.startswith("media/movies/") else "actors"
            records = json.loads((ROOT / "media/catalog" / f"{catalog}.json").read_text())
            allowed = Path(name).suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"} and any(
                item.get("local") == name for item in records.values()
            )
        else:
            allowed = name in FILES
        target = ROOT / name
        if not allowed or not target.resolve().is_relative_to(ROOT) or not target.is_file():
            self.send_error(404)
            return None
        self.path = "/" + name
        return super().send_head()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    options = parser.parse_args()
    with PreviewServer(("127.0.0.1", options.port), PreviewHandler) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
