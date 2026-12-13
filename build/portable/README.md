# Tribler Portable for Windows x64

Tribler Portable is an unofficial build of Tribler 8.4.3. Extract the entire ZIP into a writable folder.
Start `Tribler.exe` and use the system tray Quit command before moving the folder or disconnecting the drive.
Closing the browser tab leaves Tribler running. Keep `portable.ini` next to the executable.

The application creates `Data` (private profile, keys and checkpoints), `Downloads` and `Temp`.
Move the entire folder together. Destinations outside the portable folder stay absolute. Back up
`Data` privately. Never share an initialized copy. A fresh copy will not import your installed profile.
Your browser and Windows can still keep history, caches and other records outside this directory.

The Web UI uses 127.0.0.2 with a dynamically allocated port. A normal installation can use
127.0.0.1 at the same time. Run one portable profile per browser profile. Windows may prompt
about network access. This package does not register file associations or change startup settings.
You can open a torrent by dropping it onto Tribler.exe. The application version shown in the UI is the
upstream base version. Download updates manually from [Releases](https://github.com/Nexusov/Tribler-Portable/releases).

## Запуск и обновление

Распакуйте ZIP целиком и запустите `Tribler.exe`. Установка, права администратора и отдельный
Python не требуются. Папка должна быть доступна для записи. Закрытие вкладки оставляет программу в трее.
Перед переносом выберите **Quit** в трее и дождитесь завершения процесса.

Переносите папку целиком. Внутренние пути загрузок обновятся при запуске. Для внешних папок
сохраняются абсолютные пути. Профиль установленной версии не импортируется. Не публикуйте папку
`Data`, она содержит личные ключи. Для обновления распакуйте новый архив в отдельную папку
и перенесите в неё `Data`, `Downloads` и свои дополнительные папки, сохранив их расположение.
Перед обновлением сделайте резервную копию. Системные следы браузера и Windows могут остаться на ПК.

## Build and verification

Use Windows x64, CPython 3.12 x64 and 7-Zip with NSIS support. From the repository root run
the following PowerShell commands. Download the [original installer](https://github.com/Tribler/tribler/releases/tag/v8.4.3)
first. The build verifies its SHA-256 and extracts it without running the installer.

```powershell
python -B build/portable/build.py Tribler_8.4.3_x64.exe output/Tribler-Portable.zip --seven-zip "C:\Program Files\7-Zip\7z.exe"
python -B build/portable/smoke.py output/Tribler-Portable.zip
```

The build keeps the upstream cx_Freeze launcher, Python runtime, bundled dependencies and Vite assets.
It recompiles the listed Python modules and the entry point, replaces the UI shell and runs unit tests
against the packaged modules. The smoke test starts a disposable instance with networking enabled,
checks a private local torrent, then moves the profile and verifies the resumed download.

[Source](https://github.com/Nexusov/Tribler-Portable/tree/portable) · [Upstream source](https://github.com/Tribler/tribler/tree/v8.4.3).
Tribler is distributed under GPLv3. See LICENSE.txt and the bundled runtime notices.
