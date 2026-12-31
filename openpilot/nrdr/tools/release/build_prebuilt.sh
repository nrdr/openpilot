#!/usr/bin/env bash
set -euo pipefail
set -x

GITHUB_USER="${GITHUB_USER:-nrdr}"
GITHUB_REPO="${GITHUB_REPO:-openpilot}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" >/dev/null && pwd)"
SOURCE_DIR="${SOURCE_DIR:-$(cd "$SCRIPT_DIR/../../../.." && pwd)}"
# Never build over the running checkout. Keeping the generated tree beside it avoids
# breaking hardwared/manager while the release is being assembled.
BUILD_DIR="${BUILD_DIR:-/data/openpilot-prebuilt-build}"

# Daily defaults. The branch date follows Eastern time, even when the C4 clock is UTC.
: "${RELEASE_BRANCH:=nrdr-staging-$(TZ='America/New_York' date +%m.%d.%Y)}"
: "${CLEAN_BRANCH:=nrdr-clean}"
: "${NIGHTLY_BRANCH:=nrdr-nightly}"
: "${PUSH:=1}"
: "${CLEANUP:=1}"
: "${DELETE_BUILD_DIR_WHEN_DONE:=1}"
: "${GITHUB_TOKEN_FILE:=/data/gh_token}"
: "${STRIP_ONNX:=1}"
: "${REBOOT_WHEN_DONE:=0}"
: "${PREBUILT_PREFLIGHT_ONLY:=0}"
: "${CLEAN_OVERLAY_ONLY:=0}"
: "${PREBUILT_RUNTIME_CHECK_ONLY:=0}"
: "${SCONS_BIN:=}"
: "${READELF_BIN:=}"
: "${SCONS_JOBS:=4}"
: "${AGNOS_MARKER:=/AGNOS}"
: "${AGNOS_VENV:=/usr/local/venv}"
: "${AGNOS_SHIMS:=/usr/comma/shims}"

RELEASE_FILES_SCRIPT="$SOURCE_DIR/tools/release/release_files.py"
CLEAN_OVERLAY_DIR="$SOURCE_DIR/openpilot/nrdr/tools/release/clean_overlay"
BUILD_READY=0
BUILD_DIR_OWNED=0
declare -a RELEASE_FILES=()

die() {
  echo "[!] ERROR: $*" >&2
  return 1
}

resolve_path() {
  realpath -m -- "$1"
}

configure_build_environment() {
  local detected_scons python_bin

  # Manager inherits these immutable AGNOS tool paths from /etc/profile, while
  # a standalone SSH command does not. Export only the required environment;
  # do not source a user/system profile or create a project virtualenv.
  if [ -f "$AGNOS_MARKER" ]; then
    [ -d "$AGNOS_VENV/bin" ] || die "missing AGNOS build environment: $AGNOS_VENV/bin"
    export VIRTUAL_ENV="$AGNOS_VENV"
    export PATH="$AGNOS_SHIMS:$AGNOS_VENV/bin:$PATH"
    [ -n "$SCONS_BIN" ] || SCONS_BIN="$AGNOS_VENV/bin/scons"
  fi

  if [ -n "$SCONS_BIN" ]; then
    detected_scons="$(command -v "$SCONS_BIN" 2>/dev/null || true)"
  else
    detected_scons="$(command -v scons 2>/dev/null || true)"
  fi
  [ -n "$detected_scons" ] || \
    die "SCons is unavailable; install the project build environment or set SCONS_BIN"
  [ -x "$detected_scons" ] || die "SCons is not executable: $detected_scons"
  SCONS_BIN="$detected_scons"
  "$SCONS_BIN" --version >/dev/null 2>&1 || die "SCons failed its version check: $SCONS_BIN"

  if [ -f "$AGNOS_MARKER" ]; then
    python_bin="$(command -v python3 2>/dev/null || true)"
    [ -n "$python_bin" ] || die "python3 is unavailable in the AGNOS build environment"
    "$python_bin" -c 'import SCons' >/dev/null 2>&1 || \
      die "AGNOS python3 cannot import SCons: $python_bin"
  fi
  echo "[-] Build tool: $SCONS_BIN"
}

