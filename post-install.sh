#!/usr/bin/env bash
# Finish the card-action-bridge installation for one Hermes profile.
#
#   ./post-install.sh                 # auto-detect the profile that owns the plugin
#   ./post-install.sh --profile coder # explicit
#
# Idempotent: safe to run twice. It never rewrites an existing config.toml.
set -euo pipefail

PLUGIN_NAME="card-action-bridge"
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
# Called from inside a Hermes profile, HERMES_HOME already points at
# ~/.hermes/profiles/<name>; walk back to the Hermes root so the profile path is
# not doubled (.../profiles/coder/profiles/coder/...). The parent must literally be
# "profiles": a default home (~/.hermes) has a config.yaml and no profiles/ until a
# named profile exists, and walking up from there would land in $HOME.
if [ -f "$HERMES_HOME/config.yaml" ] && [ "$(basename "$(dirname "$HERMES_HOME")")" = "profiles" ]; then
  HERMES_HOME="$(dirname "$(dirname "$HERMES_HOME")")"
fi
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROFILE=""

while [ $# -gt 0 ]; do
  case "$1" in
    --profile) PROFILE="${2:-}"; shift 2 ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [ -z "$PROFILE" ]; then
  for candidate in "$HERMES_HOME"/profiles/*/plugins/"$PLUGIN_NAME"; do
    [ -e "$candidate" ] || continue
    PROFILE="$(basename "$(dirname "$(dirname "$candidate")")")"
    break
  done
fi
if [ -z "$PROFILE" ] && [ -e "$HERMES_HOME/plugins/$PLUGIN_NAME" ]; then
  PROFILE="default"
fi
if [ -z "$PROFILE" ]; then
  echo "Cannot find an installed $PLUGIN_NAME plugin under $HERMES_HOME." >&2
  echo "Install it first, or pass --profile <name>." >&2
  exit 1
fi

if [ "$PROFILE" = "default" ]; then
  PLUGIN_DIR="$HERMES_HOME/plugins/$PLUGIN_NAME"
  HERMES_ARGS=()
else
  PLUGIN_DIR="$HERMES_HOME/profiles/$PROFILE/plugins/$PLUGIN_NAME"
  HERMES_ARGS=(-p "$PROFILE")
fi

echo "==> profile: $PROFILE"
echo "==> plugin:  $PLUGIN_DIR"

CONFIG="$PLUGIN_DIR/config.toml"
if [ -f "$CONFIG" ]; then
  echo "==> config.toml already exists, leaving it untouched"
else
  cp "$SCRIPT_DIR/config.example.toml" "$CONFIG"
  echo "==> wrote $CONFIG (edit it before enabling)"
fi

hermes "${HERMES_ARGS[@]}" plugins enable "$PLUGIN_NAME"
hermes "${HERMES_ARGS[@]}" config set "plugins.entries.$PLUGIN_NAME.allow_gateway_injection" true --force

echo
echo "Done. Next steps:"
echo "  1. Edit $CONFIG: set [plugin] enabled = true and fill in your allowlists."
echo "  2. Restart the gateway so the plugin and its /card command load."
echo "     hermes [-p $PROFILE] gateway restart"
