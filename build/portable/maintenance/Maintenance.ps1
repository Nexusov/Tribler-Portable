[CmdletBinding()]
param(
    [ValidateSet('Menu', 'Check', 'Update', 'Backup', 'Restore', 'Import', 'Clean',
                 'FirewallStatus', 'FirewallAdd', 'FirewallRemove', 'FirewallOffer')]
    [string] $Action = 'Menu',
    [string] $BackupFolder
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = $PSScriptRoot
$parent = [IO.Directory]::GetParent($root).FullName
$repo = 'Nexusov/Tribler-Portable'
$utf8 = [Text.UTF8Encoding]::new($false)

function Assert-PlainItem([IO.FileSystemInfo] $Item) {
    if ($Item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'Linked files and folders are not supported. No links have been followed.'
    }
}

function Assert-PortableFolder([string] $Folder) {
    if (!$parent -or $root.StartsWith('\\')) {
        throw 'Extract the package to a subfolder on a local or removable drive.'
    }
    Assert-PlainItem ([IO.DirectoryInfo]::new($Folder))
    if (![IO.File]::Exists("$Folder\portable.ini") -or ![IO.File]::Exists("$Folder\Tribler.exe")) {
        throw 'Select the complete Tribler Portable folder.'
    }
}

function Open-ProfileLock([string] $Folder) {
    $temp = [IO.Directory]::CreateDirectory("$Folder\Temp")
    Assert-PlainItem $temp
    try {
        return [IO.File]::Open("$Folder\Temp\instance.lock", 'OpenOrCreate', 'ReadWrite', 'None')
    } catch {
        throw 'Quit Tribler from the system tray and close other maintenance windows first.'
    }
}

function Get-TreeBytes([IO.FileSystemInfo] $Item) {
    Assert-PlainItem $Item
    if ($Item -is [IO.FileInfo]) {
        return $Item.Length
    }

    [long] $size = 0
    foreach ($child in $Item.EnumerateFileSystemInfos()) {
        $size += Get-TreeBytes $child
    }
    return $size
}

function Remove-TemporaryItem([IO.FileSystemInfo] $Item, [string] $ExpectedParent) {
    $container = [IO.Directory]::GetParent($Item.FullName).FullName
    if ($container -ne [IO.Path]::GetFullPath($ExpectedParent)) {
        throw 'Unexpected temporary path. Cleanup cancelled.'
    }
    [void](Get-TreeBytes $Item)
    Remove-Item -LiteralPath $Item.FullName -Recurse -Force
}

function Assert-FreeSpace([long] $Bytes) {
    $disk = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($root))
    if ($disk.AvailableFreeSpace -lt ($Bytes + 16MB)) {
        throw 'Insufficient free space on the portable drive. The original folder is unchanged.'
    }
}

function Copy-ProfileItems($Items, [string] $Target) {
    [long] $size = 0
    foreach ($item in $Items) {
        $size += Get-TreeBytes $item
    }
    Assert-FreeSpace $size
    Write-Host ('Copying {0:N1} MiB. Keep this window open until the copy completes.' -f ($size / 1MB))

    foreach ($item in $Items) {
        if (Test-Path -LiteralPath "$Target\$($item.Name)") {
            throw 'A profile file conflicts with a file in the new package.'
        }
        Copy-Item -LiteralPath $item.FullName -Destination $Target -Recurse -Force
    }
}

function Copy-PortableFolder([string] $Source, [string] $Label) {
    $folder = [IO.DirectoryInfo]::new($Source)
    $items = $folder.GetFileSystemInfos() | Where-Object Name -ne 'Temp'
    Copy-ProfileItems $items $stage
    $target = "$parent\Tribler Portable $Label $(Get-Date -Format yyyyMMdd-HHmmss)"
    [IO.Directory]::Move($stage, $target)
    Write-Host "Created $target"
    Write-Host 'Keep this copy private. Run only one copy of this profile at a time.'
}

