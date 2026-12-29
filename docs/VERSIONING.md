# Versioning

MeDIAuto Studio uses a single version metadata file at the repository root:

```text
version.json
```

The backend reads this file through `backend/app/version.py`.

The in-app `/version` page reads every release section from `CHANGELOG.md`
through `/api/version-history`. Do not maintain a separate frontend release
list; updating the changelog automatically updates the page after restart.

## Current Version

```text
4.9.1
```

- Release channel: `production`
- Release date: `2026-12-29`

## Version Policy

The project follows Semantic Versioning:

- **MAJOR**: incompatible datastore, configuration, API, or deployment changes.
- **MINOR**: backward-compatible user or operator features.
- **PATCH**: backward-compatible fixes and internal improvements.

Version 4.0.0 changes the required stomach PD-L1 model architecture and stored class IDs. Verify the five-class checkpoint, back up labels and review the dry run of `backend/scripts/migrate_pdl1_st_labels_flat5.py` before applying any changes. The script does not convert inference results.

Version 3.0.0 requires annotation clients to load the current ETag and send it
as `If-Match` when saving. Missing revisions return HTTP 428 and stale revisions
return HTTP 409. This incompatible API contract requires a major version.
Deploy the backend and frontend together and reload open browser pages after
exporting any unsaved edits. Existing annotation data requires no migration.

Version 2.0.0 is a major release because PostgreSQL becomes the only supported
datastore and the previous database configuration and runtime dependencies are
removed.

## Update Checklist

1. Update `version.json`, the README version and the current version and tag examples in this guide.
2. Review commits since the previous release and add a matching section to `CHANGELOG.md`.
3. Run backend syntax checks.
4. Run the full backend test suite and verify `/api/version` and `/api/health`.
5. Merge the release branch into `main`.
6. Create an annotated Git tag after the merge:

```bash
git tag -a v4.9.1 -m "MeDIAuto Studio 4.9.1"
git push origin v4.9.1
```

Do not tag before the target commit is present on `main`. A version bump does
not migrate or copy production data; deployment backups and Alembic migration
checks remain separate release gates.

## Writing Release Notes

Use `<!-- reconstructed -->` directly below a release heading only when reconstructing an unrecorded milestone from commit history. The version page marks those dates separately.

Use the following section format so the API parser and version page can render
the release automatically:

```markdown
## [2.1.0] - YYYY-MM-DD

### Added

- User-visible feature.

### Changed

- Important workflow or deployment change.

### Fixed

- Corrected behavior.
```

Before writing the entry, review the full commit range rather than relying on
memory. For example, after tagging 3.0.0:

```bash
git log --format='%h %ad %s' --date=short v3.0.0..HEAD
```

Summarize internal commits into user- or operator-meaningful bullets. Keep
breaking configuration and datastore changes in a `Breaking Changes` section.

## Exposed Endpoints

```text
GET /api/version
GET /api/health
```

`/api/version` returns the full version metadata. `/api/health` includes the active version string.

## Reconstructed history

The last recorded build was 3.3.2 at `3aab9a1`. The following groups cover
all 68 subsequent commits through `b8ddcf6`. Each row includes both endpoints.
Dates use the final commit's author date. Intermediate numbers describe the
source history reconstructed on 2026-12-29. They do not certify a deployment,
a historical Git tag or a separately published binary.

New workflows and operator features start a minor series. Fixes, access
policy adjustments and internal improvements increment the patch. The
incompatible checkpoint and label schema start 4.0.0. Supporting tests,
documentation, offline tools and packaging changes travel with the related
work. Installer revisions and pinned Docker image tags keep their own build
identities, including packages based on 3.3.2.

| Version | Date | First commit | Last commit | Count | Scope |
| --- | --- | --- | --- | ---: | --- |
| 3.4.0 | 2026-09-21 | `6f1efbb` | `480bf12` | 16 | Local deployment |
| 3.4.1 | 2026-09-22 | `d21d0c2` | `d21d0c2` | 1 | Windows downloads |
| 3.5.0 | 2026-09-23 | `8e3d0e8` | `8e3d0e8` | 1 | Graphical installer |
| 3.5.1 | 2026-09-28 | `01b5fe2` | `01b5fe2` | 1 | Philips patch coordinates |
| 3.6.0 | 2026-10-01 | `053a1c4` | `cf1f100` | 3 | Product information |
| 3.6.1 | 2026-10-07 | `cb49b57` | `475a2f6` | 2 | Quanti sampling and slide access |
| 3.6.2 | 2026-10-12 | `f113504` | `5313e2b` | 4 | Installation recovery |
| 3.7.0 | 2026-10-12 | `7dc4aa3` | `7dc4aa3` | 1 | Quanti formulas |
| 3.7.1 | 2026-10-13 | `e2350cf` | `2e46412` | 3 | Saved AI edits |
| 4.0.0 | 2026-10-14 | `35afae9` | `35afae9` | 1 | Stomach PD-L1 model and label compatibility |
| 4.1.0 | 2026-10-15 | `a834456` | `42bf68a` | 2 | Annotation assistance and export |
| 4.1.1 | 2026-10-26 | `1ab4c5e` | `48d2f24` | 2 | Export permissions and source consistency |
| 4.1.2 | 2026-10-29 | `de73f43` | `95cd0a3` | 2 | Administrator access |
| 4.1.3 | 2026-11-18 | `27430a3` | `d3741bc` | 8 | Patch selection and result reuse |
| 4.1.4 | 2026-12-01 | `2e1c27d` | `2e1c27d` | 1 | Installer model validation |
| 4.2.0 | 2026-12-02 | `b2f9d10` | `b2f9d10` | 1 | Project defaults |
| 4.3.0 | 2026-12-04 | `13eeace` | `0f2e9b4` | 2 | Slide relocation |
| 4.3.1 | 2026-12-07 | `27e28b9` | `dacc56a` | 2 | Memory and tile processing |
| 4.3.2 | 2026-12-14 | `1b01507` | `4e726db` | 2 | Slide recovery |
| 4.4.0 | 2026-12-16 | `505357c` | `505357c` | 1 | Breast CPS variants |
| 4.5.0 | 2026-12-21 | `a332c90` | `a332c90` | 1 | CPS comparison and detection preferences |
| 4.5.1 | 2026-12-21 | `536d2ce` | `536d2ce` | 1 | Multi View canvas |
| 4.6.0 | 2026-12-28 | `af7748e` | `af7748e` | 1 | Stomach CPS variants |
| 4.6.1 | 2026-12-29 | `1546c10` | `1546c10` | 1 | NDPI preprocessing |
| 4.7.0 | 2026-12-29 | `85925de` | `52a6ba7` | 4 | AI product workspaces |
| 4.8.0 | 2026-12-29 | `7302017` | `84e746d` | 2 | Slide comparisons |
| 4.9.0 | 2026-12-29 | `ef928e0` | `ef928e0` | 1 | Precise maps and reviewer feedback |
| 4.9.1 | 2026-12-29 | `b8ddcf6` | `b8ddcf6` | 1 | PD-L1 catalog and annotation routing |