run_scons() {
  # Match the normal AGNOS build: full debug info exhausts RAM in params.o.
  if [ -f "$AGNOS_MARKER" ]; then
    set -- --ccflags=-g0 "$@"
  fi
  if "$SCONS_BIN" -j"$SCONS_JOBS" "$@"; then
    return 0
  fi
  [ "$SCONS_JOBS" != "1" ] || return 1
  echo "[!] Parallel build failed; retrying serially"
  "$SCONS_BIN" -j1 "$@"
}

build_clean_panda() (
  # Build from the overlaid clean tree, not the installed Panda or the full
  # package's objects. Panda's standalone SConstruct needs no host rebuild.
  cd "$BUILD_DIR/panda"
  export PYTHONPATH="$BUILD_DIR"
  export PYTHONDONTWRITEBYTECODE=1
  local outputs=(board/obj/panda_h7.bin.signed board/obj/bootstub.panda_h7.bin
                 board/obj/body_h7.bin.signed board/obj/bootstub.body_h7.bin tests/libpanda/libpanda.so)
  local output
  "$SCONS_BIN" -Q --no-cache -c "${outputs[@]}"
  for output in "${outputs[@]}"; do
    [ ! -e "$output" ] || die "clean Panda still contains a full-build artifact: $output"
  done
  "$SCONS_BIN" -Q --no-cache -j1 "${outputs[@]}"
  for output in "${outputs[@]}"; do
    [ -s "$output" ] || die "clean Panda build did not produce $output"
  done
  find . -type f \( -name '*.o' -o -name '*.os' -o -name '*.pyc' \) -delete
  rm -f -- .sconsign.dblite
)

validate_runtime_linkage() {
  local locationd="$BUILD_DIR/openpilot/selfdrive/locationd"
  local readelf_bin artifact dynamic_section relative symbols symbol

  # The manager now starts Python locationd and gps_fuser instead of native locationd_llk.
  for artifact in "$locationd/locationd.py" "$BUILD_DIR/openpilot/sunnypilot/selfdrive/locationd/gps_fuser.py"; do
    [ -f "$artifact" ] && [ -s "$artifact" ] || die "missing or empty location runtime: $artifact"
  done

  if [ -n "$READELF_BIN" ]; then
    readelf_bin="$(command -v "$READELF_BIN" 2>/dev/null || true)"
  else
    readelf_bin="$(command -v readelf 2>/dev/null || true)"
  fi
  [ -n "$readelf_bin" ] || die "readelf is required to validate release runtime linkage"
  [ -x "$readelf_bin" ] || die "readelf is not executable: $readelf_bin"

  # Rednose loads filters by path with dlopen and resolves ekf_get with dlsym.
  # They are not DT_NEEDED dependencies of a standalone locationd executable.
  for artifact in "$BUILD_DIR/rednose_repo/rednose/helpers/ekf_sym_pyx.so" "$locationd"/models/generated/lib{pose,car}.so; do
    [ -f "$artifact" ] && [ -s "$artifact" ] || die "missing or empty location runtime: $artifact"
    symbol=ekf_get
    if [[ "$artifact" == */ekf_sym_pyx.so ]]; then
      symbol=PyInit_ekf_sym_pyx
    fi
    symbols="$("$readelf_bin" --dyn-syms --wide "$artifact")" || die "could not inspect location runtime: $artifact"
    awk -v name="$symbol" '$4 == "FUNC" && $5 == "GLOBAL" && $6 == "DEFAULT" && $7 != "UND" && $8 == name { found=1 }
      END { exit !found }' <<< "$symbols" || die "missing export $symbol: $artifact"
  done

  while IFS= read -r -d '' artifact; do
    dynamic_section="$("$readelf_bin" -d "$artifact" 2>/dev/null || true)"
    if grep -Fq "$BUILD_DIR" <<< "$dynamic_section"; then
      relative="${artifact#"$BUILD_DIR"/}"
      die "runtime ELF embeds the temporary build directory: $relative"
      return 1
    fi
  done < <(find "$BUILD_DIR" -path "$BUILD_DIR/.git" -prune -o \
    -type f \( -perm /111 -o -name '*.so' -o -name '*.so.*' \) -print0)

  echo "[-] Runtime linkage is relocatable"
}

