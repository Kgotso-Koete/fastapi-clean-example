# 12. File storage: images on users and organizations, and private documents

> **Status: researched and planned on 2026-12-23; not built.** Rewritten by the AI agent on autopilot, at the human maintainer's request, after three decisions the human maintainer took the same day (Decisions 1 to 3); two more, Decisions 25 and 26, came after the first rewrite, with the human maintainer's exception to `AGENTS.md` Clause 10.1 for the original author's `User` (recorded in Clause 10.2's note). Decisions 4 to 9 were confirmed by the human maintainer in this plan's first draft and are carried over, except Decision 8, which the human maintainer replaced the same day: every file is kept byte for byte, with no thumbnail and no re-saving, so nothing an uploader sent is lost. Decisions 10 to 24 follow from the research and were taken on autopilot, each with its reason and source, and any of them can be reopened. The research is in "How this plan was researched". The stories and this plan are committed on their own, before the first RED (`AGENTS.md` Clause 13.3); later commits update this plan with what the code teaches.
>
> **Order of work** (Clause 6.13): a skateboard first, a user's own private documents on the server's disk, from upload to download (Steps 1 to 6), because it tests the ideas most likely to be wrong while they're cheap to fix: the storage port, checking a file's type by its content, the larger body limit for uploads, and downloads checked on every request. Then the `images` field of users and organizations (Steps 7 and 8), organization documents (Step 9), deleting files with their owner (Step 10), AWS S3 and Cloudflare R2 (Steps 11 and 12), and the documentation (Step 13).

## Context

Nearly every application built on this template needs files: a profile picture, an organization's logo and photos, and private documents such as a signed contract or an ID copy that only the right people may open. Today the template stores none.

This plan adds **file storage on the smallest viable infrastructure** (`AGENTS.md` Clause 6.7): files live in a folder on the server by default, needing nothing but the app, and a deployment moves them to **AWS S3 or Cloudflare R2** with one setting. Both sit behind one port, the way search runs on Postgres or Elasticsearch.

## User stories

The stories and where each one stands are in `docs/plans/user-stories/12-file-storage-user-stories.md` (feature code `FIL`). That file is the source; this plan never copies it. In short:

