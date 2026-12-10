# Как выложить программу на GitHub

Репозиторий — это **сама папка `ZapretControl`**, а не папка уровнем выше:
`main.py` должен лежать в корне репозитория, а `.github` — рядом с ним.

## 1. Первый коммит и пуш

Рядом с папкой лежит готовый архив исходников `ZapretControl-1.1.0.zip` (без `build/`, `dist/`,
`__pycache__`). Его можно распаковать на другой машине и выполнить шаги ниже оттуда.

Создайте пустой репозиторий на GitHub (без README и лицензии — они уже есть) и выполните:

```bat
cd ZapretControl
git init -b main
git add -A
git commit -m "ZapretControl 1.1.0"
git remote add origin https://github.com/<ваш-логин>/ZapretControl.git
git push -u origin main
```

Что не попадёт в репозиторий (это правильно, они в `.gitignore`):
`build/`, `dist/`, `__pycache__/`, виртуальные окружения, `*.spec.bak`.
Готовые `exe` и установщик прикладываются к релизу, а не к исходникам.

Проверить, что именно уйдёт на GitHub, можно до пуша:

```bat
git status --short
git ls-files
```

## 2. Тесты

После пуша откроется вкладка **Actions → Tests**: unit-тесты на Windows и Linux,
плюс запуск интерфейса без пользователя (`--smoke`) под Xvfb.

Локально то же самое:

```bat
python -m unittest discover -s tests -v
python main.py --smoke
```

## 3. Релиз

Сборка запускается тегом `v*`:

```bat
git tag v1.1.0
git push origin v1.1.0
```

Воркфлоу **Release** соберёт:

- `ZapretControl-Setup-1.1.0.exe` — установщик NSIS;
- `ZapretControl-portable-1.1.0.zip` — портативная сборка.

и создаст **черновик** релиза с этими файлами. Останется открыть
**Releases → черновик**, проверить заметки и нажать **Publish release**.

Версия берётся из `zapretcontrol/core.py` (`VERSION`), поэтому перед тегом
поправьте её там, в `installer/zapretcontrol.nsi` и в README.

Если нужен только установщик без релиза: **Actions → Release → Run workflow**,
файлы будут в артефактах запуска.

## 4. Описание репозитория

- About: `Графический менеджер для zapret: домены, приложения, ремонт, VPN и ИИ-ассистент`
- Topics: `zapret`, `dpi`, `windows`, `python`, `tkinter`, `vpn`, `discord`, `youtube`
- Лицензия: MIT (`LICENSE.txt`)

## 5. Бейджи в README

Бейджи в шапке README уже ссылаются на `artyleooo23/ZapretControl`.
Если репозиторий будет под другим логином, замените его одной командой из корня проекта:

```bat
git ls-files -z | xargs -0 sed -i "s/artyleooo23/ваш-логин/g"
```

Бейдж `Tests` оживёт после первого прогона `tests.yml`, `Release` — после тега `v*`,
`Downloads` — после публикации релиза.