validate_layout() {
  local source_resolved build_resolved
  source_resolved="$(resolve_path "$SOURCE_DIR")"
  build_resolved="$(resolve_path "$BUILD_DIR")"

  [ -d "$source_resolved" ] || die "source directory does not exist: $source_resolved"
  [ "$build_resolved" != "/" ] || die "refusing to use / as BUILD_DIR"
  [ "$build_resolved" != "/data" ] || die "refusing to use /data as BUILD_DIR"
  [ "$build_resolved" != "$source_resolved" ] || die "BUILD_DIR must not be the source/runtime checkout"
  case "$build_resolved/" in
    "$source_resolved/"*) die "BUILD_DIR must not be inside SOURCE_DIR" ;;
  esac
  case "$source_resolved/" in
    "$build_resolved/"*) die "SOURCE_DIR must not be inside BUILD_DIR" ;;
  esac

  SOURCE_DIR="$source_resolved"
  BUILD_DIR="$build_resolved"
  RELEASE_FILES_SCRIPT="$SOURCE_DIR/tools/release/release_files.py"
  CLEAN_OVERLAY_DIR="$SOURCE_DIR/openpilot/nrdr/tools/release/clean_overlay"
}

validate_source_tree() {
  local item validation_error="" has_version=0 has_helper=0 has_launcher=0 has_builder=0 has_backend_env=0
  validate_layout

  [ -f "$RELEASE_FILES_SCRIPT" ] || die "missing canonical release manifest: $RELEASE_FILES_SCRIPT"
  [ -f "$SOURCE_DIR/openpilot/sunnypilot/common/version.h" ] || die "missing nested version file"
  [ -d "$SOURCE_DIR/openpilot/third_party" ] || die "missing nested third_party tree"
  [ -d "$SOURCE_DIR/openpilot/selfdrive/modeld/models" ] || die "missing nested model tree"

  for item in events.py events_sp.py driver_monitoring.py mads.py backend_env.sh strip_monitoring_ui.py; do
    [ -f "$CLEAN_OVERLAY_DIR/$item" ] || die "missing clean overlay file: $CLEAN_OVERLAY_DIR/$item"
  done
  [ -f "$SOURCE_DIR/openpilot/nrdr/tools/release/validate_model_artifacts.py" ] || die "missing model artifact validator"

  set +x
  mapfile -d '' -t RELEASE_FILES < <(cd "$SOURCE_DIR" && python3 "$RELEASE_FILES_SCRIPT")
  for item in "${RELEASE_FILES[@]}"; do
    if [ -z "$item" ]; then
      validation_error="release manifest contains an empty path"
      break
    fi
    case "$item" in
      /*|../*|*/../*|*/..) validation_error="unsafe release manifest path: $item"; break ;;
    esac
    if [ ! -e "$SOURCE_DIR/$item" ] && [ ! -L "$SOURCE_DIR/$item" ]; then
      validation_error="release manifest path is missing: $item"
      break
    fi
    [ "$item" = "openpilot/sunnypilot/common/version.h" ] && has_version=1
    [ "$item" = "tools/release/release_files.py" ] && has_helper=1
    [ "$item" = "release/build_prebuilt.sh" ] && has_launcher=1
    [ "$item" = "openpilot/nrdr/tools/release/build_prebuilt.sh" ] && has_builder=1
    [ "$item" = "openpilot/nrdr/config/backend_env.sh" ] && has_backend_env=1
  done
  set -x

  [ "${#RELEASE_FILES[@]}" -gt 0 ] || die "release manifest returned no files"
  [ -z "$validation_error" ] || die "$validation_error"
  [ "$has_version" = "1" ] || die "release manifest omits the version file"
  [ "$has_helper" = "1" ] || die "release manifest omits its canonical helper"
  [ "$has_launcher" = "1" ] || die "release manifest omits the stable prebuilt launcher"
  [ "$has_builder" = "1" ] || die "release manifest omits the NRDR prebuilt implementation"
  [ "$has_backend_env" = "1" ] || die "release manifest omits the NRDR backend policy"

  git check-ref-format --branch "$RELEASE_BRANCH" >/dev/null
  git check-ref-format --branch "$NIGHTLY_BRANCH" >/dev/null
  git check-ref-format --branch "$CLEAN_BRANCH" >/dev/null
  [ "$RELEASE_BRANCH" != "$NIGHTLY_BRANCH" ] || die "release and nightly branch names must differ"
  [ "$RELEASE_BRANCH" != "$CLEAN_BRANCH" ] || die "release and clean branch names must differ"
  [ "$NIGHTLY_BRANCH" != "$CLEAN_BRANCH" ] || die "nightly and clean branch names must differ"
  echo "[-] Preflight passed: ${#RELEASE_FILES[@]} release files"
}

