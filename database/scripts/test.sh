#!/usr/bin/env bash
set -uo pipefail

tests_dir="${TESTS_DIR:-/db/tests}"
files_passed=0
files_failed=0
checks_passed=0
checks_failed=0
failed_names=()

database_for() {
    case "$1" in
        clients_*) echo parking_clients ;;
        admins_*) echo parking_admins ;;
        *) echo "" ;;
    esac
}

run_test_file() {
    local file="$1" name database
    name="$(basename "$file")"
    case "$name" in
        *.sql)
            database="$(database_for "$name")"
            if [ -z "$database" ]; then
                echo "error: cannot determine database for $name, expected clients_ or admins_ prefix"
                return 1
            fi
            PGOPTIONS="-c client_min_messages=notice" \
                psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$database" -f "$file" 2>&1
            ;;
        *.sh)
            bash "$file" 2>&1
            ;;
        *)
            echo "error: unsupported test file $name"
            return 1
            ;;
    esac
}

shopt -s nullglob
files=("$tests_dir"/*.sql "$tests_dir"/*.sh)

if [ "${#files[@]}" -eq 0 ]; then
    echo "no test files found in $tests_dir"
    exit 1
fi

for file in "${files[@]}"; do
    name="$(basename "$file")"
    echo "== $name"
    output="$(run_test_file "$file")"
    status=$?
    output="$(printf '%s\n' "$output" | sed -E \
        -e 's/^psql:[^ ]*:[0-9]+: (NOTICE|WARNING): +//' \
        -e 's/^psql:[^ ]*:[0-9]+: ERROR: +/error: /')"
    printf '%s\n' "$output" | sed 's/^/  /'
    ok_count="$(printf '%s\n' "$output" | grep -c '^ok: ' || true)"
    fail_count="$(printf '%s\n' "$output" | grep -c '^fail: ' || true)"
    checks_passed=$((checks_passed + ok_count))
    checks_failed=$((checks_failed + fail_count))
    if [ "$status" -eq 0 ] && [ "$fail_count" -eq 0 ]; then
        files_passed=$((files_passed + 1))
    else
        files_failed=$((files_failed + 1))
        failed_names+=("$name")
    fi
done

echo
echo "files: $files_passed passed, $files_failed failed"
echo "checks: $checks_passed passed, $checks_failed failed"

if [ "$files_failed" -gt 0 ]; then
    echo "failed files: ${failed_names[*]}"
    exit 1
fi
