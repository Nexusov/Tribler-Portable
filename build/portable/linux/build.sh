#!/usr/bin/env bash
# Run from the repository root with the UI built and the patched wheel installed.
set -euo pipefail

portable=build/portable
tag=$(<"$portable/portable-version.txt")
[[ "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]
if [[ ${GITHUB_REF_TYPE:-} == tag && $GITHUB_REF_NAME != "$tag" ]]; then
    echo "Tag does not match portable-version.txt" >&2
    exit 1
fi

GITHUB_TAG=8.4.3 TRIBLER_PORTABLE=1 python build/setup.py build
root="dist/Tribler Portable"
mv -T dist/tribler "$root"
python -B src/tribler/core/tor_bundle.py "$root"
install -m 755 "$portable/linux/Maintenance.sh" "$root/"
install -m 644 "$portable/linux/select_tab.py" "$root/lib/"
install -m 644 LICENSE.txt "$portable/portable-version.txt" "$portable/README.md" "$root/"
install -m 644 "$portable/libtorrent-LICENSE.txt" "$root/libtorrent-LICENSE.txt"
printf '[Tribler]\nPortable=1\n' > "$root/portable.ini"
for page in "$root"/{lib,tribler_source}/tribler/ui/dist/index.html; do
    grep -q 'PORTABLE_VERSION' "$page"
    grep -q 'PORTABLE_PLATFORM' "$page"
    sed -i "s/PORTABLE_VERSION/$tag/g;s/PORTABLE_PLATFORM/linux/g" "$page"
done

mkdir -p output
name="Tribler-Portable-${tag#v}-linux-x86_64.tar.gz"
tar --dereference --hard-dereference -C dist -czf "output/$name" "Tribler Portable"
(cd output && sha256sum "$name" > "$name.sha256")
