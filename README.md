# CINEMA HISTOMAP

## О проекте

Интерактивная карта актёрских карьер в кино за 1929–2026 годы. Проект исследует, как менялись поколения актёров, где их карьеры пересекались и кто связывал разные эпохи через совместные фильмы. В основе — данные IMDb об основных экранных кредитах.

## Карта

Откройте [index.html](index.html) в браузере. В файле уже есть данные и код. Страница работает офлайн.

Прокрутка меняет исследовательский сюжет рядом с картой. Выбор ленты или поиск по имени открывает исходный AII и число допустимых релизов за год. В сравнении двух актёров можно увидеть общий интервал, число общих лет с релизами и подтверждённые совместные фильмы. Через меню сюжетов можно перейти к нужному наблюдению или оставить только карту.

Цвет обозначает десятилетие дебюта. По умолчанию показана сглаженная доля AII, с отдельным распределением ширины между поколениями и между актёрами внутри поколения. Переключатель «Годовая доля AII» показывает точные годовые доли. [Как построены потоки и подготовлены данные](research/info.md#интерактивная-карта).

Для обновления встроенного снимка из уже рассчитанных исследовательских CSV запустите из корня:

~~~bash
python3 research/update_histomap_data.py
~~~

## Исследование

Для 91 актёра изучены смена поколений, совпадения карьер и связи по совместным фильмам. [Результаты исследования](research/insights.md) · [Методология и воспроизведение](research/info.md)

## Референсы

**[The Histomap](https://www.davidrumsey.com/luna/servlet/detail/RUMSEY~8~1~200375~3001080:The-Histomap-) · Джон Б. Спаркс, 1931.**

![Фрагмент карты The Histomap с цветными потоками на вертикальной шкале времени](./images/histomap-1931.jpg)

**[Demograph](https://alexandrosm.github.io/Demograph/).** Пример интерактивного выделения потока и навигации по длинной шкале

![Выделенный регион и цветные потоки в Demograph](./images/demograph-focus.png)

## Источники данных

Паспорт данных, команды загрузки — в [отдельном файле](data/info.md)

- [IMDb Non-Commercial Datasets](https://data.imdb.com/non-commercial-datasets/)
- [https://data.imdb.com/non-commercial-datasets/#namebasicstsvgz](https://data.imdb.com/non-commercial-datasets/#namebasicstsvgz)
- [https://data.imdb.com/non-commercial-datasets/#titlebasicstsvgz](https://data.imdb.com/non-commercial-datasets/#titlebasicstsvgz)
- [https://data.imdb.com/non-commercial-datasets/#titleprincipalstsvgz](https://data.imdb.com/non-commercial-datasets/#titleprincipalstsvgz)
- [https://data.imdb.com/non-commercial-datasets/#titleratingstsvgz](https://data.imdb.com/non-commercial-datasets/#titleratingstsvgz)
- [https://data.imdb.com/non-commercial-datasets/#titleakastsvgz](https://data.imdb.com/non-commercial-datasets/#titleakastsvgz)
