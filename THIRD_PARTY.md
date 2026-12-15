# Компоненты и источники Build Atlas

Лицензия [MIT](LICENSE) относится к собственному коду Build Atlas. Для стороннего кода, игровых данных, названий и материалов авторов действуют условия соответствующих правообладателей.

Build Atlas — независимый проект. Grinding Gear Games не участвует в разработке и не одобряла приложение. См. [правила GGG для сторонних приложений](https://www.pathofexile.com/developer/docs/index).

## Компоненты приложения

Пути в правой колонке указаны относительно папки с `BuildAtlas.exe` в ZIP для Windows.

| Компонент | Где найти лицензии и уведомления |
|---|---|
| [Path of Building Community для PoE 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/v0.26.0/LICENSE.md), © 2016 David Gowor. Расчёты выполняет версия v0.26.0 с LuaJIT, lua-utf8 и модулями Lua. Для истории графа также использованы данные v0.24.0 и v0.25.0. | `_internal/.cache/pob/LICENSE.md` |
| [CPython](https://docs.python.org/3.12/license.html), Tcl/Tk, OpenSSL, libffi, bzip2 и другие библиотеки Python | `_internal/licenses/Python.txt`, `Tk.txt` и `CPython-Extras.txt` в той же папке |
| [Lupa и Lua](https://github.com/scoder/lupa/blob/master/LICENSE.txt) | `_internal/licenses/Lupa.txt` |
| [PyInstaller](https://pyinstaller.org/en/stable/license.html), загрузчик и модули запуска | `_internal/licenses/PyInstaller.txt` |
| [Microsoft WebView2 SDK](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.3537.50). Сам WebView2 Runtime устанавливается отдельно. | `_internal/desktop/LICENSE.txt` и `_internal/desktop/NOTICE.txt` |

В составе Python также используются [SQLite](https://sqlite.org/copyright.html) и [liblzma из XZ Utils](https://github.com/python/cpython-source-deps/blob/xz-5.2.5/COPYING).

## Данные и авторские материалы

- **Изображения PoE 2.** © Grinding Gear Games. Иллюстрации и значки загружаются отдельно с [сайта Path of Exile 2](https://pathofexile2.com/) и [PoE2DB](https://poe2db.tw/us/). В каталоге [data/art](data/art) указаны источники, контрольные суммы и координаты значков. Картинки хранятся локально и не входят в лицензию MIT. См. [условия GGG](https://www.pathofexile.com/legal/terms-of-use-and-privacy-policy).

- **Игра и справочники.** Path of Exile 2 и игровые материалы принадлежат [Grinding Gear Games](https://www.pathofexile2.com/). Таблицы предметов, умений и зон получены из [RePoE 1.0.0.4](https://github.com/repoe-fork/poe2/tree/70f3cab9de23ffec9f1f514741074f02380405ab/data). В этой ревизии нет отдельного файла лицензии на выгрузку. Для сверки предметов, деревьев, локаций и реплик использован [PoE2DB](https://poe2db.tw/us/).
- **Кампания.** Сведения о маршрутах и наградах сверены с [Mobalytics](https://mobalytics.gg/poe-2/guides/0-5-campaign-checklist-stats-rewards-skillpoints-and-more), в том числе с руководствами GuyThatDies, [Path of Exile 2 Guide](https://www.pathofexile2guide.com/campaign-walkthrough/), [ConquestCapped](https://conquestcapped.com/guides/path-of-exile-2/permanent-stats/) и [PoE2 Wiki](https://www.poe2wiki.net/wiki/Book_of_Specialisation).
- **Экономика и мета.** Снимки цен получены через [API экономики poe.ninja](https://poe.ninja/docs/api). Статистика восхождений взята из публикаций [9SKY](https://ninthskygames.com/en/poe2/guides/poe2-1-0-most-played-builds) и [ARPG Meta](https://arpgmeta.com/poe-2-builds-tier-list/).
- **Сборки.** В сравнении использованы рекомендации авторов Mobalytics [madarapoe](https://mobalytics.gg/poe-2/profile/bold-shadow-3njee3/builds/34619ce4-84f4-4332-8b09-b52b3d1da37b), [Cliptis](https://mobalytics.gg/poe-2/profile/cliptis/builds/1-0-league-start-duelist-leveling), [Big Ducks](https://mobalytics.gg/poe-2/builds/bigducks-duelist-cyclone) и [Ronarray](https://mobalytics.gg/poe-2/builds/cyclone-duelist-build-leveling-starter).
- **Подтверждения для 0.1.** Архивные записи зон и названий монстров сверены с [LocalIdentity](https://github.com/LocalIdentity/poe2-data/tree/6a49dbd72e745d338958525c4c570b4891719c72/data) и [RePoE](https://github.com/repoe-fork/poe2/tree/a67420a846adfb950d96e7c384e38b874eeb8e61). Идентификаторы версий и контрольные суммы записаны в `poegraph/archive_world_01.py`.
- **Получение предметов.** Сведения из [PoE 2 Wiki](https://www.poe2wiki.net/wiki/Special:CargoTables/items) сверены с 58 редакциями статей. Номера редакций и даты сохранены в `data/wiki-drops-1.0.json`. В карточках ссылки ведут на соответствующую версию каждой статьи.
