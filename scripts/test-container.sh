#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat >&2 <<'EOF'
Usage:
  scripts/test-container.sh cpp|python|docs command [args...]
  scripts/test-container.sh build command [args...]
  scripts/test-container.sh suite command [args...]

Commands run in /tmp with the checkout mounted read-only at /src.
EOF
}

fail() { printf 'test-container: %s\n' "$*" >&2; exit 2; }
[[ $# -ge 2 ]] || { usage; exit 2; }
mode=$1
shift
project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
script_dir="$project_dir/scripts"
env_file="$script_dir/test-images.env"
[[ -r $env_file ]] || fail "cannot read $env_file"
# shellcheck disable=SC1090
source "$env_file"

case $mode in
  cpp) image=${GCLU_CPP_IMAGE:-}; scratch=${GCLU_CPP_SCRATCH_BYTES:-2147483648} ;;
  python) image=${GCLU_PYTHON_IMAGE:-}; scratch=${GCLU_PYTHON_SCRATCH_BYTES:-536870912} ;;
  docs) image=${GCLU_PYTHON_IMAGE:-}; scratch=${GCLU_DOC_SCRATCH_BYTES:-134217728} ;;
  build|suite) image=${GCLU_CPP_IMAGE:-}; scratch=${GCLU_CPP_SCRATCH_BYTES:-2147483648} ;;
  *) usage; fail "unknown mode: $mode" ;;
esac
[[ $image =~ @sha256:[0-9a-f]{64}$ ]] || fail "missing pinned image for '$mode'"

min_free=${GCLU_MIN_FREE_BYTES:-10737418240}
[[ $min_free =~ ^[0-9]+$ && $scratch =~ ^[0-9]+$ ]] || fail 'disk limits must be integer byte counts'
free_bytes=$(df -PB1 "$project_dir" | awk 'NR==2 {print $4}')
[[ $free_bytes =~ ^[0-9]+$ ]] || fail 'could not measure available workspace disk space'
printf 'Available disk space before run: %s bytes (minimum: %s bytes)\n' "$free_bytes" "$min_free"
(( scratch > 0 && scratch <= GCLU_RUN_SCRATCH_BYTES )) || fail 'invalid scratch budget'
(( free_bytes >= min_free + scratch )) || fail 'available disk space is below the configured floor'

command -v docker >/dev/null 2>&1 || fail 'docker is not available'
run_id="gclu-test-$(date -u +%Y%m%dT%H%M%SZ)-$$-${RANDOM}"
label="gclu.run=$run_id"
printf 'Run %s image %s\n' "$run_id" "$image"
cleanup() {
  local status=$?
  trap - EXIT INT TERM HUP
  local owned
  owned=$(docker ps -aq --filter "label=$label") || exit 1
  if [[ -n $owned ]]; then
    # The label is unique to this invocation; cleanup cannot select other containers.
    docker rm -fv $owned >/dev/null || status=1
  fi
  owned=$(docker ps -aq --filter "label=$label") || exit 1
  [[ -z $owned ]] || fail "cleanup incomplete for $run_id"
  local after
  after=$(df -PB1 "$project_dir" | awk 'NR==2 {print $4}')
  printf 'No containers remain. Available bytes: %s (delta %s)\n' "$after" "$((after-free_bytes))"
  printf 'test-container exit status: %s\n' "$status"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

base_args=(--pull=never --rm --label "$label" --network none --read-only --log-driver none
  -e PYTHONDONTWRITEBYTECODE=1 -e HOME=/tmp -e PYTEST_ADDOPTS=-pno:cacheprovider
  --tmpfs "/tmp:rw,exec,nosuid,nodev,size=$scratch" --mount "type=bind,src=$project_dir,dst=/src,readonly")

run_test() {
if [[ $mode == build || $mode == suite ]]; then
  packages=(cmake==3.31.6 pytest==8.4.2)
  if [[ $mode == suite ]]; then
    req_file="$script_dir/test-requirements.txt"
    [[ -r $req_file ]] || fail "suite mode requires $req_file"
    mapfile -t requirements < <(sed '/^[[:space:]]*#/d; /^[[:space:]]*$/d' "$req_file")
    packages+=("${requirements[@]}")
  fi
  python_image=${GCLU_PYTHON_IMAGE:-}
  [[ $python_image =~ @sha256:[0-9a-f]{64}$ ]] || fail 'missing pinned bootstrap image'
  # Internet is available only in this disposable bootstrap container. Its stdout
  # is a tar stream consumed directly by the offline test container.
  docker run --pull=never --rm --label "$label" --read-only --log-driver none \
    --tmpfs "/tmp:rw,nosuid,nodev,size=$GCLU_PYTHON_SCRATCH_BYTES" "$python_image" \
    sh -ec 'python -m pip install -q --disable-pip-version-check --no-cache-dir --only-binary=:all: --target /tmp/tools "$@" >&2; tar -C /tmp -cf - tools' \
    sh "${packages[@]}" |
    docker run "${base_args[@]}" -i --workdir /tmp "$image" \
      sh -ec 'tar -xf - -C /tmp; export PATH="/tmp/tools/cmake/data/bin:/tmp/tools/bin:$PATH" PYTHONPATH="/tmp/tools${PYTHONPATH:+:$PYTHONPATH}"; exec "$@"' \
      sh "$@"
else
  docker run "${base_args[@]}" --workdir /tmp "$image" "$@"
fi
}

# A foreground docker client would defer Bash's traps until the command exits.
run_test "$@" &
wait "$!"
