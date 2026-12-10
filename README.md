# CINEMA HISTOMAP

## О проекте

Интерактивная карта актёрских карьер в кино за 1929–2026 годы. Проект исследует, как менялись поколения актёров, где их карьеры пересекались и кто связывал разные эпохи через совместные фильмы. В основе — данные IMDb об основных экранных кредитах.

## Предпросмотр

Карта в разработке. Готовая визуализация будет доступна в [index.html](index.html) и будет самодостаточным файлом, работающим без интернета.

## Исследование

Карьерные траектории проверены по известным годам жизни. Индекс AII использует релизы, совместимые с этими границами, а полная хронология выпусков сохраняется отдельно. Объединение топ-10 по историческим периодам включает 91 актёра. [Методология, результаты и воспроизведение](research/info.md)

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