validate_source_git_state() {
  local source_status submodule_status
  git -C "$SOURCE_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1 || die "source is not a Git worktree"
  source_status="$(git -C "$SOURCE_DIR" status --porcelain --untracked-files=all)" || die "could not inspect source worktree"
  [ -z "$source_status" ] || \
    die "source worktree is not clean; commit or remove local changes before publishing"
  submodule_status="$(git -C "$SOURCE_DIR" submodule status --recursive)" || die "could not inspect source submodules"
  if printf '%s\n' "$submodule_status" | grep -Eq '^[-+U]'; then
    die "source submodules do not match the recorded commits"
  fi
}

replace_once() {
  local file="$1" old="$2" new="$3"
  grep -Fq -- "$old" "$file" || die "clean overlay expected text not found in $file: $old"
  python3 - "$file" "$old" "$new" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
old, new = sys.argv[2], sys.argv[3]
text = path.read_text()
if text.count(old) != 1:
  raise SystemExit(f"expected exactly one occurrence in {path}, found {text.count(old)}")
path.write_text(text.replace(old, new))
PY
}

apply_clean_overlay() {
  local hooks_target="$BUILD_DIR/openpilot/nrdr/hooks"
  local driver_policy_target="$BUILD_DIR/openpilot/nrdr/features/driver_policy"
  local backend_target="$BUILD_DIR/openpilot/nrdr/config/backend_env.sh"
  local ui_python="python3"
  # AGNOS ships PyYAML with system Python, not its read-only runtime venv.
  if [ -f "$AGNOS_MARKER" ]; then
    ui_python="/usr/bin/python3"
  fi
  [ -d "$BUILD_DIR/.git" ] || die "clean overlay target is not a Git tree: $BUILD_DIR"
  [ -d "$hooks_target" ] || die "clean hook overlay target is missing: $hooks_target"
  [ -d "$driver_policy_target" ] || die "clean driver-policy overlay target is missing: $driver_policy_target"
  [ -f "$backend_target" ] || die "clean backend policy target is missing: $backend_target"

  cp -p -- "$CLEAN_OVERLAY_DIR/events.py" "$hooks_target/events.py"
  cp -p -- "$CLEAN_OVERLAY_DIR/events_sp.py" "$hooks_target/events_sp.py"
  cp -p -- "$CLEAN_OVERLAY_DIR/driver_monitoring.py" "$hooks_target/driver_monitoring.py"
  cp -p -- "$CLEAN_OVERLAY_DIR/mads.py" "$driver_policy_target/mads.py"
  cp -p -- "$CLEAN_OVERLAY_DIR/backend_env.sh" "$backend_target"
  # Preserve source communication-alert policy and diagnostics in every build.
  # Clean's monitoring timings and customization restrictions remain separate.
  "$ui_python" "$CLEAN_OVERLAY_DIR/strip_monitoring_ui.py" "$BUILD_DIR"

  # Clean releases retain the host seam but replace its NRDR-owned backend policy.
  replace_once "$BUILD_DIR/openpilot/nrdr/ui/home/layout.py" \
    "Your drives will upload to stable.konik.ai." \
    "Your drives will upload to connect.comma.ai."
  replace_once "$BUILD_DIR/openpilot/nrdr/ui/home/mici.py" \
    'home._version_label.set_text("stable.konik.ai")' \
    'home._version_label.set_text("connect.comma.ai")'
  replace_once "$BUILD_DIR/openpilot/nrdr/ui/settings/party_tricks.py" \
    '      self._reregister_item,' \
    ''

  ! grep -Fq 'konik.ai' "$backend_target" || die "clean backend policy still selects Konik"
  grep -Fq 'openpilot/nrdr/config/backend_env.sh' "$BUILD_DIR/launch_env.sh"
  grep -Fq "https://api.commadotai.com" "$BUILD_DIR/openpilot/common/api/comma_connect.py"
  grep -Fq "wss://athena.comma.ai" "$BUILD_DIR/openpilot/system/athena/athenad.py"
  grep -Fq "connect.comma.ai" "$BUILD_DIR/openpilot/nrdr/ui/home/layout.py"
  grep -Fq "connect.comma.ai" "$BUILD_DIR/openpilot/nrdr/ui/home/mici.py"
  python3 -m py_compile \
    "$hooks_target/events.py" \
    "$hooks_target/events_sp.py" \
    "$hooks_target/driver_monitoring.py" \
    "$driver_policy_target/mads.py"
  find "$BUILD_DIR/openpilot/nrdr" -name '__pycache__' -type d -prune -exec rm -rf -- '{}' +
}

