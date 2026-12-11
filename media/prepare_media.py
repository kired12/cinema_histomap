"""Сохранить локальные миниатюры цветных редакционных портретов."""
import fcntl
import json
from urllib.parse import unquote, urlsplit

from prepare_actor_media import C, CLOCK, ROOT, clock, commons_images, download, read


def main():
    source = read(ROOT / 'media/portraits.json', {})
    files = {
        name: unquote(urlsplit(item['source']).path.split('File:', 1)[1])
        for name, item in source.items()
    }
    folder = ROOT / 'media/catalog/editorial/color'
    cache = folder / 'manifest.json'
    try:
        with (C / 'request.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            clock.update(read(CLOCK, {}))
            index = read(cache, {})
            matches = commons_images(file for name, file in files.items() if name not in index)
            index.update({name: matches[file] for name, file in files.items() if file in matches})
            download(index, cache, folder)
    except BlockingIOError:
        print('Загрузчик медиа уже запущен.')
        return 1
    except (OSError, ValueError, RuntimeError) as error:
        print(f'Загрузка прервана, прогресс сохранён: {error}')
        return 1
    local = {name: item['local'] for name, item in index.items() if item.get('local')}
    script = ROOT / 'js/local-portraits.js'
    script.write_text('window.__LOCAL_COLOR_PORTRAITS__ = ' + json.dumps(local, ensure_ascii=False) + ';\n')
    print(f'Цветные редакционные портреты: {len(local)}/{len(files)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
