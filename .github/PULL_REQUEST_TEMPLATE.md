## Что изменено

<!-- Коротко: какую проблему решает правка. -->

## Как проверено

- [ ] `python -m unittest discover -s tests -v`
- [ ] `python main.py --smoke` (или `.\dist\ZapretControl\ZapretControl.exe --smoke`)
- [ ] Проверено вживую на Windows с zapret в `C:\zapret`

## Затрагивает

<!-- vpn.py / core.py / gui.py / cli.py / installer / docs -->

## Чек-лист

- [ ] Пользовательские файлы (`*user*.txt`, `list-exclude.txt`, `ipset-exclude.txt`) не перезаписываются
- [ ] Версия в `core.VERSION`, `installer/zapretcontrol.nsi` и README согласована
- [ ] Новые строки интерфейса на русском, в стиле остальных вкладок
