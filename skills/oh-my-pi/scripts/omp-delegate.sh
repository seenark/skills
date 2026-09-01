#!/usr/bin/env bash
set -euo pipefail

# Guarded convenience wrapper for calling Oh My Pi from another coding agent.
# Defaults to read-only modes. Write mode requires explicit environment opt-in.

usage() {
  cat <<'USAGE'
Usage:
  omp-delegate.sh inspect [options] [--] <prompt...>
  omp-delegate.sh review  [options] [--] <prompt...>
  omp-delegate.sh json    [options] [--] <prompt...>
  omp-delegate.sh implement [options] [--] <prompt...>

Options:
  --cwd DIR          Working directory (default: current directory)
  --max-time DUR     OMP max runtime (default: 10m; implement: 30m)
  --model MODEL      OMP model or role, e.g. @slow
  --keep-session     Save the OMP session instead of --no-session
  -h, --help         Show help

Prompt may also be provided on stdin when no prompt arguments are supplied.

Safety:
  inspect/review/json enable only read,grep,glob.
  implement refuses to run unless OMP_DELEGATE_ALLOW_WRITE=1.
  implement also refuses a dirty Git worktree unless OMP_DELEGATE_ALLOW_DIRTY=1.
  implement uses --approval-mode yolo because it is unattended; use only in a
  workspace the user has explicitly authorized for autonomous changes.
USAGE
}

mode="${1:-}"
case "$mode" in
  inspect|review|json|implement) shift ;;
  -h|--help|"") usage; exit 0 ;;
  *) echo "error: unknown mode: $mode" >&2; usage >&2; exit 2 ;;
esac

cwd="$PWD"
max_time=""
model=""
keep_session=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --cwd)
      [[ $# -ge 2 ]] || { echo "error: --cwd requires a value" >&2; exit 2; }
      cwd="$2"; shift 2 ;;
    --max-time)
      [[ $# -ge 2 ]] || { echo "error: --max-time requires a value" >&2; exit 2; }
      max_time="$2"; shift 2 ;;
    --model)
      [[ $# -ge 2 ]] || { echo "error: --model requires a value" >&2; exit 2; }
      model="$2"; shift 2 ;;
    --keep-session)
      keep_session=1; shift ;;
    --)
      shift; break ;;
    -h|--help)
      usage; exit 0 ;;
    -*)
      echo "error: unknown option: $1" >&2; exit 2 ;;
    *)
      break ;;
  esac
done

if ! command -v omp >/dev/null 2>&1; then
  echo "error: omp executable not found in PATH" >&2
  exit 127
fi

if [[ ! -d "$cwd" ]]; then
  echo "error: working directory does not exist: $cwd" >&2
  exit 2
fi

if [[ $# -gt 0 ]]; then
  prompt="$*"
elif [[ ! -t 0 ]]; then
  prompt="$(cat)"
else
  echo "error: prompt required as arguments or stdin" >&2
  exit 2
fi

if [[ -z "${prompt//[[:space:]]/}" ]]; then
  echo "error: prompt is empty" >&2
  exit 2
fi

args=(-p --cwd "$cwd")

if [[ "$keep_session" -eq 0 ]]; then
  args+=(--no-session)
fi

if [[ -n "$model" ]]; then
  args+=(--model "$model")
fi

case "$mode" in
  inspect|review|json)
    [[ -n "$max_time" ]] || max_time="10m"
    args+=(--tools read,grep,glob --approval-mode always-ask)
    if [[ "$mode" == "json" ]]; then
      args+=(--mode json)
    fi
    ;;

  implement)
    [[ "${OMP_DELEGATE_ALLOW_WRITE:-0}" == "1" ]] || {
      cat >&2 <<'ERR'
error: implement mode is write-capable and disabled by default.
Set OMP_DELEGATE_ALLOW_WRITE=1 only after the user has authorized autonomous
changes in this workspace. Prefer a dedicated Git worktree.
ERR
      exit 3
    }

    if command -v git >/dev/null 2>&1 && git -C "$cwd" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
      if [[ -n "$(git -C "$cwd" status --porcelain)" && "${OMP_DELEGATE_ALLOW_DIRTY:-0}" != "1" ]]; then
        cat >&2 <<'ERR'
error: Git worktree is dirty. Refusing autonomous OMP write delegation.
Use an isolated/clean worktree, or set OMP_DELEGATE_ALLOW_DIRTY=1 only when the
existing changes are understood and explicitly safe to preserve.
ERR
        exit 4
      fi
    fi

    [[ -n "$max_time" ]] || max_time="30m"
    args+=(--approval-mode yolo)
    ;;
esac

args+=(--max-time "$max_time")

# Prefix a few non-negotiable caller-side constraints without replacing the
# user's actual task. OMP can discover repository rules/context on its own.
if [[ "$mode" == "implement" ]]; then
  prompt="${prompt}

Caller safety constraints:
- Do not commit or push unless the task explicitly requests it.
- Preserve unrelated user work.
- Report every changed file and the verification commands/results."
else
  prompt="${prompt}

Caller safety constraint: this delegated run is read-only. Return concrete file-path evidence and do not request or attempt mutations."
fi

exec omp "${args[@]}" -- "$prompt"
