# Changelog

All notable **user-facing** changes are documented here.

Technical details, implementation attempts and architecture decisions belong in
commit bodies, an optional `DEVLOG.md`, or ADRs — not in this file. The format
follows Keep a Changelog and the project uses semantic versioning.

## [1.9.1] - 2026-12-11

### Fixed

- Бейдж версий больше не обрезается снизу: его высота считается по реальному размеру текста, а не фиксированным 18 px, и центрируется в строке.


## [1.9.0] - 2026-12-11

### Added

- Габариты модели, объём и оценка массы пластика (PLA: сплошной и при 20 % заполнения) в карточках галереи и в 3D-просмотре. Для не замкнутой сетки добавляется пометка, что объём приблизительный. Те же числа печатает `SCADRenderer.exe stl-info файл.stl`.
- Версии одной модели (`имя_v1.scad`, `имя_v2.scad`, …) собираются в семейство. Кнопка «Версии» в галерее (или `SCADRenderer.exe family модель.scad`) открывает страницу со всеми версиями, контактными листами и сравнением двух выбранных: превью рядом, габариты, объём и построчные изменения кода.
- Несколько папок наблюдения вместо одной `Downloads\Claude`: список хранится в `ui-settings.json` (ключ `watch_roots`), его читают и наблюдатель библиотеки, и сервер галереи (папки доступны без перезапуска). Управление из командной строки: `SCADRenderer.exe roots [list|add ПАПКА|remove ПАПКА]`. Корень диска и домашняя папка отклоняются.
- Очистка рендеров старых версий: хранить N последних версий каждой модели и/или убирать рендеры версий, которые не менялись N дней; можно оставить STL и убрать только превью. Новейшая версия, исходники `.scad`, всё изменённое за последние сутки и чужие файлы не затрагиваются; `manifest.json` остаётся, поэтому страница версий по-прежнему показывает габариты и объём, а наблюдатель не рендерит такой файл заново, пока он не изменится. По умолчанию очистка выключена. `SCADRenderer.exe cleanup` показывает, что было бы удалено (пробный запуск), `--apply` удаляет, `--usage` показывает занятое место. Страница версий показывает размер рендера каждой версии и пометку «превью удалены».
- Список «Последние файлы» в трее собирает версии одной модели в одну строку со значком «v7 · ещё 6»; клик по значку или клавиша `V` открывает страницу версий. Список показывает файлы из всех папок наблюдения.
- Окно «Последние файлы» следует светлой или тёмной теме Windows; в меню трея «Тема списка» её можно выбрать вручную и включить акцентный цвет Windows вместо бирюзового. В светлой теме внешний вид прежний.
- В меню трея появились «Папки наблюдения» (открыть, добавить, убрать) и «Очистка рендеров» (занятое место, сколько версий хранить, какие рендеры считать старыми, оставлять ли STL, фоновая очистка, «Очистить сейчас…» с подтверждением).
- Список управляется с клавиатуры: стрелки, `Home`/`End`, `Enter` (открыть), `Пробел` (галочка), `Delete` (удалить с отменой на 5 секунд), `F2` (переименовать), `Ctrl+C`, `F1` (справка). В первые три запуска под списком показывается подсказка о жестах и клавишах; таблица жестов добавлена в README.

### Changed

- Лог тачпада (`%TEMP%\ScadRecent-touchpad.log`) пишется только при `SCAD_TOUCHPAD_LOG=1`, раньше писался всегда и не ограничивался по размеру.

### Fixed

- Ярлык на рабочем столе, который создаёт установщик, снова запускает трей: раньше он вёл на `tray-launch.vbs`, которого нет в релизе.
- Ошибки и уведомления слайсера снова показываются баллоном в трее (раньше они уходили в несуществующий скрипт и пропадали).

### Removed

- Старый PowerShell-трей (`scad-tray.ps1`, `tray-host.ps1`, `tray-launch.vbs`, `start-scad-tray.vbs`, `install-tray-autostart.ps1`) и `install/uninstall-notifications.ps1`: трей — это `ScadTray.exe`, ярлык и автозапуск создаёт установщик. Трей больше не опрашивает WMI каждые 3 секунды в поисках PowerShell-процессов.

## [1.8.0] - 2026-12-07

### Added

- Полноценный инлайн-редактор имени: фиолетовая строка на всю ширину, белый пульсирующий карандаш,
  акцентный карет, выделение и ввод без отдельного TextBox.
