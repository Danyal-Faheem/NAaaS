#!/bin/sh
# Run every automated test, suites side by side, against a throwaway database. Usage: sh tools/test.sh
cd "$(dirname "$0")/.." || exit 1
NET=naaas-test-$$; DB=naaas-test-db-$$; OUT=$(mktemp -d)
TAG=test-$(basename "$PWD" | tr "[:upper:]" "[:lower:]")  # one per working copy, so two can run at the same time
trap 'docker rm -fv $DB >/dev/null 2>&1; docker network rm $NET >/dev/null 2>&1; rm -r "$OUT"' EXIT
docker network create --internal $NET >/dev/null
docker run -d --name $DB --network $NET --tmpfs /var/lib/postgresql/data -e POSTGRES_PASSWORD=test postgres:17 >/dev/null

suite() { # name, then docker run arguments; records the exit code
  name=$1; shift
  { docker build -q --build-arg REQUIREMENTS=requirements-dev.txt -t naaas-$name:$TAG $name >/dev/null &&
    until docker exec $DB psql -h 127.0.0.1 -U postgres -c "create database $name" >/dev/null 2>&1; do sleep 0.5; done &&
    docker run --rm --network $NET -e TEST_DATABASE_URL=postgresql://postgres:test@$DB/$name "$@"; } >"$OUT/$name" 2>&1
  echo $? >"$OUT/$name.code"
}
suite api -e SCHEMA_SQL=/schema.sql -v "$PWD/worker/naaas/schema.sql:/schema.sql:ro" \
  naaas-api:$TAG python -m pytest -q -p no:cacheprovider tests &
suite worker naaas-worker:$TAG python -m pytest -q -p no:cacheprovider tests &
suite collector naaas-collector:$TAG sh -c 'python tests/test_archive_plan.py && python tests/test_pack_pages.py' &
{ docker build -q --target build -t naaas-web:$TAG web >/dev/null &&
  docker run --rm --network none naaas-web:$TAG sh -c 'npx tsc --noEmit && npx vitest run && TEHSILS=en,ur npx vitest run'; } >"$OUT/web" 2>&1; echo $? >"$OUT/web.code"
AREAS=data/boundaries/areas.v5.json; [ -f $AREAS ] || AREAS=  # not in the repository, so a fresh clone can't check it
python3 -I tools/check_boundaries.py web/public/geo/v2 $AREAS >"$OUT/shapes" 2>&1; echo $? >"$OUT/shapes.code"
python3 -I tools/check_sources.py >"$OUT/sources" 2>&1; echo $? >"$OUT/sources.code"
wait
FAILED=0
for s in api worker collector web shapes sources; do
  echo "== $s"; tail -25 "$OUT/$s"; [ "$(cat "$OUT/$s.code")" = 0 ] || { echo "$s FAILED"; FAILED=1; }
done
exit $FAILED