- **D1** (FIL.D1.US.J1.A1 to A3): a user uploads, sees and deletes their profile picture: the `images` field of their account, at most one image, returned in their own profile.
- **D2** (FIL.D2.OM.J1.A1 to A4): an organization's `images` field, up to 10 images, the first being the logo; an Owner or Admin adds, reorders and deletes them, and every member sees them wherever the organization is returned.
- **D3** (FIL.D3.US.J2.A1 to A4): a user's private documents: upload, list, download, delete.
- **D4** (FIL.D4.OM.J2.A1 to A3): an organization's documents: an Owner or Admin uploads and deletes, every member lists and downloads.
- **D5** (FIL.D5.AT.J1.A1 to A3, FIL.D5.AT.J2.A1, A2): the threat model and the abuse cases: disguised files, file names that steer where a file goes, huge files and decompression bombs, reaching someone else's documents, cross-site requests.
- **D6** (FIL.D6.SY.J1.A1, A2): files are deleted from storage with the account or organization that owns them (plan 17's SEC.D5.US.J1.A3).
- **D7** (FIL.D7.OP.J1.A1, A2): one setting chooses disk, AWS S3 or Cloudflare R2, and the operator can see what is stored.

---

## Decisions

Decisions 1 to 3, 25 and 26 were taken by the human maintainer on 2026-12-23, one at a time (`AGENTS.md` Clause 6.6), as was the new Decision 8. Decisions 4 to 9 are the first draft's, confirmed by the human maintainer then. Decisions 10 to 24 were taken by the AI agent on autopilot; each says what it rests on.

1. **File storage is built now, without Row-Level Security** (the human maintainer). RLS (`docs/plans/14-row-level-security.md`) stays parked: it needs the app to connect to Postgres as a separate, less powerful role, which "is so expensive for a solo dev"; it will be revisited in a few months. Each organization file query is guarded as search's are: `CurrentOrganizationService.require_role` first (404 for an outsider, 403 for too low a role), a filter by organization in the query, and an integration test that a member of one organization can't reach another's files (FIL.D5.AT.J2.A1). The new tables carry `organization_id` on every row, so RLS policies can cover them later with one line each. The roadmap's RLS item, which said RLS "still comes before file storage", is corrected in one sentence (Step 13), as plan 11's Decision 22 did for search. Rejected: finishing RLS first (scored 8/10 for protection, but a long delay to a slice nearly every application needs).
2. **Only the upload routes accept a body larger than 1 MiB** (the human maintainer). Plan 17's `BodySizeLimitMiddleware` (`src/app/base/inbound/http/body_size_limit_middleware.py`) keeps `RATE_LIMIT_MAX_BODY_BYTES` (1 MiB) for every route, login included; the upload routes get a larger limit, the largest file allowed plus room for the form around it, and each upload route still checks its exact limit (413). Rejected: raising the one global limit to about 11MB (every route, login included, would accept 11MB of junk: 4/10), and uploading straight to S3 or R2 with presigned links (three steps per upload, files fetched back to be checked, no help on the disk default, and R2 doesn't support presigned POST, the form that can carry a size limit, https://developers.cloudflare.com/r2/api/s3/presigned-urls/#supported-operations: 5/10).
3. **The storage plumbing is domain-free and its records live with their owner** (the human maintainer). As for email (`src/app/shared/main/ioc/providers.py`: "base owns the EmailSender port, shared supplies the adapter"):
   - the `FileStorage` and `FileInspector` ports live in base's core, beside `EmailSender`, so base and every module can use them (shared imports from base, never the other way);
   - their adapters (disk, S3, Pillow) live in `src/app/shared/outbound/adapters/`, and shared's provider binds them;
   - a user's picture and documents live in `src/app/base/`, beside the users; an organization's images and documents live in `src/app/modules/organizations/`, so removing that module removes them too.
   This is the layout the roadmap planned for the modular monolith: "A capability's port lives here; *whose* data it is, and who may see it, stays in the owning module" (`docs/plans/0-production-readiness-roadmap.md`, "Modular monolith"). Rejected: one new `files` module holding everything (two owners' data in one module, depending on Organizations' roles: 6/10).
4. **The logo is the first image in an organization's `images` list;** there is no "primary" flag. Reordering is how the logo changes.
5. **Image counts:** at most 1 for a user, a named constant, still a list so it can grow without a redesign; at most `STORAGE_ORGANIZATION_IMAGES_MAX` for an organization (10 by default).
6. **Sizes:** 5 MiB per image (`STORAGE_IMAGE_MAX_BYTES`), 10 MiB per document (`STORAGE_DOCUMENT_MAX_BYTES`), 10 documents per owner (`STORAGE_DOCUMENTS_MAX`), each a setting with a loader test.
7. **Organization documents:** only an Owner or Admin uploads or deletes them, for now; every member lists and downloads them.
8. **One file per image: the original, byte for byte** (the human maintainer, 2026-12-23, replacing the first draft's 256-pixel thumbnail). An image is stored and served exactly as it was uploaded: no resizing, no recompression, no thumbnail, its metadata kept. The reason: nothing an uploader sent is lost, so a later use such as machine learning gets the full-resolution original; and one file per image is the least to build, store and delete for a solo developer. Rejected: the original plus a thumbnail (a second file and the resize code, for faster lists: 7/10), and a private original plus a cleaned public copy and a thumbnail (no location leak, but three files per image: 6/10). A frontend shows the original scaled down; a thumbnail can be added later without a redesign. The cost is accepted in Decision 13.
9. **The domain knows nothing about storage:** entities and the port deal in a storage key, a file type and a size, never buckets, regions or "presigned". Every read model gets its links from the port, because a signed link expires and a disk route depends on the deployment. The port must stay usable by a backend with no S3 API, such as Google Cloud Storage.
10. **One S3 adapter serves AWS S3 and Cloudflare R2, told apart only by settings.** R2 "implements an S3 Compatible API", and django-storages configures it with the S3 backend plus an endpoint and keys alone (https://django-storages.readthedocs.io/en/latest/backends/s3_compatible/cloudflare-r2.html). R2's endpoint is `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`, and its region is `auto` (https://developers.cloudflare.com/r2/api/s3/api/#bucket-region). apptension/saas-boilerplate, this plan's model, has eight near-identical storage classes, one public and one private per provider (S3, R2, Backblaze B2, MinIO), each repeating the same `_save` workaround (https://github.com/apptension/saas-boilerplate/blob/master/packages/backend/common/storages.py); here the differences are settings, so there is one class. Its R2 settings are kept: no per-file permissions (`default_acl=None`), Signature Version 4 (R2's presigned links need "an implementation of the AWS Signature Version 4 signing algorithm", https://developers.cloudflare.com/r2/api/s3/presigned-urls/), and R2's own public domain.
11. **Two places: a public one for images, a private one for documents.** On S3 or R2, two buckets; on disk, two folders, `public/` and `private/`.
    - Neither service makes single files public: R2 doesn't implement ACLs (the PutObject row: "❌ x-amz-acl", https://developers.cloudflare.com/r2/api/s3/api/#implemented-object-level-operations), and new AWS buckets are created "with the Bucket owner enforced setting applied and ACLs are disabled" (https://docs.aws.amazon.com/AmazonS3/latest/userguide/about-object-ownership.html#requiring-bucket-owner-enforced). So "public" belongs to a whole bucket: an AWS bucket policy (https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-control-block-public-access.html#public-bucket-policies), or an R2 custom domain.
    - R2 exposes a bucket publicly per bucket, through a custom domain or its development `r2.dev` address, which "is rate-limited and should only be used for development purposes" (https://developers.cloudflare.com/r2/buckets/public-buckets/#public-development-url). One bucket made public would expose the private documents under it too, so documents get a bucket of their own. **Not stated by the docs, so a check at Step 12:** that R2 offers no way to make only part of a bucket public.
    - Zulip keeps the same two buckets, "because the 'user avatars' bucket is generally configured as world-readable, whereas the 'uploaded files' one is not" (`docs/production/upload-backends.md` in https://github.com/zulip/zulip). apptension uses one bucket split by a `public/` prefix, which works on AWS but not on R2.
12. **Where a file is stored never comes from its name.**
    - Each file gets a key of its owner's folder and a random value: `users/<user_id>/documents/<random>.pdf`, `organizations/<organization_id>/images/<random>.png`. The random value is `secrets.token_urlsafe(18)`, as in Zulip's `generate_message_upload_path` (`zerver/lib/upload/s3.py`). OWASP: "creating a random string as a filename, such as generating a UUID/GUID, is essential" (https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html#filename-safety). One folder per owner also lets Decision 18 delete an owner's files in one call.
    - The name a person sent is cleaned and kept only to show and to name a download, by rules taken from Zulip's `sanitize_name` (`zerver/lib/upload/__init__.py`, Apache 2.0) and OWASP's filename advice: Unicode normalised (NFKC); only letters, digits, spaces, dots, hyphens and underscores kept; runs of spaces and hyphens become one hyphen; no leading dots or hyphens ("reject leading periods … and sequential periods", "Reject a leading hyphen", same OWASP section); at most 100 characters, extension kept; an empty result becomes `file`.
    - The extension is replaced by the detected type's (`invoice.html` that is really a PDF becomes `invoice.pdf`), an idea from Mastodon's `set_file_extension` (`app/models/concerns/attachmentable.rb`; AGPL, so the idea only).
    - The disk adapter refuses any key that would land outside its folder, as Zulip's `assert_is_local_storage_path` does.
13. **Images are checked by content, and never changed.**
    - Pillow decides the type from the bytes: "The library automatically determines the format based on the contents of the file" (https://pillow.readthedocs.io/en/stable/handbook/tutorial.html#reading-and-writing-images). Only JPEG, PNG and WebP are accepted. GIF, SVG and everything else are refused; SVG is never served inline, after Zulip's warning in `zerver/lib/mime_types.py`: "To avoid cross-site scripting attacks, DO NOT add types such as … image/svg+xml, text/html".
    - An image whose width times height is over 33,177,600 pixels (an 8K picture, Mastodon's `MAX_MATRIX_LIMIT` in `attachmentable.rb`, the idea only) is refused from its header, before its pixels are decoded. That is far under Pillow's own guard, which warns over `MAX_IMAGE_PIXELS` (89,478,485 by default) and raises `DecompressionBombError` "if the number of pixels is greater than twice MAX_IMAGE_PIXELS" (https://pillow.readthedocs.io/en/stable/reference/Image.html#PIL.Image.open).
    - Pillow opens the image and checks it can be read, then the bytes it was given are stored unchanged (Decision 8); its width and height are recorded.
    - **Accepted (FIL.D5.T7):** a public picture keeps its metadata, so a phone photo can reveal where it was taken. OWASP recommends rewriting images "explicitly removing unnecessary metadata" (https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html#file-content-validation); the human maintainer chose keeping the original over it (Decision 8). What softens it: a picture is uploaded on purpose by its owner, or by an organization's Owner or Admin; the wiki page says the metadata is kept; and a fork that needs removal adds it inside the upload use cases. OWASP also notes rewriting "does not guarantee that all malicious content is removed", so the defences that matter here are the allow list, the pixel cap and serving with `nosniff` (Decision 15).
    - Pillow is licensed under "the open source MIT-CMU License" (https://github.com/python-pillow/Pillow/blob/main/LICENSE).
14. **Documents are stored byte for byte, and always sent as a download.**
    - A document's type is detected by content: a PDF must begin with `%PDF-`, and a JPEG, PNG or WebP must open in Pillow. OWASP warns that a signature check "should not be used on its own" (https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html#file-signature-validation), so the type check is only the first guard.
    - Every download is sent with `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`, so nothing in a document runs in the app's own origin.
    - **Accepted (FIL.D5.T8):** no virus scanning and no rebuilding of PDFs ("Content Disarm & Reconstruct", which OWASP recommends where it applies). Each needs a service or library to run and keep current, against Clause 6.7. A fork that needs it adds it behind the upload use cases.
15. **Public images open without logging in, and keep their link.**
    - On S3 or R2, an image's link is `STORAGE_S3_PUBLIC_BASE_URL` plus its key (an R2 custom domain, CloudFront, or the bucket's own address).
    - On disk, the app serves `public/` itself, at `GET /files/public/{key}`. This is OWASP's "handler that gets mapped to filenames inside the application" (https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html#introduction). It answers with the stored type, `nosniff`, and `Cache-Control: public, max-age=31536000, immutable`, since a key is never reused (Zulip sends the same header on public files).
    - Anyone given an image's link can open it, as with avatars everywhere (FIL.D5.T10); the random key means nobody can guess it.
16. **Every document download is checked when it's asked for; on S3 or R2 it then redirects to a link valid for 60 seconds.**
    - The download route checks the caller as the list does, then on disk streams the file, or on S3 or R2 answers 307 with a presigned link that expires after `STORAGE_SIGNED_URL_TTL_S` (60 by default). Zulip redirects with `SIGNED_UPLOAD_URL_DURATION = 60` (`zerver/lib/upload/s3.py`). Presigned links on both services may last up to 7 days (https://developers.cloudflare.com/r2/api/s3/presigned-urls/#generate-a-presigned-url; https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html#PresignedUrl-Expiration); 60 seconds keeps a leaked one nearly useless (FIL.D5.T6).
    - R2's presigned links "cannot be used with custom domains" (https://developers.cloudflare.com/r2/api/s3/presigned-urls/#custom-domains), so they use the S3 API address. That's fine here: documents never use the public domain.
    - The download's `Content-Type` and `Content-Disposition` are stored on the object at upload. R2 keeps both as "System Metadata" on PutObject (https://developers.cloudflare.com/r2/api/s3/api/#implemented-object-level-operations); whether R2 honours `response-content-disposition` on a GET isn't stated, so the plan doesn't rely on it.
17. **A file is written before its row, and deleted after it.**
    - Upload: check, write the file(s), add the row, commit; if the commit fails, the file(s) are deleted and the failure logged.
    - Delete: remove the row, commit, then delete the file(s).
    - A crash between the two leaves a file no row points at: harmless, since nothing links to it, and visible in the storage folder (FIL.D7.OP.J1.A2).
    - **Out of scope:** a command that finds and removes such files. Zulip has one, `delete_old_unclaimed_attachments` (dry run by default, skipping files newer than 5 minutes), a model for a later plan.
18. **Files leave with their owner through the outbox,** by deleting the owner's folder (Decision 12) in both places.
    - Base subscribes a `"background"` handler to `AccountDeletedEvent` in `BASE_WEB_SUBSCRIPTIONS`, beside its search handler (plan 11, Decision 19).
    - Organizations subscribes one to `OrganizationDeletedEvent`, which is raised both by `DeleteOrganization` and by the account-deletion participant (plan 11, Step 11b).
    - Both run in the worker with Celery on, and inline with it off (plan 11, Decision 21), so a crash can't lose a deletion.
    - Plan 17's `AccountDeletionParticipant` isn't used: it calls a unit only when the user is the last owner of something (`delete_my_account.py`, `if items:`), and a user's picture is not that kind of thing.
    - The rows go with their owner by `ON DELETE CASCADE`. An organization document's `uploaded_by_user_id` is `ON DELETE SET NULL`, like `organizations.created_by_user_id`.
19. **The S3 adapter uses boto3, calling it from a worker thread.**
    - boto3 is AWS's own library, Apache 2.0, and "clients are generally thread-safe" (https://docs.aws.amazon.com/boto3/latest/guide/clients.html#multithreading-or-multiprocessing-with-clients), so one client serves the process. Each call runs off the event loop through `anyio.to_thread.run_sync`.
    - Rejected: aiobotocore, async but pinned to a four-patch window of botocore (`"botocore >= 1.43.115, < 1.43.119"` on its main branch, https://github.com/aio-libs/aiobotocore), which would tie every botocore upgrade to it; and aioboto3, which pins an older aiobotocore exactly (`"aiobotocore[boto3]==2.25.1"`, https://github.com/terricain/aioboto3).
    - Uploads are at most 10 MiB and few, so the thread hop costs little.
    - The adapter is tested against moto's stand-in S3 (`mock_aws`), as Zulip's `zerver/tests/test_upload_s3.py` does. moto runs inside the test, so the S3 tests run in `make check` with no new container and no new test switch.
    - **To confirm at Step 11:** whether R2 needs boto3's request checksums turned off. Zulip's docs say "Non-AWS block storage providers may need `S3_SKIP_CHECKSUM = True`" for `XAmzContentSHA256Mismatch` errors (`docs/production/upload-backends.md`). Mastodon turns checksums off on download by default for the same reason (`config/initializers/paperclip.rb`; the idea only).
20. **Whether to bundle a development S3 server is decided at Step 12, after research.** Its dashboard would be D7's window on S3 (Clause 6.14), and it would let human check 10 run without a cloud account. apptension uses LocalStack for local development.
    - **Not verified, so researched first:** whether MinIO's community edition still publishes a Docker image and its console; the plan's first draft assumed it.
    - The human maintainer decides between bundling one under its own Compose profile and documenting the S3 path on a real AWS or R2 bucket.
21. **No CSV export of files.** Plan 17's export is per module (SEC.D5.US.J1.A1); base exports nothing until Identity becomes a module (plan 17, Decision 77). A user can already list and download every document of theirs, which is the file itself, not a description of it.
22. **This feature's stories have a threat model** (D5), unlike search's. `AGENTS.md` Clause 6.4 asks for one "where the work protects people or things from harm": private documents and other people's pictures are both, and OWASP gives file uploads a cheat sheet of their own.
23. **No admin moderation routes.** A platform admin can't yet remove another user's picture or document. OWASP suggests providing "a way to report illegal content" (https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html#file-content-validation); that belongs with the deferred admin record (plan 17, SEC.D6.OP.J1.A1). Until then, deactivating or deleting the account is the remedy.
24. **The feature code is `FIL`.** It is in the stories file and its README entry, and it never changes.
25. **One shared `StoredFile` in the code, one table per owner** (the human maintainer, 2026-12-23).
    - What every stored file has in common is one value object, `StoredFile`, in base's core: `storage_key`, `filename`, `content_type`, `size_bytes`, `sha256`, `width` and `height` (the last two empty for a PDF). An image is a `StoredFile` whose type is JPEG, PNG or WebP.
    - One mapping helper in base gives those columns to any table and maps them to `StoredFile`, the way the original author's composites map `Description` (`src/app/base/outbound/persistence_sqla/mappings/composite/`). With the `FileStorage` port and the `FileInspector`, it is the one reusable file concept.
    - Each owner keeps its own table: `StoredFile`'s columns, a real foreign key to the owner, and only what is special to it (`position` in an `images` list, `uploaded_by_user_id` on an organization document). A user's images are stored as the rows of `user_images`; an organization's, as the rows of `organization_images`.
    - A later module reuses all of it. A billing module adds one `bill_attachments` table and entity, with the same port, checks and helper, and its own rule for who may download.
    - In the code, those rows are the owner's `images` field (Decision 26).
    - Rejected: one shared `stored_files` table with a link table per owner (a join on every list, two-step deletes, and file rows a removed module leaves behind: 6/10), and one `files` table with "owner type" and "owner id" columns (3/10). The second is mainstream: Rails Active Storage keeps every file in `active_storage_blobs` and links it through "A polymorphic join table that connects your models to blobs" (https://guides.rubyonrails.org/active_storage_overview.html#setup), and Rails warns that its type column "must remain synchronized with the class name". It is rejected here because no foreign key can check a polymorphic owner, so nothing is deleted with its owner automatically, and base's table would have to know every module. None of the four projects read for this plan (Zulip, Mastodon, Saleor, apptension) uses it either. A Postgres array of links on `users` and `organizations` was not offered: it would change the original author's table and couldn't hold each file's type, size and fingerprint.
26. **`images` is a field of `User` and of `Organization`** (the human maintainer, 2026-12-23, with an exception to `AGENTS.md` Clause 10.1 for `User`).
    - **In the code:** `User.images` and `Organization.images` are ordered lists. Each item is a small child entity, `UserImage` or `OrganizationImage`: an id, so it can be deleted or moved, and one `StoredFile`; its place in the list is its `position`. The owner's own methods add, remove and reorder its images and enforce the limits: at most 1 for a user, at most `STORAGE_ORGANIZATION_IMAGES_MAX` for an organization, first is the logo. Microsoft's DDD guide gives the root that job: an aggregate root "can have multiple child entities and value objects", and changes are made "only via the aggregate root" (https://learn.microsoft.com/en-us/dotnet/architecture/microservices/microservice-ddd-cqrs-patterns/microservice-domain-model). A change loads the owner under a lock (`SELECT … FOR UPDATE`), so two uploads at once can't both take the last place.
    - **Where images are retrieved:** with their owner, never on their own. A user's `images` is in their own profile's answer (`GetOwnProfile`, on the cookie app and, by plan 17's rule that the two APIs answer with the same JSON, on `/public` too). An organization's `images` is in every answer that returns the organization: `GET /api/v1/organizations/` (ORG.D1.OM.J1.A1), its search (SCH.D3.OM.J1.A1), the create and update answers, and `/public/v1/organizations/` (ORG.D4.IN.J1.A1). Uploading, reordering and deleting have their own routes, the only way to change the field.
    - **In the database:** nothing changes from Decision 25. The list is stored as the rows of `user_images` and `organization_images`, and the owner's repository loads them with the owner.
    - **Nesting stops at three levels:** owner, then its list of images, then flat values. `StoredFile` holds only plain values. Anything that grows without a fixed limit, is private, or has a life of its own becomes its own aggregate, pointed at by id: that is why documents are not a field (Microsoft's guide: other aggregates by "only having the foreign key"; Fowler: "you request to load or save whole aggregates", https://martinfowler.com/bliki/DDD_Aggregate.html, so every document would load with every organization).
    - **The exception (Clause 10.2's note):** `User` is the original author's entity. The human maintainer allows adding `images` to it, its mapping, its repository's loading, and the own-profile answer; nothing else of the original author's changes. Every logged-in request loads the user, so it now also loads at most one image row: one small extra query, accepted.
    - **What the research showed:** every framework read presents files as an attribute of their owner in code: Rails' `has_one_attached :avatar` and `has_many_attached`, Django's `ImageField` column, Wagtail's foreign key to an image, Spatie's media collections with `singleFile()` "like a user's avatar" (https://spatie.be/docs/laravel-medialibrary/v11/working-with-media-collections/defining-media-collections). All four projects read keep a single avatar as a field of the user (Mastodon's `avatar_*` columns, Saleor's `User.avatar`, Zulip's `avatar_source` and `avatar_version`, apptension's one-to-one `UserProfile.avatar`). For lists of files they use a separate table fetched when needed, with the limit checked in a service (Mastodon's `MEDIA_ATTACHMENTS_LIMIT = 4` in `PostStatusService`); here the owner checks it instead. Vaughn Vernon's "Effective Aggregate Design" couldn't be read (its PDFs came back unreadable), so it isn't cited.
    - **Costs, accepted:** existing answers gain a field (the own profile, the organization list and search, create and update, the public API's two), so their tests and the OpenAPI snapshots change on purpose.
    - Rejected: images as a separate list at their own route, `User` and `Organization` unchanged (no exception and no changed answers, but a second request to show an organization, and the count rule outside its owner: 7/10).

---

## Design

### Who may do what

- **A user's picture and documents:** only that user uploads, sees, downloads and deletes them. Anyone with a picture's link can see it (Decision 15).
- **An organization's images:** an Owner or Admin adds, reorders and deletes them; every member sees them in the organization's `images` field; an outsider gets 404 for everything, as for every organization route (ORG.D1.US.J2.A1).
- **An organization's documents:** an Owner or Admin uploads and deletes; every member lists and downloads; an outsider gets 404.
- **Nobody** reaches files through the public API (`/public`): file storage is private API only, as the roadmap item says.

### The ports (base's core)

`src/app/base/core/common/ports/file_storage.py`, `FileStorage`:
- `save(key, content, content_type, *, download_name=None)`: writes the bytes; `download_name` sets the private download's `Content-Disposition`
- `delete(key)`, and `delete_owner(owner_folder)`: every file under an owner's folder, in both places (Decision 18)
- `public_url(key)`: an image's link (Decision 15)
- `private_download(key)`: either a link to redirect to (S3 or R2) or a stream of bytes (disk); the route turns either into a response (Decision 16)

The key carries whether it is public or private, so the port never says "bucket". `src/app/base/core/common/value_objects/storage_key.py` builds and checks keys (Decision 12); `stored_file_name.py` cleans names; `stored_file.py` holds what every stored file has in common (Decision 25), with its columns mapped by `src/app/base/outbound/persistence_sqla/mappings/composite/stored_file.py`.

`src/app/base/core/common/ports/file_inspector.py`, `FileInspector`:
- `inspect_document(content)`: the detected type and extension, or a refusal
- `inspect_image(content)`: the detected type, extension, width and height, or a refusal (Decision 13); it never changes the bytes

The exact method signatures are settled by the first test that needs each (`AGENTS.md` Clause 8.3(a)).

### The adapters (shared)

- **`LocalDiskFileStorage`** (the default): `STORAGE_LOCAL_ROOT` (default `var/storage`, inside the project, so inside `/code` in the containers, which already mount the project; git-ignored), with `public/` and `private/` folders; refuses keys outside its root (Decision 12).
- **`S3CompatibleFileStorage`:** one boto3 client (Decision 19), two buckets (Decision 11), presigned links for private files (Decision 16).
- **`PillowFileInspector`:** Decisions 13 and 14.
- Bound in shared's provider, chosen by `STORAGE_BACKEND`, as `SharedEmailProvider` chooses the email sender, for the web app, the worker (Decision 18) and the seed.

### The `images` field (Decision 26)

- `User.images: list[UserImage]` in `src/app/base/core/common/entities/`, and `Organization.images: list[OrganizationImage]` in `src/app/modules/organizations/core/common/entities/`. Each `UserImage` and `OrganizationImage` is an id and a `StoredFile`.
- The owner's methods, each raising a domain error the route maps to a status: `add_image(image)` (409 when full), `remove_image(image_id)` (404 when not in the list), `reorder_images(image_ids)` (400 unless every id appears exactly once).
- The answers that carry the field are listed in Decision 26.

### Settings

`StorageSettings` in `src/app/shared/main/config/settings.py`, beside `EmailSettings`, loaded by base's loader with the prefix `STORAGE_`. Each setting has a working default and a loader test (Clause 8.3(b)):

- `STORAGE_BACKEND`: `local` (default) or `s3`; anything else stops start-up (a `Literal`, like `SEARCH_BACKEND`)
- `STORAGE_LOCAL_ROOT`: `var/storage`
- `STORAGE_IMAGE_MAX_BYTES` 5,242,880; `STORAGE_DOCUMENT_MAX_BYTES` 10,485,760; `STORAGE_DOCUMENTS_MAX` 10; `STORAGE_ORGANIZATION_IMAGES_MAX` 10; `STORAGE_SIGNED_URL_TTL_S` 60
- `STORAGE_S3_ENDPOINT_URL` (empty for AWS), `STORAGE_S3_REGION`, `STORAGE_S3_PUBLIC_BUCKET`, `STORAGE_S3_PRIVATE_BUCKET`, `STORAGE_S3_PUBLIC_BASE_URL`, and `STORAGE_S3_ACCESS_KEY_ID` and `STORAGE_S3_SECRET_ACCESS_KEY` (in `.secrets`). With `STORAGE_BACKEND=s3`, a missing bucket, key or public base URL stops start-up, naming the setting and never its value (plan 17, Decision 89).

The limits reach the use cases as plain values, since base's core may not import shared's settings (the unit-order contract).

### Routes

A user's files sit with their account; an organization's with the organization:

```
POST   /api/v1/account/images/                                         UploadMyImage
DELETE /api/v1/account/images/{image_id}/                              DeleteMyImage
GET    /api/v1/account/documents/                                      ListMyDocuments
POST   /api/v1/account/documents/                                      UploadMyDocument
GET    /api/v1/account/documents/{document_id}/download/               DownloadMyDocument
DELETE /api/v1/account/documents/{document_id}/                        DeleteMyDocument
POST   /api/v1/organizations/{organization_id}/images/                 UploadOrganizationImage   (Admin)
PUT    /api/v1/organizations/{organization_id}/images/order/           ReorderOrganizationImages (Admin)
DELETE /api/v1/organizations/{organization_id}/images/{image_id}/      DeleteOrganizationImage   (Admin)
GET    /api/v1/organizations/{organization_id}/documents/              ListOrganizationDocuments (Member)
POST   /api/v1/organizations/{organization_id}/documents/              UploadOrganizationDocument (Admin)
GET    /api/v1/organizations/{organization_id}/documents/{document_id}/download/  DownloadOrganizationDocument (Member)
DELETE /api/v1/organizations/{organization_id}/documents/{document_id}/          DeleteOrganizationDocument (Admin)
GET    /files/public/{key}                                             public images, disk only (Decision 15)
```

- There is no route that lists images on their own: they are read through their owner's `images` field (Decision 26).
- An upload is a `multipart/form-data` `POST` with one field, `file`. FastAPI needs `python-multipart` for it, which the human maintainer installs at Step 5. **To confirm at Step 5 from FastAPI's request-files documentation:** which package and version it names.
- Every `POST`, `PUT` and `DELETE` needs the CSRF token (FIL.D5.AT.J2.A2); downloads and lists are `GET`s.
- A refused file is 400 with a message saying what is allowed. A file over its limit is 413. A full `images` list or document list is 409.

### The fields each file has

What is stored, and what the API returns, so tests and human checks have exact values to measure against. Four new tables, each in a new mapping file, so no existing table changes; the `users` and `organizations` mappings gain only the link that loads their images (Decision 26). The examples are seeded or typical values.

Every table holds the same file columns, mapped to one `StoredFile` (Decision 25): `storage_key`, `filename`, `content_type`, `size_bytes`, `sha256`, `width`, `height`. Each adds only its owner and what is special to it. Neither `users` nor `organizations` gains a column: the owner's `images` field (Decision 26) is stored as the rows pointing at it.

**`user_images`**, a user's profile picture (at most one row per user):
- `id`: UUID; the image's id. Example `f0000000-0000-4000-8000-000000000001`.
- `user_id`: UUID, references `users.id`, `ON DELETE CASCADE`; whose picture it is. Example `e0000000-0000-4000-8000-000000000012` (tony-stark).
- `storage_key`: text; where the file is, in public storage (Decision 12); never returned by the API. Example `users/e0000000-0000-4000-8000-000000000012/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg`.
- `filename`: text, at most 100 characters; the cleaned name the uploader sent, with the detected type's extension (Decision 12). Example `tony-at-the-lab.jpg`.
- `content_type`: text; the type detected from the bytes. One of `image/jpeg`, `image/png`, `image/webp`.
- `size_bytes`: integer; the stored file's exact size, equal to the uploaded file's. Example `482113`.
- `sha256`: text, 64 hexadecimal characters; the SHA-256 fingerprint of the stored bytes, equal to the uploaded file's, the proof nothing was changed (Decision 8). Example `9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08`.
- `width`, `height`: integers; the image's size in pixels, read from the image. Example `1200` and `800`.
- `position`: integer; the place in the owner's `images` list, from 0. Always `0` for a user.
- `created_at`: timestamp with time zone; when it was uploaded. Example `2026-12-23T10:15:00Z`.

**`organization_images`**, an organization's images (at most `STORAGE_ORGANIZATION_IMAGES_MAX` rows per organization): the same fields as `user_images`, with `organization_id` (UUID, references `organizations.id`, `ON DELETE CASCADE`) in place of `user_id`. `position` runs 0, 1, 2… with no gaps; position 0 is the logo (Decision 4). Example key `organizations/a0000000-0000-4000-8000-000000000001/images/Ub7Hn2qWc5LxDe0sGt4kRz8m.png`.

**`user_documents`**, a user's private documents (at most `STORAGE_DOCUMENTS_MAX` rows per user):
- `id`: UUID. Example `f1000000-0000-4000-8000-000000000001`.
- `user_id`: UUID, references `users.id`, `ON DELETE CASCADE`. Example `e0000000-0000-4000-8000-000000000013` (natasha-romanoff).
- `filename`: text, at most 100 characters; the cleaned name the uploader sent, with the detected type's extension (Decision 12). Example `employment-contract.pdf`.
- `storage_key`: text; where the file is, in private storage; never returned by the API. Example `users/e0000000-0000-4000-8000-000000000013/documents/Mw4Tq9Zc1RbXk7Ls2Hd8Vn0e.pdf`.
- `content_type`: text; detected from the bytes. One of `application/pdf`, `image/jpeg`, `image/png`, `image/webp`.
- `size_bytes`: integer; the exact size, equal to the uploaded file's. Example `153600`.
- `sha256`: text; as for images.
- `width`, `height`: integers, or null; filled for a JPEG, PNG or WebP document, null for a PDF.
- `created_at`: timestamp with time zone.

**`organization_documents`**, an organization's documents (at most `STORAGE_DOCUMENTS_MAX` rows per organization): the same fields as `user_documents`, with `organization_id` (`ON DELETE CASCADE`) in place of `user_id`, plus `uploaded_by_user_id`: UUID or null, references `users.id`, `ON DELETE SET NULL`; who uploaded it, cleared when that account is deleted (FIL.D6.SY.J1.A1). Example `e0000000-0000-4000-8000-000000000013` (natasha-romanoff).

**What the API returns** (the storage key never; links come from the port, Decision 9):
- **An image:** `id`, `url`, `filename`, `content_type`, `size_bytes`, `sha256`, `width`, `height`, `position`, `created_at`. On disk, `url` is the app's own path, such as `/files/public/users/e0000000-0000-4000-8000-000000000012/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg`; on S3 or R2 it is `STORAGE_S3_PUBLIC_BASE_URL` plus the key.
- **The owner's `images` field:** a list of images in `position` order, inside the owner's own answer (Decision 26): `"images": []` or one image in the user's own profile; up to 10 in each organization. Uploading answers 201 with the new image; reordering answers 200 with the whole `images` list.
- **A user's document:** `id`, `filename`, `content_type`, `size_bytes`, `sha256`, `width`, `height`, `created_at`, `download_url`, such as `/api/v1/account/documents/f1000000-0000-4000-8000-000000000001/download/`.
- **An organization's document:** the same, plus `uploaded_by_user_id`; its `download_url` is under `/api/v1/organizations/{organization_id}/documents/`.
- **A document list:** `{"documents": [ … ]}`, newest first. Lists are small (10 by default), so there is no paging.
- **A download:** the file's bytes, unchanged, with its `content_type`, `Content-Disposition: attachment; filename="…"` and `nosniff`; on S3 or R2, a 307 redirect to them (Decision 16).

A count limit is checked after locking the owner's row (`SELECT … FOR UPDATE`, as `CurrentUserService.get_current_user(for_update=True)` already does), so two uploads at once can't both take the last place: for images by the owner's own methods (Decision 26), for documents by the upload use case. Each migration is generated by the human maintainer with `make migration` (Clause 7.7).

### Deliberately out of scope

- **Showing a user's picture to other people** (in member lists, account search or the admin users list). Only the user's own profile carries their `images` field (Decision 26); other answers can add it later.
- **Admin moderation** (Decision 23), **virus scanning and PDF rebuilding** (Decision 14), **a command that finds files with no row** (Decision 17).
- **Uploading or downloading through the public API** (its answers carry the `images` field only because they share the cookie app's JSON), and **other file types** (Office documents, video, archives: OWASP: "ZIP files are not recommended").
- **Thumbnails, resizing, cropping and removing metadata** (Decision 8): every file is kept as it was sent.
- **Uploading straight to S3 or R2** (Decision 2), and **a CDN in front of the disk adapter.**
- **Keeping files across an upgrade** (Clause 6.12): before v1.0.0, `make down` empties the database but leaves `var/storage/`, so files from earlier runs stay there with no row.

---

## OWASP's file upload recommendations, checked

From https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html (`AGENTS.md` Clause 11.3). Each item in its own words, then how this plan answers it:

- "Only allow safe and critical extensions for business functionality": the allow list, JPEG, PNG, WebP and PDF (Decisions 13 and 14).
- "Validate the file type, don't trust the Content-Type header as it can be spoofed": detected by content; the browser's type is ignored.
- "Change the filename to something generated by the application": the random key (Decision 12).
- "Set a filename length limit. Restrict the allowed characters if possible": 100 characters, an allow list of characters (Decision 12).
- "Set a file size limit": Decisions 2 and 6.
- "Only allow authorized users to upload files": every upload needs a login, and an organization's an Owner or Admin.
- "Store the files on a different server. If that's not possible, store them outside of the webroot": S3 or R2, or a folder no route serves except through the app's own handlers.
- "Run the file through an antivirus or a sandbox if available", and CDR for PDFs: **accepted, not done** (Decision 14, FIL.D5.T8).
- "Ensure that any libraries used are securely configured and kept up to date": exact pins (Clause 7.8), `make pip-audit`, Pillow's decompression-bomb guard kept on.
- "Protect the file upload from CSRF attacks": FIL.D5.AT.J2.A2.
- Rewrite images "explicitly removing unnecessary metadata": **accepted, not done**; originals are kept byte for byte (Decisions 8 and 13, FIL.D5.T7).
- Images through a library with "restricted formats, resource limits": three formats only, the pixel cap (Decision 13).
- "ZIP files are not recommended": not accepted.
- "Provide a way to report illegal content": out of scope (Decision 23).
- "Set the files permissions on the principle of least privilege": **to confirm at Step 2:** the user the app container runs as, and the mode new files get.
- "set proper request limits as well for the download service": the per-IP request limits apply to every route (SEC.D1.AT.J2.A1).
- Not covered by the sheet, taken from Zulip: `nosniff` and downloads as attachments (Decisions 14 and 15).

---

## Proposed Changes

Each step lists the tests written first (RED) and the production files written second (GREEN). Every test carries the `story` marker of the story it proves (`AGENTS.md` Clause 6.3). New code lives in the folders Decision 3 names. Before each RED and GREEN, the agent re-reads `HUMANS.md` and `AGENTS.md` (Clause 7.1(e)).

### The skateboard: my documents on disk (D3, and D5's first defences)

**Step 1: clean names, storage keys and `StoredFile`** (FIL.D5.AT.J1.A2; Decision 25)
- Test: `tests/base/unit/core/common/value_objects/test_stored_file_name.py`: `../../etc/passwd.pdf`, a leading dot or hyphen, a colon, an accented name, 300 characters with the extension kept, an empty result, and a name whose extension is replaced by the detected one. `test_storage_key.py`: an owner folder plus a random part; public and private; refuses `..`, a leading `/` and an empty part. `test_stored_file.py`: holds the seven shared facts; refuses a size of 0 or less, a `sha256` that isn't 64 hexadecimal characters, and a width without a height.
- Production: `stored_file_name.py`, `storage_key.py`, `stored_file.py` in `src/app/base/core/common/value_objects/`. Its mapping helper arrives with the first table that needs it (Step 6; Clause 8.3(a)).

**Step 2: the storage port and the disk adapter** (FIL.D5.AT.J1.A2, FIL.D7.OP.J1.A1)
- Test: `tests/shared/unit/outbound/adapters/test_local_disk_file_storage.py`, against pytest's temporary folder: save then read back the same bytes; public and private land in their own folders; `delete` and `delete_owner`; a key that escapes the root is refused; `public_url` builds `/files/public/…`; `private_download` streams the bytes. The cases a backend must pass are kept in one shared set, so Step 11's S3 adapter runs the same ones (Decision 9).
- Production: the port `file_storage.py` (base), `LocalDiskFileStorage` (shared).
- First: the container user and file mode (the OWASP item above).

**Step 3: checking a file by its content** (FIL.D5.AT.J1.A1, FIL.D5.AT.J1.A3, FIL.D1.US.J1.A1)
- The human maintainer installs Pillow; it is pinned with `==` (Clause 7.8).
- Test: `tests/shared/unit/outbound/adapters/test_pillow_file_inspector.py`, with files made by Pillow inside the test: a real JPEG, PNG, WebP and PDF are accepted; a text file named `.jpg`, an SVG, an HTML page and a GIF are refused; a PNG whose header claims more than 33,177,600 pixels is refused before decoding; width and height are read; the bytes given are never changed.
- Production: the port `file_inspector.py` (base), `PillowFileInspector` (shared).

**Step 4: the storage settings** (FIL.D7.OP.J1.A1)
- Test: `tests/base/unit/main/config/test_loader.py` gains `test_load_storage_settings_reads_env_vars`, the defaults, and the refusal of an unknown `STORAGE_BACKEND`.
- Production: `StorageSettings` and its loader; `env.example`; `var/` in `.gitignore`; shared's provider binds `LocalDiskFileStorage` and `PillowFileInspector` (`s3` arrives at Step 11).

**Step 5: a larger body limit for upload routes only** (FIL.D5.AT.J1.A3; Decision 2)
- The human maintainer installs `python-multipart`, pinned with `==`.
- Test: in `tests/base/integration/with_infra/`, a body of 2 MiB to login is still 413, and the same body to an upload route reaches the route. A unit test of the middleware's choice of limit.
- Production: plan 17's `BodySizeLimitMiddleware` gets a second, larger limit for upload routes. How it knows which routes are uploads (a list gathered from the units' routers, or a marker on each route) is settled by this step's first test. If it needs a new name on the `Unit` protocol, the agent raises that first.

**Step 6: my documents, end to end** (FIL.D3.US.J2.A1 to A4, FIL.D5.AT.J2.A1, FIL.D5.AT.J2.A2)
- Test, unit: `tests/base/unit/core/commands/test_upload_my_document.py` (a refused type, an over-size file, the eleventh document refused under the lock, the file written before the row and deleted if the commit fails: Decision 17), `test_delete_my_document.py`, and `tests/base/unit/core/queries/test_list_my_documents.py`, `test_download_my_document.py` (someone else's document is not found).
- Test, integration: `tests/base/integration/with_infra/account/test_my_documents.py`: 201, 400, 413, 409, 401; another user's id is 404 for download and delete; no CSRF token is 403 (FIL.D5.AT.J2.A2); a download carries `Content-Disposition: attachment` and `nosniff`. One journey test: upload, list, download the same bytes with the same `sha256`, delete, gone (Clause 8.5(c)).
- Production: the `UserDocument` entity and its id, holding a `StoredFile`; the shared mapping helper `mappings/composite/stored_file.py`, and the mapping `user_document.py` in `src/app/base/outbound/persistence_sqla/mappings/` that uses it; the migration (`make migration msg="add user documents"`, the human maintainer); the commands, queries, repository and reader; the four routes in `src/app/base/inbound/http/account/`; the bindings appended to `CoreProvider` (Clause 10.1(e)).
- Seed: natasha-romanoff gets one private PDF, made by Pillow when the seed runs, with a fixed id; wade-wilson and matt-murdock stay empty.
- End of the skateboard: `make check`, then `make test-docker`. D3's human checks (1 to 3, 7, 9) can be run here if the human maintainer wants to judge the skateboard before the rest is built; otherwise every check runs once at the end, as plan 11's did.

### The `images` field of users and organizations (D1, D2)

**Step 7: my profile picture, `User.images`** (FIL.D1.US.J1.A1 to A3; Decision 26 and its exception)
- Test: unit tests for `User.add_image` (a second image is refused), `User.remove_image`, and the use cases `UploadMyImage` and `DeleteMyImage` (the file deleted); the existing `User` tests and the own-profile tests gain `images`, on purpose. Integration `tests/base/integration/with_infra/account/test_my_images.py`: a JPEG with a location tag is uploaded, then the own profile shows it in `images`, and its `url` serves it back byte for byte, with the reported `sha256`, width and height; the disk route `GET /files/public/{key}` answers the stored type, `nosniff` and the long cache header, with no login; a key outside `public/` is 404. The OpenAPI snapshots are refreshed with their generator, and their diff must be the new routes and the `images` field only.
- Production: `UserImage`; `images` on `User` (the exception); its mapping and migration (`make migration msg="add user images"`); the user repository loads the images with the user; the own-profile answer gains `images`; the upload and delete routes; the public files route, mounted by base when `STORAGE_BACKEND=local`.
- Seed: tony-stark gets a picture.

**Step 8: an organization's images, `Organization.images`** (FIL.D2.OM.J1.A1 to A4, FIL.D5.AT.J2.A1; Decision 26)
- Test: unit tests for `Organization.add_image` (the eleventh is refused), `remove_image` and `reorder_images` (an id twice, missing or another organization's is refused), and for the three use cases (a Member is refused). Integration `tests/modules/organizations/integration/with_infra/test_organization_images.py`: 404 for an outsider on every route; 403 for a Member on changes; an image of the X-Men's asked for under the Avengers is 404 (Decision 1's cross-organization test); deleting the logo makes the next image the logo; peter-parker's `GET /api/v1/organizations/` and organization search show the Avengers' `images` in order, as does `/public/v1/organizations/` with his API key.
- Production: `OrganizationImage`; `images` on `Organization`; its mapping and migration; the repository and the list query load the images; the list, search, create, update and public answers gain `images`; the three routes in `inbound/http/private_api/`; the bindings appended to `OrganizationsWebProvider`; `TABLE_MAPPINGS` in `module.py`.
- Seed: the Avengers get three images: a blue logo, then green, then yellow.

### Organization documents (D4)

**Step 9: an organization's documents** (FIL.D4.OM.J2.A1 to A3, FIL.D5.AT.J2.A1)
- Test: unit tests for the four use cases; integration `test_organization_documents.py`: a Member downloads, can't upload or delete (403); an outsider gets 404 on every route; peter-parker, a member of the X-Men and the Avengers, asking for an Avengers document under the X-Men gets 404; `uploaded_by_user_id` becomes `null` when its account is deleted.
- Production: `OrganizationDocument`, its mapping and migration, the use cases, routes and bindings.
- Seed: the Avengers get one PDF, uploaded by natasha-romanoff.

### Files leave with their owner (D6)

**Step 10: deleting files with their owner** (FIL.D6.SY.J1.A1, FIL.D6.SY.J1.A2)
- Test: unit tests for `DeleteAccountFiles` and `DeleteOrganizationFiles` (each calls `delete_owner` with its owner's folder). Two journey tests, with Celery off so the handlers run inline: a user with a picture and a document deletes their account, and their folders are gone; an Owner deletes an organization with images and a document, and its folders are gone, while an organization document uploaded by a deleted user stays with its organization.
- Production: the two handlers (`"background"`; Decision 18); base's in `BASE_WEB_SUBSCRIPTIONS`, Organizations' in its `module.py`; shared's provider in the worker's providers.

### AWS S3 and Cloudflare R2 (D7)

**Step 11: the S3 adapter** (FIL.D7.OP.J1.A1, FIL.D3.US.J2.A3)
- First, from the official documentation: whether R2 needs boto3's checksums off (Decision 19), and how boto3 makes a presigned GET.
- The human maintainer installs boto3, and moto as a development dependency, each pinned with `==`.
- Test: Step 2's shared set against `S3CompatibleFileStorage` under moto's `mock_aws`: public and private keys land in their own buckets; `private_download` gives a link that expires after the configured seconds; a private object stores its `Content-Type` and `Content-Disposition`; `delete_owner` removes every key under a folder, in batches. The settings: `STORAGE_BACKEND=s3`, each `STORAGE_S3_*` read, a missing bucket, key or public base URL refused at start-up.
- Production: `S3CompatibleFileStorage`; `"s3"` added to `STORAGE_BACKEND`; the S3 settings; `env.example` (placeholders only; the keys go in `.secrets`); the provider's choice.

**Step 12: trying the S3 path for real** (FIL.D7.OP.J1.A2; Decision 20)
- Research first: the development S3 servers that could be bundled (MinIO's current distribution, LocalStack, others), and whether R2 can make only part of a bucket public (Decision 11).
- The agent brings the findings to the human maintainer as a decision: bundle one under its own Compose profile, with its console as the dashboard, or document running human check 10 on a real AWS or R2 bucket.

### Documentation

**Step 13:** a wiki page, `docs/wiki/content/infrastructure-services/file-storage.md` (and its line in `mkdocs.yml`). It covers:
- the disk default and where the files are;
- the settings for AWS S3 and for Cloudflare R2, side by side, including making the public bucket readable (a bucket policy on AWS, a custom domain on R2) and keeping the private one closed;
- why there are two buckets;
- the SQL query that lists stored files' rows (FIL.D7.OP.J1.A2).

Also in this step:
- Plan 17's operator duties page (`docs/wiki/content/security/privacy-operator-duties.md`) gains object storage as an outside service that receives personal information (SEC.D5.OP.J1.A2).
- The roadmap item and its `README.md` line are marked done (Clause 12.9).
- The stories' counts are copied from a full `make test-docker`.
- A `CHANGELOG.md` entry.

---

## File Summary

**New**
- base: `core/common/value_objects/stored_file_name.py`, `storage_key.py`, `stored_file.py`; `outbound/persistence_sqla/mappings/composite/stored_file.py`; `core/common/ports/file_storage.py`, `file_inspector.py`; the user image and document entities, commands, queries, ports, adapters, mappings and routes; the account files deletion handler; the public files route
- shared: `outbound/adapters/local_disk_file_storage.py`, `s3_compatible_file_storage.py`, `pillow_file_inspector.py`
- Organizations: the image and document entities, use cases, ports, adapters, mappings, routes, and the organization files deletion handler
- four generated migrations; a wiki page

**Touched, additively**
- `CoreProvider` and `OrganizationsWebProvider` (bindings appended); shared's provider; `BASE_WEB_SUBSCRIPTIONS`; Organizations' `module.py`
- `Organization`, its mapping, repository and answers (`images`, Decision 26)
- plan 17's `BodySizeLimitMiddleware` and where it is added (Decision 2)
- `src/app/shared/main/config/settings.py`, base's loader; `env.example`; `.gitignore`; `pyproject.toml` (Pillow, python-multipart, boto3, moto)
- the seed: `scripts/seed_db.py` and Organizations' `main/seed.py`
- the roadmap, `README.md`, the privacy wiki page, `CHANGELOG.md`

**Touched, by the human maintainer's exception** (Decision 26; `AGENTS.md` Clause 10.2's note): the original author's `User` entity, its mapping, its repository's loading, and the own-profile answer, for the `images` field only. No other file of the original author's changes.

## Verification Plan

- **`make check`:** format, lint, the import contracts (the ports in base's core; shared's adapters never imported by base; boto3 and Pillow only in shared's outbound), mypy, unit tests, the S3 adapter against moto.
- **`make test-docker`:** every test, routes and deletion journeys included, on the disk adapter.
- **Human checks:** below, run once together at the end of the plan, unless the human maintainer asks to check the skateboard at Step 6.

Good test coverage is a goal (Clause 12.2(d)): every story gets unit and integration tests, and every organization file query a cross-organization test (Decision 1).

---

## How this plan was researched

On 2026-12-23, on autopilot, at the human maintainer's request. Each fact above is cited beside the decision it supports.

- **OWASP** (`AGENTS.md` Clause 11.3): the File Upload Cheat Sheet, read in full and checked item by item above.
- **Official documentation:** Cloudflare R2 (the S3 API, presigned URLs, public buckets, pricing: "There are no charges for egress for any storage class", https://developers.cloudflare.com/r2/pricing/); AWS S3 (presigned URLs, Object Ownership, Block Public Access); Pillow (opening images, decompression bombs); boto3 (thread safety); django-storages (the S3 backend and its Cloudflare R2 page).
- **Reference code,** read where it lies (`AGENTS.md` Clause 6.11). Licences checked for commercial use, at the human maintainer's request:
  - **apptension/saas-boilerplate** (https://github.com/apptension/saas-boilerplate; MIT, which allows commercial use with its notice kept; about 3,000 stars, 434 forks): storage chosen by `STORAGE_BACKEND`, with S3, R2, Backblaze B2, MinIO and local classes in `packages/backend/common/storages.py`; a random folder in each path (`UniqueFilePathGenerator`); thumbnails in `common/models.py`. Read in a private project built on it, which this repository never names (Clause 11.1). Taken: the switch, R2's settings, public and private storage, random paths. Not taken: a class per provider (Decision 10), one bucket split by prefix (Decision 11), a misspelt backend quietly falling back to S3 (here a `Literal` setting stops start-up instead: "Settings" above), and thumbnails, whose format it chose by file extension (Decision 8).
  - **django-storages** (https://github.com/jschneier/django-storages; BSD-3-Clause; about 3,000 stars and 900 forks, the official successor since 2016): the S3 settings apptension builds on, and its R2 page. Read in its documentation; not downloaded.
  - **Zulip** (https://github.com/zulip/zulip; Apache 2.0, which allows commercial use with its notice kept; a chat server run by many organizations), already in `ai_research/11-search/zulip/`: `zerver/lib/upload/` (one interface, a disk and an S3 backend), `zerver/views/upload.py` (downloads checked before they're served), `zerver/lib/mime_types.py`, `zerver/lib/thumbnail.py`, `zproject/default_settings.py`, `docs/production/upload-backends.md`. Taken: two buckets (Decision 11), the random path and name cleaning (Decision 12), the 60-second redirect (Decision 16), the type allow list and `nosniff` thinking (Decisions 13 to 15), moto for tests (Decision 19). Not taken: trusting the browser's file type, its own code admits "this does not provide any *security*" (`zerver/lib/thumbnail.py`); serving disk files through nginx; picking the backend by whether a setting is empty.
  - **Mastodon** (https://github.com/mastodon/mastodon; AGPL-3.0, a copyleft licence, so ideas only and no code copied), already in `ai_research/11-search/mastodon/`: `config/initializers/paperclip.rb` (its S3-compatible settings, an empty `S3_PERMISSION` for providers without ACLs, checksums off), `app/models/concerns/attachmentable.rb` (the pixel limit, the extension rewritten to match the type). Not taken: every file public, with no private files at all.
  - **Saleor** (https://github.com/saleor/saleor; BSD-3-Clause; an e-commerce platform backed by its company), already in `ai_research/11-search/saleor/`: `User.avatar` as a column, `ProductMedia` as a table per owner, and a shared `Thumbnail` table with one nullable foreign key per kind of owner (not taken: nothing makes exactly one of them set). Read for Decisions 25 and 26.
- **For Decisions 25 and 26, also:** the Rails Active Storage guide, Spatie's laravel-medialibrary documentation, Django's file fields, Wagtail's images and documents, Martin Fowler's "DDD_Aggregate" and "Value Object", and Microsoft's DDD guide, each cited beside the decision.
- **Not downloaded:** django-storages (its documentation was enough). No new repository was added to `ai_research/`.

---

## Human checks

The checks start here. They are planned: each check's exact commands are written at the step that builds its routes (`AGENTS.md` Clause 9.3), following Article 9. That means:
- every command block opens with its `# CHECK N.M` label;
- a CSRF token and a login for each user at the start of each check (`docs/plans/17-security.md`, D2);
- `-b` and `-c` on every request;
- JSON through `python3 -m json.tool`;
- each starting state shown before the action, and each change read back.

They run once, all together, at the end of the plan, on a freshly seeded stack with `STORAGE_BACKEND=local`; check 10 moves to S3.

### Seeded data they use

- **The Avengers** (`a0000000-0000-4000-8000-000000000001`): tony-stark is its Owner, natasha-romanoff an Admin, peter-parker a Member; after Steps 8 and 9 it has three images and one document.
- **peter-parker** is in all four organizations. **wade-wilson** is in none: he is the outsider. **matt-murdock** has only a pending invitation.
- **tony-stark** has a picture and **natasha-romanoff** a private document. wade-wilson and matt-murdock have no files.

### Who may do what

The same as "Who may do what" in the Design above.

### Checks

1. **My documents: upload, list, download the same bytes, delete; another user gets 404 (201, 200, 200, 204, 404).** wade-wilson uploads a PDF, downloads it, and `cmp` shows the same bytes, and `sha256sum` the `sha256` the API reported; matt-murdock asks for it by id and gets 404; wade deletes it and the list is empty again. FIL.D3.US.J2.A1 to A4, FIL.D5.AT.J2.A1.
2. **A disguised file is refused by its content, and an oversized one by its size (400, 413), and nothing is stored.** A text file named `photo.jpg`, an SVG, and a 6 MiB PNG; the own profile's `images` is shown empty before and after each. FIL.D5.AT.J1.A1, FIL.D5.AT.J1.A3.
3. **A file name with a path is cleaned (201).** A PDF sent as `../../etc/passwd.pdf` is listed as `passwd.pdf`, and on disk sits under wade's own folder with a random name, shown with `ls var/storage/private/users/e0000000-0000-4000-8000-000000000006/documents/`. FIL.D5.AT.J1.A2.
4. **My picture: upload, see it in my profile's `images`, open its link without logging in, byte for byte the original, a second is 409, delete (201, 200, 200, 409, 204).** The fetched picture matches the uploaded file with `cmp`, and its `sha256`, width and height are the API's. FIL.D1.US.J1.A1 to A3.
5. **The Avengers' `images`: an Admin adds and reorders, a Member can't (403), an outsider can't (404); peter's organizations list shows them in the new order, the first being the logo.** FIL.D2.OM.J1.A1 to A4.
6. **The Avengers' documents: an Admin uploads, a Member downloads, the Member can't delete (403); peter asking for it under the X-Men gets 404.** FIL.D4.OM.J2.A1 to A3, FIL.D5.AT.J2.A1.
7. **An upload with no CSRF token is refused (403), and nothing is stored.** FIL.D5.AT.J2.A2.
8. **Files leave with their owner.** A user with a picture and a document deletes their account, and `ls` shows their folders gone. An Owner deletes a new organization with an image, and its folder is gone. The rows are read with one SQL query. FIL.D6.SY.J1.A1, FIL.D6.SY.J1.A2, FIL.D7.OP.J1.A2.
9. **Login still refuses a body over 1 MiB, while an upload route takes a 5 MiB image (413, 201).** FIL.D5.AT.J1.A3, Decision 2.
10. **On S3: the same upload and download through the S3 adapter; the image's link is the public bucket's, the download a 60-second link that has stopped working a minute later.** Where it runs is Step 12's decision. FIL.D7.OP.J1.A1, FIL.D7.OP.J1.A2.

Human checks end here.