- Отмена и повтор в редакторе: `Ctrl+Z`/`Ctrl+Y`, восстановление текста, карета и выделения.
- Автодополнение по `Tab`: имена из текущей папки с тем же расширением, с фильтром по введённому префиксу.
- Навигация и удаление по под-словам: разделители, CamelCase, `Ctrl+←/→`, `Ctrl+Backspace/Delete`.
- Выбор одной из 10 иконок переименования в меню трея: сетка 5×2 с изображениями и сохранением выбора.
- Кнопка восстановления последнего удалённого файла в правом верхнем углу списка.
- Анимация отмены удаления: исходная строка выезжает слева направо за 300 мс.
- По-буквенный импульс строки при отмене переименования.

### Changed

- Свайп вправо переименовывает, свайп влево удаляет; удаление подтверждается полосой и отменой.
- В режиме редактирования свайп справа налево отменяет переименование, не запуская удаление.
- Пока редактор открыт, другие строки не подсвечиваются и не показывают preview.
- Клик внутри окна в режиме редактирования только закрывает редактор.

### Fixed

- Переименованная строка больше не исчезает из списка до обновления индекса.
- Устранено повторное появление радиального меню после перетаскивания файла.
- Карет и выделение больше не съезжают, а строка не дёргается при отмене.
- Удалённые файлы скрываются из устаревшего индекса.
## [1.7.0] - 2026-12-04

### Added

- Long-press a file to enter selection mode. Click rows to toggle them without
  using checkboxes; the selection header has animated Delete, Open and
  Clear-selection buttons and exits automatically when the last file is
  deselected.
- Physical touchpad hold enters selection mode, while tap-and-hold opens a
  terminal in the file's folder and reuses an existing tab when possible.
- The normal header again shows the SCAD and STL column names; the selection
  bar slides over them with a matching fade and hides the column divider.

### Fixed

- Touchpad raw input reconnects after reopening the list.
- Dragging a file outside the window no longer closes the list.
- An outside click with any mouse button closes the list.
- The SCAD analyzer no longer treats a string such as `")"` as a closing
  bracket, so valid files render instead of reporting an unbalanced bracket.

### Changed

- Click and hover timing logs are opt-in through `%TEMP%\scad-open.enable`;
  normal use performs no log I/O on UI input.

## [1.6.1] - 2026-12-03

### Added

- Render errors are marked with a red exclamation on the file row; hovering
  the badge shows the error text.
- The hovered row uses the shared sea-green accent, and selected rows get
  a matching soft tint.

### Changed

- The recent-files window now runs inside `ScadTray.exe` instead of launching
  `ScadRecent.exe` on every click, so it opens without a second process start.
- Preview images are cached and decoded asynchronously; the list highlight is
  painted before the preview finishes loading.
- The tray warms the recent-list code at startup, removing the first-click JIT
  pause.

### Fixed

- The frozen build reads gallery server state without depending on the missing
  `utf-8-sig` codec.
- Tray Exit stops the watcher, gallery server, render jobs and helper children.
- A broken SCAD file is retried with backoff instead of re-running the renderer
  every 1.5 seconds and showing a periodic busy cursor.
- The recent-files helper no longer starts a duplicate library watcher.

## [1.6.0] - 2026-12-03

### Added

- A native C# tray now owns the notification icon, right-click menu, left-click
  recent list and autostart, so the tray no longer depends on PowerShell.
- Ten selectable Benchy/nozzle/cube tray icons with a 90–130% glyph size
  setting; the choice is remembered.
- Render and recent-list notifications are shown as native tray balloons,
  including empty-selection and copy/delete feedback.
- One sea-green accent is shared by the tray icons, list frame and highlights,
  preview border, gallery, slots and application icon.

### Fixed

- STL previews now appear when hovering an STL row; the list was falling back
  to a scan that had no STL preview paths.
- Two-finger horizontal swipes no longer snap back while the fingers are still
  on the touchpad.

## [1.5.0] - 2026-12-02

### Added

- Left-clicking the tray opens a two-column list of the newest root `.scad`
  and `.stl` files from `Downloads\Claude`.
- The list supports hover previews, multi-selection, drag-and-drop, an
  "Open all" button, Escape/outside-click closing, and the same file actions
  and swipe gestures as ShotTool.
- A background watcher renders new or changed SCAD files, builds contact
  sheets for all their variants, and caches STL preview images.
- STL files from the list open directly in the 3D viewer; SCAD files open
  their gallery.

### Fixed

- The recent-files window follows ShotTool's DPI-aware sizing and preview
  geometry, and stays slightly above the taskbar.

