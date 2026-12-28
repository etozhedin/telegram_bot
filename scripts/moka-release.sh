#!/usr/bin/env bash
# Runs in the existing Compose directory on the VPS.
set -euo pipefail
umask 077
mkdir -p backups
exec 9>backups/release.lock
flock -n 9 || { echo "Другое обновление уже идёт." >&2; exit 1; }

compose() { docker compose -p moka "$@"; }
start() { compose up -d --no-build --no-deps --pull never --force-recreate moka; }

restore_code() {
    # Early installations had no .dockerignore. Restore that state too.
    if [[ -d src ]]; then mv src "$dir/disabled-src"; fi
    if [[ -f .dockerignore ]]; then mv .dockerignore "$dir/disabled-dockerignore"; fi
    tar xf "$dir/old.tar"
    start
}

if [[ $1 == rollback ]]; then
    release=$(readlink backups/previous) || { echo "Нет предыдущего релиза." >&2; exit 1; }
    dir=backups/$release
    test -f "$dir/old.tar"
    restore_code
    unlink backups/previous
    exit 0
fi

dir=$2
image="moka-local:main-${1:0:12}"
docker build -t "$image" "$dir"
old=$(compose config --images)
sed "s|image: $old|image: $image|" compose.yaml > "$dir/next.yaml"
grep -Fq "image: $image" "$dir/next.yaml"
docker compose -p moka --project-directory "$PWD" -f "$dir/next.yaml" config --quiet

files=(compose.yaml Dockerfile main.py requirements.txt src)
if [[ -f .dockerignore ]]; then files+=(.dockerignore); fi
tar cf "$dir/old.tar" "${files[@]}"
cp -p config/runtime.env "$dir/runtime.env"
compose stop -t 60 moka
trap 'start' EXIT
cp -a data "$dir/data"
mv src "$dir/old-src"
trap restore_code EXIT
cp -a "$dir/src" src
cp "$dir"/{Dockerfile,main.py,requirements.txt,.dockerignore} .
cp "$dir/next.yaml" compose.yaml
start
trap - EXIT
ln -sfn "$(basename "$dir")" backups/previous
echo "Резервная копия в $PWD/$dir"
