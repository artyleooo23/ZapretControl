# ZapretControl

[![Release](https://img.shields.io/github/v/release/artyleooo23/ZapretControl?label=release&color=2ea043)](https://github.com/artyleooo23/ZapretControl/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/artyleooo23/ZapretControl/total?label=downloads)](https://github.com/artyleooo23/ZapretControl/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE.txt)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)
![Windows](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D6?logo=windows&logoColor=white)
![Linux](https://img.shields.io/badge/Linux-x86__64-FCC624?logo=linux&logoColor=black)

> Бейджи заработают после первого пуша и первого релиза. Подробнее — `.github/PUBLISHING.md`.
> История изменений — [CHANGELOG.md](CHANGELOG.md).

Графический менеджер для **zapret** (сборки `zapret-discord-youtube` под Windows и `bol-van/zapret` под Linux).
Одна программа, чтобы добавлять домены в обход, находить их поддомены, добавлять приложения,
переключать стратегии и управлять службой — без ручного редактирования `.bat` и `.txt`.

Код: Python 3.10+ и Tkinter, без сторонних зависимостей. Windows и Linux.

---

## Скачать

Готовые файлы — на странице [Releases](https://github.com/artyleooo23/ZapretControl/releases/latest)
(бейдж `release` вверху ведёт туда же):

| Файл | Что это |
|---|---|
| `ZapretControl-Setup-1.1.0.exe` | установщик с ярлыками и удалением, спросит папку zapret |
| `ZapretControl-portable-1.1.0.zip` | портативная версия, распаковать и запустить `ZapretControl.exe` |

Нужны права администратора: `winws.exe` без них не работает. Первый запуск спросит, где лежит
сборка zapret (по умолчанию `C:\zapret`); если её ещё нет — распакуйте туда `zapret-discord-youtube`.

Linux: `sudo bash installer/linux/install.sh` (см. [Установка](#установка-и-запуск)).

---

## Быстрый старт

1. **Распакуйте zapret** в `C:\zapret` (внутри появится папка `z` со сборкой).
   Нужна сборка [zapret-discord-youtube](https://github.com/Flowseal/zapret-discord-youtube).
2. **Запустите ZapretControl** из установщика или портативной папки и подтвердите UAC.
   Если сборка лежит в другом месте — укажите путь в поле «Каталог zapret» и нажмите «Подключить».
3. **Вкладка «Простой»** → вставьте домен или ссылку → **«ДОБАВИТЬ САЙТ»**.
   Программа сама добавит корень, поддомены и проверит, что страница открывается.
4. **Не работает YouTube, Discord, Telegram?** → вкладка «Ремонт» → **«ПОЧИНИТЬ»**.
   В конце будет итог: «Готово успешно» или честное объяснение, что осталось (например,
   Telegram блокируется по IP — тогда поможет VPN).
5. **Ничего не помогает?** → там же **«ПОДОБРАТЬ СТРАТЕГИЮ»**: программа переберёт все `.bat`
   и закрепит в службе ту, при которой сайты открываются.

Больше возможностей — на вкладках «Домены и поддомены», «Приложения», «Стратегии и служба»,
«VPN» и «ИИ». Всё то же самое доступно из командной строки (см. [CLI](#cli)).

---

## Скриншоты

| Главное окно | Простой режим |
|---|---|
| ![Главное окно](docs/screenshots/01-main.png) | ![Простой режим](docs/screenshots/02-simple.png) |
| **VPN** | **Ремонт** |
| ![VPN](docs/screenshots/03-vpn.png) | ![Ремонт](docs/screenshots/04-repair.png) |

> На снимках — демонстрационные данные (списки, VPN-клиенты и журнал). Снять заново:
> `python docs/screenshots/make_screenshots.py`.

---

## Что умеет

**Домены и поддомены**
- Добавление домена в пользовательский список обхода (`list-general-user.txt`) или в исключения
  (`list-exclude-user.txt`) — понимает ссылки, `*.домен`, порты, кириллицу (переводит в punycode).
- Поиск поддоменов («семейства») двумя способами:
  - **crt.sh** — журналы Certificate Transparency, находит реальные поддомены сервиса;
  - **DNS-перебор** — типовые имена (`api`, `cdn`, `gateway`, …) с проверкой, что они резолвятся.
- Массовое добавление выбранных поддоменов в обход или их IP — в `ipset-all.txt`.
- Готовые семейства сервисов (YouTube, Discord, Instagram, X, Telegram, ChatGPT, Spotify, Twitch,
  трекеры и др.) — один клик на весь набор.
- Готовый набор исключений: госуслуги, банки, локальные сети.

**Приложения — галочки и одна большая кнопка**
- Программа сама находит установленные Telegram, Discord, Spotify, Claude, Steam, Chrome, Edge, Firefox.
- Отметьте галочками нужные программы и нажмите **«ЗАПУСТИТЬ ВСЁ НУЖНОЕ СРАЗУ»** —
  zapret поднимется один раз и откроются все отмеченные программы подряд.
- Галочки запоминаются в настройках и восстанавливаются при следующем запуске.
- Если служба zapret уже работает, второй winws не запускается — просто открываются программы.
- «Добавить свою программу…» — один диалог выбора exe, название берётся из имени файла.
- Опция «останавливать zapret, когда приложение закрылось».

**Ремонт**
- Вкладка **«Ремонт»** с двумя кнопками: **«ПРОВЕРИТЬ»** (ничего не меняет — показывает, какие домены
  отсутствуют в списках и доступны ли сервисы) и **«ПОЧИНИТЬ»** (добавляет домены
  YouTube / Discord / Telegram / SoundCloud / Spotify / Claude / ChatGPT / Instagram / RuTracker,
  дописывает IP-сети Telegram в ipset, который реально использует служба (из `sc qc zapret`,
  а не вслепую), перезапускает службу и проверяет доступ).
- Проверка доменов сверяет сертификат TLS и запрашивает страницу: подменённая блок-страница
  и гео-блок (HTTP 403) больше не показываются как «доступен».
- Кнопка **«НЕ РАБОТАЕТ? ПОДОБРАТЬ СТРАТЕГИЮ»**: программа останавливает службу, перебирает все
  .bat из сборки, для каждого проверяет, что домены реально отдают страницу, и закрепляет в службе
  ту стратегию, при которой всё открылось (команда движка записывается прямо в `binPath` службы).
- Поддерживаются обе ветки сборки: 1.x (`winws.exe`) и **2.x (`winws2.exe`, lua-профили,
  режим YouTube WS)**. Команда для службы берётся из самого .bat с уже раскрытыми переменными и
  абсолютными путями к `lua`, поэтому служба не зависит от рабочего каталога.
- Любая правка списков (домен, семейство, поддомены, ipset, обновление из GitHub) сразу
  применяется: служба автоматически перезапускается — winws читает hostlist только при старте.
- В конце консоль пишет «Готово успешно» либо честно объясняет, что осталось (например,
  Telegram блокируется на уровне IP — тогда нужен VPN/MTProxy, zapret бессилен).

**Путь zapret — спрашивается при установке**
- Установщик показывает страницу **«Куда поставить zapret?»** (по умолчанию `C:\zapret`, папку можно выбрать).
- Путь сохраняется навсегда: реестр `HKLM\SOFTWARE\ZapretControl\ZapretDir` (Windows) или
  `/etc/zapretcontrol/zapret.path` (Linux), плюс `zapret-path.ini` в папке программы.
- Базовая папка может содержать несколько сборок — программа выбирает нужную сама:

```
C:\zapret\
├─ z\                 ← Windows-сборка (bin\winws.exe, lists\) — используется на Windows
├─ zapret-linux\      ← сборка для Linux
└─ zapret-1.10.4.zip  ← архив, просто лежит рядом
```

- Портативная версия при первом запуске задаёт тот же вопрос и запоминает ответ.
- Если сборки в папке ещё нет, путь всё равно сохраняется — достаточно распаковать туда zapret.

**Стратегии и служба**
- Список всех `*.bat`-стратегий zapret, запуск выбранной, запуск с широким фильтром портов,
  остановка `winws`/`nfqws`.
- Старт/стоп/перезапуск/статус службы `zapret` (Windows `sc`, Linux `systemctl`).

**Обновления с GitHub**
- Проверка версии `Flowseal/zapret-discord-youtube`: локальная версия читается из `service.bat`
  (`LOCAL_VERSION`), последняя — из GitHub Releases (при недоступности API — из `.service/version.txt`).
- Кнопка «Открыть страницу релизов» и вывод заметок к релизу.
- Обновление списков: новые домены из `list-general.txt` / `list-google.txt` и свежий IP-набор
  (`.service/ipset-service.txt`) **дописываются** в локальные списки.
- Пользовательские файлы (`list-general-user.txt`, `list-exclude-user.txt` и любые `*user*.txt`),
  а также `list-exclude.txt` / `ipset-exclude.txt` не изменяются. Существующие строки не удаляются
  и не перезаписываются, отключённый ipset (режим `none`/`any`) не трогается.

**Диагностика и безопасность данных**
- Проверка домена: DNS → TCP :443 → TLS с SNI. Если TCP проходит, а TLS падает — похоже на DPI,
  домен стоит добавить в обход.
- Резервные копии всех изменяемых файлов списков в папке настроек (хранятся последние 15 версий).
- Журнал действий.

**CLI** — те же операции без GUI (удобно для скриптов):

```bash
python main.py status
python main.py add discord.com youtube.com
python main.py find discord.com --dns --add --ip
python main.py check discord.com youtube.com
python main.py start --strategy general --wide
python main.py service status
python main.py families
python main.py update            # проверить версию и дополнить списки
python main.py update --check    # только проверка версии на GitHub
python main.py repair            # починить доступ: домены сервисов, ipset, проверка
python main.py vpn status       # статус VPN-клиентов и туннелей
python main.py vpn on           # переключиться на VPN (остановит zapret)
python main.py vpn off          # вернуться на zapret
python main.py ask статус       # спросить ИИ-ассистента
python main.py youtube-ws       # показать режим YouTube WS
python main.py youtube-ws ws-disorder  # применить режим
```

---

## Установка и запуск

### Windows

**Готовый установщик (NSIS).** Сначала соберите программу (нужны Python 3.10+ и
[NSIS](https://nsis.sourceforge.io/Download)):

```bat
cd ZapretControl
installer\build_windows.cmd
```

На выходе:
- `dist\ZapretControl\ZapretControl.exe` — портативная сборка;
- `dist\ZapretControl-Setup-1.1.0.exe` — установщик с ярлыками, пунктом «Удалить» и записью
  в «Программы и компоненты».

Без сборки тоже работает:

```bat
python main.py
```

Установщик кладёт программу в `%ProgramFiles%\ZapretControl`, ярлыки — на рабочий стол и в меню «Пуск»,
спрашивает **«Куда поставить zapret?»** (по умолчанию `C:\zapret`) и запоминает путь в реестре.
Манифест сборки запрашивает права администратора: `winws.exe` без них не работает.

Тихий режим установки тоже работает: `ZapretControl-Setup-1.1.0.exe /S` (путь zapret по умолчанию).

### Linux

```bash
# зависимости (Debian/Ubuntu): python3 и python3-tk
sudo apt install python3 python3-tk

# установка в /opt/zapretcontrol + launcher zapretcontrol + ярлык в меню
# установщик спросит: «Куда поставить zapret?» (по умолчанию /opt/zapret)
sudo bash installer/linux/install.sh

# или без вопросов:
sudo bash installer/linux/install.sh --zapret-dir /opt/zapret

# удаление
sudo bash installer/linux/uninstall.sh
```

Запуск: `zapretcontrol` (или через меню приложений). Установка без root:

```bash
PREFIX=$HOME/.local/share/zapretcontrol BIN_DIR=$HOME/.local/bin bash installer/linux/install.sh
```

---

## Как это работает с zapret

Программа не содержит zapret и не скачивает его — она редактирует его файлы. Адрес по умолчанию —
`C:\zapret` (Windows) или `/opt/zapret` (Linux), он спрашивается при установке и сохраняется.
Внутри этой папки программа ищет сборку zapret: сам каталог с `bin\winws.exe` / `nfqws`, либо
подпапки (`z`, `zapret-linux`, `zapret-discord-youtube`). Если пути нет — используется автопоиск
(`C:\zapret`, `Downloads`, рабочий стол, домашний каталог) или ручной выбор на верхней панели.

| Платформа | Что редактируется |
|---|---|
| Windows (Flowseal) | `lists\list-general-user.txt`, `lists\list-exclude-user.txt`, `lists\ipset-all.txt` |
| Linux (bol-van) | `ipset/zapret-hosts-user.txt`, `ipset/zapret-hosts-user-exclude.txt`, `ipset/zapret-ip-user.txt` |

Важные свойства zapret, которые учтены в интерфейсе:

- **Поддомены покрываются автоматически.** Запись `discord.com` действует и на `cdn.discord.com`.
  Отдельные поддомены нужны, когда корень исключён (`^домен`), или для IP-набора.
- **Списки перечитываются на лету** — перезапуск zapret после правки не требуется.
- **Winws фильтрует по портам и доменам, а не по процессу.** WinDivert не поддерживает
  `processId` на сетевом слое, поэтому «добавить приложение» реализовано как запуск приложения
  вместе с zapret плюс широкий фильтр портов (аналог Game Filter: TCP 80/443 и 1024-65535,
  UDP 443 и 1024-65535). Это честно работает для игр, лаунчеров и любых программ.
- Стратегии с `--wf-raw` (собственный фильтр WinDivert) не расширяются: программа сообщит
  об этом и предложит запустить их как есть.

## Структура

```
ZapretControl/
├── main.py                    точка входа
├── zapretcontrol/
│   ├── core.py                ядро: списки, домены, поддомены, стратегии, служба
│   ├── presets.py             готовые семейства доменов
│   ├── vpn.py                 VPN-клиенты и переключение zapret ↔ VPN
│   ├── assistant.py           ИИ-ассистент (встроенный мозг + Qwen)
│   ├── gui.py                 интерфейс Tkinter
│   ├── cli.py                 командная строка
│   └── __main__.py            python -m zapretcontrol
├── installer/
│   ├── zapretcontrol.nsi      установщик NSIS (Windows)
│   ├── build_windows.cmd      сборка exe + установщика
│   └── linux/
│       ├── install.sh         установщик Linux
│       └── uninstall.sh       удаление
├── tests/test_core.py         тесты ядра
├── tests/test_assistant.py    тесты ИИ-ассистента
├── tests/test_vpn.py          тесты VPN-модуля
├── docs/screenshots/          снимки окна для README и скрипт их снятия
├── CHANGELOG.md               история версий
├── .gitattributes             CRLF для .cmd/.nsi, LF для .sh
├── .github/
│   ├── workflows/tests.yml    CI: тесты на Windows и Linux, smoke интерфейса
│   ├── workflows/release.yml  сборка exe + установщика по тегу и черновик релиза
│   ├── ISSUE_TEMPLATE/        формы для сообщений об ошибках и идей
│   └── PUBLISHING.md          как выложить программу на GitHub
└── ZapretControl.spec         конфигурация PyInstaller
```

## Тесты

```bash
cd ZapretControl
python -m unittest discover -s tests -v
```

Тесты не ходят в сеть: проверяются нормализация доменов, работа со списками и резервными
копиями, разбор реального вида `.bat`-стратегии, расширение портов и наборы семейств.

## Обновления

```bash
# проверить версию и обновить списки (только дополнение)
python main.py update

# только проверка версии
python main.py update --check

# обновить списки из конкретного тега
python main.py update --only-lists --tag 2.0.0
```

В графическом интерфейсе — вкладка **«Обновления»**.

Как работает обновление списков:

- `list-general.txt` и `list-google.txt` дополняются записями из того же файла релиза;
  уже имеющиеся строки (в том числе ваши правки) остаются как есть.
- `ipset-all.txt` (и `.backup`, если он есть) дополняется свежим
  `.service/ipset-service.txt`. Если ipset отключён (`203.0.113.113/32` или пустой файл),
  файл не трогается — как и задумано в service.bat.
- Перед изменением создаётся резервная копия в папке настроек.
- Списки исключений не обновляются: удалённые оттуда домены не должны возвращаться без спроса.
- Служебный `hosts` (`.service/hosts`) программа не меняет — это системный файл Windows.

## Ограничения

- Проверка домена не является полноценным тестом DPI: блокировка может проявляться только
  на конкретной стратегии. Для точной диагностики используйте `blockcheck` из zapret.
- `ipset-all.txt` обновляется апстримом zapret — пользовательские IP помечаются комментарием
  `# ZapretControl`, но при полной замене файла их нужно добавить заново.
- Управление службой требует прав администратора; на Linux используется `pkexec`.
- **Telegram** подключается к серверам по IP, без домена и SNI. Если провайдер блокирует сами
  IP-адреса (TCP не устанавливается ни на одном порту), zapret не поможет — нужен VPN/MTProxy.
  «Ремонт» это проверяет и сообщает. SoundCloud-музыка использует `soundcloud.cloud`,
  Claude — `claude.com`; оба домена добавлены в готовые семейства.
- **ChatGPT**: если `chatgpt.com` подключается и сертификат настоящий, а сайт всё равно не работает,
  это гео-блок OpenAI (Россия в списке неподдерживаемых стран) — zapret такой ответ не меняет.
  Нужен VPN или аккаунт/сеть другой страны.
- **RuTracker**: у части провайдеров `rutracker.org` отдаёт TLS и тут же глушит трафик — ни одна
  стратегия не помогает. Зеркало `https://rutracker.net/forum/index.php` при этом работает.
- **Instagram**: `www.instagram.com` у части провайдеров блокируется на уровне IP (TCP не
  устанавливается), тогда домены в списке бесполезны. `static.rutracker.cc` (картинки RuTracker)
  раньше не покрывался — теперь добавлен в семейство вместе с `rutracker.cc` и `rutracker.me`.

## Лицензия

MIT, см. `LICENSE.txt`. ZapretControl не связан с bol-van/zapret и Flowseal; использование
инструментов обхода блокировок — ваша ответственность и должно соответствовать местным законам.
