# Native renewal request coordinator — workstream2

Development source only,2026-11-30. `renewal_request.request_native_renewal`
now connects saved preparation, owned native delivery admission, committed root
PATCH custody, one transient invocation, retained response and existing candidate
review. It is deliberately internal: no whitelist, RPC, form action, scheduler,
invoice hook or command adopts it. Complete installed fleet/legacy fencing is
still required before exposing a sender. No authority API was called.

This is the root exchange before the separately implemented pending-Compliance
checks and Final POST in [NATIVE_RENEWAL_OPERATIONS.md](NATIVE_RENEWAL_OPERATIONS.md).
It does not activate the returned certificate. Local activation remains an
explicit, separately guarded transition, described in
[NATIVE_RENEWAL_ACTIVATION.md](NATIVE_RENEWAL_ACTIVATION.md).

## Transaction and authentication contract

1. Resolve only the saved renewal ID. Require current System Manager/native mode,
   saved owner READ+WRITE, Company/renewal/chain/unit READ, exact current owner,
   material/configuration/route and authenticated pause/head before pending keys.
2. Obtain the saved owner's six ASCII-digit OTP and **old Production**
   authorization. Read the new CSR from encrypted pending custody. Caller-supplied
   URLs, credentials, approval booleans and readiness reports are not accepted.
3. Under the same owned transaction, verify the active epoch proof and collect
   the full locked native custody census. The shared `renewal_delivery` reader
   replaces the former activation-only helper without changing its decisions or
   V2 evidence format. Known legacy counter aliases/references, conflicting
   declared owners, nontransactional tables, unknown attempts, orphan/unattributed
   queue work, ledger gaps and unresolved originals hold before reservation.
   Exact accepted correction families may close verified rejected versions;
   those parents remain unaccepted and unchanged.
4. Reserve one exact encrypted PATCH body and durable fence, then commit. A lost
   acknowledgment is uncertain. It never permits another request or another CSR.
5. In a fresh owned transaction, repeat saved authorization, pause/head, actual
   retained request and native delivery admission. Compare the delivery digest,
   site, actor, route, OTP, old authentication and request/fence/preparation/pause
   bindings with the transient result. Exit and release all locks before HTTP.
6. The actual root transport rejects a live owned transaction and verifies that
   the Basic authentication certificate DER fingerprint is the retained old
   certificate fingerprint. Use one PATCH, old Production Basic auth and OTP.
   No automatic POST fallback, retry or replacement request exists.
7. Retain and commit the exact response before parsing or projecting a candidate.
   Late source permission/head changes do not discard the received bytes. Saved
   candidate review independently rechecks current permissions and frozen head.
   Invalid/technical responses stay available for review; they do not authorize
   a second request. Replay of a retained response needs no current OTP.

The delivery digest is transient evidence of the current owned census, not a
stored whole-fleet permission. No new column, DocType, request/receipt header,
encryption domain or activation-proof format is introduced. The root invocation
gains an internal certificate-fingerprint field; it is nonserializable and is
never queued. OTP/authentication stay out of stored request metadata and results.

## Evidence and limits

The [ZATCA Developer Portal manual](https://www.zatca.gov.sa/en/E-Invoicing/SystemsDevelopers/ComplianceEnablementToolbox/Documents/Developer%20Portal%20User%20Manual.pdf)
documents renewal PATCH/OTP. The [developer-community clarification,2024-11-04](https://zatca1.discourse.group/t/how-to-renew-expired-pcsid/524/11)
specifies old Production authentication plus a new CSR and, when returned, new
Compliance credentials for the subsequent checks/Final. Public documentation
reading is not an authority API call or a claim of remote acceptance.

Preparation/current renewal access already permits expired old Production
material. This coordinator does not add an expiry bypass to fiscal signing: it
may present that material for renewal authentication only. It does not prove that
an expired/revoked credential will be remotely accepted. Unsent or unknown old
signed originals still hold before renewal; they are not re-signed, relabeled or
treated as unreceived. Full historical/expired-delivery recovery remains open.

The mandatory native census does **not** prove stopped legacy/external workers,
complete physical issuer inventory, reviewed legacy continuity or whole-runtime
adoption. Keeping the service internal preserves those gates; do not add a
public sender merely because the tests below pass. Installed ERPNext15/16,
authentic SDK/CA, GL/File/PDF and separately authorized dummy-company/pilot
acceptance remain unexecuted external gates. Workstream2 is still active.

## Offline qualification

The new private suite exercises real owned SQL/custody, the actual root transport
guard with `_exchange` intercepted, Company/device200 and428, accepted linked
corrections, empty and nonempty ledgers, open/unknown/technical old deliveries,
current evidence and source drift, competing operations, late response retention,
invalid/cleared OTP, negative responses and lost commit acknowledgment at each
write. A separate physical SQL connection sees committed request state and can
lock the request/head NOWAIT during intercepted HTTP. The coordinated200 path
continues through actual local activation and first new-epoch generation at
ICV1, while the previous ledger stays intact.

Release qualification:466 local cases across17 suites in3.23s and884 private
cases across30 suites in142.15s. New2 local/33 private cases are included. Logs:
`/tmp/zatca-axis2-root-request-local-release.log` and
`/tmp/zatca-axis2-root-request-private-release.log`. Earlier53 local/84 private
focused selections overlap these results. The manifest contains267 local/105
private suites, not run in full; fixed81 was not rerun. UI source/catalog are
unchanged and the previous124 VM cases were not rerun. See STATUS.md for context.

The private framework/CA/metadata XML
and responses are synthetic, on fixture-owned `/tmp` MariaDB with TCP disabled.
The compulsory offline plugin denies external network and site initialization.
This is not an installed or real dummy-company rehearsal. Financial algorithms,
golden references and original24091 identical/117 review/32 blocked are unchanged.

Two initial failures were fixture assertions: a replacement permission function
omitted the explicit inspected Frappe quiet keyword, and a raw-response comparison
regenerated a nondeterministic signed certificate. The tests now use the supported
permission signature and compare the exact captured response. No runtime ACL,
response-binding or delivery guard was relaxed.

The later [historical native material protection](HISTORICAL_NATIVE_MATERIAL.md)
closes an inactive/superseded renewed-key lookup gap and qualifies existing holds
across six entrypoints, prepared dispatch and accepted reads. This is additional
negative admission evidence, not the still-required external fleet handoff.
