# Account-wide mirror specification

Status: DESIGN / NOT YET IMPLEMENTED
Scope: the complete GitHub account `rtynbirf`, treated as one versioned object graph.
Primary implementation home: `rtynbirf/mirror-vault`.

## 1. Non-negotiable unit of backup

A backup run produces one account snapshot, not unrelated per-repository backups. Every repository archive is a child object of the same snapshot manifest. The root manifest binds all objects, their source identities, relationships, capture times, and SHA-256 digests.

A snapshot is COMPLETE only when every required inventory domain is either exported and verified or explicitly recorded as unsupported / inaccessible with a reason. Missing domains must never be silently treated as empty.

## 2. Capture domains

### Repository and Git data
- Account repository inventory, including archived/private repositories visible to the authorized token.
- Repository metadata: immutable repository ID, full name, visibility, description, topics, default branch, archived/fork status, timestamps, permissions where readable.
- All advertised refs (branches and tags), commit graph, annotated tags, notes and other refs supported by the capture implementation.
- Git LFS objects: fetch and verify actual LFS payloads, not just pointer files.
- Submodules: record URL, pinned commit and availability; do not silently bundle external repositories as if owned by this account.
- Wiki Git repositories where enabled.

### GitHub collaboration and project data
- Issues and pull requests, including bodies, state, labels, milestones, assignees, timestamps and cross-links.
- Issue comments, PR reviews, review comments and review-thread resolution state where API access permits.
- Releases, tags, release notes and every downloadable release asset.
- Discussions, categories, comments and answers where API access permits.
- Projects (v2) and classic projects where accessible: fields, items, status and relationships.
- Webhooks and repository/account configuration that is readable and safe to export.
- Actions workflow definitions, run metadata, logs and artifacts while available under GitHub retention/access limits.
- Pages/deployment metadata where readable.

### Account-level graph
- Account identity and public profile metadata.
- Organization/team membership and organization-owned resources only when explicitly in scope and authorized.
- A relationship index linking repositories, issues, PRs, releases, discussions, projects, workflows, artifacts, dependencies and cross-repository references.

## 3. Explicit exclusions and limits

Never export secret values, private keys, OAuth tokens, GitHub Actions secret values, cookie files, recovery codes or other credentials. Record only the existence/name/metadata of secrets when the API permits and where doing so is safe.

Some GitHub objects cannot be fully exported or restored through public APIs. For each such object, record:
- `status: unsupported | inaccessible | expired | omitted_by_policy`
- exact resource type and source identifier
- reason and API limitation
- whether a partial representation was captured

A snapshot with any required unresolved domain is PARTIAL, never COMPLETE.

## 4. Snapshot layout

Use immutable, versioned prefixes, for example:

```text
account/rtynbirf/snapshots/<snapshot_id>/
  account.json
  inventory/
    repositories.json
    collaboration.json
    projects.json
    automation.json
    limitations.json
  repositories/<repository_id>/
    metadata.json
    git.bundle
    lfs/
    wiki.bundle
    issues.ndjson
    pull-requests.ndjson
    releases/
    discussions.ndjson
    projects.ndjson
    actions/
  graph/
    entities.ndjson
    edges.ndjson
  checksums/
    sha256sums.txt
  MANIFEST.json
  COMPLETE.json   # created only after all required verification succeeds
```

Large payloads may be chunked. The manifest must list each chunk's size, digest, media type, source identifier and object key.

## 5. Root manifest contract

The root manifest must include:
- schema version and snapshot ID
- account login and immutable account ID
- capture start/end timestamps
- source API version and capture tool revision
- repository count and inventory pagination evidence
- per-domain counts and statuses
- object inventory with byte sizes and SHA-256 digests
- relationship graph digest
- limitations and omissions
- overall status: COMPLETE or PARTIAL

Sign the manifest if a signing key is configured; never store the signing private key in the snapshot or repository.

## 6. Multi-destination storage

The same immutable snapshot must be replicated to:
1. GitHub Releases (existing publication path, not considered independent protection against GitHub account loss);
2. Cloudflare R2;
3. Tigris Object Storage.

Each destination receives the same manifest and byte-identical objects. Destination-specific receipts record endpoint, bucket, object key, ETag (not treated as a SHA-256 substitute), upload time, remote size and independently downloaded SHA-256.

