#!/usr/bin/env bash
# shfmt -i 2 -ci -w
set -Eeuo pipefail
trap exit SIGINT SIGTERM

# Simulated on-premises gateway network. No inbound access; no credentials generated.
AZURE_SUBSCRIPTION_ID=${AZURE_SUBSCRIPTION_ID:-}
RESOURCE_GROUP=${RESOURCE_GROUP:-}
LOCATION=${LOCATION:-}
KEY_VAULT_NAME=${KEY_VAULT_NAME:-}
AKS_RESOURCE_GROUP=${AKS_RESOURCE_GROUP:-}
AKS_VNET_NAME=${AKS_VNET_NAME:-}
GATEWAY_VNET_NAME=${GATEWAY_VNET_NAME:-vnet-heath-services-onprem}
GATEWAY_VM_NAME=${GATEWAY_VM_NAME:-vm-heath-services-gateway}
GATEWAY_ADMIN_USER=${GATEWAY_ADMIN_USER:-}
GATEWAY_ADDRESS_PREFIX=${GATEWAY_ADDRESS_PREFIX:-}
GATEWAY_SUBNET_PREFIX=${GATEWAY_SUBNET_PREFIX:-}
NSG_NAME=${NSG_NAME:-nsg-heath-services-gateway}
PUBLIC_IP_NAME=${PUBLIC_IP_NAME:-pip-heath-services-gateway}

__usage="
  -x install|check-deps   Provision the gateway network/VM, or check dependencies.
Required environment: AZURE_SUBSCRIPTION_ID, RESOURCE_GROUP, LOCATION, KEY_VAULT_NAME,
AKS_RESOURCE_GROUP, AKS_VNET_NAME, GATEWAY_ADMIN_USER, GATEWAY_ADDRESS_PREFIX,
GATEWAY_SUBNET_PREFIX. Store gateway-vm-admin-password in your vault beforehand.
Review address ranges and obtain approval before install."

usage() { printf 'usage: %s [options]\n%s\n' "${0##*/}" "$__usage"; }
print_header() { printf '\nHeath Services gateway VM\n=========================\n'; }
log() { printf '[%s] %s\n' "$(date +%r)" "$*"; }

check_dependencies() {
  local tool
  for tool in az; do
    command -v "$tool" >/dev/null || { log "Missing dependency: $tool"; return 1; }
  done
}

az_quiet() { az "$@" --subscription "$AZURE_SUBSCRIPTION_ID" --output none; }

do_install() {
  check_dependencies
  local local_id remote_id password
  : "${AZURE_SUBSCRIPTION_ID:?Set AZURE_SUBSCRIPTION_ID}"
  : "${RESOURCE_GROUP:?Set RESOURCE_GROUP}"
  : "${LOCATION:?Set LOCATION}"
  : "${KEY_VAULT_NAME:?Set KEY_VAULT_NAME}"
  : "${AKS_RESOURCE_GROUP:?Set AKS_RESOURCE_GROUP}"
  : "${AKS_VNET_NAME:?Set AKS_VNET_NAME}"
  : "${GATEWAY_ADMIN_USER:?Set GATEWAY_ADMIN_USER}"
  : "${GATEWAY_ADDRESS_PREFIX:?Set GATEWAY_ADDRESS_PREFIX}"
  : "${GATEWAY_SUBNET_PREFIX:?Set GATEWAY_SUBNET_PREFIX}"
  password=$(az keyvault secret show --vault-name "$KEY_VAULT_NAME" -n gateway-vm-admin-password \
    --subscription "$AZURE_SUBSCRIPTION_ID" --query value -o tsv)
  [[ -n "$password" ]] || { log "Missing gateway administrator credential"; return 1; }
  az_quiet network nsg create -g "$RESOURCE_GROUP" -n "$NSG_NAME" -l "$LOCATION"
  az_quiet network nsg rule create -g "$RESOURCE_GROUP" --nsg-name "$NSG_NAME" -n deny-all-inbound \
    --priority 4000 --direction Inbound --access Deny --protocol '*' --source-address-prefixes '*' --destination-port-ranges '*'
  az_quiet network vnet create -g "$RESOURCE_GROUP" -n "$GATEWAY_VNET_NAME" -l "$LOCATION" \
    --address-prefixes "$GATEWAY_ADDRESS_PREFIX" --subnet-name snet-gateway \
    --subnet-prefixes "$GATEWAY_SUBNET_PREFIX" --network-security-group "$NSG_NAME"
  local_id=$(az network vnet show -g "$RESOURCE_GROUP" -n "$GATEWAY_VNET_NAME" --subscription "$AZURE_SUBSCRIPTION_ID" --query id -o tsv)
  remote_id=$(az network vnet show -g "$AKS_RESOURCE_GROUP" -n "$AKS_VNET_NAME" --subscription "$AZURE_SUBSCRIPTION_ID" --query id -o tsv)
  az_quiet network vnet peering create -g "$RESOURCE_GROUP" --vnet-name "$GATEWAY_VNET_NAME" -n to-aks --remote-vnet "$remote_id" --allow-vnet-access
  az_quiet network vnet peering create -g "$AKS_RESOURCE_GROUP" --vnet-name "$AKS_VNET_NAME" -n to-heath-services-onprem --remote-vnet "$local_id" --allow-vnet-access
  # Outbound connectivity for gateway registration; the NSG denies all inbound traffic.
  az_quiet network public-ip create -g "$RESOURCE_GROUP" -n "$PUBLIC_IP_NAME" -l "$LOCATION" --sku Standard --allocation-method Static
  az_quiet vm create -g "$RESOURCE_GROUP" -n "$GATEWAY_VM_NAME" -l "$LOCATION" \
    --image MicrosoftWindowsServer:WindowsServer:2022-datacenter-azure-edition:latest \
    --size Standard_D2s_v5 --admin-username "$GATEWAY_ADMIN_USER" --admin-password "$password" \
    --vnet-name "$GATEWAY_VNET_NAME" --subnet snet-gateway --public-ip-address "$PUBLIC_IP_NAME" \
    --nsg "" --license-type Windows_Server --tags project=heath-services-finance role=onprem-data-gateway
  unset password
  log "Gateway VM provisioned"
}

exec_case() {
  case "$1" in
    install) do_install ;;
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