safe_remove_build_dir() {
  local resolved
  resolved="$(resolve_path "$BUILD_DIR")"
  if [ "$resolved" != "$BUILD_DIR" ]; then
    die "BUILD_DIR resolution changed unexpectedly"
    return 1
  fi
  if [ "$resolved" = "/" ] || [ "$resolved" = "/data" ] || [ "$resolved" = "$SOURCE_DIR" ]; then
    die "refusing to remove unsafe BUILD_DIR: $resolved"
    return 1
  fi
  rm -rf -- "$resolved"
}

# Called only with xtrace off, after the credential gate. The helper text is
# literal: Git sees no password in argv, the remote URL, or a credential store.
push_release_refs() {
  local helper='!f() { if test "$1" = get; then printf "username=%s\npassword=%s\n" "$NRDR_PUSH_USER" "$NRDR_PUSH_TOKEN"; fi; }; f'
  NRDR_PUSH_USER="$GITHUB_USER" NRDR_PUSH_TOKEN="$GITHUB_TOKEN" GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=/bin/false \
    GIT_TRACE_CURL=0 GIT_CURL_VERBOSE=0 GIT_TRACE_REDACT=1 \
    git -c credential.helper= -c "credential.https://github.com/${GITHUB_USER}/${GITHUB_REPO}.git.helper=$helper" \
      -c http.followRedirects=false push --atomic -f origin \
      "$RELEASE_BRANCH:$RELEASE_BRANCH" "$RELEASE_BRANCH:$NIGHTLY_BRANCH" "$CLEAN_BRANCH:$CLEAN_BRANCH"
}

finish() {
  local status=$?
  set +e

  if [ "$status" = "0" ]; then
    if [ "$PUSH" = "1" ] && [ "$DELETE_BUILD_DIR_WHEN_DONE" = "1" ] && [ "$BUILD_DIR_OWNED" = "1" ]; then
      echo "[-] Removing completed temporary build tree $BUILD_DIR"
      safe_remove_build_dir || true
    fi
  elif [ "$BUILD_READY" = "1" ] && [ -d "$BUILD_DIR/.git" ]; then
    echo "[!] Run failed after a complete prebuilt was committed; preserving $BUILD_DIR for a push retry."
    echo "[!] Retry all three refs atomically from that tree after fixing connectivity/auth:"
    echo "[!]   git remote set-url origin git@github.com:${GITHUB_USER}/${GITHUB_REPO}.git"
    echo "[!]   git push --atomic -f origin ${RELEASE_BRANCH}:${RELEASE_BRANCH} ${RELEASE_BRANCH}:${NIGHTLY_BRANCH} ${CLEAN_BRANCH}:${CLEAN_BRANCH}"
  elif [ "$BUILD_DIR_OWNED" = "1" ] && [ -e "$BUILD_DIR" ]; then
    echo "[!] Run failed before a publishable prebuilt existed; removing the incomplete temporary tree."
    safe_remove_build_dir || true
  fi

  if [ "$status" = "0" ] && [ "$REBOOT_WHEN_DONE" = "1" ]; then
    echo "[-] Reboot requested explicitly (REBOOT_WHEN_DONE=1)"
    sync
    sudo reboot
  fi
  exit "$status"
}

validate_source_tree

if [ "$CLEAN_OVERLAY_ONLY" != "1" ] && [ "$PREBUILT_RUNTIME_CHECK_ONLY" != "1" ]; then
  configure_build_environment