Do not assume Cloudflare R2 or Tigris credentials are available. Configure them only as GitHub Actions secrets using least-privilege bucket-scoped credentials. Never commit credentials or cookies.

## 7. Verification and restore

For every destination:
- enumerate remote objects and compare against the manifest;
- download every object to an isolated restore workspace;
- verify byte count and SHA-256;
- run `git bundle verify`, `git fsck --full` and LFS integrity checks;
- reconstruct a staging account inventory from exported metadata;
- compare entities and edges with the source inventory;
- produce a machine-readable restore report.

A successful upload is not a successful backup. A destination is RESTORE_VERIFIED only after independent download and validation. The account snapshot is COMPLETE only if all required domains are captured and each required destination is RESTORE_VERIFIED.

## 8. Consistency and conflict preservation

Capture an inventory watermark at start and end. If the account changes during capture, record the changed resource set and retry affected domains or mark the snapshot PARTIAL. Never silently discard divergent refs, deleted refs, conflict branches or historical evidence. Preserve prior immutable snapshots until a newer snapshot is independently restore-verified and retention policy explicitly permits expiry.

## 9. Implementation sequence

1. Build paginated account-wide inventory and immutable root manifest.
2. Extend capture for Git refs, LFS and Wiki.
3. Export collaboration, releases, discussions, projects and automation metadata.
4. Implement object-store adapters for R2 and Tigris.
5. Add remote enumeration and independent download verification.
6. Implement staging restore and graph comparison.
7. Add scheduled runs, alerts and retention only after restore verification works.

## 10. Acceptance criteria

- One root snapshot represents the account as a connected graph.
- Inventory pagination is complete and auditable.
- Every resource is captured, or has an explicit limitation record.
- No credentials or secret values are included.
- Every stored object matches its SHA-256 after independent download.
- Git history, refs, LFS and Wiki pass their integrity checks.
- Collaboration and project entities/relationships reconcile against the captured inventory.
- R2 and Tigris independently pass restore verification.
- Any missing or unverified component forces PARTIAL / FAIL; no green status by omission.

This document is a specification. It does not claim that the listed capture, replication or restore mechanisms are already implemented.

## 11. Required repository secrets (owner-only values)

The snapshot workflows fail closed while these repository secrets are absent
(§10: no green status by omission). Both snapshot workflows have been red since
their creation on 2026-12-14 because the provider secrets were never configured.
Configure once at **rtynbirf/mirror-vault → Settings → Secrets and variables →
Actions → New repository secret**; the values are known only to the account owner.

| Workflow | Secret | Format / source |
|---|---|---|
| Account Snapshot — Cloudflare R2 (morning) | `R2_ENDPOINT` | `https://<ACCOUNT_ID>.r2.cloudflarestorage.com` — Cloudflare dashboard → R2 shows the ACCOUNT_ID |
| | `R2_BUCKET` | existing R2 bucket name |
| | `R2_ACCESS_KEY_ID` | R2 → Manage API Tokens → S3 API token (Object Read & Write, scoped to this bucket only) |
| | `R2_SECRET_ACCESS_KEY` | the token's secret part |
| Account Snapshot — Tigris (evening) | `TIGRIS_ENDPOINT` | `https://t3-storage.dev` — Tigris S3-compatible endpoint |
| | `TIGRIS_BUCKET` | existing Tigris bucket name |
| | `TIGRIS_ACCESS_KEY_ID` | Tigris Console access key (scoped to this bucket only) |
| | `TIGRIS_SECRET_ACCESS_KEY` | the key's secret part |

Notes:
- `ACCOUNT_MIRROR_TOKEN` (GitHub PAT used by the capture steps) is already configured and working; only the eight provider secrets above are missing.
- Both workflows pass `OBJECT_REGION: auto` (R2 semantics). If Tigris rejects the `auto` region, adjust the Tigris workflow region in a separate change after the endpoint answers.
- Preflight steps (added 2027-01-01) name the missing secrets explicitly before any capture work begins and never print secret values.
- After configuring the secrets, re-run both snapshot workflows (`workflow_dispatch`) and require the `Upload ... and verify by independent download` step to reach `READBACK_VERIFIED` before calling the external mirrors healthy.
