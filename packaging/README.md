# Release packaging

## Build application

```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\build-release.ps1
```

The C# executables (`ScadRecent.exe`, `ScadTray.exe`) are compiled by
`build-csharp.ps1`, which `build-release.ps1` calls; the CI workflow
(`.github/workflows/ci.yml`) calls the same script, so the compiler flags live in
one place:

```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\build-csharp.ps1 -OutDir .\out
```

## Release installer

Official installers are built and published by CI/GitHub. Do not build the installer
locally for a release or for Scoop.

For local UI testing use `build-release.ps1` and run the application from
`release\SCADRenderer-<VERSION>-win64`; that folder is not a release artifact and does
not need to be pushed.

`build-installer.ps1` is for debugging the installer itself only. It requires Inno Setup 6
and writes:

```text
release\SCADRendererSetup-<VERSION>.exe
```

The setup wizard installs the full application into
`%LOCALAPPDATA%\Programs\SCADRenderer`. The folder can be changed on the
directory page.

If the application is already installed, the wizard offers:

- **Переустановить SCAD Renderer**;
- **Удалить SCAD Renderer**.

The Start Menu also gets a **Удалить SCAD Renderer** shortcut. The normal
uninstaller is registered in Windows Apps & Features. The uninstall dialog
offers:

```text
[x] Удалить также настройки, журналы и профиль браузера
```

It is enabled by default and removes the runtime state folder. Slots in
`%USERPROFILE%\slicer-slots` are always preserved. After removal, a
confirmation window is shown and closes automatically after 10 seconds.

## Release folder

```text
release\SCADRenderer-<VERSION>-win64\
  SCADRenderer.exe
  _internal\
  tray\
    ScadTray.exe
    ScadRecent.exe
    icons\
  install.ps1
  VERSION
  BUILD
  README.md
```

`SCADRenderer.exe` contains Python, Pillow, the renderer, gallery server,
slots and the 3D assets. Python is not required on the target machine.

OpenSCAD and Edge remain external.

## Manual install

```powershell
.\SCADRenderer.exe install
```

Fallback:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

## Remove

```powershell
.\SCADRenderer.exe uninstall
```

The installed setup also appears in Windows Apps & Features.

## Data

- slots: `%USERPROFILE%\slicer-slots`;
- state: `<install>\scad-variants\state`;
- recent renders: `<install>\scad-drop\state\recent.json`.

