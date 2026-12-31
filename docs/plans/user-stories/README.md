# User stories

User stories are the north star of every feature's design: what each actor can do, and where each story stands. Each feature has one stories file here, named after its plan in `docs/plans/`, and the plan links to it rather than copying it. The rules are in `AGENTS.md`, section 6.1.

The first stories file, Organizations, was written on 2026-11-15, after that feature was built. It is also the template for every future stories file.

## Missing tests show in red

In every stories file's "Tests passing" column, a story with no tests of a kind shows `0/0` for that kind in red: `0/0 (BU)` for a story with no unit test, `0/0 (BI)` for one with no integration test. Red is used for those `0/0` counts only. Set by the human maintainer on 2026-11-18.

Keep doing this even when every story has all its tests and no red shows, as in Organizations since 2026-11-18. The rule is for the next story that's missing a test, so the gap is spotted at a glance. The red is written as an HTML span, which shows in VS Code's Markdown preview (GitHub drops the colour):

```html
<span style="color:#c00000"><b>0/0 (BI)</b></span>
```

## Feature codes

Every story ID starts with its feature's code, so IDs stay unique across features (`ORG.D2.US.J3.A2`). Pick a new feature's code from letters not listed here, and add it when its stories file is created. A code never changes.

- `ORG`: Organizations (multi-tenancy). Stories: [`9-organizations-user-stories.md`](9-organizations-user-stories.md). Plan: [`9-organizations.md`](../9-organizations.md).
- `SEC`: Security. Stories: [`17-security-user-stories.md`](17-security-user-stories.md). Plan: [`17-security.md`](../17-security.md). The first stories file with threat-model rows, a Threat column and deferred rows (`AGENTS.md` 6.1).
- `USR`: Accounts (signing up, logging in, the profile, the password, API keys). Stories: [`account-user-stories.md`](account-user-stories.md). No plan of its own: written on 2026-12-09, after the features were built by the original author and plans 1, 7, 8 and 10, so it's named after its subject, not a plan.
- `ADM`: Administration (managing other people's accounts, over HTTP and the CLI). Stories: [`admin-user-stories.md`](admin-user-stories.md). No plan of its own: written on 2026-12-09, after the features were built by the original author and plans 6 and 10.
- `SCH`: Search (users and organizations, as you type). Stories: [`11-search-user-stories.md`](11-search-user-stories.md). Plan: [`11-search.md`](../11-search.md). Written on 2026-12-21, before the feature was built.
- `FIL`: File storage (the `images` field of users and organizations, private documents; on disk, AWS S3 or Cloudflare R2). Stories: [`12-file-storage-user-stories.md`](12-file-storage-user-stories.md). Plan: [`12-file-storage.md`](../12-file-storage.md). Written on 2026-12-23, before the feature was built, with threat-model rows in D5.
- `PUB`: Public profiles (an organization's or a person's profile, opened without an account when its owner makes it public). Stories: [`18-public-profiles-user-stories.md`](18-public-profiles-user-stories.md). Plan: [`18-public-profiles.md`](../18-public-profiles.md). Written on 2026-12-31, before the feature was built, with threat-model rows in D3.
