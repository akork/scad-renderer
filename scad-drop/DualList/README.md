# DualList UI module

Переносимый набор контролов для двухколоночного списка: строки, hover, свайпы,
выделение, клавиатура, инлайн-редактор, drag-зоны и анимации.

## Файлы модуля

- `DualList.cs` — контролы и взаимодействие;
- `RenameIcon.cs` — 10 иконок переименования, без зависимости от приложения;
- `DualListPalette` (внутри `DualList.cs`) — цвета с безопасными значениями по умолчанию.

Модуль не использует `Theme`, `ScadRecent`, `ScadTray`, настройки приложения или
файловую систему для отображения. Пути остаются строками, а всё прикладное
передаётся через колбэки.

## Контракт приложения

Заполнить данные:

```csharp
list.LeftFiles / list.RightFiles
list.LeftHeader / list.RightHeader
list.RowCount
list.Selected
list.SetFiles(left, right)
```

Задать палитру до создания контрола:

```csharp
DualListPalette.Accent = ...
DualListPalette.Surface = ...
DualListPalette.Text = ...
// остальные поля палитры
```

Необязательные обработчики: `Hover`, `Open`, `Copy`, `Reveal`, `TerminalReveal`,
`Delete`, `SwipeDelete`, `SwipeCopy`, `Rename`, `RestoreLast`, `BadgeFor`,
`BadgeClick`, `ErrorFor`, `RenameSuggestions`, `AgeFor`, `PadButtonDown`.

Приложение само решает, откуда брать имена для Tab-подсказок (`RenameSuggestions`)
и как считать возраст файла (`AgeFor`). Модуль не ходит в файловую систему.

## Проверка

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scad-drop\tests\run-inline-editor-tests.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build-csharp.ps1 -OutDir out-dualist-check
```
