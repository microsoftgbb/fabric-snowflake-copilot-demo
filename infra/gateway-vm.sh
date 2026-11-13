#!/usr/bin/env bash
# Simulated "on-prem" network edge: Windows VM that hosts the On-premises data gateway,
# peered to the AKS VNet that runs the Oracle HR/Finance database. No inbound access.
set -uo pipefail
S=${S:-ME-Caldova63232896-dicasati-1}
RG=rg-hss-finance-poc
LOC=westus2
KV=kv-hssfin-923221
MC=MC_rg-byoaks-caldova-westus2_aks-byoaks-caldova-westus2_westus2
AKSVNET=aks-vnet-30530378
VNET=vnet-hss-onprem
VM=vm-hss-gw01
q() { "$@" --subscription "$S" -o none 2>&1 | { grep -viE 'warning|serviceconnector|deadlock' || true; }; }

q az network nsg create -g $RG -n nsg-hss-gw -l $LOC
q az network nsg rule create -g $RG --nsg-name nsg-hss-gw -n deny-all-inbound --priority 4000 --direction Inbound --access Deny --protocol '*' --source-address-prefixes '*' --destination-port-ranges '*'
q az network vnet create -g $RG -n $VNET -l $LOC --address-prefixes 10.60.0.0/24 --subnet-name snet-gateway --subnet-prefixes 10.60.0.0/26 --network-security-group nsg-hss-gw

LOCAL_ID=$(az network vnet show -g $RG -n $VNET --subscription $S --query id -o tsv 2>/dev/null)
REMOTE_ID=$(az network vnet show -g $MC -n $AKSVNET --subscription $S --query id -o tsv 2>/dev/null)
q az network vnet peering create -g $RG --vnet-name $VNET -n to-aks --remote-vnet "$REMOTE_ID" --allow-vnet-access
q az network vnet peering create -g $MC --vnet-name $AKSVNET -n to-hss-onprem --remote-vnet "$LOCAL_ID" --allow-vnet-access

if ! az keyvault secret show --vault-name $KV -n gateway-vm-admin-password --subscription $S -o none 2>/dev/null; then
  PW=$(python3 -c "import secrets,string; a=string.ascii_letters+string.digits; print('Gw!'+''.join(secrets.choice(a) for _ in range(20))+'7a')")
  q az keyvault secret set --vault-name $KV -n gateway-vm-admin-password --value "$PW"
fi
PW=$(az keyvault secret show --vault-name $KV -n gateway-vm-admin-password --subscription $S --query value -o tsv 2>/dev/null)

q az network public-ip create -g $RG -n pip-hss-gw -l $LOC --sku Standard --allocation-method Static
q az vm create -g $RG -n $VM -l $LOC --image MicrosoftWindowsServer:WindowsServer:2022-datacenter-azure-edition:latest \
  --size Standard_D2s_v5 --admin-username hssadmin --admin-password "$PW" --vnet-name $VNET --subnet snet-gateway \
  --public-ip-address pip-hss-gw --nsg "" --license-type Windows_Server --tags project=hss-finance-poc role=onprem-data-gateway
echo "VM provisioned: $(az vm show -g $RG -n $VM --subscription $S --query provisioningState -o tsv 2>/dev/null)"