fi

if [ "$PREBUILT_PREFLIGHT_ONLY" = "1" ]; then
  echo "[-] PREBUILT_PREFLIGHT_ONLY=1: no files changed"
  exit 0
fi

if [ "$PREBUILT_RUNTIME_CHECK_ONLY" = "1" ]; then
  validate_runtime_linkage
  echo "[-] PREBUILT_RUNTIME_CHECK_ONLY=1: no files changed"
  exit 0
fi

if [ "$CLEAN_OVERLAY_ONLY" = "1" ]; then
  apply_clean_overlay
  echo "[-] CLEAN_OVERLAY_ONLY=1: overlay applied to $BUILD_DIR"
  exit 0
fi

validate_source_git_state
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "[-] Release branch: $RELEASE_BRANCH"
echo "[-] Source dir: $SOURCE_DIR"
echo "[-] Temporary build dir: $BUILD_DIR"

if [ -e "$BUILD_DIR" ]; then
  if [ "$CLEANUP" != "1" ]; then
    die "$BUILD_DIR already exists; set CLEANUP=1 to replace this dedicated temporary build tree"
  fi
  echo "[-] Removing previous temporary build tree $BUILD_DIR"
  safe_remove_build_dir
fi

mkdir -p "$BUILD_DIR"
BUILD_DIR_OWNED=1
cd "$BUILD_DIR"

git init
git remote add origin "https://github.com/${GITHUB_USER}/${GITHUB_REPO}.git"
git remote set-url --push origin "https://github.com/${GITHUB_USER}/${GITHUB_REPO}.git"
git checkout --orphan "$RELEASE_BRANCH"

echo "[-] Copying release files T=$SECONDS"
cd "$SOURCE_DIR"
cp -pR --parents -- "${RELEASE_FILES[@]}" "$BUILD_DIR/"

cd "$BUILD_DIR"
# The source checkout normally gets these links from setup. Recreate them in the
# standalone tree so the build never depends on host-checkout symlink behavior.
ln -sfn msgq_repo/msgq msgq
ln -sfn opendbc_repo/opendbc opendbc
ln -sfn rednose_repo/rednose rednose
ln -sfn teleoprtc_repo/teleoprtc teleoprtc
ln -sfn tinygrad_repo/tinygrad tinygrad
ln -sfn jetlink_repo/jetlink jetlink
rm -f panda/board/obj/panda.bin.signed panda/board/obj/panda_h7.bin.signed || true

VERSION="$(awk -F'["-]' 'NR == 1 {print $2}' openpilot/sunnypilot/common/version.h)"
[ -n "$VERSION" ] || die "could not read release version"
echo "[-] Committing version $VERSION T=$SECONDS"

git add -f .
git commit -m "openpilot v$VERSION prebuilt"

echo "[-] Building T=$SECONDS"
export PYTHONPATH="$BUILD_DIR"
export PREBUILT_ALL_CAMERAS=1
# A developer's local skip flag must never produce an incomplete release.
unset SKIP_TINYGRAD_COMPILE
run_scons --minimal
run_scons panda/

# Generic model compiles are atomic whole files. Split large release payloads
# only after compilation; provenance hashes cover the same concatenated bytes.
python3 - <<'PY'
from pathlib import Path
from openpilot.common.file_chunker import chunk_file, get_chunk_targets
models = Path('openpilot/selfdrive/modeld/models')
for name in ('driving_tinygrad.pkl', 'dmonitoring_model_tinygrad.pkl', 'big_driving_tinygrad.pkl'):
    path = models / name
    if path.is_file() and path.stat().st_size > 45 * 1024 * 1024:
        chunk_file(str(path), get_chunk_targets(str(path), path.stat().st_size))
PY

echo "[-] Ensuring no submodules in release"
if test "$(git submodule status --recursive | wc -l)" -gt 0; then
  git submodule status --recursive
  exit 1
fi

echo "[-] Cleaning build junk"
find . -name '*.a' -delete
find . -name '*.o' -delete
find . -name '*.os' -delete
find . -name '*.pyc' -delete
find . -name 'moc_*' -delete
find . -name '__pycache__' -type d -prune -exec rm -rf -- '{}' +
rm -rf -- .sconsign.dblite Jenkinsfile release/ tools/release/ || true

