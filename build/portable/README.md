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

## Experimental network stack

This pre-release uses libtorrent 2.1.3 and ipv8-rust-tunnels 0.1.76. Use a fresh folder.
Back up your entire existing portable folder while Tribler is closed. For rollback, use the
original backup, including the old checkpoints. Keep the two copies closed when switching.

To opt in, select **Settings → Anonymity → Require tunnels for all downloads and seeding**,
save and restart via Quit. Check the status message above Downloads. Direct jobs stay on
disk and will be skipped until the option is disabled and Tribler restarted. Import magnets
or local torrent files. HTTP and HTTPS imports are blocked in this mode. This setting covers
BitTorrent transfers. It does not anonymize the browser, other software or all Tribler traffic.
Tunnels depend on available relays and may reduce throughput.

## Запуск и обновление

Распакуйте ZIP целиком и запустите `Tribler.exe`. Установка, права администратора и отдельный
Python не требуются. Папка должна быть доступна для записи. Закрытие вкладки оставляет программу в трее.
Перед переносом выберите **Quit** в трее и дождитесь завершения процесса.

Переносите папку целиком. Внутренние пути загрузок обновятся при запуске. Для внешних папок
сохраняются абсолютные пути. Профиль установленной версии не импортируется. Не публикуйте папку
`Data`, она содержит личные ключи. Для обновления распакуйте новый архив в отдельную папку
и перенесите в неё `Data`, `Downloads` и свои дополнительные папки, сохранив их расположение.
Перед обновлением закройте Tribler и сделайте резервную копию всей папки. Для возврата к старой
версии используйте эту копию вместе с прежними данными о загрузках. Не запускайте обе копии
одновременно. Системные следы браузера и Windows могут остаться на ПК.

В этой экспериментальной версии обновлены libtorrent до 2.1.3 и Rust-туннели до 0.1.76.
В разделе **Настройки → Анонимность** включите **Загружать и раздавать только через туннели**,
сохраните изменения, выйдите через **Quit** и запустите программу снова. Над списком загрузок
появится подтверждение. Прямые задания сохранятся на диске. Чтобы вернуть их в список,
отключите режим и перезапустите программу. Для добавления используйте magnet-ссылки или локальные
файлы .torrent. Импорт по HTTP и HTTPS будет отключён. Режим касается передач BitTorrent.
Он не гарантирует анонимности всей программы. Скорость зависит от доступных узлов.

## Build and verification

Use Windows x64, CPython 3.12 x64, Node.js 22, Git and 7-Zip with NSIS support. From the repository root run
the following PowerShell commands. Download the [original installer](https://github.com/Tribler/tribler/releases/tag/v8.4.3)
first. The build verifies its SHA-256 and extracts it without running the installer.

```powershell
git submodule update --init pyipv8
Push-Location src/tribler/ui
npm ci --no-audit --no-fund --ignore-scripts
npm run build
Pop-Location
python -B build/portable/build.py Tribler_8.4.3_x64.exe output/Tribler-Portable.zip --seven-zip "C:\Program Files\7-Zip\7z.exe"
python -B build/portable/smoke.py output/Tribler-Portable.zip
```

The build keeps the upstream cx_Freeze launcher and Python runtime. It verifies the SHA-256 hashes
of both replacement wheels, compiles the pinned py-ipv8 submodule, the listed Python modules
and the entry point, replaces the Web UI and runs unit tests
against the packaged modules. The smoke test starts a disposable instance with networking enabled,
checks a private local torrent, moves the profile, verifies the resumed download and checks
that tunnel-only mode preserves the direct checkpoint without starting the task.

[Source](https://github.com/Nexusov/Tribler-Portable/tree/v8.4.3-portable.2) · [Upstream source](https://github.com/Tribler/tribler/tree/v8.4.3).
Tribler is distributed under GPLv3. See LICENSE.txt and the bundled runtime notices.
