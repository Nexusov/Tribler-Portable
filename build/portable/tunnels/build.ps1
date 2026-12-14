$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$commit = 'c424327d73b4350fd4aab6f2d1e03f884dea9ef6'
$out = New-Item -ItemType Directory -Force -Path 'output/wheels'
$source = Join-Path ([IO.Path]::GetTempPath()) "tribler-tunnels-$([guid]::NewGuid())"
git clone --quiet --depth 1 --branch 0.1.76 https://github.com/Tribler/ipv8-rust-tunnels.git $source
Push-Location $source
try {
    if ((git rev-parse HEAD) -ne $commit) { throw 'Unexpected tunnel source revision' }
    git apply --ignore-space-change "$PSScriptRoot/exit-routing.patch"
    git apply --ignore-space-change "$PSScriptRoot/identity.patch"
    git apply --ignore-space-change "$PSScriptRoot/recovery.patch"
    git apply --ignore-space-change "$PSScriptRoot/discovery.patch"
    git apply --ignore-space-change "$PSScriptRoot/udp-fast-path.patch"
    git apply --ignore-space-change "$PSScriptRoot/route-health.patch"
    git apply --ignore-space-change "$PSScriptRoot/cell-flags.patch"
    foreach ($module in 'retry_window', 'udp_fast_path') {
        Copy-Item "$PSScriptRoot/$module.rs" "src/community/$module.rs"
        rustc --edition 2021 --test "src/community/$module.rs" -o "$module-tests.exe"
        & "./$module-tests.exe"
    }
    foreach ($file in 'Cargo.toml', 'pyproject.toml') {
        $text = (Get-Content $file -Raw).Replace('version = "0.1.0"', 'version = "0.1.76+portable.6"')
        Set-Content $file $text -Encoding utf8NoBOM
    }
    Copy-Item "$PSScriptRoot/Cargo.lock" Cargo.lock
    python -m pip install 'maturin==1.16.0'
    # Playback runs in a separate FFmpeg process. The tunnel module needs no media codecs.
    python -m maturin build --locked --release --no-default-features --features python-extension --interpreter python --out $out
} finally {
    Pop-Location
}
