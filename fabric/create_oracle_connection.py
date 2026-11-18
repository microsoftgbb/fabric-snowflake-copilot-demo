"""Create (or update) the Fabric connection to the simulated on-prem Oracle DB through the on-prem data gateway.

Credentials are encrypted locally with the gateway's public key using the Power BI gateway
credential scheme (RSA-OAEP-SHA256 wrapped AES-256-CBC + HMAC-SHA256 keys, as in the Power BI .NET SDK), so the password is never
sent in clear text.

Env: FABRIC_TOKEN, ORACLE_PASSWORD
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_config import required

import base64
import hmac
import hashlib
import json
import os
import urllib.request

from cryptography.hazmat.primitives import hashes, padding as sym_padding
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

API = "https://api.fabric.microsoft.com/v1"
GATEWAY_ID = required("FABRIC_GATEWAY_ID")
SERVER = required("ORACLE_DSN")
NAME = "heath-services-onprem-oracle-hrfin"


def call(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {os.environ['FABRIC_TOKEN']}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            data = r.read()
            return r.status, json.loads(data) if data else {}
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def b64int(s):
    return int.from_bytes(base64.b64decode(s), "big")


def encrypt_credentials(plaintext: str, modulus_b64: str, exponent_b64: str) -> str:
    pub = rsa.RSAPublicNumbers(b64int(exponent_b64), b64int(modulus_b64)).public_key()
    key_enc, key_mac = os.urandom(32), os.urandom(64)
    iv = os.urandom(16)
    padder = sym_padding.PKCS7(128).padder()
    data = padder.update(plaintext.encode("utf-8")) + padder.finalize()
    enc = Cipher(algorithms.AES(key_enc), modes.CBC(iv)).encryptor()
    ciphertext = enc.update(data) + enc.finalize()
    algorithm_choices = bytes([0, 0])  # AES-CBC-256, HMAC-SHA256
    tag = hmac.new(key_mac, algorithm_choices + iv + ciphertext, hashlib.sha256).digest()
    authenticated = algorithm_choices + tag + iv + ciphertext
    key_lengths_prefix = bytes([0, 1])  # KeyLength32, KeyLength64
    wrapped = pub.encrypt(key_lengths_prefix + key_enc + key_mac,
                          padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
    return base64.b64encode(wrapped).decode() + base64.b64encode(authenticated).decode()


def main():
    status, gw = call("GET", f"/gateways/{GATEWAY_ID}")
    if status != 200:
        sys.exit(f"gateway lookup failed: {status} {gw}")
    cred = json.dumps({"credentialData": [{"name": "username", "value": "HRFIN"},
                                          {"name": "password", "value": os.environ["ORACLE_PASSWORD"]}]})
    encrypted = encrypt_credentials(cred, gw["publicKey"]["modulus"], gw["publicKey"]["exponent"])
    credential_details = {
        "singleSignOnType": "None", "connectionEncryption": "NotEncrypted", "skipTestConnection": False,
        "credentials": {"credentialType": "Basic", "values": [{"gatewayId": GATEWAY_ID, "encryptedCredentials": encrypted}]},
    }
    _, existing = call("GET", "/connections")
    match = next((c for c in existing.get("value", []) if c.get("displayName") == NAME), None)
    if match:
        status, out = call("PATCH", f"/connections/{match['id']}", {
            "connectivityType": "OnPremisesGateway", "privacyLevel": "Organizational", "credentialDetails": credential_details})
    else:
        status, out = call("POST", "/connections", {
            "connectivityType": "OnPremisesGateway", "gatewayId": GATEWAY_ID, "displayName": NAME,
            "connectionDetails": {"type": "Oracle", "creationMethod": "Oracle",
                                  "parameters": [{"dataType": "Text", "name": "server", "value": SERVER}]},
            "privacyLevel": "Organizational", "credentialDetails": credential_details})
    print(status, json.dumps({k: out.get(k) for k in ("id", "displayName", "connectivityType", "errorCode", "message")}))
    if status >= 300:
        print(json.dumps(out, indent=1)[:1500])


if __name__ == "__main__":
    main()
