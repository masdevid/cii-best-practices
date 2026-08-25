#!/usr/bin/env bash
#
# install.sh — manual installer fallback for the cii-best-practices skill.
#
# PREFERRED INSTALLER: npx skills add masdevid/cii-best-practices
# (see https://github.com/vercel-labs/skills). Use this script only when the
# skills CLI is unavailable.
#
# Usage:
#   ./install.sh [--global] [--target opencode|claude|both] [dest_dir=.]
#
# Copies skills/cii-best-practices/ into:
#   <dest>/.opencode/skills/cii-best-practices   (opencode)
#   <dest>/.claude/skills/cii-best-practices     (claude)
# With --global, dest resolves to:
#   ~/.config/opencode  (opencode)
#   ~/.claude           (claude)
#
# Idempotent: existing installs are overwritten in place.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SOURCE_DIR="${SCRIPT_DIR}/skills/cii-best-practices"

TARGET="both"
GLOBAL=0
DEST="."

usage() {
  cat <<EOF
Usage: $(basename "$0") [--global] [--target opencode|claude|both] [dest_dir=.]

Options:
  --global                 Install into ~/.config/opencode and/or ~/.claude
                           instead of a project directory.
  --target WHICH           opencode | claude | both (default: both).
  -h, --help               Show this help.

Examples:
  ./install.sh                          # current project, both agents
  ./install.sh --global                 # user-level, both agents
  ./install.sh --target claude ~/proj   # one agent, specific project

Preferred installer: npx skills add masdevid/cii-best-practices
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --global)
      GLOBAL=1
      shift
      ;;
    --target)
      [ $# -ge 2 ] || { echo "error: --target requires an argument" >&2; usage >&2; exit 1; }
      TARGET="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    --*)
      echo "error: unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
    *)
      DEST="$1"
      shift
      ;;
  esac
done

case "${TARGET}" in
  opencode|claude|both) ;;
  *)
    echo "error: invalid --target '${TARGET}' (expected opencode, claude, or both)" >&2
    exit 1
    ;;
esac

if [ ! -d "${SOURCE_DIR}" ]; then
  echo "error: skill source not found at ${SOURCE_DIR}" >&2
  exit 1
fi

if [ ! -f "${SOURCE_DIR}/SKILL.md" ]; then
  echo "error: ${SOURCE_DIR} does not contain SKILL.md" >&2
  exit 1
fi

# Build the list of base directories to install into.
BASES=""
case "${TARGET}" in
  opencode) BASES=".opencode" ;;
  claude)   BASES=".claude" ;;
  both)     BASES=".opencode .claude" ;;
esac

for base in ${BASES}; do
  if [ "${GLOBAL}" -eq 1 ]; then
    case "${base}" in
      .opencode) base_dir="${HOME}/.config/opencode" ;;
      .claude)   base_dir="${HOME}/.claude" ;;
    esac
  else
    if [ -z "${DEST}" ]; then
      echo "error: destination directory must not be empty" >&2
      exit 1
    fi
    base_dir="${DEST%/}/${base}"
  fi

  target_skills_dir="${base_dir}/skills"
  target_skill_dir="${target_skills_dir}/cii-best-practices"

  mkdir -p "${target_skills_dir}"
  rm -rf "${target_skill_dir}"
  cp -R "${SOURCE_DIR}" "${target_skill_dir}"

  # Sanity check: SKILL.md landed.
  if [ ! -f "${target_skill_dir}/SKILL.md" ]; then
    echo "error: copy failed — ${target_skill_dir}/SKILL.md missing" >&2
    exit 1
  fi
  chmod u+rwX "${target_skill_dir}"
  echo "installed: ${target_skill_dir}"
done

echo "done. Restart your agent session so it discovers the new skill."