function Restore-PortableBackup {
    $source = [IO.Path]::GetFullPath($BackupFolder).TrimEnd('\')
    Assert-PortableFolder $source
    if ($stage.StartsWith("$source\", [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Select a separate backup folder.'
    }
    $backupLock = Open-ProfileLock $source
    try {
        Copy-PortableFolder $source 'restored'
    } finally {
        $backupLock.Dispose()
    }
}

function Import-InstalledProfile {
    $source = [IO.DirectoryInfo]::new("$env:APPDATA\.Tribler")
    $config = '8.0\configuration.json'
    if (Test-Path -LiteralPath "$root\Data") {
        throw 'Import requires a freshly extracted package. Run Maintenance before the first launch.'
    }
    if ($stage.StartsWith("$($source.FullName)\", [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Extract the portable folder outside your installed profile.'
    }
    if (![IO.File]::Exists("$($source.FullName)\$config")) {
        throw 'No installed Tribler 8 profile found.'
    }
    if (Get-Process -Name Tribler -ErrorAction SilentlyContinue) {
        throw 'Quit all installed and portable Tribler instances before importing.'
    }

    Assert-PlainItem $source
    $items = $source.GetFileSystemInfos() | Where-Object {
        $_.Name -in '8.0', 'dlcheckpoints', 'lt.state' -or $_.Extension -eq '.pem'
    }
    Copy-ProfileItems $items $stage
    if (Get-Process -Name Tribler -ErrorAction SilentlyContinue) {
        throw 'Tribler started during import. Quit it and import again.'
    }

    try {
        $settings = [IO.File]::ReadAllText("$stage\$config") | ConvertFrom-Json
    } catch {
        throw 'The installed configuration could not be read.'
    }
    if ($settings.state_dir -ne $source.FullName) {
        throw 'Unexpected profile location. Only standard installed profiles are supported.'
    }
    $settings.state_dir = "$root\Data"
    $settings.libtorrent.download_defaults.saveas = "$root\Downloads"
    $settings.api.PSObject.Properties.Remove('key')
    if ($settings.watch_folder) {
        $settings.watch_folder.enabled = $false
    }

    # The Windows client reads configuration.json in the system code page.
    $json = $settings | ConvertTo-Json -Depth 100
    $ascii = [regex]::Replace($json, '[^\x00-\x7F]', {
        param($m)
        '\u{0:x4}' -f [int][char]$m.Value
    })
    [IO.File]::WriteAllText("$stage\$config", $ascii, $utf8)

    # Installed checkpoints use the local code page and escape literal percent signs.
    if ([IO.Directory]::Exists("$stage\dlcheckpoints")) {
        foreach ($file in [IO.Directory]::GetFiles("$stage\dlcheckpoints", '*.conf')) {
            $text = [IO.File]::ReadAllText($file, [Text.Encoding]::Default)
            [IO.File]::WriteAllText($file, $text.Replace('%%', '%'), $utf8)
        }
    }

    [void][IO.Directory]::CreateDirectory("$root\Downloads")
    [IO.Directory]::Move($stage, "$root\Data")
    Write-Host 'Imported settings, keys and saved tasks. Existing tasks still use the original files.'
    Write-Host 'Do not run the installed profile while its portable copy is in use.'
}

function Get-PortableVersion([string] $Tag) {
    if ($Tag -cnotmatch '^v(\d+\.\d+\.\d+)$') {
        throw 'Unrecognized portable release tag.'
    }
    return [version] $Matches[1]
}

function Get-StableUpdate {
    $current = [IO.File]::ReadAllText("$root\portable-version.txt").Trim()
    $installed = Get-PortableVersion $current
    $release = Invoke-RestMethod -Uri "https://api.github.com/repos/$repo/releases/latest" -TimeoutSec 30
    $tag = $release.tag_name
    if ($release.prerelease -or $release.draft) {
        throw 'Expected a published stable release.'
    }
    # Legacy tags used the upstream Tribler version, not the fork's version.
    if ($tag -match '^v8\.4\.3-portable\.\d+$') {
        Write-Host "Installed $current. No newer stable release is available."
        return
    }

    $version = Get-PortableVersion $tag
    Write-Host "Installed $current. Latest stable $tag."
    if ($version -le $installed) {
        return
    }

    $name = "Tribler-Portable-$version-win-x64.zip"
    $asset = @($release.assets | Where-Object name -eq $name)
    $url = "https://github.com/$repo/releases/download/$tag/$name"
    if ($asset.Count -ne 1 -or $asset[0].digest -notmatch '^sha256:[a-f0-9]{64}$' -or
        $asset[0].browser_download_url -ne $url) {
        throw 'Missing Windows x64 archive or SHA-256 digest in the release.'
    }
    return @{ Tag = $tag; Asset = $asset[0] }
}

function Expand-ReleaseArchive($Asset) {
    Assert-FreeSpace $asset.size
    $zip = "$stage\release.zip"
    Invoke-WebRequest -UseBasicParsing -Uri $asset.browser_download_url -OutFile $zip -TimeoutSec 300
    $hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash
    if ("sha256:$hash" -ne $asset.digest) {
        throw 'Download failed SHA-256 verification.'
    }

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::OpenRead($zip)
    try {
        [long] $bytes = 0
        foreach ($entry in $archive.Entries) {
            $name = $entry.FullName
            if ($name -notmatch '^Tribler Portable/' -or $name -match '[\\:]|(^|/)\.\.?(/|$)' -or
                $name -match '^Tribler Portable/(Data|Downloads|Temp)(/|$)') {
                throw 'Unexpected folder in the release ZIP.'
            }
            $bytes += $entry.Length
        }
        Assert-FreeSpace $bytes
    } finally {
        $archive.Dispose()
    }

    [IO.Compression.ZipFile]::ExtractToDirectory($zip, $stage)
}

function Move-UpdateItems($Items, $Destination, $Undo) {
    foreach ($item in $Items) {
        $original = $item.FullName
        $item.MoveTo("$Destination\$($item.Name)")
        $Undo.Push(@{ Item = $item; Original = $original })
    }
}

function Install-StableUpdate($Release) {
    $tag = $Release.Tag
    # Another updater may have finished between the version check and acquiring the profile lock.
    $current = [IO.File]::ReadAllText("$root\portable-version.txt").Trim()
    if ((Get-PortableVersion $current) -ge (Get-PortableVersion $tag)) {
        return
    }

    Expand-ReleaseArchive $Release.Asset
    $new = "$stage\Tribler Portable"
    Assert-PortableFolder $new
    if ([IO.File]::ReadAllText("$new\portable-version.txt").Trim() -ne $tag) {
        throw 'The downloaded package version does not match the release.'
    }

    $ffmpeg = [IO.FileInfo]::new("$root\tools\ffmpeg.exe")
    if ($ffmpeg.Exists -and ![IO.File]::Exists("$new\tools\ffmpeg.exe")) {
        Assert-PlainItem $ffmpeg.Directory
        [void][IO.Directory]::CreateDirectory("$new\tools")
        Copy-ProfileItems $ffmpeg "$new\tools"
    }
    $items = [IO.DirectoryInfo]::new($root).GetFileSystemInfos() | Where-Object Name -ne 'Temp'
    $incoming = [IO.DirectoryInfo]::new($new).GetFileSystemInfos()
    $runtime = 'lib', 'share', 'tools', 'tribler_source'
    if ([IO.File]::Exists("$root\Data\tor-removed")) {
        $incoming = $incoming | Where-Object Name -ne 'Tor'
    } elseif ([IO.Directory]::Exists("$new\Tor")) {
        if ([IO.Directory]::Exists("$root\Tor")) {
            [void](Get-TreeBytes ([IO.DirectoryInfo]::new("$root\Tor")))
            foreach ($item in Get-ChildItem -LiteralPath "$root\Tor" -Force -Recurse) {
                if (!(Test-Path -LiteralPath ($new + $item.FullName.Substring($root.Length)))) {
                    throw 'Custom files in the Tor folder conflict with the new package.'
                }
            }
        }
        $runtime += 'Tor'
    }
    $outgoing = $items | Where-Object {
        $_.Name -in $runtime -or ($_ -is [IO.FileInfo] -and [IO.File]::Exists("$new\$($_.Name)"))
    }
    foreach ($item in $incoming) {
        if ($item.Name -notin $outgoing.Name -and (Test-Path -LiteralPath "$root\$($item.Name)")) {
            throw 'A profile folder conflicts with a file in the new package.'
        }
    }

    $rollback = "$root rollback $current $(Get-Date -Format yyyyMMdd-HHmmss)"
    [void][IO.Directory]::CreateDirectory("$stage\backup")
    Copy-ProfileItems $items "$stage\backup"
    [IO.Directory]::Move("$stage\backup", $rollback)

    # Keep the locked profile in place. Remove the launcher first and publish it last.
    $retired = [IO.Directory]::CreateDirectory("$stage\retired")
    $undo = [Collections.Stack]::new()
    try {
        Move-UpdateItems ($outgoing | Sort-Object { $_.Name -eq 'Tribler.exe' } -Descending) $retired.FullName $undo
        Move-UpdateItems ($incoming | Sort-Object { $_.Name -eq 'Tribler.exe' }) $root $undo
    } catch {
        Write-Host "Update interrupted. A complete rollback copy is available in $rollback"
        while ($undo.Count) {
            $move = $undo.Pop()
            $move.Item.MoveTo($move.Original)
        }
        throw
    }
    Write-Host "Updated $root. Previous version saved in $rollback"
    Write-Host 'Keep the rollback copy private. Run only one copy of this profile at a time.'
}

function Clear-PortableTemp {
    $temp = [IO.DirectoryInfo]::new("$root\Temp")
    $items = $temp.GetFileSystemInfos() | Where-Object Name -ne 'instance.lock'
    foreach ($item in $items) {
        Remove-TemporaryItem $item $temp.FullName
    }
    Write-Host 'Portable temporary files cleared.'
}

try {
    Assert-PortableFolder $root
    if ($Action -eq 'Menu') {
        Write-Host 'Tribler Portable maintenance'
        Write-Host 'Quit Tribler before making changes. Backups and updates copy local downloads.'
        Write-Host '1. Check for a stable update on GitHub'
        Write-Host '2. Update in place and keep a rollback copy next to this folder'
        Write-Host '3. Back up the entire portable folder except Temp'
        Write-Host '4. Restore a backup to a separate folder'
        Write-Host '5. Import installed Tribler 8 settings, keys and tasks before first launch'
        Write-Host '6. Delete all files in the portable Temp folder'
        Write-Host '7. Check Windows Firewall rules for this copy'
        Write-Host '8. Set up Windows Firewall rules for this copy'
        Write-Host '9. Remove firewall rules created by this copy'
        Write-Host '0. Exit'
        $choice = Read-Host 'Choose an action'
        if ($choice -notmatch '^[1-9]$') {
            exit 0
        }
        $Action = @('Check', 'Update', 'Backup', 'Restore', 'Import', 'Clean',
                    'FirewallStatus', 'FirewallAdd', 'FirewallRemove')[[int]$choice - 1]
        if ($Action -eq 'Clean' -and (Read-Host 'Permanently clear portable Temp? [y/N]') -ne 'y') {
            exit 0
        }
    }

    if ($Action -like 'Firewall*') {
        . "$root\Firewall.ps1"
        $result = Invoke-TriblerFirewall $Action "$root\Tribler.exe"
        exit $result
    }

    if ($Action -in 'Check', 'Update') {
        $release = Get-StableUpdate
        if (!$release -or $Action -eq 'Check') {
            exit 0
        }
    }

    if ($Action -eq 'Restore' -and !$BackupFolder) {
        $BackupFolder = (Read-Host 'Full path to a backup folder').Trim('"')
    }

    $lock = Open-ProfileLock $root
    try {
        if ($Action -eq 'Clean') {
            Clear-PortableTemp
            exit 0
        }

        $stage = [IO.Path]::Combine($parent, ".tribler-maint-$([guid]::NewGuid())")
        [void][IO.Directory]::CreateDirectory($stage)
        try {
            switch ($Action) {
                'Backup' { Copy-PortableFolder $root 'backup' }
                'Restore' { Restore-PortableBackup }
                'Import' { Import-InstalledProfile }
                'Update' { Install-StableUpdate $release }
            }
        } finally {
            if ([IO.Directory]::Exists($stage)) {
                Remove-TemporaryItem ([IO.DirectoryInfo]::new($stage)) $parent
            }
        }
    } finally {
        $lock.Dispose()
    }
    exit 0
} catch {
    Write-Host "Maintenance stopped. $($_.Exception.Message)"
    exit 1
}
