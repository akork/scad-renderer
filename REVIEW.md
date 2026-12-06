# SCAD Renderer 1.8.0 — код для ревью

Релиз: `v1.8.0`

Тег: `v1.8.0`

Архив исходников: `source-archive/scad-renderer-1.8.0-source.zip`

SHA-256: `A8C54AEC514FDE8279E94ACB35D1F80D63744F7E9324232B29C81CCDC542723C`

Архив создан через `git archive HEAD` и содержит только файлы, отслеживаемые Git:
исходники, тесты, упаковку и документацию. Сборки, `state/`, логи и локальные
артефакты в архив не попадают.

## Что смотреть в первую очередь

1. `scad-variants/scadvariants/` — анализ `.scad`, рендер, галерея и 3D-вьюер.
2. `scad-drop/ScadRecent/DualList.cs` — кастомный инлайн-редактор, свайпы,
   hover, отмена удаления и восстановление последнего файла.
3. `scad-drop/ScadTray/ScadTray.cs` — меню трея, выбор иконок и запуск компонентов.
4. `packaging/` — сборка, установка и контекстное меню Проводника.
5. `scad-drop/tests/` — примеры тестов и harness для редактора.

## Проверки

```powershell
cd scad-variants
python -m unittest discover -s tests
python -m unittest discover -s ..\scad-drop\tests
powershell -NoProfile -ExecutionPolicy Bypass -File ..\scad-drop\tests\run-inline-editor-tests.ps1
```

Ожидаемый результат: `16 core + 4 scad-drop + 17 harness = 37 passed`.

## Архитектурные замечания

- Инлайн-редактор намеренно не использует `TextBox`: строка, текст, выделение,
  карет и отмена реализованы одним контролом, чтобы не терять фокус и не
  рассинхронизировать отрисовку.
- Свайпы обрабатывают сырые события тачпада; для отмены переименования
  используется отдельная правая накладка, а редактор замирает.
- Последний удалённый файл копируется в `scad-variants/state/restore-last` для
  кнопки восстановления; сам файл при удалении отправляется в корзину.
- `source-archive/**` исключён из будущих `git archive`, чтобы архивы не
  вкладывались друг в друга.