## [1.4.0] - 2026-12-02

### Added

- The 3D viewer remembers the camera position, zoom and pan for each model
  and restores the same view when it is reopened.
- The 3D viewer shows the source `.scad` file name next to the selected part
  name, including for galleries created before this release.

### Fixed

- Gallery cards show the correct part name instead of the last slicer label.
- Part names are shown directly above the preview, and the slicer selector is
  labelled explicitly.

## [1.3.3] - 2026-12-01

### Added

- Automatic Manifold backend detection and use when the installed OpenSCAD
  supports it.
- A confirmation warning before rendering with a legacy OpenSCAD backend,
  including instructions for installing a Manifold-capable version.

### Fixed

- A Manifold-capable OpenSCAD installation is preferred over an older
  `openscad.exe` found earlier in `PATH`.

## [1.3.2] - 2026-12-01

### Fixed

- OpenSCAD no longer opens console windows during rendering.

## [1.3.1] - 2026-11-27

### Changed

- The Start Menu entry now launches the tray through
  `SCADRenderer.exe tray` and uses the application icon instead of a folder
  icon.

## [1.3.0] - 2026-11-27

### Added

- A standard Windows setup wizard, `SCADRendererSetup.exe`, with:
  - installation into a selected folder;
  - reinstall or removal when the application is already installed;
  - optional cleanup of settings, logs and the preview browser profile;
  - a timed removal confirmation.
- A single `SCADRenderer.exe` that bundles Python, Pillow, the renderer,
  gallery server, slots and 3D viewer assets.
- Configurable slot storage from the tray.

### Changed

- The default slot folder is now `%USERPROFILE%\slicer-slots` instead of the
  project-local `orca-slots` folder.

## [1.2.0] - 2026-11-27

### Added

- Tray **Сервис** submenu with restart, local changelog and GitHub actions.
- Local changelog preview in the browser, including unpushed changes.
- Bambu Studio support alongside OrcaSlicer, with independent slot storage.
- Recent-render list follows context-menu renders anywhere on disk.

### Changed

- Slots are stored in the project-local `orca-slots` folder; a frozen EXE uses
  the folder next to the executable.
- OpenSCAD discovery is portable: environment, app-relative, `PATH`, standard
  install folders, Scoop and Chocolatey.

### Removed

- The “open in OpenSCAD” action and the bundled portable OpenSCAD copy.
- The fixed `SCAD` and `deliverables` folders.

## [1.1.2] - 2026-11-27

### Fixed

- The left-click tray menu no longer creates an extra button in the Windows
  taskbar.

## [1.1.1] - 2026-11-27

### Fixed

- Setup works on another computer without the original DeepSeek Harness Python
  path.

## [1.1.0] - 2026-11-27

### Added

- The tray shows the local development build label.
- Hovering the folder icon in a recent render shows the full render folder path.

### Changed

- Recent-render rows keep the render name on the left and the date/time on one
  line in the right-hand column; the em dash separator was removed.

## [1.0.4] - 2026-11-27

### Added

- Complete Russian project documentation in the root `README.md`.
- Detailed documentation for the `scad-variants` and `scad-drop` components.

### Changed

- Documentation now reflects context-menu rendering without a permanent folder
  watcher.

### Removed

- Stale documentation for folder watching, `Downloads`, `SCAD` and old startup
  scripts.

## [1.0.3] - 2026-11-27

### Added

- `CHANGELOG.md` as the durable, user-readable release history.
- A README link to the changelog.

## [1.0.2] - 2026-11-27

### Changed

- No user-facing changes; release and versioning process only.

## [1.0.1] - 2026-11-27

### Changed

- No user-facing changes; release and versioning process only.

## [1.0.0] - 2026-11-27

### Added

- One-shot OpenSCAD variant renderer with switch detection, PNG previews and
  STL export.
- HTML gallery with variant cards, contact sheet, copy-path controls, slot
  controls and embedded source-code view.
- Local gallery server, 3D viewer and in-gallery 3D modal.
- Explorer context-menu entry point for rendering one `.scad` file in place,
  anywhere on the filesystem.
- Windows tray application with active render progress, recent renders, folder
  shortcut, Edge preview and server status.
- Dedicated Edge preview profile that reuses an existing render tab and brings
  its window to the foreground.
- OrcaSlicer focus/launch helper and slot integration.
- Installation scripts for the context menu, protocols, notifications and tray
  autostart.

### Removed

- Permanent folder watching and folder-specific auto-open behavior.
- Copying sources into a fixed `SCAD` folder.
