#!/usr/bin/env bash
# Refresh (reframe) the Direct Lake semantic model and wait for completion.
set -euo pipefail
t=$(az account get-access-token --resource https://analysis.windows.net/powerbi/api --query accessToken -o tsv)
G=7feab92a-3dfc-44e7-979a-b4aeec04ef90; D=06099ef0-5441-45da-9745-a9607299f7dc
curl -s -o /dev/null -X POST -H "Authorization: Bearer $t" -H "Content-Type: application/json" "https://api.powerbi.com/v1.0/myorg/groups/$G/datasets/$D/refreshes" -d '{"type":"full"}'
for i in $(seq 1 60); do sleep 10
  s=$(curl -s -H "Authorization: Bearer $t" "https://api.powerbi.com/v1.0/myorg/groups/$G/datasets/$D/refreshes?\$top=1" | jq -r '.value[0] | .status + " " + (.serviceExceptionJson // "")')
  case "$s" in Completed*|Failed*) echo "refresh: $s" | cut -c1-500; break;; esac
done
