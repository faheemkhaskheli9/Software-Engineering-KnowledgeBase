---
title: Passkeys and WebAuthn
category: security
tags: [passkeys, webauthn, fido2, passwordless, phishing-resistant, mfa, public-key-credential, attestation, account-recovery, biometrics]
use_cases:
  - "let users sign in with a fingerprint, face or device PIN instead of a password"
  - "make login resistant to phishing and credential stuffing"
  - "add passkeys next to existing passwords and plan account recovery"
  - "verify a WebAuthn assertion on the server correctly"
status: stable
last_verified: 2026-12-24
sources:
  - https://www.w3.org/TR/webauthn-3/
  - https://www.w3.org/news/2026/web-authentication-an-api-for-accessing-public-key-credentials-level-3-is-now-a-w3c-recommendation/
  - https://fidoalliance.org/webauthn-level-3-is-now-a-w3c-recommendation/
  - https://passkeys.dev/
  - https://pages.nist.gov/800-63-4/sp800-63b.html
---

# Passkeys and WebAuthn

## Summary
A passkey is a public-key credential for one website, kept by the user's device or password manager and unlocked with a fingerprint, face or PIN. WebAuthn is the browser API for it; Level 3 became a W3C Recommendation in August 2026. The server stores only a public key, and the browser ties each signature to the site's domain, so there is no shared secret to leak and a look-alike site gets nothing useful. The hard parts are rollout and account recovery, not cryptography.

## Key concepts
- **Relying party (RP) and RP ID:** your site and the domain the credential belongs to. `example.com` also covers `login.example.com`.
- **Registration vs authentication:** `navigator.credentials.create()` makes a key pair, `navigator.credentials.get()` signs a challenge.
- **Challenge:** random bytes the server issues per attempt, used once.
- **User presence (UP) vs user verification (UV):** someone touched the device, versus the device checked a PIN or biometric. Biometrics never leave the device.
- **Discoverable credential:** the authenticator can list accounts for the site, so no username is typed. This is what makes it a passkey.
- **Synced vs device-bound:** synced passkeys follow the user across devices. The backup eligibility (BE) and backup state (BS) flags tell the server which kind it has.
- **Attestation:** a statement about the authenticator's make. Consumer sites normally do not ask for it.
- **Conditional UI:** passkeys offered in the username field's autofill.

## When to use / scenarios
- Consumer or workforce login where phishing or credential stuffing matters: offer passkeys, promote them after a successful password login.
- Step-up before a sensitive action, such as changing a payout account.
- High-assurance or regulated environments: device-bound keys (hardware security keys) with attestation.
- When NOT: machine-to-machine access (use keys, mTLS or workload identity, see [[choosing-an-auth-approach]]). If users come through an identity provider, let the provider do passkeys and consume OIDC ([[oauth2-and-oidc]]).

## How it works / example

```
browser                                   server
  | GET /login/options                      | store random challenge (single use, short expiry)
  |<-- challenge, rpId, userVerification ---|
  | user unlocks the passkey                |
  |-- id, clientDataJSON, authenticatorData, signature -->|
  |                                         | check type, challenge, origin, rpIdHash, flags, signature
  |<-- session cookie ----------------------|
```

The authenticator signs `authenticatorData || SHA-256(clientDataJSON)`. Use a maintained library in production; this shows what it must check:

```python
import base64
import hashlib
import json
import secrets

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

RP_ID, ORIGIN = "example.com", "https://example.com"
UP, UV = 0x01, 0x04

def b64url(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()

class FakeAuthenticator:
    """Stands in for the browser and device. The browser, not the page, fills in the origin."""
    def __init__(self):
        self.key, self.count = ec.generate_private_key(ec.SECP256R1()), 0
    def sign(self, challenge, origin=ORIGIN, rp_id=RP_ID, flags=UP | UV):
        self.count += 1
        client = json.dumps({"type": "webauthn.get", "challenge": b64url(challenge), "origin": origin}).encode()
        auth = hashlib.sha256(rp_id.encode()).digest() + bytes([flags]) + self.count.to_bytes(4, "big")
        return client, auth, self.key.sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))

pending = set()                                             # in production, tie each challenge to the login session

def new_challenge():
    challenge = secrets.token_bytes(32)
    pending.add(b64url(challenge))
    return challenge

def verify(public_key, client, auth, signature):
    data = json.loads(client)
    if data["challenge"] not in pending:
        return "unknown or reused challenge"
    pending.discard(data["challenge"])                      # single use, even when a later check fails
    if data["type"] != "webauthn.get" or data["origin"] != ORIGIN:
        return "wrong type or origin"
    if auth[:32] != hashlib.sha256(RP_ID.encode()).digest():
        return "wrong rpId"
    if not (auth[32] & UP and auth[32] & UV):
        return "user not verified"
    try:
        public_key.verify(signature, auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        return "bad signature"
    return "ok"

device = FakeAuthenticator()
stored = device.key.public_key()                            # no secret: the server keeps only the public key
answer = device.sign(new_challenge())
assert verify(stored, *answer) == "ok"
assert verify(stored, *answer) == "unknown or reused challenge"                       # replay
assert verify(stored, *device.sign(new_challenge(), origin="https://examp1e.com")) == "wrong type or origin"
assert verify(stored, *device.sign(new_challenge(), flags=UP)) == "user not verified"
assert verify(stored, *FakeAuthenticator().sign(new_challenge())) == "bad signature"
print("ok")
```

Store per credential: credential id, public key, user id, signature counter, transports, BE/BS flags, created and last-used times, and a user-visible name.

## Trade-offs
- **Synced vs device-bound:** synced survives a lost phone and moves some trust to the platform account; device-bound is stronger and needs a spare key and a support process.
- **Keep passwords vs remove them:** keeping them eases rollout, but the account remains as weak as its weakest login. Let users remove the password once they have two passkeys or a solid recovery path.
- **Require UV vs prefer it:** requiring it makes a passkey count as two factors and locks out some older security keys.
- **Build vs buy:** a library plus your own screens is moderate work; an identity provider also gives you recovery and risk signals.

## Gotchas
- Choosing the RP ID wrongly: credentials cannot be moved to another domain later. Use the registrable domain, and look at Related Origin Requests if you own several.
- Recovery by emailed link or SMS brings phishing back in. Protect it as strongly as login: delays, notifications, a second factor.
- Only one passkey per account means one lost device locks the user out. Prompt for a second.
- Treating a signature counter that stays at zero as cloning: many synced passkeys always report zero.
- Accepting the challenge that the client sends back without comparing it to the one you issued.
- Session theft after login is unaffected by passkeys; cookies and session rules still matter ([[authentication-and-sessions]]).
- Origin checks with `endswith("example.com")` also accept `evilexample.com`. Compare exact values.

## Related
- [[authentication-and-sessions]] - passwords, MFA and the session that follows login.
- [[choosing-an-auth-approach]] - where passkeys fit among other options.
- [[oauth2-and-oidc]] - getting passkey login through an identity provider.
- [[cryptography-and-tls]] - signatures and key handling.
- [[threat-modeling]] - assessing recovery and enrollment paths.

## References
- W3C, *Web Authentication: An API for accessing Public Key Credentials, Level 3* (Recommendation, August 2026).
- FIDO Alliance announcement of WebAuthn Level 3; passkeys.dev implementation guidance.
- NIST SP 800-63B-4, authenticators and syncable authenticators.
