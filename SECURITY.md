# Security policy

Closing Guard is a local-first prototype. It is **not** a certified fire,
gas, or electrical safety system.

## Reporting

Please open a private security advisory on GitHub if you find a vulnerability
that could cause a false PASS, evidence tampering, or local data exposure.
Do not include real customer photos or store credentials in a public issue.

## Scope

- The Hub binds to `127.0.0.1` by default. LAN demos must opt in with
  `HOST=0.0.0.0` (or `CG_HOST`) and still keep the port off the public internet.
- Hub session, confirmation, report, hook, duty, and handover endpoints require
  a Bearer token. Set `CG_API_TOKEN`, or let the Hub generate one and persist it
  to `runs/hub.token`. `/api/health` stays public for process checks.
- CORS only limits browser cross-origin reads. Direct HTTP clients still need
  the token; do not treat the localhost CORS allow-list as authentication.
- The Android WebView loads `http://localhost:8000` through `adb reverse`; do
  not expose that port to the public internet. Enter the Hub token in the UI
  when the WebView asks for it.
- Evidence is stored under `runs/`; protect the host disk and back it up.
- The hash chain detects accidental or simple tampering; it is not a substitute
  for a trusted timestamping service or a hardware root of trust.

## Safety reports

If you find a model failure that could produce a false PASS, please include the
image, checkpoint, model version, and the exact verdict. We will add it to the
adversarial set and document it.
