$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$commit = 'c424327d73b4350fd4aab6f2d1e03f884dea9ef6'
$out = New-Item -ItemType Directory -Force -Path 'wheels'
$source = Join-Path ([IO.Path]::GetTempPath()) "tribler-tunnels-$([guid]::NewGuid())"
git clone --quiet --depth 1 --branch 0.1.76 https://github.com/Tribler/ipv8-rust-tunnels.git $source
Push-Location $source
try {
    if ((git rev-parse HEAD) -ne $commit) { throw 'Unexpected tunnel source revision' }
    git apply --ignore-space-change "$PSScriptRoot/exit-routing.patch"
    git apply --ignore-space-change "$PSScriptRoot/identity.patch"
    foreach ($file in 'Cargo.toml', 'pyproject.toml') {
        $text = (Get-Content $file -Raw).Replace('version = "0.1.0"', 'version = "0.1.76+portable.1"')
        Set-Content $file $text -Encoding utf8NoBOM
    }
    if (Test-Path "$PSScriptRoot/Cargo.lock") {
        Copy-Item "$PSScriptRoot/Cargo.lock" Cargo.lock
    } else {
        cargo generate-lockfile
    }
    Copy-Item Cargo.lock $out
    python -m pip install 'maturin>=1.9,<2'
    # Playback runs in a separate FFmpeg process. The tunnel module needs no media codecs.
    python -m maturin build --locked --release --no-default-features --features python-extension --interpreter python --out $out
} finally {
    Pop-Location
}