echo "[-] Stripping oversized driving model (>100 MB GitHub limit)"
rm -f openpilot/selfdrive/modeld/models/big_driving_supercombo.onnx || true

if [ "$STRIP_ONNX" = "1" ]; then
  echo "[-] Stripping baked-in driving models (STRIP_ONNX=1)"
  rm -f openpilot/selfdrive/modeld/models/driving_supercombo.onnx || true
  rm -f openpilot/sunnypilot/modeld*/models/supercombo.onnx || true
else
  echo "[-] STRIP_ONNX=0: retaining the standard model floor"
fi

git checkout -- openpilot/third_party/ || true
touch prebuilt

validate_runtime_linkage
python3 "$SOURCE_DIR/openpilot/nrdr/tools/release/validate_model_artifacts.py" "$BUILD_DIR"

git add -A -f .
git commit --amend -m "openpilot v$VERSION prebuilt"

oversized="$(find . -type f -size +100M -not -path './.git/*' 2>/dev/null)"
if [ -n "$oversized" ]; then
  echo "[!] ERROR: files over GitHub's 100 MB limit remain:"
  echo "$oversized" | sed 's#^#[!]   #'
  exit 1
fi

RELEASE_COMMIT="$(git rev-parse HEAD)"

echo "[-] Building mandatory $CLEAN_BRANCH tree T=$SECONDS"
apply_clean_overlay
build_clean_panda
python3 "$SOURCE_DIR/openpilot/nrdr/tools/release/validate_model_artifacts.py" "$BUILD_DIR"
git branch -D "$CLEAN_BRANCH" 2>/dev/null || true
git checkout --orphan "$CLEAN_BRANCH"
git add -A -f .
git commit -m "openpilot v$VERSION prebuilt"
CLEAN_COMMIT="$(git rev-parse HEAD)"
[ "$(git rev-parse "$CLEAN_COMMIT^{tree}")" != "$(git rev-parse "$RELEASE_COMMIT^{tree}")" ] || \
  die "clean branch tree is unexpectedly identical to the full release"
BUILD_READY=1

if [ "$PUSH" = "1" ]; then
  git config http.version HTTP/1.1
  git config http.postBuffer 524288000
  git config http.lowSpeedLimit 1000
  git config http.lowSpeedTime 600
  set +x
  echo "RELEASE_READY full=$RELEASE_COMMIT clean=$CLEAN_COMMIT"
  if [ -z "${GITHUB_TOKEN:-}" ] && [ -f "$GITHUB_TOKEN_FILE" ]; then
    echo "[-] Using GitHub token from $GITHUB_TOKEN_FILE"
    GITHUB_TOKEN="$(tr -d '[:space:]' < "$GITHUB_TOKEN_FILE")"
  fi
  if [ -z "${GITHUB_TOKEN:-}" ]; then
    printf "GitHub PAT for %s: " "$GITHUB_USER"
    IFS= read -r -s GITHUB_TOKEN || die "publish gate closed; no push attempted"
    GITHUB_TOKEN="${GITHUB_TOKEN%$'\r'}"  # Accept a Windows CRLF line over non-PTY SSH.
    printf "\n"
  fi

  [ -n "$GITHUB_TOKEN" ] || die "empty publish credential; no push attempted"

  push_all_with_retry() {
    local tries=0
    while :; do
      echo "PUSH_START utc=$(date -u +%FT%T.%3NZ) attempt=$((tries+1))"
      if push_release_refs; then
        echo "PUSH_END utc=$(date -u +%FT%T.%3NZ) result=ok"
        return 0
      fi
      echo "PUSH_END utc=$(date -u +%FT%T.%3NZ) result=failed"
      tries=$((tries + 1))
      [ "$tries" -ge 3 ] && return 1
      echo "[!] Atomic release push failed (try $tries/3); retrying in 15s..."
      sleep 15
    done
  }

  # All three refs move together, or none do. This prevents a stale clean branch.
  push_all_with_retry || exit 1

  unset GITHUB_TOKEN
  set -x
else
  echo "[-] PUSH=0: release and clean trees are committed locally at $BUILD_DIR"
fi

echo "[-] Done T=$SECONDS"
