#!/usr/bin/env bash
# shfmt -i 2 -ci -w
set -Eeuo pipefail
trap exit SIGINT SIGTERM

# Refresh the explicitly selected Direct Lake semantic model.
FABRIC_WORKSPACE_ID=${FABRIC_WORKSPACE_ID:-}
FABRIC_MODEL_ID=${FABRIC_MODEL_ID:-}
__usage="
  -x refresh|check-deps
Required environment: FABRIC_WORKSPACE_ID, FABRIC_MODEL_ID.
Refresh polls for at most ten minutes and fails on errors or timeout."
usage() { printf 'usage: %s [options]\n%s\n' "${0##*/}" "$__usage"; }
print_header() { printf '\nHeath Services semantic model refresh\n'; }
log() { printf '[%s] %s\n' "$(date +%r)" "$*"; }
check_dependencies() {
  local tool
  for tool in az curl jq; do
    command -v "$tool" >/dev/null || { log "Missing dependency: $tool"; return 1; }
  done
}
do_refresh() {
  check_dependencies
  : "${FABRIC_WORKSPACE_ID:?Set FABRIC_WORKSPACE_ID}"
  : "${FABRIC_MODEL_ID:?Set FABRIC_MODEL_ID}"
  local token url status i
  token=$(az account get-access-token --resource https://analysis.windows.net/powerbi/api --query accessToken -o tsv)
  url="https://api.powerbi.com/v1.0/myorg/groups/$FABRIC_WORKSPACE_ID/datasets/$FABRIC_MODEL_ID/refreshes"
  curl --fail --silent --show-error -o /dev/null -X POST -H "Authorization: Bearer $token" \
    -H "Content-Type: application/json" "$url" -d '{"type":"full"}'
  for ((i = 0; i < 60; i++)); do
    sleep 10
    status=$(curl --fail --silent --show-error -H "Authorization: Bearer $token" "$url?\$top=1" | jq -er '.value[0].status')
    case "$status" in
      Completed) log "Refresh completed"; return 0 ;;
      Failed|Disabled|Cancelled) log "Refresh $status"; return 1 ;;
    esac
  done
  log "Refresh timed out"
  return 1
}
exec_case() {
  case "$1" in
    refresh) do_refresh ;;
    check-deps) check_dependencies ;;
    *) usage; return 1 ;;
  esac
}
main() {
  local action="" opt
  while getopts "hx:" opt; do
    case "$opt" in
      h) usage; return 0 ;;
      x) action="$OPTARG" ;;
      *) usage; return 1 ;;
    esac
  done
  if [[ -z "$action" ]]; then print_header; usage; return 0; fi
  exec_case "$action"
}
main "$@"
exit 0
