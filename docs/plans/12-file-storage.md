# 12. File storage: images on users and organizations, and private documents

> **Status: researched and planned on 2026-12-23; built and tested by 2026-12-26 (Steps 1 to 13); human checks passed on 2026-12-30 (checks 1 to 6 on the disk, check 7 on AWS S3).** Rewritten by the AI agent on autopilot, at the human maintainer's request, after three decisions the human maintainer took the same day (Decisions 1 to 3); two more, Decisions 25 and 26, came after the first rewrite, with the human maintainer's exception to `AGENTS.md` Clause 10.1 for the original author's `User` (recorded in Clause 10.2's note); Decision 27 came during Step 1. Decisions 4 to 9 were confirmed by the human maintainer in this plan's first draft and are carried over, except Decision 8, which the human maintainer replaced the same day: every file is kept byte for byte, with no thumbnail and no re-saving, so nothing an uploader sent is lost. Decisions 10 to 24 follow from the research and were taken on autopilot, each with its reason and source, and any of them can be reopened. The research is in "How this plan was researched". The stories and this plan are committed on their own, before the first RED (`AGENTS.md` Clause 13.3); later commits update this plan with what the code teaches.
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

Decisions 1 to 3 and 25 to 27 were taken by the human maintainer on 2026-12-23, one at a time (`AGENTS.md` Clause 6.6), as was the new Decision 8. Decisions 4 to 9 are the first draft's, confirmed by the human maintainer then. Decisions 10 to 24 were taken by the AI agent on autopilot; each says what it rests on.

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
    - Each file gets a key of its visibility (Decision 27), its owner's folder and a random value: `private/users/<user_id>/documents/<random>.pdf`, `public/organizations/<organization_id>/images/<random>.png`. The random value is `secrets.token_urlsafe(18)`, as in Zulip's `generate_message_upload_path` (`zerver/lib/upload/s3.py`). OWASP: "creating a random string as a filename, such as generating a UUID/GUID, is essential" (https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html#filename-safety). One folder per owner also lets Decision 18 delete an owner's files in one call.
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
    - On S3 or R2, an image's link is `STORAGE_S3_PUBLIC_BASE_URL` plus its key after `public/` (an R2 custom domain, CloudFront, or the bucket's own address).
    - On disk, the app serves `public/` itself, at `GET /files/{key}`, refusing any key not under `public/` (Decision 27). This is OWASP's "handler that gets mapped to filenames inside the application" (https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html#introduction). It answers with the stored type, `nosniff`, and `Cache-Control: public, max-age=31536000, immutable`, since a key is never reused (Zulip sends the same header on public files).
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
    - boto3 is AWS's own library, Apache 2.0, and "clients are generally thread-safe" (https://docs.aws.amazon.com/boto3/latest/guide/clients.html#multithreading-or-multiprocessing-with-clients), so one client serves the process. Each call runs off the event loop through the standard library's `asyncio.to_thread`, as the disk adapter's file work does (anyio only comes in through FastAPI; Step 2).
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
27. **A storage key starts with its visibility** (the human maintainer, 2026-12-23, taken during Step 1): `public/users/<user_id>/images/<random>.jpg`, `private/users/<user_id>/documents/<random>.pdf`. The first draft of this plan said both that "the key carries whether it is public or private" and, in its examples, that it didn't.
    - One string says everything, and it is the file's real path under `STORAGE_LOCAL_ROOT`, so an operator matches a row to a file by eye (FIL.D7.OP.J1.A2, `AGENTS.md` Clause 6.14).
    - The S3 adapter picks the bucket from the first part and uses the rest as the object's key in it; the value object is rebuilt from its one column; any future table can hold either kind.
    - The disk route serving public images is `GET /files/{key}`, refusing any key not under `public/` (Decision 15), so an image's `url` is `/files/public/users/…`.
    - `delete_owner("users/<user_id>")` still clears both places (Decision 18).
    - All images are public for now (Decision 11), so every image key starts with `public/`.
    - Rejected: the key as the path alone, its visibility decided by which table holds the row (matches the first draft's examples, but the row alone doesn't say where the file is, and the mapping must supply the visibility for each table: 6/10).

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
- `private_download(key)`: either a link to redirect to (S3 or R2) or the file's bytes (disk, `FileContent`; Step 2); the route turns either into a response (Decision 16)

The key carries whether it is public or private, its first part being `public/` or `private/` (Decision 27), so the port never says "bucket". `src/app/base/core/common/value_objects/storage_key.py` builds and checks keys (Decision 12); `stored_file_name.py` cleans names; `stored_file.py` holds what every stored file has in common (Decision 25), with its columns mapped by `src/app/base/outbound/persistence_sqla/mappings/composite/stored_file.py`.

`src/app/base/core/common/ports/file_inspector.py`, `FileInspector`:
- `inspect_document(content)`: the detected type and extension, or a refusal
- `inspect_image(content)`: the detected type, extension, width and height, or a refusal (Decision 13); it never changes the bytes

The exact method signatures are settled by the first test that needs each (`AGENTS.md` Clause 8.3(a)).

### The adapters (shared)

- **`LocalDiskFileStorage`** (the default): `STORAGE_LOCAL_ROOT` (default `var/storage`, inside the project, so inside `/code` in the containers, which already mount the project; git-ignored; in Docker, `/srv/storage` on the `file_storage` volume since Decision 42), with `public/` and `private/` folders; refuses keys outside its root (Decision 12).
- **`S3CompatibleFileStorage`:** one boto3 client (Decision 19), two buckets (Decision 11), presigned links for private files (Decision 16).
- **`PillowFileInspector`:** Decisions 13 and 14.
- Bound in shared's provider, chosen by `STORAGE_BACKEND`, as `SharedEmailProvider` chooses the email sender, for the web app, the worker (Decision 18) and the seed.

### The `images` field (Decision 26)

- `User.images: list[UserImage]` in `src/app/base/core/common/entities/`, and `Organization.images: list[OrganizationImage]` in `src/app/modules/organizations/core/common/entities/`. Each `UserImage` and `OrganizationImage` is an id and a `StoredFile`.
- The owner's methods, each raising a domain error the route maps to a status: `add_image(image)` (409 when full), `remove_image(image_id)` (404 when not in the list), `reorder_images(image_ids)` (400 unless every id appears exactly once).
- The answers that carry the field are listed in Decision 26.

### Settings

`StorageSettings` in `src/app/shared/main/config/settings.py`, beside `EmailSettings`, loaded by base's loader with the prefix `STORAGE_`. Each setting has a working default and a loader test (Clause 8.3(b)):

- `STORAGE_BACKEND`: `local` (default), `aws`, `r2` or `s3-compatible` (Decision 41; `s3` until then); anything else stops start-up (a `Literal`, like `SEARCH_BACKEND`)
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
GET    /files/{key}                                                    public images, disk only (Decisions 15, 27)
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
- `storage_key`: text; where the file is, in public storage (Decision 12); never returned by the API. Example `public/users/e0000000-0000-4000-8000-000000000012/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg` (Decision 27).
- `filename`: text, at most 100 characters; the cleaned name the uploader sent, with the detected type's extension (Decision 12). Example `tony-at-the-lab.jpg`.
- `content_type`: text; the type detected from the bytes. One of `image/jpeg`, `image/png`, `image/webp`.
- `size_bytes`: integer; the stored file's exact size, equal to the uploaded file's. Example `482113`.
- `sha256`: text, 64 hexadecimal characters; the SHA-256 fingerprint of the stored bytes, equal to the uploaded file's, the proof nothing was changed (Decision 8). Example `9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08`.
- `width`, `height`: integers; the image's size in pixels, read from the image. Example `1200` and `800`.
- `position`: integer; the place in the owner's `images` list, from 0. Always `0` for a user.
- `created_at`: timestamp with time zone; when it was uploaded. Example `2026-12-23T10:15:00Z`.

**`organization_images`**, an organization's images (at most `STORAGE_ORGANIZATION_IMAGES_MAX` rows per organization): the same fields as `user_images`, with `organization_id` (UUID, references `organizations.id`, `ON DELETE CASCADE`) in place of `user_id`. `position` runs 0, 1, 2… with no gaps; position 0 is the logo (Decision 4). Example key `public/organizations/a0000000-0000-4000-8000-000000000001/images/Ub7Hn2qWc5LxDe0sGt4kRz8m.png`.

**`user_documents`**, a user's private documents (at most `STORAGE_DOCUMENTS_MAX` rows per user):
- `id`: UUID. Example `f1000000-0000-4000-8000-000000000001`.
- `user_id`: UUID, references `users.id`, `ON DELETE CASCADE`. Example `e0000000-0000-4000-8000-000000000013` (natasha-romanoff).
- `filename`: text, at most 100 characters; the cleaned name the uploader sent, with the detected type's extension (Decision 12). Example `employment-contract.pdf`.
- `storage_key`: text; where the file is, in private storage; never returned by the API. Example `private/users/e0000000-0000-4000-8000-000000000013/documents/Mw4Tq9Zc1RbXk7Ls2Hd8Vn0e.pdf`.
- `content_type`: text; detected from the bytes. One of `application/pdf`, `image/jpeg`, `image/png`, `image/webp`.
- `size_bytes`: integer; the exact size, equal to the uploaded file's. Example `153600`.
- `sha256`: text; as for images.
- `width`, `height`: integers, or null; filled for a JPEG, PNG or WebP document, null for a PDF.
- `created_at`: timestamp with time zone.

**`organization_documents`**, an organization's documents (at most `STORAGE_DOCUMENTS_MAX` rows per organization): the same fields as `user_documents`, with `organization_id` (`ON DELETE CASCADE`) in place of `user_id`, plus `uploaded_by_user_id`: UUID or null, references `users.id`, `ON DELETE SET NULL`; who uploaded it, cleared when that account is deleted (FIL.D6.SY.J1.A1). Example `e0000000-0000-4000-8000-000000000013` (natasha-romanoff).

**What the API returns** (the storage key never; links come from the port, Decision 9):
- **An image:** `id`, `url`, `filename`, `content_type`, `size_bytes`, `sha256`, `width`, `height`, `position`, `created_at`. On disk, `url` is the app's own path, `/files/` plus the key, such as `/files/public/users/e0000000-0000-4000-8000-000000000012/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg`; on S3 or R2 it is `STORAGE_S3_PUBLIC_BASE_URL` plus the key after `public/`.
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
- **Keeping files across an upgrade** (Clause 6.12): before v1.0.0, `make down` empties the database but leaves `var/storage/` (the `file_storage` volume in Docker, Decision 42), so files from earlier runs stay there with no row.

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
- Built one value object per TDD cycle, smallest first.
- **Cycle 1, `StoredFileName`: done (2026-12-23).** Two ways in: `from_upload(sent_name, extension)` cleans, and `StoredFileName(value)` only checks a name already clean, so a name loaded from the database is never quietly changed.
  - RED: `uv run pytest tests/base/unit/core/common/value_objects/test_stored_file_name.py -v` failed with `ModuleNotFoundError: No module named 'app.base.core.common.value_objects.stored_file_name'`.
  - GREEN: the same command, 20 passed (FIL.D5.AT.J1.A2: 20/20 (BU); FIL.D5.AT.J1.A1: 2/2 (BU)). Then `make check`: 1303 passed, 13 contracts kept, mypy found no issues, and the new file is 100% covered (`logs/plan12-step1a-make-check.log`).
- **Cycle 2, `StorageKey`: done (2026-12-23).** Decision 27 was taken first: a key starts with its visibility. `StorageKey.new(visibility, owner_folder, extension)` makes a random name with `secrets.token_urlsafe(18)`; `StorageKey(value)` checks a key, with `StorageVisibility` (`public`, `private`) beside it.
  - RED: `uv run pytest tests/base/unit/core/common/value_objects/test_storage_key.py -v` failed with `ModuleNotFoundError: No module named 'app.base.core.common.value_objects.storage_key'`.
  - GREEN: the same command, 17 passed (FIL.D5.AT.J1.A2: 17/17 (BU)). Then `make check`: 1320 passed, 13 contracts kept, mypy found no issues, and the new file is 100% covered (`logs/plan12-step1b-make-check.log`).
- **Cycle 3, `StoredFile`: done (2026-12-23).** The seven facts, holding a `StorageKey` and a `StoredFileName`; it refuses a size of 0 or less, a `sha256` that isn't 64 lowercase hexadecimal characters (`hexdigest()`'s form, so two fingerprints of the same bytes compare equal), and a width and height that aren't both positive or both missing. Which content types are accepted is left to the upload's inspector (Step 3), so a later module may accept others.
  - RED: `uv run pytest tests/base/unit/core/common/value_objects/test_stored_file.py -v` failed with `ModuleNotFoundError: No module named 'app.base.core.common.value_objects.stored_file'`.
  - GREEN: the same command, 12 passed (FIL.D1.US.J1.A1: 12/12 (BU); FIL.D3.US.J2.A1: 12/12 (BU)). Then `make check`: 1332 passed, 13 contracts kept, mypy found no issues, and the new file is 100% covered (`logs/plan12-step1c-make-check.log`).

**Step 2: the storage port and the disk adapter** (FIL.D5.AT.J1.A2, FIL.D7.OP.J1.A1)
- Test: `tests/shared/unit/outbound/adapters/test_local_disk_file_storage.py`, against pytest's temporary folder: save then read back the same bytes; public and private land in their own folders; `delete` and `delete_owner`; a key that escapes the root is refused; `public_url` builds `/files/public/…`; `private_download` streams the bytes. The cases a backend must pass are kept in one shared set, so Step 11's S3 adapter runs the same ones (Decision 9).
- Production: the port `file_storage.py` (base), `LocalDiskFileStorage` (shared).
- First: the container user and file mode (the OWASP item above).
- **Done (2026-12-23).**
  - RED: `uv run pytest tests/shared/unit/outbound/adapters/test_local_disk_file_storage.py -v` failed with `ModuleNotFoundError: No module named 'app.base.core.common.ports.file_storage'`.
  - GREEN: the same command, 11 passed (FIL.D7.OP.J1.A1: 11/11 (BU); FIL.D7.OP.J1.A2, FIL.D1.US.J1.A1, FIL.D3.US.J2.A3, FIL.D5.AT.J1.A1, FIL.D5.AT.J2.A1: 1/1 each; FIL.D3.US.J2.A4, FIL.D5.AT.J1.A2, FIL.D6.SY.J1.A1: 2/2 each). Then `make check`: 1343 passed, 13 contracts kept, mypy found no issues, both new files 100% covered (`logs/plan12-step2-make-check.log`). Its first run stopped at two lint rules in the test (`ASYNC240`, blocking folder reads in an async test; `PTH116`, `os.stat`), fixed in the test itself.
  - What the code taught:
    - `private_download` returns the file's bytes (`FileContent`), not a stream: files are at most 10 MiB, and the upload already holds one in memory. The S3 adapter's redirect link joins the return type at Step 11.
    - File work runs through the standard library's `asyncio.to_thread`, not anyio's: anyio only comes in through FastAPI, and importing it would make it a direct dependency (Decision 19 changes to match).
    - The tests every backend must pass stay in the disk adapter's test file until the S3 adapter needs them (Step 11), when they move to one shared set.
    - The file mode: written with `Path.write_bytes`, never executable; a test checks it. The container runs as the user `runner` and mounts the project folder, which may stop it writing `var/storage/` there; the first test that writes through the running app (Step 6) shows whether it can.

**Step 3: checking a file by its content** (FIL.D5.AT.J1.A1, FIL.D5.AT.J1.A3, FIL.D1.US.J1.A1)
- The human maintainer installs Pillow; it is pinned with `==` (Clause 7.8).
- Test: `tests/shared/unit/outbound/adapters/test_pillow_file_inspector.py`, with files made by Pillow inside the test: a real JPEG, PNG, WebP and PDF are accepted; a text file named `.jpg`, an SVG, an HTML page and a GIF are refused; a PNG whose header claims more than 33,177,600 pixels is refused before decoding; width and height are read; the bytes given are never changed.
- Production: the port `file_inspector.py` (base), `PillowFileInspector` (shared).
- **Done (2026-12-24).** Pillow 13.0.0, installed by the human maintainer with `uv add pillow`, pinned `==13.0.0` in `pyproject.toml` and `uv.lock`.
  - RED: `uv run pytest tests/shared/unit/outbound/adapters/test_pillow_file_inspector.py -v` failed with `ModuleNotFoundError: No module named 'app.base.core.common.ports.file_inspector'`.
  - GREEN: the same command, 25 passed (FIL.D5.AT.J1.A1: 25/25 (BU); FIL.D3.US.J2.A1: 4/4; FIL.D1.US.J1.A1: 3/3; FIL.D5.AT.J1.A3: 3/3). Then `make check`: 1368 passed, 13 contracts kept, mypy found no issues, both new files 100% covered (`logs/plan12-step3-make-check.log`). Its first run stopped at mypy on a bare `list` annotation in the test, removed.
  - What the code taught:
    - Pillow may try only the three allowed formats (`Image.open(..., formats=[...])`), so no other image parser ever runs on an upload, and a GIF is refused as unknown.
    - `image.verify()` refuses a file that only starts like an image (a PNG cut in half); the pixel cap is checked first, from the header.
    - A refused file raises `FileRefusedError`, defined beside the port, so base's `exceptions.py` (the original author's) is untouched.
    - No test that "the bytes given are never changed": Python's `bytes` can't be changed by anyone, so the port's docstring says it instead.
    - The port is synchronous: the work is a few milliseconds of reading, with no waiting on a network or disk.
- **End of Steps 1 to 3 (2026-12-24):** `make test-docker` passed: 1859 passed, 32 skipped, then the 15 migration tests (`logs/plan12-step3-make-test-docker.log`). Every new file is 100% covered. The stories file's counts come from this run. Two earlier runs didn't count: one collected Step 2's RED test while it was being written, and one was cancelled when a session ended.

**Step 4: the storage settings** (FIL.D7.OP.J1.A1)
- Test: `tests/base/unit/main/config/test_loader.py` gains `test_load_storage_settings_reads_env_vars`, the defaults, and the refusal of an unknown `STORAGE_BACKEND`.
- Production: `StorageSettings` and its loader; `env.example`; `var/` in `.gitignore`; shared's provider binds `LocalDiskFileStorage` and `PillowFileInspector` (`s3` arrives at Step 11).
- **Done (2026-12-24),** narrower than written above:
  - `StorageSettings` holds only `BACKEND` (`Literal["local"]`) and `LOCAL_ROOT` (`var/storage`). Each limit joins it with the step whose use case reads it, with its loader test: the document limits at Step 6, the image limit at Step 7, the organization images limit at Step 8, the S3 settings at Step 11. A setting nothing reads would be a promise no test keeps.
  - `SharedStorageProvider` sits beside `SharedEmailProvider` and binds both ports. It's registered for the web app at Step 6, alongside the first route that needs it, since registering it also means passing `StorageSettings` into the web app's container from `make_app`.
  - `var/` was already in `.gitignore` (Python's standard template), so nothing changed there.
  - RED: `uv run pytest tests/base/unit/main/config/test_loader.py tests/shared/unit/main/ioc/test_providers.py -v` failed with `ImportError: cannot import name 'StorageEnvConfig' from 'app.base.main.config.loader'` and `cannot import name 'StorageSettings' from 'app.shared.main.config.settings'`.
  - GREEN: the same command, 68 passed (5 new: FIL.D7.OP.J1.A1: 4/4 (BU); FIL.D5.AT.J1.A1: 1/1). Then `make check`: 1373 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step4-make-check.log`).

**Step 5: a larger body limit for upload routes only** (FIL.D5.AT.J1.A3; Decision 2)
- The human maintainer installs `python-multipart`, pinned with `==`.
- Test: in `tests/base/integration/with_infra/`, a body of 2 MiB to login is still 413, and the same body to an upload route reaches the route. A unit test of the middleware's choice of limit.
- Production: plan 17's `BodySizeLimitMiddleware` gets a second, larger limit for upload routes. How it knows which routes are uploads (a list gathered from the units' routers, or a marker on each route) is settled by this step's first test. If it needs a new name on the `Unit` protocol, the agent raises that first.
- **Decision 28 (the human maintainer, 2026-12-24): each upload route carries its own body limit** (Option A, 8/10). Rejected: each unit listing its upload paths in a new registry name (7/10: the list lives apart from the routes and can drift), and the larger limit for any `multipart/form-data` request (3/10: anyone could label a request multipart, login included, reopening what Decision 2 closed).
  - **How it is built is still open:** FastAPI added its own per-route body limit, `max_body_size`, on the app, a router or a single route (https://fastapi.tiangolo.com/advanced/request-body-limits/), most likely in 0.164.0 (2026-11-18, "Add configurable request body size limits", PR #16781, https://fastapi.tiangolo.com/release-notes/#01640-2026-11-18; the note doesn't name the setting, so the match is inferred). This project pins 0.142.2. The choice is between our own route labels inside plan 17's guard on 0.142.2, and upgrading FastAPI to use its own.
  - **Decided (the human maintainer, 2026-12-24): upgrade FastAPI to 0.168.4 and use its per-route `max_body_size`** (A2, 8/10). The upgrade is its own cycle, first: the human maintainer installs it, the agent reads the release notes from 0.142.2 to 0.168.4, and the full test suite runs before any Step 5 code. Step 5 then sets the app's default to 1 MiB, each upload route its own limit, and raises plan 17's outer guard to the largest upload limit, so it still refuses anything bigger at the front door and keeps the app's 413 shape. FastAPI 0.165.0's form limits (files per request, size of each field) come with it. Rejected: our own route labels inside plan 17's guard, staying on 0.142.2 (7/10: about 40 lines we'd own, duplicating what the framework now offers).
  - **The upgrade, done (2026-12-24):** the human maintainer ran `uv add "fastapi==0.168.4"`, with no conflict (Starlette stays 1.7.0, Pydantic 2.13.5). The release notes from 0.142.3 to 0.168.4 were read first (https://fastapi.tiangolo.com/release-notes/). Of their 12 breaking entries, four could touch this app: `root_path` on `FastAPI()` deprecated (0.146.0); an explicit JSON `null` now told apart from an omitted field (0.151.0), the distinction plan 15's omitted marker relies on; `**extra` removed from `Query`, `Body`, `File` and the like (0.155.0); omitted and empty form values read differently (0.147.0 to 0.162.0). None names a change to the 422 or 413 body, exception handlers or middleware order.
    - `make check` after it: 1386 passed, 13 contracts kept, mypy found no issues, and one warning, `FastAPIDeprecationWarning: The root_path parameter is deprecated`, from a test that builds an app with `root_path` (`tests/base/unit/inbound/http/test_request_limits_middleware.py:81`); `make_app` passes it too. It still works. Moving the root path to the server's start command changes how the app is started, outside this plan, so it's left for the human maintainer to decide (`logs/plan12-fastapi-upgrade-make-check.log`).
    - `make test-docker` on 0.168.4, the whole-system check an upgrade calls for: 1877 passed, 32 skipped, the same warning, then the 15 migration tests (`logs/plan12-fastapi-upgrade-make-test-docker.log`). Nothing failed, so no change was needed for the four release notes above.
  - **Decision 29 (the human maintainer, 2026-12-24): an upload route's limit reaches it as one keyword down the router chain** (Option 1, 8/10). FastAPI fixes `max_body_size` on a route when its router is built, at start-up (https://fastapi.tiangolo.com/advanced/request-body-limits/#set-a-default-for-a-router: "A path operation can always declare a smaller or larger limit of its own"), so `make_app` reads `StorageSettings` and passes `document_upload_max_body_bytes` (the file limit plus room for the form) to `make_fastapi_root_router`, then `make_v1_router`, then `make_account_router`, the way `cookie_name` already travels. Each gains one keyword and one forwarded argument; the first two are the original author's (Clause 10.1(e)). Step 7's image limit travels beside it; Step 8's, in a module, needs its own decision about `make_web_routers`. Rejected: the documents router handed in beside the modules' routers (5/10: base's routes in the modules' list), and a fixed limit on the route with the setting checked only in the use case (4/10: raising the setting past the fixed number would fail at the route with a confusing 413).
  - **`python-multipart` 0.0.37** was installed by the human maintainer and pinned `==0.0.37`. FastAPI's documentation names it: "To receive uploaded files, first install `python-multipart`" (https://fastapi.tiangolo.com/tutorial/request-files/#import-file); it gives no minimum version.

**Step 6: my documents, end to end** (FIL.D3.US.J2.A1 to A4, FIL.D5.AT.J2.A1, FIL.D5.AT.J2.A2)
- Test, unit: `tests/base/unit/core/commands/test_upload_my_document.py` (a refused type, an over-size file, the eleventh document refused under the lock, the file written before the row and deleted if the commit fails: Decision 17), `test_delete_my_document.py`, and `tests/base/unit/core/queries/test_list_my_documents.py`, `test_download_my_document.py` (someone else's document is not found).
- Test, integration: `tests/base/integration/with_infra/account/test_my_documents.py`: 201, 400, 413, 409, 401; another user's id is 404 for download and delete; no CSRF token is 403 (FIL.D5.AT.J2.A2); a download carries `Content-Disposition: attachment` and `nosniff`. One journey test: upload, list, download the same bytes with the same `sha256`, delete, gone (Clause 8.5(c)).
- Production: the `UserDocument` entity and its id, holding a `StoredFile`; the shared mapping helper `mappings/composite/stored_file.py`, and the mapping `user_document.py` in `src/app/base/outbound/persistence_sqla/mappings/` that uses it; the migration (`make migration msg="add user documents"`, the human maintainer); the commands, queries, repository and reader; the four routes in `src/app/base/inbound/http/account/`; the bindings appended to `CoreProvider` (Clause 10.1(e)).
- Seed: natasha-romanoff gets one private PDF, made by Pillow when the seed runs, with a fixed id; wade-wilson and matt-murdock stay empty.
- **Built before Step 5, while its decision waits (2026-12-24):** the core of this step needs neither Step 5's body limit nor `python-multipart`, only its routes do, so the use cases come first, tested with fakes.
- **Cycle 6a, `UploadMyDocument`: done.** With it, `UserDocument` (an id, its owner, a `StoredFile` and `created_at`; no rules of its own, so no test cycle of its own), its id factory, the `UserDocumentRepository` port (`add`, `count_for_user`) and `file_exceptions.py` (`FileTooLargeError`, `FileCountLimitError`). The fakes are shared in `tests/base/unit/core/commands/user_documents/factories.py`, as the API-key tests' are.
  - RED: `uv run pytest tests/base/unit/core/commands/user_documents/test_upload_my_document.py -v` failed with `ModuleNotFoundError: No module named 'app.base.core.commands.file_exceptions'`.
  - GREEN: the same command, 10 passed (FIL.D3.US.J2.A1: 10/10 (BU); FIL.D5.AT.J1.A1: 1/1; FIL.D5.AT.J1.A3: 3/3). Then `make check`: 1383 passed, 13 contracts kept, mypy found no issues, every new file 100% covered (`logs/plan12-step6a-make-check.log`).
  - What the code taught: the size is checked before the inspector sees the file, so an oversized upload never reaches Pillow; the user's row is locked first, through `CurrentUserService.get_current_user(for_update=True)`.
- **Cycle 6b, `DeleteMyDocument`: done.** The port gains `get_for_user(document_id, user_id)`, whose lookup includes the owner so another user's document can never come back, and `remove`; `UserDocumentNotFoundError` (404) joins `file_exceptions.py`. The row is removed and committed, then the file deleted (Decision 17).
  - RED: `uv run pytest tests/base/unit/core/commands/user_documents/ -v` failed with `ModuleNotFoundError: No module named 'app.base.core.commands.delete_my_document'`.
  - GREEN: the same command, 13 passed (3 new: FIL.D3.US.J2.A4: 3/3 (BU); FIL.D5.AT.J2.A1: 1/1). Then `make check`: 1386 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step6b-make-check.log`).
- **Tidy-up: `file_exceptions.py` moved, unchanged, from `core/commands/` to `core/common/`,** because the download query needs `UserDocumentNotFoundError` and queries may never import commands (the CQRS import contracts). `make check` still passes: 1386 passed, 13 contracts kept (`logs/plan12-step6-refactor-make-check.log`).
- **Cycle 6c, `ListMyDocuments`: done.** The query side's own port, `UserDocumentReader` (`list_by_user`, newest first), with `UserDocumentQm` and `ListUserDocumentsQm`; no paging, since a user holds at most 10.
  - RED: `uv run pytest tests/base/unit/core/queries/test_list_my_documents.py -v` failed with `ModuleNotFoundError: No module named 'app.base.core.queries.list_my_documents'`.
  - GREEN: the same command, 1 passed (FIL.D3.US.J2.A2: 1/1 (BU)). `make check unit=base` (the per-cycle check since 2026-12-24) then failed 4 tests in `tests/base/unit/main/test_makefile_test_paths.py`, which check that the Makefile runs every module's tests: `unit=base` reaches them too, so they see a Makefile narrowed to base. They pass in a full run. The full `make check` passed: 13 contracts kept, mypy found no issues (`logs/plan12-step6c-make-check.log`).
- **Cycle 6d, `DownloadMyDocument`: done.** The reader gains `get_download_for_user(document_id, user_id)`, owner included in the lookup, answering `UserDocumentDownloadQm` (the storage key, the cleaned name and the type, inside the app only); the query then reads the bytes through `FileStorage.private_download` and returns them with the name and type, for the route to send as a download (Decision 14). Someone else's document, or an unknown id, is `UserDocumentNotFoundError`.
  - RED: `uv run pytest tests/base/unit/core/queries/test_download_my_document.py -v` failed with `ModuleNotFoundError: No module named 'app.base.core.queries.download_my_document'`.
  - GREEN: `uv run pytest tests/base/unit/core/queries/test_download_my_document.py tests/base/unit/core/queries/test_list_my_documents.py -v`, 4 passed (FIL.D3.US.J2.A3: 3/3 (BU); FIL.D5.AT.J2.A1: 1/1; FIL.D3.US.J2.A2: 1/1). Then `make check`: 1390 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step6d-make-check.log`).
- **Cycle 6e, the documents in Postgres: done.** The shared helper `mappings/composite/stored_file.py` (the seven file columns, `storage_key` unique so two rows never name one file, and the composite that rebuilds a `StoredFile`, its two inner value objects included, using the original author's description recipe), the `user_documents` table (`user_id` indexed, `ON DELETE CASCADE`, Decision 18), `SqlaUserDocumentRepository` and `SqlaUserDocumentReader`. Registered with one line each in `mappings/composite/registry.py` and `mappings/all.py` (Clause 10.1(e)); the two tests that pin the mapped tables gain `user_documents` on purpose.
  - RED: `make test-docker-file path=tests/base/integration/with_infra/outbound/adapters/test_sqla_user_documents.py` failed with `ModuleNotFoundError: No module named 'app.base.outbound.adapters.sqla_user_document_reader'` (`logs/plan12-step6e-red.log`).
  - Migration: the human maintainer ran `make migration msg="add user documents"`, which generated `alembic/versions/2026-12-24_212416_add_user_documents.py` (revision `bad2f70e2994`): the table, its foreign key with `ON DELETE CASCADE`, the unique `storage_key` and the `user_id` index, nothing else. The stairway test passed, 16 of 16.
  - GREEN: the same `make test-docker-file` command, 7 passed (FIL.D3.US.J2.A1: 2/2 (BI); FIL.D3.US.J2.A2, A3, A4: 1/1 each; FIL.D5.AT.J2.A1: 1/1; FIL.D6.SY.J1.A1: 1/1) (`logs/plan12-step6e-green.log`). Then `make check`: 1390 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step6e-make-check.log`).
  - Tidy-up: the first GREEN tagged the whole file with all four D3 stories, so each counted all 7 tests; each test now carries only the story it most directly protects (Clause 8.5), and the counts above are from the re-run.
- **Cycle 6f, the document limits as settings: done.** `StorageSettings` gains `DOCUMENT_MAX_BYTES` (10 MiB) and `DOCUMENTS_MAX` (10), Decision 6's defaults, read as `STORAGE_DOCUMENT_MAX_BYTES` and `STORAGE_DOCUMENTS_MAX` and listed in `env.example`. `UploadMyDocument`'s own tests already use plain values (Clause 8.3(b)).
  - RED: `uv run pytest tests/base/unit/main/config/test_loader.py -v -k "document"` failed with `AttributeError: 'StorageEnvConfig' object has no attribute 'DOCUMENT_MAX_BYTES'`.
  - GREEN: `uv run pytest tests/base/unit/main/config/test_loader.py -v -k "storage or document"`, 5 passed (FIL.D3.US.J2.A1: 2/2 (BU); FIL.D7.OP.J1.A1: 3/3). Then `make check`: 1392 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step6f-make-check.log`).
- **Cycle 6g, the four routes: done.** `src/app/base/inbound/http/account/my_documents.py` (each answer a document's fields plus its `download_url`), included by `make_account_router`; `file_download.py` beside `csv_download.py` (`Content-Disposition: attachment`, in RFC 6266's `filename*` form for a non-ASCII name, as Starlette's `FileResponse` writes it, and `nosniff`, set by the route itself because the security headers can be switched off); `SharedStorageProvider` registered in shared's `WEB_PROVIDERS`; the documents' bindings appended to `CoreProvider`, `UploadMyDocument` built from `StorageSettings`'s two limits; `make_app` loads `StorageSettings` into the container. The test app's `it_storage_settings` fixture (in `tests/base/integration/with_infra/conftest.py`) puts every integration test's files in its own temporary folder, never the project's `var/storage/`, which the test stack mounts.
  - RED: `make test-docker-file path=tests/base/integration/with_infra/account/test_my_documents.py`: 12 errors, `TypeError: make_app() got an unexpected keyword argument 'storage_settings'` (`logs/plan12-step6g-red.log`).
  - GREEN: the same command, 12 passed (FIL.D3.US.J2.A1, A2, A3: 3/3 (BI) each; A4: 2/2; FIL.D5.AT.J1.A1, FIL.D5.AT.J1.A3, FIL.D5.AT.J2.A1, FIL.D5.AT.J2.A2: 1/1 each) (`logs/plan12-step6g-green.log`). Two runs before it failed on the test itself: a second login on the same client is refused while logged in (403), and log-out is a `DELETE`; the test now logs the owner out first.
  - `make check`: 1401 passed, 1 failed, the cookie app's OpenAPI snapshot, which the four new routes change on purpose; lint, the 13 contracts and mypy pass (`logs/plan12-step6g-make-check.log`). Two characterisation tests were updated on purpose: `test_container_bindings.py` (`StorageSettings` in the web container's context, the eight new web bindings, and `FileStorage` and `UploadMyDocument` absent from the public API) and `test_modules.py` (`SharedStorageProvider` in shared's web providers).
  - The snapshot: the human maintainer authorised the agent to run its generator; `uv run python -m tests.base.characterisation.main.test_openapi_snapshots` rewrote `cookie_app.json` only (430 lines added, none removed: the four routes, `MyDocumentSchema`, `MyDocumentsSchema` and the upload form; `logs/plan12-step6g-snapshot-diff.log`). `make check` then passed: 1402 passed, 13 contracts kept, mypy found no issues.
  - `make test-docker` (the composition root changed): 1778 passed, 32 skipped, 134 errors, every one in Organizations' integration tests: their `conftest.py` imports base's fixtures by name and lacked the new `it_storage_settings`, now added (`logs/plan12-step6g-make-test-docker.log`). Two re-runs of `make test-docker-file path=tests/modules/organizations/integration/with_infra` then stopped before any test: the test stack's worker failed its health check. Its command, `celery … inspect ping --timeout=8`, answers `OK` but takes about 16 seconds against Docker's `timeout: 15s` (about 5 seconds of imports, Celery's start-up, and the full 8-second wait); Pillow and shared's module add 0.08 seconds of it (`logs/plan12-step6g-worker-ping.log`, `logs/plan12-step6g-worker-importtime-top.log`). Put to the human maintainer.
  - **Decision 30 (the human maintainer, 2026-12-25): the worker health check gets 30 seconds, not 15** (Option 1, 8/10), in `docker-compose.yml`, with the measurement in a comment. Rejected: Celery's wait cut from 8 to 3 seconds (6/10: a busy but healthy worker answering after 3 seconds would be marked unhealthy, and the margin shrinks as the app grows), and leaving it to re-runs (3/10).
  - Then `make test-docker-file path=tests/modules/organizations/integration/with_infra`: the worker started healthy, 135 passed, 4 skipped (Elasticsearch only) (`logs/plan12-step6g-organizations-docker.log`). A second full `make test-docker` was started and stopped by the agent at the human maintainer's question: both fixes were already proved by Organizations' own tests, and the other 1778 tests hadn't changed. The rule was restated in `AGENTS.md` Clause 8.6's note the same day: the full suite runs only for core infrastructure or as the last run before the human checks.
  - Left for cycle 6h, with its own RED: the body limits (Decision 29's keyword, the app's 1 MiB default, the upload route's own limit, and plan 17's outer guard raised to the largest upload limit). Until then an upload over 1 MiB is refused by the outer guard in a real deployment.
  - What reading FastAPI 0.168.4's source taught (`fastapi/_body_limit.py`, `starlette/middleware/body_limit.py`): its `max_body_size` is Starlette's `RequestBodyLimitMiddleware`, wrapped round the app, each router and each route, the most specific limit winning even when larger. A route that reads its body is cut off as it reads; a route that never reads it runs to the end, and only its answer becomes a 413. So with the outer guard raised, memory stays protected (every route that reads is capped), but a body between 1 MiB and the upload limit sent to a route that ignores its body, such as log-out, lets that route run before its 413.
- **Cycle 6h, the upload body limits: done.** `UPLOAD_FORM_OVERHEAD_BYTES` (64 KiB) and `document_upload_max_body_bytes()` in `run.py`; Decision 29's keyword down `make_fastapi_root_router`, `make_v1_router` and `make_account_router` to the upload route's `max_body_size`; every other route keeps `RATE_LIMIT_MAX_BODY_BYTES`, set on the root router's `include_router` and on the `/public` app; plan 17's outer guard raised to the larger of the two.
  - RED: `make test-docker-file path=tests/base/integration/with_infra/main/test_upload_body_size_limit.py` failed with `ImportError: cannot import name 'UPLOAD_FORM_OVERHEAD_BYTES' from 'app.base.main.run'` (`logs/plan12-step6h-red.log`). Its first run was cut off when the editor closed.
  - `make check`: passed; two callers of the router chain gained the keyword (`tests/base/unit/inbound/http/test_api_v1_router.py`, `tests/base/sanity/inbound/http/conftest.py`).
  - What the code taught: a limit set on `FastAPI(max_body_size=...)` answers its 413 in plain text from outside every middleware, so plan 17's `BodySizeLimitMiddleware` never gives it the app's error shape. Set on the root router's `include_router` instead, the 413 passes through it.
  - GREEN: `make test-docker-file path=tests/base/integration/with_infra/main`: this cycle's 2 passed (FIL.D5.AT.J1.A3: 2/2 (BI)); 3 of plan 17's failed, each an oversized request with no CSRF token now answered 403 instead of 413: the front door lets the body in, and the CSRF check refuses it before the route reads it (`logs/plan12-step6h-green.log`). Put to the human maintainer.
  - **Decision 31 (the human maintainer, 2026-12-25): the new order is accepted** (Option 1, 8/10): a write without its CSRF token is refused (403) before any route reads its body; the three tests now send a token, the "still counted" test allows two requests a minute (the token's, then the huge login), and plan 17's middleware docstring says so. Rejected: a front door that knows the upload paths (5/10: the route list Decision 28 rejected).
  - Then the same command: 51 passed (FIL.D5.AT.J1.A3: 2/2 (BI); every SEC count whole) (`logs/plan12-step6h-green.log`).
  - **Found in that run's log, not by a test:** the oversized upload sent an alert email, "Unhandled server error: _RequestBodyLimitResponseSent". After a route's limit refuses a body, Starlette sends the 413, then raises that signal for its own outer limiter to drop (`starlette/middleware/body_limit.py`, lines 115 to 121 and 95 to 96); on the way up, `GlobalExceptionMiddleware` (`src/app/base/inbound/http/errors/exception_middleware.py`) takes it for a crash, logs an error, counts it and emails an alert. Put to the human maintainer.
- **Cycle 6i, a refused body is no crash: done.** **Decision 32 (the human maintainer, 2026-12-25): `GlobalExceptionMiddleware` passes Starlette's "413 already sent" signal on untouched** (Option 1, 8/10): one `except _RequestBodyLimitResponseSent: raise` before its catch-all, so no log, crash count or alert; Starlette's outer limiter drops it, as designed. It imports a name Starlette marks private; Starlette is pinned exactly and the test fails if an upgrade renames it. Rejected: the front door checking the size header first (4/10: a body between 1 MiB and the upload limit sent to another route would still alert), and relying on the 5-minute alert cooldown (2/10).
  - RED: `uv run pytest tests/base/unit/inbound/http/errors/test_exception_middleware.py -v` failed with `DID NOT RAISE _RequestBodyLimitResponseSent`, and an "Unhandled exception" logged (`logs/plan12-step6i-red.log`).
  - GREEN: the same command, 3 passed (FIL.D5.AT.J1.A3: 1/1 (BU); SEC.D3.AT.J1.A2: 2/2) (`logs/plan12-step6i-green.log`). Then `make check`: 1403 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step6i-make-check.log`).
- **The seed: done.** `scripts/seed_db.py`'s `SEED_DOCUMENTS` gives natasha-romanoff one private PDF, `employment-contract.pdf`, with the fixed id `f1000000-0000-4000-8000-000000000001` and the fixed key `private/users/e0000000-0000-4000-8000-000000000013/documents/Mw4Tq9Zc1RbXk7Ls2Hd8Vn0e.pdf`. Pillow draws the one-page PDF when the seed runs, so no binary file is kept in the repository; the file is saved through `FileStorage`, then its row added, and a row already there is skipped. wade-wilson and matt-murdock stay empty. No test of its own (Clause 8.4): human check 1 reads it back. `make check` passed (`logs/plan12-step6-seed-make-check.log`).
- **Step 6 is done.**
- **Full Docker run after cycles 6h and 6i (2026-12-25),** which changed core infrastructure (the front door, the app's wiring and the alerting middleware): `make test-docker` passed: 1915 passed, 32 skipped, then the 16 migration tests (`logs/plan12-step6i-make-test-docker.log`).
- **Full Docker run, Steps 4 to 6b (2026-12-24):** `make test-docker` passed: 1877 passed, 32 skipped, then the 15 migration tests (`logs/plan12-step6b-make-test-docker.log`).
- End of the skateboard: `make check`, then `make test-docker`. D3's human checks (1 to 3, 7, 9) can be run here if the human maintainer wants to judge the skateboard before the rest is built; otherwise every check runs once at the end, as plan 11's did.

### The `images` field of users and organizations (D1, D2)

**Step 7: my profile picture, `User.images`** (FIL.D1.US.J1.A1 to A3; Decision 26 and its exception)
- Test: unit tests for `User.add_image` (a second image is refused), `User.remove_image`, and the use cases `UploadMyImage` and `DeleteMyImage` (the file deleted); the existing `User` tests and the own-profile tests gain `images`, on purpose. Integration `tests/base/integration/with_infra/account/test_my_images.py`: a JPEG with a location tag is uploaded, then the own profile shows it in `images`, and its `url` serves it back byte for byte, with the reported `sha256`, width and height; the disk route `GET /files/{key}` answers the stored type, `nosniff` and the long cache header, with no login; a key outside `public/` is 404. The OpenAPI snapshots are refreshed with their generator, and their diff must be the new routes and the `images` field only.
- Production: `UserImage`; `images` on `User` (the exception); its mapping and migration (`make migration msg="add user images"`); the user repository loads the images with the user; the own-profile answer gains `images`; the upload and delete routes; the public files route, mounted by base when `STORAGE_BACKEND=local`.
- Seed: tony-stark gets a picture.
- **Cycle 7a, `UserImage` and `User.images`: done.** `UserImage` (an id, a `StoredFile`, `created_at`) in `core/common/entities/user_image.py`; `User` gains `MAX_IMAGES = 1`, an `images` list (empty by default, so every existing caller works unchanged), `add_image` (a second is `FileCountLimitError`, 409) and `remove_image` (returns the image; an id not held is the new `UserImageNotFoundError`, 404), the change Clause 10.2's exception allows. Its tests are in their own file, `tests/base/unit/core/common/entities/test_user_images.py`, so the original author's `test_user.py` stays as it was.
  - RED: `uv run pytest tests/base/unit/core/common/entities/test_user_images.py -v` failed with `ModuleNotFoundError: No module named 'app.base.core.common.entities.user_image'` (`logs/plan12-step7a-red.log`).
  - GREEN: the same command, 5 passed (FIL.D1.US.J1.A1: 2/2 (BU); A2: 1/1; A3: 2/2) (`logs/plan12-step7a-green.log`). Then `make check`: 1408 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step7a-make-check.log`).
- **Cycle 7b, `UploadMyImage` and `DeleteMyImage`: done.** The upload locks the user, refuses a file over `max_image_bytes` before inspecting it, checks it as an image (`inspect_image`), lets the user add it (a second is refused before any file is written), writes it under a random public key (`public/users/<id>/images/…`, Decision 27), then commits, deleting the file if the commit fails; its answer carries the image's `url` from the storage port and its `position`. The delete locks the user, removes the image (an id not held is 404), commits, then deletes the file. The image id is a uuid7 (`user_image_id_factory.py`). The shared fakes gain `public_url` (`/files/` plus the key, as the disk adapter answers) and `inspect_image`.
  - RED: `uv run pytest tests/base/unit/core/commands/user_images/ -v` failed with `ModuleNotFoundError: No module named 'app.base.core.commands.delete_my_image'` and `'app.base.core.commands.upload_my_image'` (`logs/plan12-step7b-red.log`).
  - GREEN: the same command, 10 passed (FIL.D1.US.J1.A1: 8/8 (BU); A3: 2/2; FIL.D5.AT.J1.A1, FIL.D5.AT.J1.A3, FIL.D5.AT.J2.A1: 1/1 each) (`logs/plan12-step7b-green.log`). Then `make check`: 1418 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step7b-make-check.log`).
- **Cycle 7c, the images in Postgres: done.** `mappings/user_image.py` (the seven file columns, `user_id` indexed with `ON DELETE CASCADE`, `position`, `created_at`); the original author's users mapping gains one property, `images`: the rows in `position` order, loaded with every user in one extra query (SQLAlchemy's select-in loading, Decision 26's accepted cost), each image's place in the list written to its `position` by SQLAlchemy's `ordering_list`, a removed image's row deleted (`delete-orphan`), a deleted account's rows left to the database's cascade (`passive_deletes`). Because the mapping loads them, the original author's `SqlaUserTxStorage` needs no change at all, a smaller touch than "the repository loads them" above. One registration line in `mappings/all.py`; `user_images` added on purpose to the two tests that pin the mapped tables.
  - RED: `make test-docker-file path=tests/base/integration/with_infra/outbound/adapters/test_sqla_user_images.py` failed with `ModuleNotFoundError: No module named 'app.base.outbound.persistence_sqla.mappings.user_image'` (`logs/plan12-step7c-red.log`).
  - `make check` on the GREEN: 1418 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step7c-make-check.log`).
  - Migration: the human maintainer ran `make migration msg="add user images"`, which generated `alembic/versions/2026-12-25_164108_add_user_images.py` (revision `f0707a058a6c`): the table, its cascading foreign key, the unique `storage_key` and the `user_id` index, nothing else. The stairway test passed, 17 of 17.
  - GREEN: the same `make test-docker-file` command, 4 passed (FIL.D1.US.J1.A1, A2, A3, FIL.D6.SY.J1.A1: 1/1 (BI) each) (`logs/plan12-step7c-green.log`).
  - (Cycle 7d follows this cycle's notes.)
- **Cycle 7d, the image limit as a setting: done.** `StorageSettings.IMAGE_MAX_BYTES` (5 MiB, Decision 6), read as `STORAGE_IMAGE_MAX_BYTES` and listed in `env.example`; `UploadMyImage`'s own tests already use a plain value (Clause 8.3(b)).
  - RED: `uv run pytest tests/base/unit/main/config/test_loader.py -v -k "image"` failed with `AttributeError: 'StorageEnvConfig' object has no attribute 'IMAGE_MAX_BYTES'` (`logs/plan12-step7d-red.log`).
  - GREEN: the same command, 2 passed (FIL.D1.US.J1.A1: 2/2 (BU)) (`logs/plan12-step7d-green.log`). Then `make check`: 1420 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step7d-make-check.log`).
- **Cycle 7e, `images` in the own-profile answer: done.** The original author's `UserQm` is the answer of four handlers, not one: `GetOwnProfile` (on the cookie app and `/public`), `LogIn`, `SignUp` and `UpdateOwnProfile`. An image's `url` comes from the storage port (Decision 9), which none of them has. Put to the human maintainer.
  - **Decision 33 (the human maintainer, 2026-12-25): a separate answer, `OwnProfileQm`, for the user's own profile** (Option 1, 8/10, with the human maintainer's addition): `UserQm`'s fields plus `images`, answered by `GetOwnProfile` and by `UpdateOwnProfile` (plan 10's, our own code), so whatever a user changes on their profile, the answer is the whole profile, picture included. `UserQm` stays as it is for `LogIn`, `SignUp` and the admin users list (`ListUsersQm`), which describes other users to admins: giving it `images` would show other people's pictures there, which this plan leaves out of scope. Rejected: `UserQm` gaining `images` everywhere (6/10: the admin list and five of the original author's pieces would change).
  - **Decision 34 (the human maintainer, 2026-12-25): a narrow, read-only `FileLinks` port, bound in both apps** (Option 1, 8/10): one method, `public_url(key)`, which the storage adapters already have. `GetOwnProfile` and `UpdateOwnProfile` ask for it alone, so `/public` builds an image's link with no way to save or delete a file, the profile answers stay the same JSON on both APIs (plan 17's rule), and `FileStorage` stays absent from `/public` (Clause 11.4). Rejected: the whole storage provider in `/public` (6/10), and `/public`'s profile without `images` (3/10).
  - Built: `FileLinks` (`core/common/ports/file_links.py`); `OwnProfileQm` and `UserImageQm`, with `own_profile_from(user, file_links)` shared by both handlers (`core/queries/models/own_profile.py`); `GetOwnProfile` and `UpdateOwnProfile` take `FileLinks` and answer `OwnProfileQm`, as do their three routes (the cookie profile, `/public`'s profile, the PATCH); shared's `SharedFileLinksProvider` is bound in both apps' provider lists, and `/public`'s container receives `StorageSettings`. The new tests are in files of their own (`tests/base/unit/core/queries/test_own_profile_images.py`, `tests/base/unit/outbound/auth_ctx/handlers/test_update_own_profile_images.py`).
  - RED: `uv run pytest tests/base/unit/core/queries/test_own_profile_images.py tests/base/unit/outbound/auth_ctx/handlers/test_update_own_profile_images.py -v` failed with `ModuleNotFoundError: No module named 'app.base.core.common.ports.file_links'` (`logs/plan12-step7e-red.log`).
  - GREEN: the same command, 3 passed (FIL.D1.US.J1.A2: 3/3 (BU)) (`logs/plan12-step7e-green.log`). Updated on purpose: the two existing tests that build the handlers pass the fake `FileLinks` and expect `OwnProfileQm`; `test_container_bindings.py` (`StorageSettings` in `/public`'s context, `FileLinks` pinned in both apps, `FileStorage` still absent from `/public`); `test_modules.py` (`SharedFileLinksProvider` at both apps). The snapshots were regenerated with their generator, by the agent at the human maintainer's earlier word: in `public_api_app.json` the profile answer became `OwnProfileQm` (with `UserImageQm`), and `UserQm` left that document, which no longer uses it; in `cookie_app.json` the only removed lines are the GET and PATCH profile answers' `UserQm`, now `OwnProfileQm` (`logs/plan12-step7e-snapshot-public-diff.log`, `logs/plan12-step7e-snapshot-cookie-diff.log`). Then `make check`: 1425 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step7e-make-check.log`).
  - Docker: `make test-docker-file path=tests/base/integration/with_infra/account`: 96 passed (`logs/plan12-step7e-account-docker.log`); `make test-docker-file path=tests/base/integration/with_infra/api_keys`, `/public`'s profile among them: 53 passed (`logs/plan12-step7e-api-keys-docker.log`).
- **Cycle 7f, the picture's upload and delete routes: done.** `src/app/base/inbound/http/account/my_images.py`: `POST /api/v1/account/images/` (201 with the image's fields and `url`; 400, 409, 413) with its own `max_body_size`, `IMAGE_MAX_BYTES` plus the form's room (`image_upload_max_body_bytes()` in `run.py`), and `DELETE /api/v1/account/images/{image_id}/` (204; 404 for an id not the caller's). The image limit travels down the router chain beside the document one (Decision 29), and the front door takes the largest of the three limits. `CoreProvider` gains the two use cases' bindings, appended.
  - RED: `make test-docker-file path=tests/base/integration/with_infra/account/test_my_images.py`: 8 failed with 404 from the unmounted routes; the CSRF test already passed, since the CSRF check refuses a write before routing (`logs/plan12-step7f-red.log`).
  - GREEN: the same command, 9 passed (FIL.D1.US.J1.A1: 4/4 (BI); A2, A3: 2/2 each; FIL.D5.AT.J1.A1, FIL.D5.AT.J2.A1, FIL.D5.AT.J2.A2: 1/1 each) (`logs/plan12-step7f-green.log`). Updated on purpose: the two callers of the router chain gain the image keyword; `test_container_bindings.py` pins the two use cases on the web app and `UploadMyImage` absent from `/public`. The cookie app's snapshot was regenerated; against its copy from before this cycle it gains 282 lines, the two image routes, and loses none (`logs/plan12-step7f-snapshot-diff.log`). Then `make check`: 1428 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step7f-make-check.log`).
- **Cycle 7g, the public files route, `GET /files/{key}`: done.** On disk the app serves public pictures itself (Decision 15), so the route needs a picture's bytes and type, and the storage port's only read was `private_download`. Put to the human maintainer.
  - **Decision 35 (the human maintainer, 2026-12-25): a read-only port that can only read public files** (Option 1, 8/10): `PublicFileReader.read_public(key)` (`core/common/ports/public_file_reader.py`), which the disk adapter implements. The adapter itself refuses a key not under `public/`, so a bug in the route can't serve natasha-romanoff's contract to someone who isn't logged in. The type comes from the key's extension, which the app picked from the detected type at upload (Decision 12): `.jpg`, `.png` or `.webp`, anything else refused. A private file, another type and a missing file all raise `PublicFileNotFoundError`, answered 404 alike. Rejected: `read_public` on `FileStorage` with the type from the database (5/10: a query per picture, and in Step 8 base's route would need Organizations' table), and reusing `private_download` with a prefix check in the route (4/10: private files protected by one line in a public route).
  - **Cycle 7g-1, `read_public` on the disk adapter.**
    - RED: `uv run pytest tests/shared/unit/outbound/adapters/test_local_disk_file_storage.py -v` failed with `ModuleNotFoundError: No module named 'app.base.core.common.ports.public_file_reader'` (`logs/plan12-step7g1-red.log`).
    - GREEN: the same command, 17 passed, 6 of them new (FIL.D1.US.J1.A2: 4/4 (BU); FIL.D5.AT.J2.A1, FIL.D5.AT.J1.A1: 1/1 each) (`logs/plan12-step7g1-green.log`). Then `make check`: 1434 passed, 13 contracts kept, mypy found no issues, the adapter 100% covered (`logs/plan12-step7g1-make-check.log`).
  - **Cycle 7g-2, the route.** `src/app/base/inbound/http/public_files.py`, outside `/api/v1`, mounted by `make_app` with one line; it answers the type, `nosniff` and `Cache-Control: public, max-age=31536000, immutable` (plan 17's security headers keep a route's own `Cache-Control`), and maps a key that `StorageKey` refuses to 404 too. `SharedStorageProvider` binds `PublicFileReader` to the disk adapter, for the web app only. `STORAGE_BACKEND` has one value today, so the route is always mounted; the condition on `local` arrives with `s3` at Step 11.
    - RED: `make test-docker-file path=tests/base/integration/with_infra/files/test_public_files.py`: the picture's own link answered 404 from the unmounted route; the three 404 tests already passed, since an unmounted route is 404 too, and prove the refusals only once it is mounted (`logs/plan12-step7g2-red.log`).
    - GREEN: the same command, 4 passed (FIL.D1.US.J1.A2: 2/2 (BI); FIL.D5.AT.J1.A2, FIL.D5.AT.J2.A1: 1/1 each) (`logs/plan12-step7g2-green.log`). Updated on purpose: `test_container_bindings.py` pins `PublicFileReader` on the web app and absent from `/public`. The cookie app's snapshot was regenerated with its generator: 43 lines added, the route only, none removed (`logs/plan12-step7g-snapshot-diff.log`). Then `make check`: 1436 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step7g2-make-check.log`).
- **The seed: done.** `scripts/seed_db.py`'s `SEED_PICTURES` gives tony-stark a profile picture, `tony-at-the-lab.jpg`, 1200 by 800 pixels, with the fixed id `f0000000-0000-4000-8000-000000000001` and the fixed key `public/users/e0000000-0000-4000-8000-000000000012/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg`, so its link is `/files/public/users/e0000000-0000-4000-8000-000000000012/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg`. Pillow draws the JPEG when the seed runs; the file is saved first, then added through `User.add_image`, the only way into the field; an image already there is skipped. Every other seed user has none. No test of its own (Clause 8.4). `make check` passed: 1436 passed (`logs/plan12-step7-seed-make-check.log`).
  - Every user load now reads its images too, which is core infrastructure (Clause 8.6's note). Step 7's later cycles change the same core again (the own-profile answer, the routes), so the full `make test-docker` runs once, at the end of Step 7. Meanwhile `make test-docker-file path=tests/base/integration/with_infra/account`, the flows that load and delete users: 96 passed (`logs/plan12-step7c-account-docker.log`).
- **Step 7 is done.**
- **Full Docker run at the end of Step 7 (2026-12-25),** which changed core infrastructure (every user load reads its images, the app's wiring, base's users): `make test-docker` passed: 1965 passed, 32 skipped, then the 17 migration tests (`logs/plan12-step7-make-test-docker.log`). It took 34 minutes.

**Step 8: an organization's images, `Organization.images`** (FIL.D2.OM.J1.A1 to A4, FIL.D5.AT.J2.A1; Decision 26)
- Test: unit tests for `Organization.add_image` (the eleventh is refused), `remove_image` and `reorder_images` (an id twice, missing or another organization's is refused), and for the three use cases (a Member is refused). Integration `tests/modules/organizations/integration/with_infra/test_organization_images.py`: 404 for an outsider on every route; 403 for a Member on changes; an image of the X-Men's asked for under the Avengers is 404 (Decision 1's cross-organization test); deleting the logo makes the next image the logo; peter-parker's `GET /api/v1/organizations/` and organization search show the Avengers' `images` in order, as does `/public/v1/organizations/` with his API key.
- Production: `OrganizationImage`; `images` on `Organization`; its mapping and migration; the repository and the list query load the images; the list, search, create, update and public answers gain `images`; the three routes in `inbound/http/private_api/`; the bindings appended to `OrganizationsWebProvider`; `TABLE_MAPPINGS` in `module.py`.
- Seed: the Avengers get three images: a blue logo, then green, then yellow.
- **Cycle 8a, `OrganizationImage` and `Organization.images`: done (2026-12-25).** `OrganizationImage` (an id, a `StoredFile`, `created_at`), base's `UserImage`'s twin, in Organizations' `core/common/entities/organization_image.py`; `Organization` (plan 9's, our own) gains an `images` list (empty by default, so every existing caller works unchanged), `add_image(image, *, max_images)` (one over the limit is base's `FileCountLimitError`, 409), `remove_image` (returns the image; the ones after it move up; an id not held is the new `OrganizationImageNotFoundError`, 404) and `reorder_images` (every id exactly once, or the new `ImageOrderError`, 400, and nothing changes). The limit is `STORAGE_ORGANIZATION_IMAGES_MAX`, a setting, so the caller passes it, as the upload use cases receive theirs; the two errors join `organization_exceptions.py` in Organizations' `core/common`.
  - RED: `uv run pytest tests/modules/organizations/unit/core/common/entities/test_organization_images.py -v` failed with `ModuleNotFoundError: No module named 'app.modules.organizations.core.common.entities.organization_image'` (`logs/plan12-step8a-red.log`).
  - GREEN: the same command, 9 passed (FIL.D2.OM.J1.A1: 2/2 (BU); A2: 1/1; A3: 4/4; A4: 2/2) (`logs/plan12-step8a-green.log`). Then `make check`: 1445 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step8a-make-check.log`).
- **Cycle 8b, `UploadOrganizationImage`, `ReorderOrganizationImages` and `DeleteOrganizationImage`: done.** Each needs ADMIN (`require_role`: 403 for a Member, 404 for an outsider), then loads the organization under a lock, so changes to its `images` wait their turn: `OrganizationRepository.get_by_id` gains `for_update` (default off), as base's `AuthzUserFinder.get_by_id` has, and `SqlaOrganizationRepository` passes it to `session.get(..., with_for_update=...)`. The upload follows `UploadMyImage` (size, then content, then `add_image` with the configured limit, then the file, then the commit, the file deleted if the commit fails), under `public/organizations/<id>/images/`; the reorder answers the whole list; the delete commits, then deletes the file (Decision 17). One image's answer is built by `organization_image_response` (`core/commands/organization_image_response.py`), shared by the upload and the reorder; the image id is a uuid7 (`organization_image_id_factory.py`). The fakes are in `tests/modules/organizations/unit/core/commands/organization_images/factories.py`, using base's file storage and inspector fakes.
  - RED: `uv run pytest tests/modules/organizations/unit/core/commands/organization_images/ -v` failed with `ModuleNotFoundError` for `upload_organization_image`, `reorder_organization_images` and `delete_organization_image` (`logs/plan12-step8b-red.log`).
  - GREEN: the same command, 20 passed (FIL.D2.OM.J1.A1: 11/11 (BU); A3: 5/5; A4: 4/4; FIL.D5.AT.J2.A1: 2/2; FIL.D5.AT.J1.A1, A3: 1/1 each) (`logs/plan12-step8b-green.log`). `make check` then named, through mypy, the seven existing fakes of `OrganizationRepository` whose `get_by_id` lacked the new keyword; each gained it, one line per file (`factories.py` and the accept, decline, create, update, invite and delete tests). Then `make check`: 1465 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step8b-make-check.log`).
- **Cycle 8c, the images in Postgres: done.** Organizations' `mappings/organization_image.py` (base's `user_images` twin: the seven file columns from base's shared helper, `organization_id` indexed with `ON DELETE CASCADE`, `position`, `created_at`); Organizations' organizations mapping gains one property, `images`, set up as base's users mapping's is (select-in loading, `ordering_list("_position")`, `delete-orphan`, `passive_deletes`); `map_organization_images_table` is first in the module's `TABLE_MAPPINGS`. The two tests that pin the mapped tables gain it on purpose (`test_mapped_tables.py`, `test_modules.py`).
  - RED: `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_sqla_organization_images.py` failed with `ModuleNotFoundError: No module named 'app.modules.organizations.outbound.persistence_sqla.mappings.organization_image'` (`logs/plan12-step8c-red.log`).
  - `make check` on the GREEN: 1465 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step8c-make-check.log`).
  - Migration: the human maintainer ran `make migration msg="add organization images"`, which generated `alembic/versions/2026-12-25_194629_add_organization_images.py` (revision `7a01e1c8b188`): the table, its cascading foreign key, the unique `storage_key` and the `organization_id` index, nothing else. The stairway test passed, 18 of 18.
  - First GREEN run: 4 passed, 1 failed: a new order was never saved, the rows kept blue, green, yellow. `reorder_images` gives the organization a new list, SQLAlchemy appends the images it already had to it, and `ordering_list` keeps an appended image's old position unless `reorder_on_append=True`. Deleting the logo passed, since `ordering_list` renumbers on removal. The fix is in the mapping, not the domain: `ordering_list("_position", reorder_on_append=True)`, with a comment; a load appends in position order, so it changes nothing.
  - GREEN: the same `make test-docker-file` command, 5 passed (FIL.D2.OM.J1.A1, A2, A3, A4, FIL.D6.SY.J1.A2: 1/1 (BI) each) (`logs/plan12-step8c-green.log`). Then `make check`: 1465 passed (`logs/plan12-step8c-make-check.log`).
  - Every organization load now reads its images, so the change reaches the whole module: `make test-docker-file path=tests/modules/organizations/integration/with_infra`: 140 passed, 4 skipped (Elasticsearch only) (`logs/plan12-step8c-organizations-docker.log`).
- **Cycle 8d, the organization images limit as a setting: done.** `StorageSettings.ORGANIZATION_IMAGES_MAX` (10, Decision 5), read as `STORAGE_ORGANIZATION_IMAGES_MAX` and listed in `env.example`; `UploadOrganizationImage`'s own tests already use a plain value (Clause 8.3(b)).
  - RED: `uv run pytest tests/base/unit/main/config/test_loader.py -v -k "organization_images or organization_may"` failed with `AttributeError: 'StorageEnvConfig' object has no attribute 'ORGANIZATION_IMAGES_MAX'` (`logs/plan12-step8d-red.log`).
  - GREEN: the same command, 2 passed (FIL.D2.OM.J1.A1: 2/2 (BU)) (`logs/plan12-step8d-green.log`). Then `make check`: 1467 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step8d-make-check.log`).
- **Decision 36 (the human maintainer, 2026-12-25): a module's upload routes get their body limits as two plain keywords on `make_web_routers`** (Option 1, 8/10): `make_web_routers(*, cookie_name, document_upload_max_body_bytes, image_upload_max_body_bytes)`, the names base's router chain already carries (Decision 29). `make_app` passes them; Organizations hands the image one to its upload route now and the document one at Step 9; shared and Notifications accept and ignore them. Rejected: one `UploadBodyLimits` object (7/10: a new type, and two styles for the same thing beside base's plain integers), and a fixed limit on the route (4/10: raising `STORAGE_IMAGE_MAX_BYTES` would fail at the route with a confusing 413).
- **Decision 37 (the human maintainer, 2026-12-25): a small `FileLimits` value in base's core, and the organization images limit moved to Organizations' own settings** (Option 1, 8/10). Organizations' provider can't read shared's `StorageSettings` (only base's `main/` may import shared), yet its upload use cases need the file limits. `FileLimits(image_max_bytes, document_max_bytes, documents_max)` sits beside the `FileStorage` port; shared's storage provider builds it from `StorageSettings`, and any module's provider asks for it. How many images an organization holds is Organizations' own rule (Decision 3), so cycle 8d's setting moves from `StorageSettings` to `OrganizationSettings`, renamed `ORGANIZATION_IMAGES_MAX`. Rejected: letting modules' `main/` import shared (6/10: loosens plan 16's boundary for every module), and copying the limits into `OrganizationSettings` (4/10: two settings for one rule).
- **Cycle 8e, `FileLimits`, and the organization images limit moved: done.** `FileLimits` in `core/common/ports/file_storage.py`, bound by `SharedStorageProvider.provide_file_limits` from `StorageSettings`; `OrganizationSettings.IMAGES_MAX` (10), read as `ORGANIZATION_IMAGES_MAX` and listed in `env.example` beside `ORGANIZATION_INVITATION_TTL_DAYS`. Cycle 8d's `StorageSettings.ORGANIZATION_IMAGES_MAX` and its `env.example` line are removed, and its two loader tests now read Organizations' setting.
  - RED: `uv run pytest tests/shared/unit/main/ioc/test_providers.py tests/base/unit/main/config/test_loader.py -v -k "file_limits or images_limit or organization_may"` failed with `ImportError: cannot import name 'FileLimits' from 'app.base.core.common.ports.file_storage'`; the loader tests alone (`-k "images_limit or organization_may"` on `test_loader.py`) failed with `AttributeError: 'OrganizationEnvConfig' object has no attribute 'IMAGES_MAX'` (`logs/plan12-step8e-red.log`).
  - GREEN: the first command, 3 passed (FIL.D2.OM.J1.A1: 3/3 (BU)) (`logs/plan12-step8e-green.log`). Then `make check`: 1468 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step8e-make-check.log`).
- **Cycle 8g, the three image routes: done.** Organizations' `inbound/http/private_api/organization_images.py`: `POST /api/v1/organizations/{organization_id}/images/` (201; 400, 403, 404, 409, 413) with its own `max_body_size`, `PUT .../images/order/` (200 with the whole list; 400) and `DELETE .../images/{image_id}/` (204; 404 for an image not in this organization's list), included by `make_organizations_router`. Decision 36's keywords: the registry's `Unit.make_web_routers` and the three units' functions take `document_upload_max_body_bytes` and `image_upload_max_body_bytes`, and `make_app` passes base's own values. `OrganizationsWebProvider` binds the three use cases, the upload built from `FileLimits.image_max_bytes` and `OrganizationSettings.IMAGES_MAX` (Decision 37).
  - RED: `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_organization_images.py`: 8 failed with 404 from the unmounted routes; the CSRF test already passed, since the CSRF check refuses a write before routing (`logs/plan12-step8g-red.log`).
  - GREEN: the same command, 9 passed (FIL.D2.OM.J1.A1: 3/3 (BI); A3: 2/2; A4: 1/1; FIL.D5.AT.J2.A1: 2/2; FIL.D5.AT.J1.A3, FIL.D5.AT.J2.A2: 1/1 each) (`logs/plan12-step8g-green.log`).
  - `make check` then named, on purpose: the two other callers of `make_web_routers` (`test_modules.py`'s router test and its `FakeUnit`, and the sanity tests' `conftest.py`), each given the keywords; `test_container_bindings.py` (the three use cases on the web app, `UploadOrganizationImage` absent from `/public`); Organizations' own `test_providers.py` (the three use cases, and shared's `FileStorage`, `FileInspector` and `FileLimits` in its stand-in base provider); and the sanity test that every request body shows an example, so the reorder body gained one. The cookie app's snapshot was regenerated: 501 lines added, the three routes and their schemas, none removed; the public API's is unchanged (`logs/plan12-step8g-snapshot-diff.log`). Then `make check`: 1472 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step8g-make-check.log`).
  - `make_app`'s call to the units changed, which is the app's wiring: the full `make test-docker` runs at the end of Step 8.
- **Decision 38 (the human maintainer, 2026-12-26): the query use cases attach an organization's images after their main read** (Option 1, 8/10). The list comes from `SqlaOrganizationReader` and search from Postgres or Elasticsearch; none reads images, and none has `FileLinks`. So `OrganizationReader` gains one method, `images_for(organization_ids)`, one query by id in position order; `ListMyOrganizations` and `SearchMyOrganizations` (the public list reuses the first) call it after their main read and build each `url` through `FileLinks`, as the own profile does (Decision 34). The list's SQL and both search adapters stay as they are, and Elasticsearch never stores images. `UpdateOrganization` answers from the entity it holds, whose `images` it already loaded; `CreateOrganization` answers `[]`. Rejected: each reader and search adapter joining images into its own query (5/10: three places to keep in step, and storage keys in Elasticsearch's index), and images in the two lists only (3/10: breaks Decision 26, so one organization would look different by route).
- **Cycle 8h-1, the reader's `images_for`: done.** `StoredOrganizationImageQm` (an image's stored facts, its storage key included, for the use cases only) and `images_for(organization_ids)` on the `OrganizationReader` port; `SqlaOrganizationReader` answers it with one query for the whole page, in position order, keyed by organization, an organization without images left out, and an empty page asking nothing. The unit tests' `FakeOrganizationReader` gains the method.
  - RED: `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_sqla_organization_reader.py` failed with `ImportError: cannot import name 'StoredOrganizationImageQm' from 'app.modules.organizations.core.queries.ports.organization_reader'` (`logs/plan12-step8h1-red.log`).
  - GREEN: the same command, 15 passed, 2 of them new (FIL.D2.OM.J1.A2: 2/2 (BI)) (`logs/plan12-step8h1-green.log`). Then `make check`: 1472 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step8h1-make-check.log`).
- **Cycle 8h-2, `images` in the list and search answers: done.** `OrganizationQm` gains `images: list[OrganizationImageQm]` (an image's fields with its `url`, never its key); one helper, `with_images` (`core/queries/organization_images.py`), asks `images_for` for the whole page and turns each key into a link through `FileLinks`. `ListMyOrganizations` (both apps) takes `FileLinks`; `SearchMyOrganizations` takes the reader and `FileLinks`. The list's SQL and both search adapters set `images=[]`, filled by the use case. The test fakes and helpers are in `organization_factories.py`.
  - RED: `uv run pytest tests/modules/organizations/unit/core/queries/test_list_my_organizations.py tests/modules/organizations/unit/core/queries/test_search_my_organizations.py -v` failed with `ImportError: cannot import name 'OrganizationImageQm' from 'app.modules.organizations.core.queries.ports.organization_reader'` (`logs/plan12-step8h2-red.log`).
  - GREEN: the same command, 8 passed, 2 of them new (FIL.D2.OM.J1.A2: 2/2 (BU)) (`logs/plan12-step8h2-green.log`).
  - `make check` then named, on purpose: Organizations' `test_providers.py`, whose stand-in base provider gained `FileLinks`; and both OpenAPI snapshots, regenerated with their generator. Against their copies from before this cycle, each gains the `OrganizationImageQm` schema, `images` on `OrganizationQm`, and one line in each changed route's description, and loses nothing (`logs/plan12-step8h2-snapshot-cookie-diff.log`, `logs/plan12-step8h2-snapshot-public-diff.log`). Then `make check`: 1474 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step8h2-make-check.log`).
  - A journey test in `test_organization_images.py`: a member sees the Avengers' two images, whole and in order, in the list, in search and in `/public`'s list with an API key. It was written after the GREEN, so it passed at its first run; it proves the wiring, not the order of work.
  - `make test-docker-file path=tests/modules/organizations/integration/with_infra`: 152 passed, 4 skipped (Elasticsearch only) (`logs/plan12-step8h2-organizations-docker.log`). The Elasticsearch adapter changed too, so `make test-docker search=elasticsearch`: 62 passed, 1 skipped (`logs/plan12-step8h2-search-elasticsearch.log`).
- **Cycle 8h-3, `images` in the create and update answers: done.** `UpdateOrganizationResponse` gains `images`, built from the organization it already loaded, through `organization_image_response`, which now asks for the read-only `FileLinks` (the upload and the reorder still pass their `FileStorage`, which has the same `public_url`); `UpdateOrganization` takes `FileLinks`. `CreateOrganizationResponse` gains `images`, always `[]`. The answers' image is `OrganizationImageResponse`, the queries' `OrganizationImageQm`: the same fields twice in the OpenAPI document, because queries may not import commands.
  - RED: `uv run pytest tests/modules/organizations/unit/core/commands/test_update_organization.py tests/modules/organizations/unit/core/commands/test_create_organization.py -v`: 15 failed, the update tests with `TypeError: UpdateOrganization.__init__() got an unexpected keyword argument 'file_links'`, the create test with `KeyError: 'images'` (`logs/plan12-step8h3-red.log`).
  - GREEN: the same command, 23 passed, 2 of them new (FIL.D2.OM.J1.A2: 2/2 (BU)) (`logs/plan12-step8h3-green.log`). Updated on purpose: the unit test that pins the update answer exactly gains `"images": []`.
  - `make check` stopped first at one line too long, then failed only the cookie app's snapshot, regenerated with its generator: it gains `images` on the two answers and the `OrganizationImageResponse` schema, and loses nothing (`logs/plan12-step8h3-snapshot-diff.log`). Then `make check`: 1476 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step8h3-make-check.log`).
  - `make test-docker-file path="tests/modules/organizations/integration/with_infra/test_create_organization.py tests/modules/organizations/integration/with_infra/test_update_organization.py"`: 2 failed at first, the integration test that pins the update answer exactly, which gained `"images": []` on purpose; then 14 passed (`logs/plan12-step8h3-docker.log`).
- **The seed: done.** Organizations' `main/seed.py` gives the Avengers three images, in order: `avengers-logo.png` (blue, the logo), `avengers-tower.png` (green), `avengers-quinjet.png` (yellow), each a 512 by 512 PNG drawn by Pillow when the seed runs. Their fixed ids are `f2000000-0000-4000-8000-000000000001` to `…003`, the ids the reorder route's example body names. Their fixed keys are under `public/organizations/a0000000-0000-4000-8000-000000000001/images/`, the logo's being the plan's example, `Ub7Hn2qWc5LxDe0sGt4kRz8m.png`. Each file is saved through `FileStorage`, then added through `Organization.add_image` with `ORGANIZATION_IMAGES_MAX`; an image already there is skipped. Every other organization has none. No test of its own (Clause 8.4). `make check` passed: 1476 passed (`logs/plan12-step8-seed-make-check.log`).
- **Step 8 is done.**
- **Full Docker run at the end of Step 8 (2026-12-26),** which changed the app's wiring (cycle 8g's `make_web_routers`) and every organization load: `make test-docker` passed: 2022 passed, 32 skipped, then the 18 migration tests (`logs/plan12-step8-make-test-docker.log`). It took 44 minutes.

### Organization documents (D4)

**Step 9: an organization's documents** (FIL.D4.OM.J2.A1 to A3, FIL.D5.AT.J2.A1)
- Test: unit tests for the four use cases; integration `test_organization_documents.py`: a Member downloads, can't upload or delete (403); an outsider gets 404 on every route; peter-parker, a member of the X-Men and the Avengers, asking for an Avengers document under the X-Men gets 404; `uploaded_by_user_id` becomes `null` when its account is deleted.
- Production: `OrganizationDocument`, its mapping and migration, the use cases, routes and bindings.
- Seed: the Avengers get one PDF, uploaded by natasha-romanoff.
- **Cycle 9a, `UploadOrganizationDocument`: done (2026-12-26).** With it, `OrganizationDocument` (an id, its organization, `uploaded_by_user_id`, a `StoredFile` and `created_at`; base's `UserDocument` twin, with no rules of its own, so no test cycle of its own), its uuid7 id factory, and the `OrganizationDocumentRepository` port (`add`, `count_for_organization`). The use case needs ADMIN (`require_role`, whose returned caller is the uploader), locks the organization's row (`get_by_id(for_update=True)`), then follows `UploadMyDocument`: size, content, count, the file under `private/organizations/<id>/documents/`, the row, the commit, the file deleted if the commit fails. Its answer is a user document's fields plus `uploaded_by_user_id`. The fake repository is in `tests/modules/organizations/unit/core/commands/organization_documents/factories.py`, beside base's storage and inspector fakes and the images' organization and transaction fakes.
  - RED: `uv run pytest tests/modules/organizations/unit/core/commands/organization_documents/ -v` failed with `ModuleNotFoundError: No module named 'app.modules.organizations.core.commands.upload_organization_document'` (`logs/plan12-step9a-red.log`).
  - GREEN: the same command, 11 passed (FIL.D4.OM.J2.A1: 11/11 (BU); FIL.D5.AT.J1.A1, FIL.D5.AT.J1.A3, FIL.D5.AT.J2.A1: 1/1 each) (`logs/plan12-step9a-green.log`). Then `make check`: 1487 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step9a-make-check.log`).
- **Cycle 9b, `DeleteOrganizationDocument`: done.** The port gains `get_for_organization(document_id, organization_id)`, whose lookup includes the organization so another organization's document can never come back (Decision 1), and `remove`; `OrganizationDocumentNotFoundError` (404) joins Organizations' `core/common/organization_exceptions.py`, where the download query can reach it too. It needs ADMIN; the row is removed and committed, then the file deleted (Decision 17).
  - RED: `uv run pytest tests/modules/organizations/unit/core/commands/organization_documents/ -v` failed with `ModuleNotFoundError: No module named 'app.modules.organizations.core.commands.delete_organization_document'` (`logs/plan12-step9b-red.log`).
  - GREEN: the same command, 17 passed, 6 of them new (FIL.D4.OM.J2.A3: 6/6 (BU); FIL.D5.AT.J2.A1: 2/2) (`logs/plan12-step9b-green.log`). Then `make check`: 1493 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step9b-make-check.log`).
- **Cycle 9c, `ListOrganizationDocuments` and `DownloadOrganizationDocument`: done.** The query side's own port, `OrganizationDocumentReader` (`list_by_organization`, newest first; `get_download_for_organization`, the organization part of the lookup), with `OrganizationDocumentQm`, `ListOrganizationDocumentsQm` (no paging, at most 10) and `OrganizationDocumentDownloadQm` (inside the app only). Both queries need MEMBER (`require_role`: 404 for an outsider, before anything is read); the download then reads the bytes through `FileStorage.private_download`, as `DownloadMyDocument` does. One small cycle for both, since each is a few lines over Step 6's twins.
  - RED: `uv run pytest tests/modules/organizations/unit/core/queries/test_list_organization_documents.py tests/modules/organizations/unit/core/queries/test_download_organization_document.py -v` failed with `ModuleNotFoundError` for `list_organization_documents` and `download_organization_document` (`logs/plan12-step9c-red.log`).
  - GREEN: the same command, 8 passed (FIL.D4.OM.J2.A2: 8/8 (BU); FIL.D5.AT.J2.A1: 3/3) (`logs/plan12-step9c-green.log`). Then `make check`: 1501 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step9c-make-check.log`).
- **Cycle 9d, the documents in Postgres: done.** Organizations' `mappings/organization_document.py` (base's `user_documents` twin: the seven file columns from base's shared helper, `organization_id` indexed with `ON DELETE CASCADE`, `uploaded_by_user_id` with `ON DELETE SET NULL`, `created_at`), last in the module's `TABLE_MAPPINGS`; `SqlaOrganizationDocumentRepository` and `SqlaOrganizationDocumentReader`, base's twins with the organization in every lookup. The two tests that pin the mapped tables gain it on purpose (`test_mapped_tables.py`, `test_modules.py`).
  - RED: `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_sqla_organization_documents.py` failed with `ModuleNotFoundError: No module named 'app.modules.organizations.outbound.adapters.sqla_organization_document_reader'` (`logs/plan12-step9d-red.log`).
  - `make check` on the GREEN: it stopped first at one line too long in the new test, then 1501 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step9d-make-check.log`).
  - Migration: the human maintainer ran `make migration msg="add organization documents"`, which generated `alembic/versions/2026-12-26_030557_add_organization_documents.py` (revision `18bccded20c8`, parent `7a01e1c8b188`): the table, its two foreign keys (`organization_id` with `ON DELETE CASCADE`, `uploaded_by_user_id` with `ON DELETE SET NULL`), the unique `storage_key` and the `organization_id` index, nothing else. The stairway test passed, 19 of 19.
  - GREEN: the same `make test-docker-file` command, 7 passed (FIL.D4.OM.J2.A2: 2/2 (BI); FIL.D4.OM.J2.A1, A3, FIL.D5.AT.J2.A1, FIL.D6.SY.J1.A1, A2: 1/1 each) (`logs/plan12-step9d-green.log`). No organization load reads this table, so this cycle's own file is the run (Clause 8.6).
- **Cycle 9e, the four routes: done.** Organizations' `inbound/http/private_api/organization_documents.py`, base's `my_documents.py` twin: `GET` and `POST /api/v1/organizations/{organization_id}/documents/` (200; 201, 400, 403, 409, 413), `GET .../documents/{document_id}/download/` (an attachment with `nosniff`, through base's `file_download_response`) and `DELETE .../documents/{document_id}/` (204); each answer a document's fields, `uploaded_by_user_id` and its `download_url`; 404 for an outsider and for another organization's document. `make_organizations_router` takes Decision 36's `document_upload_max_body_bytes` for the upload route, passed on by the module's `make_web_routers`. `OrganizationsWebProvider` binds the repository, the reader and the four use cases, the upload built from `FileLimits`' two document limits.
  - RED: `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_organization_documents.py`: 4 failed with 404 from the unmounted routes; the CSRF test already passed, since the CSRF check refuses a write before routing (`logs/plan12-step9e-red.log`).
  - GREEN: the same command, 5 passed (FIL.D4.OM.J2.A1: 3/3 (BI); A2, A3: 1/1 each, in one journey test; FIL.D5.AT.J2.A1: 2/2; FIL.D5.AT.J1.A1, A3, FIL.D5.AT.J2.A2: 1/1 each) (`logs/plan12-step9e-green.log`).
  - `make check` stopped twice at too-long lines in the two new files' route tables, then failed only the cookie app's snapshot, regenerated with its generator: the four routes and their schemas added, no line removed (`logs/plan12-step9e-snapshot-diff.log`, and `logs/plan12-step9e-snapshot-removed-lines.log`, empty). Pinned on purpose: `test_container_bindings.py` (the six bindings on the web app, the upload and download absent from `/public`) and Organizations' `test_providers.py`. Then `make check`: 1509 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step9e-make-check.log`).
- **The seed: done.** Organizations' `main/seed.py` gives the Avengers one private PDF, `avengers-charter.pdf`, uploaded by natasha-romanoff, with the fixed id `f3000000-0000-4000-8000-000000000001` and the fixed key `private/organizations/a0000000-0000-4000-8000-000000000001/documents/Rc6Vb9Nm2Kj5Hg8Fd1Sa4Qw7.pdf`. Pillow draws the one-page PDF when the seed runs; the file is saved through `FileStorage`, then its row added; a row already there is skipped. Every other organization has none. No test of its own (Clause 8.4). `make check` passed: 1509 passed (`logs/plan12-step9-seed-make-check.log`).
- **Step 9 is done.** It changed Organizations' router and wiring, not the app's own (`make_app` and `make_web_routers` keep their shape since Decision 36), so the module's integration folder is the run (Clause 8.6, point 2): `make test-docker-file path=tests/modules/organizations/integration/with_infra`: 164 passed, 4 skipped (Elasticsearch only) (`logs/plan12-step9-organizations-docker.log`). The full `make test-docker` runs at the next core change or before the human checks.

### Files leave with their owner (D6)

**Step 10: deleting files with their owner** (FIL.D6.SY.J1.A1, FIL.D6.SY.J1.A2)
- Test: unit tests for `DeleteAccountFiles` and `DeleteOrganizationFiles` (each calls `delete_owner` with its owner's folder). Two journey tests, with Celery off so the handlers run inline: a user with a picture and a document deletes their account, and their folders are gone; an Owner deletes an organization with images and a document, and its folders are gone, while an organization document uploaded by a deleted user stays with its organization.
- Production: the two handlers (`"background"`; Decision 18); base's in `BASE_WEB_SUBSCRIPTIONS`, Organizations' in its `module.py`; shared's provider in the worker's providers.
- **Cycle 10a, base's `DeleteAccountFiles`: done (2026-12-26).** A `"background"` handler of `AccountDeletedEvent` (`core/common/events/handlers/delete_account_files.py`, beside `SyncAccountSearchIndex`) that calls `FileStorage.delete_owner("users/<user_id>")`, the folder the upload use cases put a user's files under. The shared `FakeFileStorage`'s `delete_owner` now records the folder instead of raising.
  - RED: `uv run pytest tests/base/unit/core/common/events/handlers/test_delete_account_files.py -v` failed with `ModuleNotFoundError: No module named 'app.base.core.common.events.handlers.delete_account_files'` (`logs/plan12-step10a-red.log`).
  - GREEN: the same command, 2 passed (FIL.D6.SY.J1.A1: 2/2 (BU)) (`logs/plan12-step10a-green.log`). Then `make check`: 1511 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step10a-make-check.log`).
- **Cycle 10b, Organizations' `DeleteOrganizationFiles`: done.** Its twin, a `"background"` handler of `OrganizationDeletedEvent` (raised by `DeleteOrganization` and with a last Owner's account) calling `delete_owner("organizations/<organization_id>")`.
  - RED: `uv run pytest tests/modules/organizations/unit/core/common/events/handlers/test_delete_organization_files.py -v` failed with `ModuleNotFoundError: No module named 'app.modules.organizations.core.common.events.handlers.delete_organization_files'` (`logs/plan12-step10b-red.log`).
  - GREEN: the same command, 2 passed (FIL.D6.SY.J1.A2: 2/2 (BU)) (`logs/plan12-step10b-green.log`). Then `make check`: 1513 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step10b-make-check.log`).
- **Cycle 10c, the wiring: done.** `BASE_WEB_SUBSCRIPTIONS` subscribes `DeleteAccountFiles` to `AccountDeletedEvent` after the search index's handler; Organizations' `WEB_SUBSCRIPTIONS` subscribes `DeleteOrganizationFiles` to `OrganizationDeletedEvent` the same way. The web app binds them in `CoreProvider` (appended, Clause 10.1(e)) and `OrganizationsWebProvider`; the worker in `WorkerProvider` and `OrganizationsWorkerProvider`. Shared's `WORKER_PROVIDERS` gains `SharedStorageProvider`, and the worker's container loads `StorageSettings`.
  - What the code taught: the test app queues `"background"` handlers in the outbox, as production does with Celery on, so the two journey tests deliver the queued row with the worker's own code (`_dispatch`), as `test_delete_my_account.py` does for its email, rather than with Celery off as this step first said. In the tests `_dispatch` runs on the test app's container; the worker's own bindings are pinned by `test_container_bindings.py`.
  - RED: `make test-docker-file path="tests/base/integration/with_infra/account/test_account_files_deletion.py tests/modules/organizations/integration/with_infra/test_organization_files_deletion.py"`: 2 failed, each finding no queued file-deletion handler in the outbox (`StopIteration`), the deletion having staged only the search index's (`logs/plan12-step10c-red.log`).
  - GREEN: the same command, 2 passed (FIL.D6.SY.J1.A1, A2: 1/1 (BI) each) (`logs/plan12-step10c-green.log`).
  - `make check` then failed 18 tests, each on purpose: `test_container_bindings.py` (the worker's container now needs `StorageSettings`; the two handlers on the web app and the worker, `FileStorage` on the worker; the web app's subscriptions) and `test_modules.py` (the web subscriptions, shared's worker providers, and the no-modules registry test's settings, since base's handler reaches shared's storage). Each was updated. Then `make check`: 1518 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step10c-make-check.log`). `test_delete_my_account.py`'s outbox rows gain `DeleteAccountFiles` on purpose.
- **Step 10 is done.**
- **Full Docker run at the end of Step 10 (2026-12-26),** which changed core infrastructure (base's subscriptions, `CoreProvider`, the worker's container and its providers) after Step 9's module changes: `make test-docker` passed: 2078 passed, 32 skipped, then the 19 migration tests (`logs/plan12-step10-make-test-docker.log`). It took 43 minutes, with the human maintainer's frontend stack running beside it.

### AWS S3 and Cloudflare R2 (D7)

**Step 11: the S3 adapter** (FIL.D7.OP.J1.A1, FIL.D3.US.J2.A3)
- First, from the official documentation: whether R2 needs boto3's checksums off (Decision 19), and how boto3 makes a presigned GET.
- The human maintainer installs boto3, and moto as a development dependency, each pinned with `==`.
- Test: Step 2's shared set against `S3CompatibleFileStorage` under moto's `mock_aws`: public and private keys land in their own buckets; `private_download` gives a link that expires after the configured seconds; a private object stores its `Content-Type` and `Content-Disposition`; `delete_owner` removes every key under a folder, in batches. The settings: `STORAGE_BACKEND=s3`, each `STORAGE_S3_*` read, a missing bucket, key or public base URL refused at start-up.
- Production: `S3CompatibleFileStorage`; `"s3"` added to `STORAGE_BACKEND`; the S3 settings; `env.example` (placeholders only; the keys go in `.secrets`); the provider's choice.
- **The documentation, read first (2026-12-26):**
  - **R2 and boto3's checksums: not stated.** Cloudflare's own boto3 page configures the client with `endpoint_url="https://<ACCOUNT_ID>.r2.cloudflarestorage.com"` and `region_name="auto"`, and no `Config(...)` at all; it says nothing about checksums (https://developers.cloudflare.com/r2/examples/aws/boto3/). R2's API page lists checksum algorithms (CRC32, CRC32C, CRC64NVME, SHA1, SHA256) under "Checksum Types", but its PutObject row names no `x-amz-checksum-*` header (https://developers.cloudflare.com/r2/api/s3/api/#implemented-object-level-operations). botocore's `Config` takes `request_checksum_calculation` and `response_checksum_validation`, each `when_supported` or `when_required` (https://docs.aws.amazon.com/botocore/latest/reference/config.html). **Taken on autopilot, reopenable:** the adapter sets both to `when_required`, so a checksum is sent only where an operation requires one, which AWS and R2 both accept, as Zulip's `S3_SKIP_CHECKSUM` and Mastodon's settings do for non-AWS providers (Decision 19). Whether R2 would accept boto3's default stays **a check at Step 12**, on a real bucket.
  - **A presigned download link:** `generate_presigned_url("get_object", Params={"Bucket": …, "Key": …}, ExpiresIn=seconds)` (https://docs.aws.amazon.com/boto3/latest/reference/services/s3/client/generate_presigned_url.html). boto3 may sign it with the old Signature Version 2 in some regions unless `signature_version="s3v4"` is set (same page), and R2 needs Signature Version 4 (Decision 10), so the client sets it. R2 presigns GET, HEAD, PUT and DELETE, from 1 second to 7 days (https://developers.cloudflare.com/r2/api/s3/presigned-urls/#supported-operations).
  - **The other calls:** `put_object(Bucket, Key, Body, ContentType, ContentDisposition)` (https://docs.aws.amazon.com/boto3/latest/reference/services/s3/client/put_object.html); R2 keeps both headers as "System Metadata" on PutObject. `delete_objects(Bucket, Delete={"Objects": [{"Key": …}], "Quiet": True})`, "up to 1,000 keys" per request (https://docs.aws.amazon.com/boto3/latest/reference/services/s3/client/delete_objects.html), so `delete_owner` deletes in batches of 1,000; R2 implements DeleteObjects and ListObjectsV2 with `prefix` and `continuation-token` (R2's API page). The `list_objects_v2` paginator lists every key under a `Prefix` (https://docs.aws.amazon.com/boto3/latest/reference/services/s3/paginator/ListObjectsV2.html). Clients "are generally thread-safe" but can't be shared across processes (https://docs.aws.amazon.com/boto3/latest/guide/clients.html#multithreading-or-multiprocessing-with-clients): one per process, as Decision 19 says.
  - **moto:** `mock_aws` intercepts boto3's requests inside the test process, with no server (https://docs.getmoto.org/en/latest/docs/getting_started.html), and needs dummy keys and the client made after the mock starts. Its S3 page doesn't mention presigned links, so the tests check the link's own parts (its bucket, key and `X-Amz-Expires=60`) rather than fetching it.
  - **Versions** (PyPI, 2026-12-26): boto3 1.45.8 (Apache-2.0, https://pypi.org/project/boto3/), moto 5.2.7 with its `s3` extra (Apache-2.0, https://pypi.org/project/moto/). No type stubs are needed: mypy here ignores a library's missing types (`ignore_missing_imports = true` in `pyproject.toml`).
- **Installed (2026-12-26):** the human maintainer ran `uv add --dev "moto[s3]==5.2.7"` and `uv add "boto3==1.45.8"`; `pyproject.toml` pins `boto3==1.45.8` in `dependencies` and `moto[s3]==5.2.7` in the `dev` group. The first command alone brought boto3 in only as moto's own requirement, which production installs leave out, so the second made it the app's.
- **Cycle 11a, a download that redirects: done.** The S3 adapter answers a private download with a link, not bytes, so the routes come first. The port gains `DownloadLink(url)` beside `FileContent`, and `private_download` answers either; `DownloadMyDocument` and `DownloadOrganizationDocument` pass either through; base's `file_download.py` gains `private_file_response`, which both download routes now call: bytes as the attachment, as before, or a 307 to the link (Decision 16). The owner or membership is checked first, so a link never reaches anyone else. `LinkFileStorage` (`tests/base/integration/with_infra/link_file_storage.py`) stands in for the S3 adapter through `it_di_overrides`.
  - RED: `make test-docker-file path="tests/base/integration/with_infra/account/test_my_document_download_link.py tests/modules/organizations/integration/with_infra/test_organization_document_download_link.py"` failed with `ImportError: cannot import name 'DownloadLink' from 'app.base.core.common.ports.file_storage'` (`logs/plan12-step11a-red.log`).
  - GREEN: the same command, 3 passed (FIL.D3.US.J2.A3, FIL.D4.OM.J2.A2: 1/1 (BI) each; FIL.D5.AT.J2.A1: 2/2) (`logs/plan12-step11a-green.log`). Then `make check`: 1518 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step11a-make-check.log`); the disk downloads' own tests, `make test-docker-file path="tests/base/integration/with_infra/account/test_my_documents.py tests/modules/organizations/integration/with_infra/test_organization_documents.py"`: 17 passed (`logs/plan12-step11a-disk-downloads.log`).
- **Cycle 11b, `S3CompatibleFileStorage`: done.** In shared's `outbound/adapters/s3_compatible_file_storage.py`, with `make_s3_client(endpoint_url, region, access_key_id, secret_access_key)`: Signature Version 4, checksums only where required (the documentation notes above), and no endpoint for AWS. A key's first part picks the bucket and the rest is the object's key; `save` stores the type, and a private file's `Content-Disposition: attachment`, on the object; `delete_owner` lists the owner's prefix in both buckets and deletes in batches of 1,000, refusing a folder that is empty or holds an empty, `.` or `..` part, since an empty prefix would match a whole bucket; `public_url` is `STORAGE_S3_PUBLIC_BASE_URL` plus the rest of the key; `private_download` answers a presigned `DownloadLink` valid for the configured seconds. Every boto3 call runs through `asyncio.to_thread`.
  - What the code taught: Step 2's plan to share one set of test cases between the two backends was dropped. They answer a private download differently (bytes or a link) and keep files differently (folders or buckets), so each adapter's tests state the same rules in their own terms. The attachment header's few lines are duplicated from base's `file_download_response`, which shared may not import (the `outbound-not-base-inbound` contract).
  - RED: `uv run pytest tests/shared/unit/outbound/adapters/test_s3_compatible_file_storage.py -v` failed with `ModuleNotFoundError: No module named 'app.shared.outbound.adapters.s3_compatible_file_storage'` (`logs/plan12-step11b-red.log`).
  - GREEN: the same command, 14 passed, under moto's `mock_aws` (FIL.D7.OP.J1.A1: 14/14 (BU); FIL.D5.AT.J1.A2: 4/4; FIL.D3.US.J2.A3, FIL.D5.AT.J2.A1, FIL.D6.SY.J1.A1: 2/2 each; FIL.D1.US.J1.A1, FIL.D3.US.J2.A4, FIL.D7.OP.J1.A2: 1/1 each) (`logs/plan12-step11b-green.log`). Then `make check` stopped at one line too long, then passed: 1532 passed, 13 contracts kept, mypy found no issues, the adapter 97% covered (the non-ASCII download name's branch is the one line left) (`logs/plan12-step11b-make-check.log`).
- **Cycle 11c, the S3 settings and the choice of adapter: done.** `StorageSettings.BACKEND` takes `"local"` or `"s3"`, and gains `SIGNED_URL_TTL_S` (60) and the `S3_` settings: `ENDPOINT_URL` (empty, AWS itself), `REGION` (`us-east-1`, a real AWS region that R2 ignores), the two buckets, `PUBLIC_BASE_URL` and the two keys (empty). Shared's `SharedStorageProvider` and `SharedFileLinksProvider` build the adapter `STORAGE_BACKEND` names (`_file_storage_for`), so an image's link always points where the file is. `load_storage_settings` raises `MissingStorageSettingsError` when `s3` is chosen with an empty bucket, public address or key, naming every one and never a value (plan 17, Decision 89); the loader is where every program reads these settings. `env.example` gains the TTL and the non-secret S3 settings, empty, and says the keys go in `.secrets`.
  - RED: `uv run pytest tests/base/unit/main/config/test_loader.py tests/shared/unit/main/ioc/test_providers.py -v -k "s3 or download_link"` failed with `ImportError: cannot import name 'MissingStorageSettingsError' from 'app.base.main.config.loader'` (`logs/plan12-step11c-red.log`).
  - GREEN: the same command, 4 passed (FIL.D7.OP.J1.A1: 4/4 (BU)) (`logs/plan12-step11c-green.log`). Then `make check`: 1536 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step11c-make-check.log`).
- **Cycle 11d, `/files/` on disk only: done.** `make_app` mounts the public files route only with `STORAGE_BACKEND=local` (Decision 15): on S3 or R2 the public bucket's address serves pictures, so the app keeps no route of its own.
  - RED: `make test-docker-file path=tests/base/integration/with_infra/files/test_public_files_on_s3.py`: 1 failed, the app built with `STORAGE_BACKEND=s3` still serving a picture from its local folder (200) (`logs/plan12-step11d-red.log`).
  - GREEN: `make test-docker-file path=tests/base/integration/with_infra/files`, the disk route's tests with it: 5 passed (FIL.D7.OP.J1.A1: 1/1 (BI); FIL.D1.US.J1.A2: 2/2; FIL.D5.AT.J1.A2, FIL.D5.AT.J2.A1: 1/1 each) (`logs/plan12-step11d-green.log`). Then `make check`: 1536 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step11d-make-check.log`).
- **Step 11 is done.** `make_app`, the app's wiring, and base's `FileStorage` port changed, so the full `make test-docker` closed it (2026-12-26): 2100 passed, 32 skipped, then the 19 migration tests (`logs/plan12-step11-make-test-docker.log`). It took 51 minutes, with the human maintainer's frontend stack running beside it.

**Step 12: trying the S3 path for real** (FIL.D7.OP.J1.A2; Decision 20)
- Research first: the development S3 servers that could be bundled (MinIO's current distribution, LocalStack, others), and whether R2 can make only part of a bucket public (Decision 11).
- The agent brings the findings to the human maintainer as a decision: bundle one under its own Compose profile, with its console as the dashboard, or document running human check 10 on a real AWS or R2 bucket.
- **The research (2026-12-26):**
  - **MinIO:** its repository was archived on 2026-04-25 as no longer maintained, source only, its console split out; not offered.
  - **moto's server mode:** the official image `motoserver/moto` is "a local in-memory instance of AWS" (https://hub.docker.com/r/motoserver/moto), so every file vanishes on a restart; by default "moto will never perform any authentication at all" (https://docs.getmoto.org/en/latest/docs/iam.html); its dashboard is at `/moto-api/` (https://docs.getmoto.org/en/latest/docs/server_mode.html#dashboard), but whether it shows buckets, and whether it refuses a bad or expired presigned link, isn't stated.
  - **SeaweedFS** (Apache-2.0): one container, `weed mini`, keeps its data on a volume (https://github.com/seaweedfs/seaweedfs/wiki/Quick-Start-with-weed-mini#run-with-docker); one bucket can be public and another private (https://github.com/seaweedfs/seaweedfs/wiki/S3-Bucket-Policies#public-read-access); a file browser on port 8888; whether it refuses a bad or expired presigned link isn't stated.
  - **LocalStack:** what the reference SaaS project uses: `localstack/localstack:2.3.0` on port 4566 with dummy keys, one bucket made by a boto3 script, the app reaching it at `http://localstack:4566` and browsers at `localhost:4566`, and no check of presigned links. The current image needs an auth token, `LOCALSTACK_AUTH_TOKEN` (https://docs.localstack.cloud/aws/getting-started/auth-token/); its free "Hobby" plan is "For hobbyists & other non-commercial usage" (https://localstack.cloud/pricing). With `S3_SKIP_SIGNATURE_VALIDATION=0` it refuses a presigned link with a wrong signature or a passed expiry, 403 (https://docs.localstack.cloud/aws/services/s3/#pre-signed-urls). Default keys `test` and `test` (same page, "Signature validation"). Health at `/_localstack/health`, and scripts in `/etc/localstack/init/ready.d/` run once it is ready (https://docs.localstack.cloud/aws/capabilities/config/initialization-hooks/). `localhost.localstack.cloud` and its subdomains resolve to `localhost` "using a public DNS entry by LocalStack unless your router has DNS rebind protection enabled" (https://docs.localstack.cloud/aws/customization/networking/dns-server/). IAM enforcement is off by default, so "all APIs can be accessed without authentication" (https://docs.localstack.cloud/aws/developer-tools/security-testing/iam-policy-enforcement/).
  - **Not stated, so checks for later:** whether LocalStack's web app (https://app.localstack.cloud) browses a local instance's buckets on the free plan; whether R2 can make only part of a bucket public (Decision 11).
- **Decision 39 (the human maintainer, 2026-12-26): LocalStack, as an optional development service,** the reference SaaS project's choice. The human maintainer made the free account; the token goes in `.secrets`. Its link checks are on, so a forged or expired download link fails locally as it will on AWS. Because the free plan is non-commercial, a commercial fork keeps it off (disk locally, real buckets for S3) or buys a plan. Rejected: no local server (6/10 on reflection: the app's own S3 wiring would first be tried against real buckets, against Clause 8.8(b)'s "simulated first"), SeaweedFS (8/10 before LocalStack was chosen: keeps its data and has a file browser, but its link checks are unproven), and moto's server mode (4/10: files lost on a restart, no checks).
- **Decision 40 (the human maintainer, 2026-12-26): one switch, `LOCALSTACK_ENABLED`** (Option 1, 8/10), `false` in `env.example`. Set to `true` in `.secrets`, `scripts/makefile/docker_env.sh` starts the `localstack` profile and appends LocalStack's S3 settings last in `.env`, so they win, as it already appends `COMPOSE_PROFILES`. Development only. Rejected: copying seven settings by hand, the container started when the endpoint matches LocalStack's address (5/10), and a separate compose file outside `make upd` (4/10).
  - **One address for the app and the browser:** `http://s3.localhost.localstack.cloud:4566`, path-style. On the host it resolves to `localhost` through LocalStack's public DNS; inside Docker a network alias on the `localstack` service gives the same name to the container. A presigned link is signed for its host, so a link signed for a name only Docker knows would fail in a browser.
  - **What it can't show,** left to the real buckets before the human checks: that the private bucket is closed (LocalStack lets anyone read any bucket by default), R2's own behaviour, and a router that blocks LocalStack's public DNS.
- **Cycle 12a, a path-style link at the endpoint's own host: done.** A test that, with an endpoint set, the presigned link keeps the endpoint's host and puts the bucket in the path. It passed on its first run (`uv run pytest tests/shared/unit/outbound/adapters/test_s3_compatible_file_storage.py -v -k path_style`, 1 passed, `logs/plan12-step12a-red.log`): boto3 already does so at a custom endpoint, so it pins that and changes no code.
- **Cycle 12b, the `localstack` service and its switch: done.** `docker-compose.yml` gains `localstack` (profile `localstack`, `localstack/localstack:2026.12.2`, S3 only, the token from `.secrets`, `S3_SKIP_SIGNATURE_VALIDATION=0`, `127.0.0.1:4566:4566`, the alias `s3.localhost.localstack.cloud`, LocalStack's own health check); `scripts/localstack/create_buckets.py` makes the two buckets once LocalStack is ready, with Python's standard library only; `scripts/makefile/docker_env.sh` reads `LOCALSTACK_ENABLED`, refuses it outside development, adds the profile and appends the S3 settings last; `env.example` gains `LOCALSTACK_ENABLED=false`. No bucket policy is set, since LocalStack wouldn't enforce it.
  - RED: `uv run pytest tests/base/unit/main/test_docker_compose_localstack.py tests/base/unit/main/test_docker_env_localstack.py tests/base/unit/main/test_docker_compose_ports.py -v`: 9 failed (no `localstack` service, no profile or settings written, production not refused, port not found); the "off" case passed, as it should (`logs/plan12-step12b-red.log`). A first run failed the "off" case for the wrong reason, the test's `env.example` lacking settings the script already reads; the test now supplies them.
  - GREEN: the same command, 14 passed (FIL.D7.OP.J1.A1: 10/10 (BU); FIL.D5.AT.J2.A1: 1/1) (`logs/plan12-step12b-green.log`). Then `make check` stopped at one long line in the test, then passed: 1547 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step12-make-check.log`).
  - The service is behind a profile the test stack never starts, so no Docker test runs it; the full `make test-docker` before the human checks covers the Compose file, and the simulated human checks try LocalStack itself.
- **Decision 41 (the human maintainer, 2026-12-26): `STORAGE_BACKEND` names the provider: `local`, `aws`, `r2` or `s3-compatible`** (Option 1, 8/10). Before it, `s3` meant AWS when `STORAGE_S3_ENDPOINT_URL` was empty and R2 or another service when it was filled, which the human maintainer found unintuitive, and which let an endpoint left over from R2 send AWS keys to Cloudflare, or an R2 set-up with no endpoint send R2 keys to AWS, failing only at the first upload. Still one adapter (Decision 10). Start-up now refuses `aws` with an endpoint, and `r2` or `s3-compatible` without one; `r2` always signs for R2's region, `auto`; LocalStack is `s3-compatible`. Rejected: keeping `s3` with a better explanation (5/10), and a second setting, `STORAGE_S3_PROVIDER` (6/10: two settings to keep in step).
- **Cycle 12c, the provider named: done.** `StorageSettings.BACKEND` takes the four values; `load_storage_settings` checks each provider's endpoint, with the new `ConflictingStorageSettingsError` beside `MissingStorageSettingsError`; shared's `_file_storage_for` builds the S3 adapter for any of the three, with `auto` for R2; `docker_env.sh` writes `s3-compatible` for LocalStack; `env.example`, the wiki and the privacy page say the new names. At the human maintainer's request the wiki page gains step-by-step set-up for AWS and R2 (where to click, the secrets shown only once, regions and jurisdictions), each fact cited from AWS's or Cloudflare's documentation; two weren't stated there and are marked so on the page: that a new AWS bucket starts with "Block public access" on, and the names of `s3:PutObject`, `s3:GetObject` and `s3:ListBucket` in the least-privilege policy, which the real-bucket check proves.
  - RED: `uv run pytest tests/base/unit/main/config/test_loader.py tests/shared/unit/main/ioc/test_providers.py tests/base/unit/main/test_docker_env_localstack.py -v -k "storage or s3 or r2 or aws or endpoint or localstack or on_it"` failed with `ImportError: cannot import name 'ConflictingStorageSettingsError' from 'app.base.main.config.loader'` (`logs/plan12-step12c-red.log`).
  - GREEN: the same command. Its first run failed 5 storage loader tests on the human maintainer's own `.env`, whose `STORAGE_BACKEND` was still the old `s3` and whose S3 values filled what the tests expected empty: those tests read the project's `.env`. An autouse fixture in `test_loader.py` now leaves `.env` out of `StorageEnvConfig`, so every storage test sets exactly what it tests. Then 20 passed (`logs/plan12-step12c-green.log`). Updated on purpose: the R2 provider test (the region `auto`), the public-files test and the LocalStack switch test (the new names). Then `make check` stopped at mypy on a `**dict` of settings in the provider tests, rewritten with `model_copy`, then passed (`logs/plan12-step12c-make-check.log`).
- **Step 12 is done.**
- **Full Docker run after Steps 12 and 13 (2026-12-26):** `make test-docker` passed: 2111 passed, 32 skipped, then the 19 migration tests; no story short of its count (`logs/plan12-final-make-test-docker.log`). The app tests took 45 minutes, with the human maintainer's frontend stack running beside them. Decision 41 came after it.
- **Full Docker run after Decision 41 (2026-12-26),** which changed the storage settings every program loads, the last run before the human checks (Clause 8.6's note). The first attempt failed, 59 failed and 64 errors, nearly all `STORAGE_BACKEND` refusing the old `s3`: the agent started it before the human maintainer had changed `.secrets`, which the test stack's `.env` is built from (`logs/plan12-final2-make-test-docker.log`). Its background job reported exit 0, the code of the line writing make's code into the log, not make's own; the log said `exit 2`. Re-run once `.secrets` was changed: `make test-docker` passed: 2117 passed, 32 skipped, then the 19 migration tests, `exit 0`, and no story short of its count (`logs/plan12-final3-make-test-docker.log`). The stories file's counts are copied from this run.
- **The simulated human checks (2026-12-26 and 2026-12-29),** run by the agent as the human maintainer would, before handing them over, each recorded with `script` in `logs/plan12-sim-check*.log` (replay with `scriptreplay --divisor 4 --log-timing <name>.timing <name>.log`). Checks 1 to 6 passed on the disk, and check 7 on LocalStack, AWS S3 (`af-south-1`) and Cloudflare R2, after the fixes below. The files check 7 uploads are left in each real bucket, under `users/e0000000-0000-4000-8000-000000000006/`, with the seed's files at their fixed keys. On both real providers the private bucket refuses a plain request with no signature (AWS 403, R2 400), which LocalStack can't show (Decision 40).
  - **Trimmed and run again (2026-12-29),** at the human maintainer's request that the checks repeat no test unless a story needs it, and that every command be easy to read. Removed, 13 steps: another user's 404 for a document (check 1), a second picture's 409 (check 2), a Member's 403 and an outsider's 404 on an image (check 4) and a Member's 403 on a document (check 5), all proven by the integration tests; check 5's cross-organization 404 stays as FIL.D5.AT.J2.A1's human check. Every `curl` now has its method and URL on the first line and each option on its own line, and every long Python or JSON argument is split over lines. A script took each shell block out of this plan and ran it as written (`logs/plan12-sim2-*.log`, replay as above): checks 1 to 6 passed on the disk, and check 7 on LocalStack, AWS and R2, except R2's step 7.12 (below), whose new fallback then passed. Two faults in the written steps were found and fixed: check 7's switch to AWS or R2 left Setup step 1's lower `STORAGE_BACKEND=local` in force, and step 7.12's "wait a few minutes" did not help on R2. What the buckets hold afterwards: `logs/plan12-sim2-bucket-listing.log`.
  - **Steps folded together and run again (2026-12-29),** at the human maintainer's question whether any fat was left, and under the new `AGENTS.md` Clause 9.10, which the human maintainer added the same day. 118 blocks became 58, with nothing a story needs removed: each login's three commands share one block; Setup makes the four test files once, instead of each check making its own; an action and the request that proves it share a block (an upload and the id it returns, a download and its byte comparison, a delete and the list after it); check 6 shows both stories with one deletion, kitty's account with the organization she alone owns (`delete_sole_owned`), so natasha's login and the separate organization delete go; check 7 runs once, on the backend the human maintainer chooses; and its changed-signature step goes, since the signature is checked by the provider, not the app, and step 7.11 already shows the private bucket refusing a request with none. Peter's list after the reorder stays: in cycle 8c the reorder's own answer was right while the rows kept the old order. A script took each shell block out of this plan and ran it as written (`logs/plan12-sim3-*.log`): Setup and checks 1 to 6 passed on the disk, and check 7 on LocalStack, AWS and R2, R2's step 7.6 through its fallback, as the plan says.
  - **The human maintainer's first run (2026-12-30) met what the simulation couldn't:** check 1.5 answered `401`, 7 minutes after 1.4, because a login ends after 5 idle minutes and a script takes seconds per step. Setup step 1 now sets `SESSION_TTL_MIN=60`.
  - **The human maintainer's run passed (2026-12-30):** Setup and checks 1 to 6 on the disk, then check 7 on AWS S3, each result as its Expect line says. Switching `.secrets` to AWS cost two tries (the provider's `STORAGE_S3_*` lines left commented out, then `LOCALSTACK_ENABLED=true` beside `STORAGE_BACKEND=aws`), and the R2-only block of step 7.6 was run on AWS, where its `dig` answered an alias first. So check 7 now opens with a box giving each backend's exact `.secrets` lines, each step's results are split by backend, the R2-only block says to skip it on the others and keeps only address lines from `dig`, and a box before step 7.13 gives the lines that put the disk back. `env.example` now lists every name `.secrets` may set (`SESSION_TTL_MIN`, `STORAGE_S3_ACCESS_KEY_ID`, `STORAGE_S3_SECRET_ACCESS_KEY` and `LOCALSTACK_AUTH_TOKEN` were only in comments) and opens with what goes in `.secrets`.
  - **The pre-commit `make test-docker` (2026-12-30): 1 failed, 2121 passed, 32 skipped.** The failure was a test that depended on the developer's `.secrets`: the public API's fixture, `it_public_app` (`tests/base/integration/with_infra/api_keys/conftest.py`), built its app with storage settings read from `.env`, while the web app's used the test's own disk folder (`it_storage_settings`). With `.secrets` left on R2, the public list's picture links pointed at R2 and the web app's at `/files/`. The fixture now passes `it_storage_settings` too. With `.secrets` still on R2, `make test-docker-file path=tests/modules/organizations/integration/with_infra`: 166 passed, 4 skipped (`logs/plan12-public-app-storage-orgs.log`); `make test-docker-file path=tests/base/integration/with_infra/api_keys`: 53 passed (`logs/plan12-public-app-storage-api-keys.log`). Then, at the human maintainer's choice, the full `make test-docker` again: 2122 passed, 32 skipped, then the 19 migration tests passed; every `FIL` story's count matches the stories file (`logs/plan12-precommit-make-test-docker-2.log`).
  - **Found in plan 18's human checks (2026-12-31):** steps 2.3 and 7.5 saved the upload's answer to a file with `-o` and showed only its status code (and, in 7.5, its link), so the new picture was never seen whole (`AGENTS.md` Clauses 6.14 and 9.9). Both now print it with `| tee <file> | python3 -m json.tool`: shown whole and still kept, since the id and link are new each run and later steps read them from the file. 7.5's `echo` went, the link being in the answer. The agent ran Setup 4 and check 2 again on the disk (`logs/plan12-sim-check2-v2.log`): as expected. Step 7.5 needs a bucket and was not run again; its command is the same pipe as 2.3's.
  - **The first commit attempt (2026-12-30) failed the `typos` hook** on nine words neither `make check` nor `make test-docker` checks. Seven were reworded: "select-in loading" in two comments and two plan lines, "PNG pictures", and the accented test file name `café` became `résumé` in `test_stored_file_name.py` and `test_my_documents.py` (20 and 12 passed). SQLAlchemy's `lazy="selectin"` can't be reworded, so `pyproject.toml`'s `[tool.typos]` names it a word, by the human maintainer's exception to `AGENTS.md` Clause 7.10. Then `typos` over the repository found nothing (`logs/plan12-typos-repo-2.log`), and `make check` passed: 1558 (`logs/plan12-typos-make-check.log`). `AGENTS.md` Clause 8.6(d) now has the agent run the commit's own checks, spelling among them, before the human checks.
- **Decision 42 (the human maintainer, 2026-12-26): the disk storage lives on a named Docker volume, `file_storage`, at `/srv/storage`** (Option 1, 8/10). Found by the simulation: the image runs as `runner`, and Compose mounts the project folder over `/code`, which `runner` can't write, so with the default `STORAGE_BACKEND=local` the seed's first file failed and the app restarted in a loop; the tests never write to the real folder (`it_storage_settings` uses a temporary one). `app` and `worker` mount the volume and get `STORAGE_LOCAL_ROOT=/srv/storage`; one Dockerfile line makes the folder `runner`'s, which a new volume takes on. Files then sit where a deployment keeps data and survive `make down`; an operator lists them inside the `app` container, `docker compose -p <APP_SERVICE_NAME> exec -T app ls -R /srv/storage`. Rejected: `docker_env.sh` making `var/storage` writable by everyone (5/10: files only `sudo` can delete, and a weak default), and building `runner` with the developer's user number (6/10: a deeper change to the original author's Dockerfile, and a build setting per machine).
  - **Cycle 12d: done.** RED: `uv run pytest tests/base/unit/main/test_docker_compose_file_storage_volume.py -v`: 4 failed, the volume, the setting and the Dockerfile line not there yet (`logs/plan12-step12d-red.log`). GREEN: the same command, 4 passed (FIL.D7.OP.J1.A1: 4/4 (BU)) (`logs/plan12-step12d-green.log`). Then `make check`: 1557 passed (`logs/plan12-step12d-make-check.log`).
- **Cycle 12e, AWS download links at the bucket's regional host: done (2026-12-29).** Found by check 7 on the real `af-south-1` bucket: the download's presigned link answered 400, `AuthorizationQueryParametersError: the region 'af-south-1' is wrong; expecting 'us-east-1'`. boto3's default signs links for AWS's legacy global host, `<bucket>.s3.amazonaws.com`, which for a bucket in a region launched after 20 March 2019 "returns an HTTP 400 Bad Request error instead" (https://docs.aws.amazon.com/AmazonS3/latest/userguide/VirtualHosting.html#deprecated-global-endpoint). moto's tests couldn't show it. **Taken on autopilot, reopenable:** with no endpoint (`aws`), `make_s3_client` sets botocore's `addressing_style="virtual"` ("Addressing style is always virtual", https://docs.aws.amazon.com/botocore/latest/reference/config.html#botocore.config.Config), giving `<bucket>.s3.<region>.amazonaws.com`; with an endpoint (`r2`, `s3-compatible`) boto3's path-style link at the endpoint's host stays, as Decision 40 needs. Compared offline first for `af-south-1`, `eu-west-1`, `us-east-1` and LocalStack's endpoint. The rejected alternative, an explicit regional endpoint for AWS, gives a path-style link, which AWS calls a legacy form.
  - RED: `uv run pytest tests/shared/unit/outbound/adapters/test_s3_compatible_file_storage.py -v -k "regional_host or path_style"`: 1 failed, the host `example-private.s3.amazonaws.com`, and the path-style test passed (`logs/plan12-step12e-red.log`).
  - GREEN: `uv run pytest tests/shared/unit/outbound/adapters/test_s3_compatible_file_storage.py -v`: 16 passed (FIL.D3.US.J2.A3: 4/4 (BU); FIL.D7.OP.J1.A1: 16/16) (`logs/plan12-step12e-green.log`). Then `make check`: 1558 passed, 13 contracts kept, mypy found no issues (`logs/plan12-step12e-make-check.log`). Check 7 on AWS then passed (`logs/plan12-sim-check7-aws-2.log`).
- **What the real providers taught, beyond the code:**
  - **R2's endpoint must name the buckets' jurisdiction.** With `.eu.` in it, R2 answered `NoSuchBucket` for buckets created in the default location; the seed's first file failed and the app restarted in a loop (`logs/plan12-sim-check7-r2.log`, `logs/plan12-sim-app-log-r2.log`). Without `.eu.` both buckets were found, and check 7 passed on R2 (`logs/plan12-sim-check7-r2-2.log`).
  - **An `r2.dev` address may not resolve on the operator's network.** The home router answered with no address in two runs hours apart (2026-12-29), while Cloudflare's 1.1.1.1 and Google's 8.8.8.8 both gave one; fetched through Cloudflare's answer, the picture came back byte for byte. The network's DNS, not the app and not a passing cache, so step 7.12 carries a fallback fetch through Cloudflare's DNS. A deployment serves pictures from its own domain, never `r2.dev` (Decision 11).
  - **boto3's DEBUG lines write each request's `Authorization` header**, the access key ID and a signature, never the secret key, into the app's log at `APP_LOGGING_LEVEL=DEBUG` (`logs/plan12-sim-app-log-r2.log`). Against Clause 11.2's "a key from `.secrets`"; raised with the human maintainer as its own item.
- **Full Docker run after Decision 42 and cycle 12e (2026-12-29),** which changed Docker Compose, the Dockerfile and the S3 adapter, the last run before the human checks (Clause 8.6's note): `make test-docker` passed: 2122 passed, 32 skipped, then the 19 migration tests, `exit 0`, no story short of its count (`logs/plan12-final4-make-test-docker.log`). The stories file's counts are copied from this run.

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

The checks start here. They run once, all together, in order, at the end of the plan: checks 1 to 6 on the disk (`STORAGE_BACKEND=local`), check 7 once on S3, on the backend the human maintainer chooses: the bundled LocalStack, the real AWS buckets or the real R2 buckets. Each check is a journey; what the unit and integration tests already prove (the body size limits, every refusal's status code, each role on each route) is not repeated here, except where a story would otherwise have no human check: check 3's three refusals (FIL.D5.AT.J1.A1, FIL.D5.AT.J1.A3, FIL.D5.AT.J2.A2) and check 5's document asked for under the X-Men (FIL.D5.AT.J2.A1). Every check was first run by the agent, as written, against the running stack, and corrected where the real output differed (the simulated human checks in Step 12; `AGENTS.md` Clause 9.10). Each block is one step: an action and the request that proves it share a block, and its Expect line gives each output in order.

### Setup

1. In `.secrets`, set these five lines, each below every other line that sets the same name, since the last one wins (change any that are there; add those that aren't, at the end of the file):
   ```
   SEED_DB_WITH_TEST_DATA=true
   ```
   ```
   SESSION_TTL_MIN=60
   ```
   ```
   STORAGE_BACKEND=local
   ```
   ```
   LOCALSTACK_ENABLED=false
   ```
   ```
   OPEN_DASHBOARDS=
   ```
   - The seed fills the database with the superhero accounts, organizations and seeded files; `SESSION_TTL_MIN=60` lets a login go unused for 60 minutes instead of 5, since reading a step takes longer than a script does (the first human run met a `401` at check 1.5, 7 minutes after 1.4; remove the line after the checks); `local` keeps files on the disk, on the `file_storage` volume at `/srv/storage` inside the containers (Decision 42); LocalStack stays off until check 7; the empty `OPEN_DASHBOARDS` stops `make upd` opening the dashboards. Leave `LOCALSTACK_AUTH_TOKEN` and `CELERY_ENABLED=true` as they are.
2. Restart the stack:
   ```shell
   # SETUP 2: restart the stack: empty the database, migrate and seed
   make down
   make upd
   ```
   - `make down` **empties the database**, so `make upd` re-seeds it and the lists below are exact. It keeps the `file_storage` volume, where stored files live (Decision 42), so a folder may hold files from earlier runs (Clause 6.12); each step says which file it is about.
   - If it stops with `dependency failed to start: container …-db_pg-1 is unhealthy`, run the same block again.
3. Wait for the worker:
   ```shell
   # SETUP 3: the stack's containers (repeat until the worker is healthy)
   make ps
   ```
   Expect the `app` line `Up` and the `worker` line `(healthy)`; if not yet, run the same block again.
4. Make the four test files every check uploads, in one terminal, from the project's folder:
   ```shell
   # SETUP 4: make the test files
   printf '%%PDF-1.7\n%%a tiny test document\n' > /tmp/check-document.pdf
   printf 'I am only text, not a picture.\n' > /tmp/photo.jpg
   uv run python -c "from PIL import Image; \
     Image.new('RGB', (64, 48), 'red').save('/tmp/check-picture.png')"
   uv run python -c "import os; \
     from PIL import Image; \
     pixels = os.urandom(2048 * 1024 * 3); \
     Image.frombytes('RGB', (2048, 1024), pixels).save('/tmp/big-6mib.png')"
   ```
   - `printf` writes text into a file (`\n` a line break, `%%` one `%`; `>` puts it in the file): a 31-byte PDF, whose first bytes `%PDF-` make it one (Decision 14), and a text file named like a JPEG.
   - `uv run python -c "…"` runs Python with the project's Pillow; each ` \` joins the next line on, so Python sees one line. The first makes a 64 by 48 red PNG. The second makes a 2048 by 1024 PNG of random noise, which PNG can't shrink: about 6 MiB, over the 5 MiB image limit.
   - It prints nothing. The files stay in `/tmp` until the computer restarts; if a step says one is missing, run this block again.
5. **Logins.** Each check logs in every user it acts as, at its own start, in one block of three commands: a CSRF token for a fresh cookie file, the login, then a fresh token, because the login starts a new session (`docs/plans/17-security.md`, D2). Every request sends the cookie file with `-b` and saves into it with `-c`, so a renewed session cookie is kept. Uploads and deletes send the token in `X-CSRF-Token`; `GET`s need none. Run each check's blocks in one terminal, from the project's folder: later blocks use shell variables earlier ones set.

### Seeded data the checks use

- **wade-wilson** (`e0000000-0000-4000-8000-000000000006`, password `MaximumEffort2024!!!`): in no organization; no files.
- **natasha-romanoff** (`e0000000-0000-4000-8000-000000000013`, password `BlackWidow!!Red1`): the Avengers' Admin.
- **peter-parker** (`e0000000-0000-4000-8000-000000000011`, password `SpideySense2024!`): a Member of the Avengers and of the X-Men.
- **The Avengers** (`a0000000-0000-4000-8000-000000000001`): three 512 by 512 PNG pictures, in order: `avengers-logo.png` (blue, the logo, `f2000000-0000-4000-8000-000000000001`), `avengers-tower.png` (green, `…-000000000002`), `avengers-quinjet.png` (yellow, `…-000000000003`); one document, `avengers-charter.pdf` (`f3000000-0000-4000-8000-000000000001`), uploaded by natasha.
- **The X-Men** (`a0000000-0000-4000-8000-000000000002`): no files.

### Who may do what

- **A user's picture and documents:** only that user uploads, sees, downloads and deletes them; anyone with a picture's link opens it, with no login (Decision 15).
- **An organization's images:** an Owner or Admin adds, reorders and deletes; every member sees them in the organization's `images`; an outsider gets 404 (ORG.D1.US.J2.A1).
- **An organization's documents:** an Owner or Admin uploads and deletes; every member lists and downloads; an outsider gets 404.

### A user's own files (D1, D3, D5)

1. **My documents: upload under a name with a path, list it cleaned, see it on disk under a random name, download the same bytes, delete, and the file leaves the disk (201, 200, 200, 204).**

   **Why:** a user's private documents are theirs to upload, list, download and delete (FIL.D3.US.J2.A1, FIL.D3.US.J2.A2, FIL.D3.US.J2.A3, FIL.D3.US.J2.A4). Where a file is stored never comes from its name: `../../etc/passwd.pdf` is kept as `passwd.pdf`, only to show, and the file goes under a random name in wade's own folder (Decision 12; FIL.D5.AT.J1.A2), which the operator can list (FIL.D7.OP.J1.A2). The download is the uploaded bytes, unchanged (Decision 8). That another user gets 404 for wade's document is proven by the integration tests; check 5 shows the harder case, an organization's document asked for under another organization.

   **Acts on:** wade-wilson's documents (none at the start); the new document, kept in `$DOC_ID`.

   Log in as `wade-wilson`:
   ```shell
   # CHECK 1.1: log in as wade
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/wade-wilson.cookies \
     | jq -r .csrf_token)
   curl -sS -X POST http://localhost:8000/api/v1/account/login/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "wade-wilson", "password": "MaximumEffort2024!!!"}' \
     | python3 -m json.tool
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | jq -r .csrf_token)
   ```
   - The first command gets a CSRF token: `-sS` hides the progress bar but shows errors; `-c` starts a fresh cookie file; `| jq -r .csrf_token` takes the token out; `CSRF_TOKEN=$( … )` keeps it.
   - The second logs in: `-X POST` sends a POST; `-w '%{stderr}%{http_code}\n'` prints the status code on its own line; `-b` sends the cookie file and `-c` saves into it; `-H` adds a header; `-d` is the JSON body; `| python3 -m json.tool` prints the JSON one field per line.
   - The third gets a fresh token for the new session. The first and third print nothing.

   Expect `200` and wade's profile, `"username": "wade-wilson"`. **Prove** wade has no documents:
   ```shell
   # CHECK 1.2: wade's documents, before
   curl -sS http://localhost:8000/api/v1/account/documents/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | python3 -m json.tool
   ```
   Expect `200` and `{"documents": []}`. Upload the PDF under the name `../../etc/passwd.pdf`, keeping its id:
   ```shell
   # CHECK 1.3: wade uploads a PDF named ../../etc/passwd.pdf
   curl -sS -X POST http://localhost:8000/api/v1/account/documents/ \
     -o /tmp/check-1-upload.json \
     -w '%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -F "file=@/tmp/check-document.pdf;filename=../../etc/passwd.pdf;type=application/pdf"
   DOC_ID=$(jq -r .id /tmp/check-1-upload.json)
   ```
   - `-o` saves the answer to a file; `-w '%{http_code}\n'` prints the status code.
   - `-F "file=@…"` sends a multipart form, as a browser's file picker does, with the file's bytes in the field `file`; `filename=` is the name curl sends, as an attacker would; `type=` is the type it claims, which the app ignores.
   - `jq -r .id` reads the `id` out of the saved answer; `DOC_ID=$( … )` keeps it.

   Expect `201`. **Prove** it is stored: in wade's list under the cleaned name, and in his private folder under a random one:
   ```shell
   # CHECK 1.4: wade's documents and his private folder, after the upload
   curl -sS http://localhost:8000/api/v1/account/documents/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | python3 -m json.tool
   docker compose -p fast-api-clean-template exec -T app \
     ls -lt /srv/storage/private/users/e0000000-0000-4000-8000-000000000006/documents/
   ```
   - `docker compose -p fast-api-clean-template exec -T app` runs the command inside the running `app` container; `-p` names the stack (your `APP_SERVICE_NAME`); `-T` prints plainly, without a terminal's extra characters. The files live on the `file_storage` volume at `/srv/storage`, never in the project folder (Decision 42).
   - `ls -lt` lists the folder's files with their owner, size and time, newest first.

   Expect `200` and one document, whole: `"id"` the same as `$DOC_ID`, `"filename": "passwd.pdf"`, `"content_type": "application/pdf"`, `"size_bytes": 31`, a `sha256` (64 characters), `"width": null`, `"height": null`, `created_at`, and `"download_url": "/api/v1/account/documents/"` then the id and `/download/`; no `storage_key`, since where a file lives is never returned (Decision 9). Then one file, `31` bytes, owned by `runner`, with a random 24-character name ending `.pdf` (never `passwd.pdf`), `-rw-r--r--`: not executable. Download it and compare it with the file sent:
   ```shell
   # CHECK 1.5: wade downloads his document, byte for byte
   rm -f /tmp/check-document-downloaded.pdf
   curl -sS "http://localhost:8000/api/v1/account/documents/$DOC_ID/download/" \
     -D - \
     -o /tmp/check-document-downloaded.pdf \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies
   cmp /tmp/check-document.pdf /tmp/check-document-downloaded.pdf && echo "same bytes"
   ```
   - `rm -f` first removes a copy an earlier run left, so the comparison can only pass on this run's file.
   - `-D -` prints the status line and headers on the screen; `-o` saves the body to the file. The double quotes let the shell fill in `$DOC_ID`.
   - `cmp` compares two files byte by byte and prints nothing when they're the same; `&& echo "same bytes"` prints that only then.

   Expect `HTTP/1.1 200 OK`, `content-type: application/pdf`, `content-disposition: attachment; filename="passwd.pdf"` and `x-content-type-options: nosniff` (saved as a file, never opened in the app's pages: Decision 14), then `same bytes`. Wade deletes his document:
   ```shell
   # CHECK 1.6: wade deletes his document
   curl -sS -X DELETE "http://localhost:8000/api/v1/account/documents/$DOC_ID/" \
     -o /dev/null \
     -w '%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN"
   ```
   - `-X DELETE` sends a DELETE; `-o /dev/null` drops the empty body.

   Expect `204`. **Prove** it is gone, from the list and from the disk:
   ```shell
   # CHECK 1.7: wade's documents and his private folder, after the delete
   curl -sS http://localhost:8000/api/v1/account/documents/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | python3 -m json.tool
   docker compose -p fast-api-clean-template exec -T app \
     ls -lt /srv/storage/private/users/e0000000-0000-4000-8000-000000000006/documents/
   ```
   Expect `200` and `{"documents": []}`, then `total 0` and no file: the row was removed, then the file deleted (Decision 17).

2. **My picture: upload, see it in my profile, open its link with no login, byte for byte; delete, and its link stops working (201, 200, 200, 204, 404).**

   **Why:** a user's picture is the `images` field of their own profile, at most one, which the tests prove (Decision 26; FIL.D1.US.J1.A1). It is public: anyone with its link opens it without logging in, and a key is never reused, so it may be cached for a year (Decision 15; FIL.D1.US.J1.A2). It is kept byte for byte (Decision 8). Deleting it empties the field and its link (FIL.D1.US.J1.A3).

   **Acts on:** wade-wilson's picture (none at the start), kept in `$IMAGE_ID` and `$IMAGE_URL`.

   Log in as `wade-wilson`:
   ```shell
   # CHECK 2.1: log in as wade
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/wade-wilson.cookies \
     | jq -r .csrf_token)
   curl -sS -X POST http://localhost:8000/api/v1/account/login/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "wade-wilson", "password": "MaximumEffort2024!!!"}' \
     | python3 -m json.tool
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | jq -r .csrf_token)
   ```
   - A CSRF token for a fresh cookie file (`-c` starts it; `| jq -r .csrf_token` takes the token out; `CSRF_TOKEN=$( … )` keeps it), the login (`-X POST`; `-w '%{stderr}%{http_code}\n'` prints the status code on its own line; `-b` and `-c` send and save the cookie file; `-H` adds a header; `-d` is the body; `| python3 -m json.tool` prints the JSON one field per line), then a fresh token for the new session.

   Expect `200` and `"username": "wade-wilson"`. **Prove** wade has no picture:
   ```shell
   # CHECK 2.2: wade's profile, before
   curl -sS http://localhost:8000/api/v1/account/profile/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | python3 -m json.tool
   ```
   Expect `200` and wade's whole profile: `"id": "e0000000-0000-4000-8000-000000000006"`, `"username": "wade-wilson"`, `"email": "wade.wilson@mercforhire.com"`, `"phone_number": "27821000006"`, `"role": "user"`, `"is_active": true`, `created_at`, `updated_at`, `"description": null`, `"images": []`. Upload the PNG, keeping its id and link:
   ```shell
   # CHECK 2.3: wade uploads his picture
   curl -sS -X POST http://localhost:8000/api/v1/account/images/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -F "file=@/tmp/check-picture.png;type=image/png" \
     | tee /tmp/check-2-upload.json \
     | python3 -m json.tool
   IMAGE_ID=$(jq -r .id /tmp/check-2-upload.json)
   IMAGE_URL=$(jq -r .url /tmp/check-2-upload.json)
   ```
   - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line; `-F "file=@…;type=…"` sends the file in the form's `file` field.
   - `| tee /tmp/check-2-upload.json` saves the answer to a file and passes it on; `| python3 -m json.tool` prints it one field per line, so the answer is seen whole as well as kept.
   - Each `jq -r` reads one field out of the saved answer, kept in a shell variable: the id and the link are new each run, so the later steps take them from here.

   Expect `201`, then the new picture whole: an `"id"`, a `"url"` starting `/files/public/users/e0000000-0000-4000-8000-000000000006/images/` and ending in a random name and `.png`, `"filename": "check-picture.png"`, `"content_type": "image/png"`, a `size_bytes`, a `sha256`, `"width": 64`, `"height": 48`, `"position": 0`, `created_at`. **Prove** it is in wade's profile:
   ```shell
   # CHECK 2.4: wade's profile, after the upload
   curl -sS http://localhost:8000/api/v1/account/profile/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | python3 -m json.tool
   ```
   Expect `200` and the profile of step 2.2 with one image in `images`, whole: `"id"` the same as `$IMAGE_ID`, a `url` starting `/files/public/users/e0000000-0000-4000-8000-000000000006/images/` and ending in a random name and `.png`, `"filename": "check-picture.png"`, `"content_type": "image/png"`, a `size_bytes`, a `sha256`, `"width": 64`, `"height": 48`, `"position": 0`, `created_at`. Open the link with no cookie, as anyone could, and compare it with the file sent:
   ```shell
   # CHECK 2.5: open the picture's link without logging in, byte for byte
   rm -f /tmp/check-picture-fetched.png
   curl -sS "http://localhost:8000$IMAGE_URL" \
     -D - \
     -o /tmp/check-picture-fetched.png
   cmp /tmp/check-picture.png /tmp/check-picture-fetched.png && echo "same bytes"
   ```
   - `rm -f` first removes a copy an earlier run left. No `-b`: no cookie, a visitor who never logged in. `-D -` prints the status line and headers; `-o` saves the body.
   - `cmp` compares byte by byte and prints nothing when the files match; `&& echo "same bytes"` prints that only then.

   Expect `HTTP/1.1 200 OK`, `content-type: image/png`, `x-content-type-options: nosniff` and `cache-control: public, max-age=31536000, immutable`, then `same bytes`. Wade deletes his picture:
   ```shell
   # CHECK 2.6: wade deletes his picture
   curl -sS -X DELETE "http://localhost:8000/api/v1/account/images/$IMAGE_ID/" \
     -o /dev/null \
     -w '%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN"
   ```
   - `-X DELETE` sends a DELETE; `-o /dev/null` drops the empty body.

   Expect `204`. **Prove** it is gone, from the profile and from the disk: the profile, then the old link with no cookie:
   ```shell
   # CHECK 2.7: wade's profile and the picture's old link, after the delete
   curl -sS http://localhost:8000/api/v1/account/profile/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | python3 -m json.tool
   curl -sS "http://localhost:8000$IMAGE_URL" \
     -o /dev/null \
     -w '%{http_code}\n'
   ```
   Expect `200` and wade's whole profile, as in step 2.2, with `"images": []`; then `404`: the file is gone, so its link stopped working (FIL.D1.US.J1.A3).

3. **Three refused uploads, side by side, and nothing stored: a disguised file (400), an oversized one (413), and a real picture sent without the CSRF token (403).**

   **Why:** three guards stand between an upload and the disk, and each request below differs from a good upload in one thing only. The type is decided from the bytes, never the name, so a text file named `photo.jpg` is refused (Decision 13; FIL.D5.AT.J1.A1). A picture over 5 MiB is cut off as it arrives, before anything reads it (Decision 2; FIL.D5.AT.J1.A3). A write without the CSRF token, as a forged request from another site would be, is refused before any route runs (FIL.D5.AT.J2.A2). None of them leaves a picture behind.

   **Acts on:** wade-wilson's picture (none).

   It uses Setup step 4's text file named `photo.jpg`, its 6 MiB PNG and its small real PNG. Log in as `wade-wilson`:
   ```shell
   # CHECK 3.1: log in as wade
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/wade-wilson.cookies \
     | jq -r .csrf_token)
   curl -sS -X POST http://localhost:8000/api/v1/account/login/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "wade-wilson", "password": "MaximumEffort2024!!!"}' \
     | python3 -m json.tool
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | jq -r .csrf_token)
   ```
   - A CSRF token for a fresh cookie file (`-c` starts it; `| jq -r .csrf_token` takes the token out; `CSRF_TOKEN=$( … )` keeps it), the login (`-X POST`; `-w '%{stderr}%{http_code}\n'` prints the status code on its own line; `-b` and `-c` send and save the cookie file; `-H` adds a header; `-d` is the body; `| python3 -m json.tool` prints the JSON one field per line), then a fresh token for the new session.

   Expect `200` and `"username": "wade-wilson"`. The text file named `photo.jpg`, with the token:
   ```shell
   # CHECK 3.2: upload a text file named photo.jpg
   curl -sS -X POST http://localhost:8000/api/v1/account/images/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -F "file=@/tmp/photo.jpg;type=image/jpeg" \
     | python3 -m json.tool
   ```
   - `-F "file=@…;type=image/jpeg"` sends the file in the form's `file` field, claiming a JPEG: a lie the app ignores.

   Expect `400` and `{"code": "HTTP_400_BAD_REQUEST", "message": "Only JPEG, PNG and WebP images are accepted."}`. The 6 MiB PNG, with the token:
   ```shell
   # CHECK 3.3: upload a 6 MiB PNG
   curl -sS -X POST http://localhost:8000/api/v1/account/images/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -F "file=@/tmp/big-6mib.png;type=image/png" \
     | python3 -m json.tool
   ```
   Expect `413` and `{"code": "HTTP_413_CONTENT_TOO_LARGE", "message": "Request body is too large."}`. The small real PNG, without the token (the `X-CSRF-Token` line is left out):
   ```shell
   # CHECK 3.4: upload a real PNG without the CSRF token
   curl -sS -X POST http://localhost:8000/api/v1/account/images/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -F "file=@/tmp/check-picture.png;type=image/png" \
     | python3 -m json.tool
   ```
   Expect `403` and `{"code": "HTTP_403_FORBIDDEN", "message": "Missing or invalid CSRF token."}`: the same picture check 2 accepted, refused only for the missing header. **Prove** nothing was stored:
   ```shell
   # CHECK 3.5: wade's profile, after the three refusals
   curl -sS http://localhost:8000/api/v1/account/profile/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | python3 -m json.tool
   ```
   Expect `200` and wade's whole profile (`"username": "wade-wilson"`, `"email": "wade.wilson@mercforhire.com"`, …) with `"images": []`.

### An organization's files (D2, D4)

4. **The Avengers' images: an Admin adds one and makes it the logo, a Member sees the new order, and deleting it puts the old logo back (201, 200, 200, 204, 200).**

   **Why:** an organization's images are its `images` field, the first being the logo (Decisions 4 and 26). An Owner or Admin adds, reorders and deletes them (FIL.D2.OM.J1.A1, FIL.D2.OM.J1.A3, FIL.D2.OM.J1.A4); every member sees them, in order, in the organization list (FIL.D2.OM.J1.A2). That a Member gets 403 and an outsider 404 on each of these routes is proven by the integration tests, so it isn't repeated here.

   **Acts on:** the Avengers (`a0000000-0000-4000-8000-000000000001`) and its three seeded images; the image natasha adds, kept in `$NEW_IMAGE_ID`.

   Log in as `peter-parker`:
   ```shell
   # CHECK 4.1: log in as peter
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/peter-parker.cookies \
     | jq -r .csrf_token)
   curl -sS -X POST http://localhost:8000/api/v1/account/login/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}' \
     | python3 -m json.tool
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | jq -r .csrf_token)
   ```
   - A CSRF token for a fresh cookie file (`-c` starts it; `| jq -r .csrf_token` takes the token out; `CSRF_TOKEN=$( … )` keeps it), the login (`-X POST`; `-w '%{stderr}%{http_code}\n'` prints the status code on its own line; `-b` and `-c` send and save the cookie file; `-H` adds a header; `-d` is the body; `| python3 -m json.tool` prints the JSON one field per line), then a fresh token for the new session.

   Expect `200` and `"username": "peter-parker"`. **Prove** peter is a Member, and the seeded order:
   ```shell
   # CHECK 4.2: the Avengers in peter's list, before
   curl -sS http://localhost:8000/api/v1/organizations/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | jq '.organizations[] | select(.name == "Avengers")'
   ```
   - `| jq '.organizations[] | select(.name == "Avengers")'` keeps only the Avengers from the list and prints it whole, one field per line.

   Expect `200`, then the Avengers whole: `"id": "a0000000-0000-4000-8000-000000000001"`, `"name": "Avengers"`, `"description": "Earth's mightiest heroes."`, `"role": "member"`, `"member_count": 3`, `created_at`, and three whole images, in order: `"id": "f2000000-0000-4000-8000-000000000001"`, `"filename": "avengers-logo.png"`, `"position": 0`, `"url": "/files/public/organizations/a0000000-0000-4000-8000-000000000001/images/Ub7Hn2qWc5LxDe0sGt4kRz8m.png"`; then `…-000000000002`, `avengers-tower.png`, `"position": 1`; then `…-000000000003`, `avengers-quinjet.png`, `"position": 2`; each `"content_type": "image/png"`, `"width": 512`, `"height": 512`, with a `size_bytes`, `sha256` and `created_at`. Log in as `natasha-romanoff`:
   ```shell
   # CHECK 4.3: log in as natasha
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/natasha-romanoff.cookies \
     | jq -r .csrf_token)
   curl -sS -X POST http://localhost:8000/api/v1/account/login/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/natasha-romanoff.cookies \
     -c /tmp/natasha-romanoff.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "natasha-romanoff", "password": "BlackWidow!!Red1"}' \
     | python3 -m json.tool
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -b /tmp/natasha-romanoff.cookies \
     -c /tmp/natasha-romanoff.cookies \
     | jq -r .csrf_token)
   ```
   - The same three commands as step 4.1, for natasha's own cookie file.

   Expect `200` and `"username": "natasha-romanoff"`. Natasha adds Setup's small PNG, keeping its id:
   ```shell
   # CHECK 4.4: natasha adds an image to the Avengers
   curl -sS -X POST http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/images/ \
     -o /tmp/check-4-upload.json \
     -w '%{http_code}\n' \
     -b /tmp/natasha-romanoff.cookies \
     -c /tmp/natasha-romanoff.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -F "file=@/tmp/check-picture.png;type=image/png"
   NEW_IMAGE_ID=$(jq -r .id /tmp/check-4-upload.json)
   ```
   - `-o` saves the answer; `-w '%{http_code}\n'` prints the status code; `-F "file=@…;type=…"` sends the file in the form's `file` field; `jq -r .id` reads the new image's id out of the answer, kept in `$NEW_IMAGE_ID`.

   Expect `201`. Natasha makes it the logo, the seeded three after it; then peter, a Member, reads the list again, which proves the new order was saved, not only answered:
   ```shell
   # CHECK 4.5: natasha reorders the images, new one first; peter's list after it
   curl -sS -X PUT http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/images/order/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/natasha-romanoff.cookies \
     -c /tmp/natasha-romanoff.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d "$(jq -n --arg first "$NEW_IMAGE_ID" '{image_ids: [
           $first,
           "f2000000-0000-4000-8000-000000000001",
           "f2000000-0000-4000-8000-000000000002",
           "f2000000-0000-4000-8000-000000000003"
         ]}')" \
     | python3 -m json.tool
   curl -sS http://localhost:8000/api/v1/organizations/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | jq '.organizations[] | select(.name == "Avengers")'
   ```
   - `-X PUT` sends a PUT; `jq -n --arg first "$NEW_IMAGE_ID" '{…}'` builds the JSON body, one id per line, the new one first; `-d "$( … )"` sends it.
   - The second request is step 4.2's, with peter's cookie file.

   Expect `200` and the whole `images` list: `check-picture.png` (`"width": 64`, `"height": 48`) at `"position": 0`, then `avengers-logo.png` (1), `avengers-tower.png` (2), `avengers-quinjet.png` (3); then `200` and the Avengers whole, with those four images in that order. A database that kept the old order would show it here: the reorder's own answer can't. Natasha deletes the new image; then peter's list again:
   ```shell
   # CHECK 4.6: natasha deletes the image; peter's list after it
   curl -sS -X DELETE "http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/images/$NEW_IMAGE_ID/" \
     -o /dev/null \
     -w '%{http_code}\n' \
     -b /tmp/natasha-romanoff.cookies \
     -c /tmp/natasha-romanoff.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN"
   curl -sS http://localhost:8000/api/v1/organizations/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | jq '.organizations[] | select(.name == "Avengers")'
   ```
   - `-X DELETE` sends a DELETE; `-o /dev/null` drops the empty body.

   Expect `204`; then `200` and the Avengers exactly as in step 4.2: `avengers-logo.png` back at `"position": 0`, then the tower (1) and the quinjet (2).

5. **The Avengers' documents: an Admin uploads, a Member lists and downloads the same bytes, the same download under the X-Men is 404, and the Admin deletes (201, 200, 404, 204).**

   **Why:** an organization's documents are private to it: an Owner or Admin uploads and deletes, every member lists and downloads (Decision 7; FIL.D4.OM.J2.A1, FIL.D4.OM.J2.A2, FIL.D4.OM.J2.A3). Every lookup includes the organization, so the Avengers' document asked for under the X-Men, where peter is also a member, is not found (Decision 1; FIL.D5.AT.J2.A1): the one way in that a membership check alone would let through. That a Member can't upload or delete (403) is proven by the integration tests.

   **Acts on:** the Avengers (`a0000000-0000-4000-8000-000000000001`) and its seeded `avengers-charter.pdf`; the document natasha uploads, kept in `$ORG_DOC_ID`; the X-Men (`a0000000-0000-4000-8000-000000000002`).

   Log in as `peter-parker`:
   ```shell
   # CHECK 5.1: log in as peter
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/peter-parker.cookies \
     | jq -r .csrf_token)
   curl -sS -X POST http://localhost:8000/api/v1/account/login/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}' \
     | python3 -m json.tool
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | jq -r .csrf_token)
   ```
   - A CSRF token for a fresh cookie file (`-c` starts it; `| jq -r .csrf_token` takes the token out; `CSRF_TOKEN=$( … )` keeps it), the login (`-X POST`; `-w '%{stderr}%{http_code}\n'` prints the status code on its own line; `-b` and `-c` send and save the cookie file; `-H` adds a header; `-d` is the body; `| python3 -m json.tool` prints the JSON one field per line), then a fresh token for the new session.

   Expect `200` and `"username": "peter-parker"`. **Prove** what peter sees before:
   ```shell
   # CHECK 5.2: peter lists the Avengers' documents, before
   curl -sS http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/documents/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200` and one document, whole: `"id": "f3000000-0000-4000-8000-000000000001"`, `"filename": "avengers-charter.pdf"`, `"content_type": "application/pdf"`, a `size_bytes`, a `sha256`, `"width": null`, `"height": null`, `"uploaded_by_user_id": "e0000000-0000-4000-8000-000000000013"` (natasha), `created_at`, `"download_url": "/api/v1/organizations/a0000000-0000-4000-8000-000000000001/documents/f3000000-0000-4000-8000-000000000001/download/"`. Log in as `natasha-romanoff`:
   ```shell
   # CHECK 5.3: log in as natasha
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/natasha-romanoff.cookies \
     | jq -r .csrf_token)
   curl -sS -X POST http://localhost:8000/api/v1/account/login/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/natasha-romanoff.cookies \
     -c /tmp/natasha-romanoff.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "natasha-romanoff", "password": "BlackWidow!!Red1"}' \
     | python3 -m json.tool
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -b /tmp/natasha-romanoff.cookies \
     -c /tmp/natasha-romanoff.cookies \
     | jq -r .csrf_token)
   ```
   - The same three commands as step 5.1, for natasha's own cookie file.

   Expect `200` and `"username": "natasha-romanoff"`. Natasha uploads Setup's PDF, keeping its id:
   ```shell
   # CHECK 5.4: natasha uploads a document to the Avengers
   curl -sS -X POST http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/documents/ \
     -o /tmp/check-5-upload.json \
     -w '%{http_code}\n' \
     -b /tmp/natasha-romanoff.cookies \
     -c /tmp/natasha-romanoff.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -F "file=@/tmp/check-document.pdf;type=application/pdf"
   ORG_DOC_ID=$(jq -r .id /tmp/check-5-upload.json)
   ```
   - `-o` saves the answer; `-w '%{http_code}\n'` prints the status code; `-F "file=@…;type=…"` sends the file in the form's `file` field; `jq -r .id` reads the new document's id out of the answer, kept in `$ORG_DOC_ID`.

   Expect `201`. Peter downloads it under the Avengers and compares it with natasha's file:
   ```shell
   # CHECK 5.5: peter downloads the new document under the Avengers, byte for byte
   rm -f /tmp/check-org-document-downloaded.pdf
   curl -sS "http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/documents/$ORG_DOC_ID/download/" \
     -D - \
     -o /tmp/check-org-document-downloaded.pdf \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies
   cmp /tmp/check-document.pdf /tmp/check-org-document-downloaded.pdf && echo "same bytes"
   ```
   - `rm -f` first removes a copy an earlier run left; `-D -` prints the status line and headers; `-o` saves the body to the file.
   - `cmp` compares byte by byte and prints nothing when the files match; `&& echo "same bytes"` prints that only then.

   Expect `HTTP/1.1 200 OK`, `content-type: application/pdf`, `content-disposition: attachment; filename="check-document.pdf"`, `x-content-type-options: nosniff`, then `same bytes`. Peter asks for the same document under the X-Men; only the organization in the path changes, `…-000000000001` to `…-000000000002`:
   ```shell
   # CHECK 5.6: peter downloads the Avengers' document under the X-Men
   curl -sS "http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000002/documents/$ORG_DOC_ID/download/" \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `404` and `{"code": "HTTP_404_NOT_FOUND", "message": "Document not found."}`: peter passes the X-Men's membership check, but the X-Men hold no such document. Natasha deletes it; then peter's list again:
   ```shell
   # CHECK 5.7: natasha deletes the document; peter's list after it
   curl -sS -X DELETE "http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/documents/$ORG_DOC_ID/" \
     -o /dev/null \
     -w '%{http_code}\n' \
     -b /tmp/natasha-romanoff.cookies \
     -c /tmp/natasha-romanoff.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN"
   curl -sS http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/documents/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   - `-X DELETE` sends a DELETE; `-o /dev/null` drops the empty body. The second request is step 5.2's.

   Expect `204`; then `200` and the one document of step 5.2, whole: the new one is gone and the charter stays.

### Files leave with their owner (D6)

6. **One account deletion takes its owner's files with it, and those of the organization it alone owned: the folders go a few seconds later, the rows at once (200, 200, 201, 201, 201, 201, 204).**

   **Why:** a deleted account's or organization's files must not stay behind where nothing links to them (FIL.D6.SY.J1.A1, FIL.D6.SY.J1.A2). Kitty, a new account, is the only Owner of a new organization; deleting her account with `delete_sole_owned` deletes the organization too (SEC.D5.US.J1.A3), so one deletion shows both. The rows go at once, by `ON DELETE CASCADE`; the files go through the outbox: the worker collects the jobs within about 3 seconds and deletes each owner's whole folder in `public/` and `private/` (Decision 18). An Owner deleting an organization directly takes the same background path, which the integration tests prove. The folders and the rows are the operator's windows on what is stored (FIL.D7.OP.J1.A2). Nothing seeded is touched.

   **Acts on:** a new account `kitty-pryde`, kept in `$KITTY_ID`; her new organization `Storage Check`, kept in `$ORG_ID`.

   Sign up as `kitty-pryde`, keeping her id:
   ```shell
   # CHECK 6.1: sign up kitty-pryde
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/kitty-pryde.cookies \
     | jq -r .csrf_token)
   curl -sS -X POST http://localhost:8000/api/v1/account/signup/ \
     -o /tmp/check-6-signup.json \
     -w '%{http_code}\n' \
     -b /tmp/kitty-pryde.cookies \
     -c /tmp/kitty-pryde.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{
           "username": "kitty-pryde",
           "password": "PhaseShift2024!",
           "email": "kitty.pryde@xmen.org",
           "phone_number": "0821000016"
         }'
   KITTY_ID=$(jq -r .id /tmp/check-6-signup.json)
   ```
   - The first command gets a CSRF token for a fresh cookie file (`-c` starts it), since signing up is a write.
   - The second signs up: `-X POST` sends a POST; `-o` saves the answer; `-w '%{http_code}\n'` prints the status code; `-b` and `-c` send and save the cookie file; `-H` adds a header; `-d` is the JSON body.
   - `jq -r .id` reads her id out of the saved answer, kept in `$KITTY_ID`.

   Expect `200`. Log in as `kitty-pryde`:
   ```shell
   # CHECK 6.2: log in as kitty
   curl -sS -X POST http://localhost:8000/api/v1/account/login/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/kitty-pryde.cookies \
     -c /tmp/kitty-pryde.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "kitty-pryde", "password": "PhaseShift2024!"}' \
     | python3 -m json.tool
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -b /tmp/kitty-pryde.cookies \
     -c /tmp/kitty-pryde.cookies \
     | jq -r .csrf_token)
   ```
   - The login, with step 6.1's token (`-w '%{stderr}%{http_code}\n'` prints the status code on its own line; `| python3 -m json.tool` prints the JSON one field per line), then a fresh token for the new session.

   Expect `200`, `"username": "kitty-pryde"`, `"email": "kitty.pryde@xmen.org"`, `"phone_number": "27821000016"`, and `"id"` the same as `$KITTY_ID`. Kitty uploads Setup's picture and PDF as her own:
   ```shell
   # CHECK 6.3: kitty uploads her picture and a document
   curl -sS -X POST http://localhost:8000/api/v1/account/images/ \
     -o /dev/null \
     -w '%{http_code}\n' \
     -b /tmp/kitty-pryde.cookies \
     -c /tmp/kitty-pryde.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -F "file=@/tmp/check-picture.png;type=image/png"
   curl -sS -X POST http://localhost:8000/api/v1/account/documents/ \
     -o /dev/null \
     -w '%{http_code}\n' \
     -b /tmp/kitty-pryde.cookies \
     -c /tmp/kitty-pryde.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -F "file=@/tmp/check-document.pdf;type=application/pdf"
   ```
   - `-F "file=@…;type=…"` sends the file in the form's `file` field; `-o /dev/null` drops the answers, which checks 1 and 2 already showed; step 6.5 shows the files themselves.

   Expect `201`, then `201`. Kitty creates an organization, which makes her its only Owner, and adds the picture to it:
   ```shell
   # CHECK 6.4: kitty creates Storage Check and adds an image to it
   curl -sS -X POST http://localhost:8000/api/v1/organizations/ \
     -o /tmp/check-6-org.json \
     -w '%{http_code}\n' \
     -b /tmp/kitty-pryde.cookies \
     -c /tmp/kitty-pryde.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{
           "name": "Storage Check",
           "description": "A short-lived organization for the file storage checks."
         }'
   ORG_ID=$(jq -r .id /tmp/check-6-org.json)
   curl -sS -X POST "http://localhost:8000/api/v1/organizations/$ORG_ID/images/" \
     -o /dev/null \
     -w '%{http_code}\n' \
     -b /tmp/kitty-pryde.cookies \
     -c /tmp/kitty-pryde.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -F "file=@/tmp/check-picture.png;type=image/png"
   ```
   - The first request creates the organization, saving the answer; `jq -r .id` reads its id, kept in `$ORG_ID`; the second adds the image.

   Expect `201`, then `201`. Look at kitty's two folders and the organization's:
   ```shell
   # CHECK 6.5: kitty's and Storage Check's folders, before the deletion
   docker compose -p fast-api-clean-template exec -T app \
     ls -R \
     /srv/storage/public/users/$KITTY_ID \
     /srv/storage/private/users/$KITTY_ID \
     /srv/storage/public/organizations/$ORG_ID
   ```
   - `docker compose -p fast-api-clean-template exec -T app` runs the command inside the `app` container, where the `file_storage` volume is mounted at `/srv/storage` (Decision 42); `-p` names the stack (your `APP_SERVICE_NAME`); `-T` prints plainly.
   - `ls -R` lists each folder and everything inside it; your shell fills in `$KITTY_ID` and `$ORG_ID` first.

   Expect three folders: kitty's public folder with `images/` holding one random-named `.png`, her private folder with `documents/` holding one random-named `.pdf`, and Storage Check's folder with `images/` holding one random-named `.png`. Kitty deletes her account, with her password, and asks to delete what she is the last Owner of:
   ```shell
   # CHECK 6.6: kitty deletes her account and Storage Check
   curl -sS -X POST http://localhost:8000/api/v1/account/delete/ \
     -o /dev/null \
     -w '%{http_code}\n' \
     -b /tmp/kitty-pryde.cookies \
     -c /tmp/kitty-pryde.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"password": "PhaseShift2024!", "delete_sole_owned": true}'
   ```
   - `"delete_sole_owned": true` is the box "also delete what I'm the last owner of"; without it the deletion is refused (409) while she owns Storage Check alone.

   Expect `204`. Wait a few seconds for the worker, then look again:
   ```shell
   # CHECK 6.7: the three folders, after the deletion (repeat until all are gone)
   docker compose -p fast-api-clean-template exec -T app \
     ls -R \
     /srv/storage/public/users/$KITTY_ID \
     /srv/storage/private/users/$KITTY_ID \
     /srv/storage/public/organizations/$ORG_ID
   ```
   Expect three lines, `ls: cannot access '/srv/storage/…': No such file or directory`, one for each folder. If any is still listed, wait 5 seconds and run the same block again. After 30 seconds, the worker failed: `make logs service=worker tail=50` shows why. **Prove** no row is left for either owner, in all four file tables:
   ```shell
   # CHECK 6.8: file rows left for kitty and for Storage Check
   docker compose -p fast-api-clean-template exec -T db_pg \
     psql -U postgres -d clean-example -c "
       SELECT 'user_images' AS table_name, id, storage_key
         FROM user_images
         WHERE user_id = '$KITTY_ID'
       UNION ALL
       SELECT 'user_documents', id, storage_key
         FROM user_documents
         WHERE user_id = '$KITTY_ID'
       UNION ALL
       SELECT 'organization_images', id, storage_key
         FROM organization_images
         WHERE organization_id = '$ORG_ID'
       UNION ALL
       SELECT 'organization_documents', id, storage_key
         FROM organization_documents
         WHERE organization_id = '$ORG_ID';"
   ```
   - `docker compose -p fast-api-clean-template exec -T db_pg` runs a command in the stack's Postgres container (`-p` names the stack, your `APP_SERVICE_NAME`); `psql -U postgres -d clean-example` opens its shell (`POSTGRES_USER`, `POSTGRES_DB`); `-c "…"` runs the one query, the shell filling in the two ids.
   - The query looks in every file table for the two owners; `UNION ALL` joins the four answers into one list.

   Expect the header line `table_name | id | storage_key` and `(0 rows)`.

### On S3 (D7)

7. **On S3: a picture's link is the public bucket's and opens with no login; a document download is a 307 to a 60-second link that gives the same bytes and has stopped working a minute later; the private bucket refuses the file without a signature (201, 200, 201, 307, 200, refused, 403).**

   **Why:** one setting moves files from the disk to S3 (FIL.D7.OP.J1.A1). A picture's link is then `STORAGE_S3_PUBLIC_BASE_URL` plus its key, served by the bucket, not the app (Decision 15). A document download is still checked by the app first, then answered with a redirect to a presigned link, signed for one file and valid for `STORAGE_SIGNED_URL_TTL_S`, 60 seconds, so a leaked one is nearly useless (Decision 16). The bucket itself is the operator's window (FIL.D7.OP.J1.A2): the files this check uploads are left there, to look at in the bucket's own console. LocalStack checks expiry as AWS does (`S3_SKIP_SIGNATURE_VALIDATION=0`), but can't show that a private bucket is closed or how R2 behaves (Decision 40), which the real buckets show. The presigned link is never printed whole: it grants access to whoever holds it (Clause 11.2), so it stays in a shell variable and only its harmless parts are shown.

   **Acts on:** the stack's settings; wade-wilson's picture and document on the chosen backend, kept in `$IMAGE_URL` and `$DOC_ID`; the download link, kept in `$LINK`.

   **Which backend.** Run this check once, on **one** backend: AWS, R2 or LocalStack, never two at once. The agent's simulation ran it on all three (Step 12), so one is enough to see it with your own eyes. A real bucket shows more than LocalStack: that the private bucket is closed (step 7.11). Where a step's result differs by backend, it says so under **On AWS**, **On R2** and **On LocalStack**: read only yours. On a real bucket, the seed also writes the seeded pictures and documents there, at their fixed keys.

   > **⚠ Before step 7.1, set `.secrets` for your backend, exactly as below.** The last value of each name wins, so the `STORAGE_BACKEND` and `LOCALSTACK_ENABLED` lines that count are the ones at the bottom from Setup step 1: a `STORAGE_BACKEND` written higher up, inside a provider's block, is overruled and must stay commented out. Only one provider's `STORAGE_S3_*` lines may be active (no `#`) at a time. Each value comes from the File Storage wiki page, where you set the buckets up.
   >
   > **On AWS:**
   > - at the bottom: `STORAGE_BACKEND=aws` and `LOCALSTACK_ENABLED=false`
   > - active: your AWS `STORAGE_S3_ENDPOINT_URL=` (empty), `STORAGE_S3_REGION`, `STORAGE_S3_PUBLIC_BUCKET`, `STORAGE_S3_PRIVATE_BUCKET`, `STORAGE_S3_PUBLIC_BASE_URL`, `STORAGE_S3_ACCESS_KEY_ID` and `STORAGE_S3_SECRET_ACCESS_KEY`
   > - commented out: every R2 line
   >
   > **On R2:**
   > - at the bottom: `STORAGE_BACKEND=r2` and `LOCALSTACK_ENABLED=false`
   > - active: your R2 `STORAGE_S3_ENDPOINT_URL` (`https://` + account id + `.r2.cloudflarestorage.com`, with `.eu.` only for EU buckets), `STORAGE_S3_PUBLIC_BUCKET`, `STORAGE_S3_PRIVATE_BUCKET`, `STORAGE_S3_PUBLIC_BASE_URL`, `STORAGE_S3_ACCESS_KEY_ID` and `STORAGE_S3_SECRET_ACCESS_KEY`; `STORAGE_S3_REGION` may stay commented out, since `r2` always uses `auto`
   > - commented out: every AWS line
   >
   > **On LocalStack:**
   > - at the bottom: `STORAGE_BACKEND=local` (as in Setup) and `LOCALSTACK_ENABLED=true`
   > - commented out: every AWS and every R2 `STORAGE_S3_*` line. `make upd` starts the `localstack` container and appends its own S3 settings last in `.env`, so they win: `STORAGE_BACKEND=s3-compatible`, the buckets `public-files` and `private-files` at `http://s3.localhost.localstack.cloud:4566` (Decision 40).
   >
   > Step 7.3 shows whether it took.

   Restart the stack on the chosen backend:
   ```shell
   # CHECK 7.1: restart the stack on the chosen backend (empties the database)
   make down
   make upd
   ```
   - The first LocalStack run downloads its image, which can take a few minutes. If it stops with `dependency failed to start: container …-db_pg-1 is unhealthy`, run the same block again.

   Wait for it:
   ```shell
   # CHECK 7.2: the stack's containers (repeat until ready)
   make ps
   ```
   Expect the `app` line `Up`, for as long as the other containers have been (an `app` that is `Up` only a few seconds is restarting: its seed couldn't reach a bucket, and `make logs service=app` shows why); if not yet, run the same block again.
   - **On LocalStack** also a `localstack` line `(healthy)`, within about a minute.

   Show which backend is running, and where its pictures are served:
   ```shell
   # CHECK 7.3: the backend and the public address this run uses
   grep '^STORAGE_BACKEND=' .env | tail -1
   grep '^STORAGE_S3_PUBLIC_BASE_URL=' .env | tail -1
   ```
   - `grep '^NAME=' .env` finds that setting's lines in the generated `.env`; `| tail -1` keeps the last, the one the app uses. Neither is a secret.

   Expect:
   - **On AWS:** `STORAGE_BACKEND=aws`, then the `STORAGE_S3_PUBLIC_BASE_URL` you set: your public bucket's name, `.s3.`, its region and `.amazonaws.com`.
   - **On R2:** `STORAGE_BACKEND=r2`, then your public bucket's `https://pub-….r2.dev` address (or its custom domain).
   - **On LocalStack:** `STORAGE_BACKEND=s3-compatible`, then `STORAGE_S3_PUBLIC_BASE_URL=http://s3.localhost.localstack.cloud:4566/public-files`.
   - An empty `STORAGE_S3_PUBLIC_BASE_URL=` means your provider's `STORAGE_S3_*` lines in `.secrets` still start with `#` (the box above): remove the `#` from them and go back to step 7.1 (the human maintainer's first run met this, 2026-12-30). A backend that isn't yours means the bottom lines are wrong.

   Log in as `wade-wilson`:
   ```shell
   # CHECK 7.4: log in as wade
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/wade-wilson.cookies \
     | jq -r .csrf_token)
   curl -sS -X POST http://localhost:8000/api/v1/account/login/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "wade-wilson", "password": "MaximumEffort2024!!!"}' \
     | python3 -m json.tool
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | jq -r .csrf_token)
   ```
   - A CSRF token for a fresh cookie file (`-c` starts it; `| jq -r .csrf_token` takes the token out; `CSRF_TOKEN=$( … )` keeps it), the login (`-X POST`; `-w '%{stderr}%{http_code}\n'` prints the status code on its own line; `-b` and `-c` send and save the cookie file; `-H` adds a header; `-d` is the body; `| python3 -m json.tool` prints the JSON one field per line), then a fresh token for the new session.

   Expect `200` and `"username": "wade-wilson"`. Wade uploads Setup's picture, and the answer, its link included, is shown whole (the link is a public address, not a secret):
   ```shell
   # CHECK 7.5: wade uploads his picture to the bucket
   curl -sS -X POST http://localhost:8000/api/v1/account/images/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -F "file=@/tmp/check-picture.png;type=image/png" \
     | tee /tmp/check-7-picture.json \
     | python3 -m json.tool
   IMAGE_URL=$(jq -r .url /tmp/check-7-picture.json)
   ```
   - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line; `-F "file=@…;type=…"` sends the file in the form's `file` field.
   - `| tee /tmp/check-7-picture.json` saves the answer to a file and passes it on; `| python3 -m json.tool` prints it one field per line, so the answer is seen whole as well as kept.
   - `jq -r .url` reads the link out of the saved answer; `IMAGE_URL=$( … )` keeps it for the next step, since the name is new each run.

   Expect `201`, then the new picture whole: an `"id"`, `"filename": "check-picture.png"`, `"content_type": "image/png"`, a `size_bytes`, a `sha256`, `"width": 64`, `"height": 48`, `"position": 0`, `created_at`, and a `"url"` made of step 7.3's `STORAGE_S3_PUBLIC_BASE_URL` followed by `/users/e0000000-0000-4000-8000-000000000006/images/`, a random name and `.png` (on LocalStack, `http://s3.localhost.localstack.cloud:4566/public-files/users/e0000000-0000-4000-8000-000000000006/images/…png`). Open it with no cookie, straight from the bucket, and compare it with the file sent:
   ```shell
   # CHECK 7.6: open the picture's link without logging in, byte for byte
   rm -f /tmp/check-picture-bucket.png
   curl -sS "$IMAGE_URL" \
     -o /tmp/check-picture-bucket.png \
     -w '%{http_code}\n'
   cmp /tmp/check-picture.png /tmp/check-picture-bucket.png && echo "same bytes"
   ```
   - `rm -f` first removes the copy an earlier run left, so the comparison can only pass on this run's file; no `-b`: a visitor who never logged in; `-o` saves the body; `-w` prints the status code.
   - `cmp` compares byte by byte and prints nothing when the files match; `&& echo "same bytes"` prints that only then.

   Expect `200`, then `same bytes`, on every backend. If not:
   - **On AWS:** a `403` means the public bucket isn't readable yet (its bucket policy, on the wiki page).
   - **On LocalStack:** `Could not resolve host` means your router blocks LocalStack's public DNS.
   - **On R2:** `Could not resolve host` means your network's DNS gives no address for the `r2.dev` name: in both simulated runs, hours apart, the home router answered with no address while Cloudflare's DNS (1.1.1.1) and Google's (8.8.8.8) both gave one. `r2.dev` is R2's rate-limited development address; a real deployment serves pictures from its own domain (Decision 11). Run the next block, R2's only.

   **R2 only, and only after `Could not resolve host`. On AWS or LocalStack, skip this block and go to step 7.7.** Fetch the picture through Cloudflare's DNS instead:
   ```shell
   # CHECK 7.6, R2 ONLY (skip on AWS and LocalStack): fetch the picture through Cloudflare's DNS
   R2_HOST=$(echo "$IMAGE_URL" | cut -d/ -f3)
   R2_ADDRESS=$(dig +short @1.1.1.1 "$R2_HOST" \
     | grep -E '^[0-9.]+$' \
     | head -1)
   rm -f /tmp/check-picture-bucket.png
   curl -sS "$IMAGE_URL" \
     --resolve "$R2_HOST:443:$R2_ADDRESS" \
     -o /tmp/check-picture-bucket.png \
     -w '%{http_code}\n'
   cmp /tmp/check-picture.png /tmp/check-picture-bucket.png && echo "same bytes"
   ```
   - `cut -d/ -f3` keeps the link's third `/`-separated part, its host; `dig +short @1.1.1.1` asks Cloudflare's DNS for that host's addresses; `grep -E '^[0-9.]+$'` keeps only the lines that are an address, dropping any alias name (the human maintainer's run on AWS got an alias first, which `--resolve` can't use); `head -1` keeps the first. Neither is a secret.
   - `--resolve "host:443:address"` makes curl use that address for the host, skipping your network's DNS; the request is otherwise the same, still with no cookie. `cmp` is step 7.6's.

   Expect `200`, then `same bytes`. Wade uploads Setup's PDF, keeping its id:
   ```shell
   # CHECK 7.7: wade uploads a document to the bucket
   curl -sS -X POST http://localhost:8000/api/v1/account/documents/ \
     -o /tmp/check-7-document.json \
     -w '%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -F "file=@/tmp/check-document.pdf;type=application/pdf"
   DOC_ID=$(jq -r .id /tmp/check-7-document.json)
   ```
   - `jq -r .id` reads the document's id out of the saved answer, kept in `$DOC_ID`.

   Expect `201`. Ask the app for the download twice: the first time printing only the status code, the second keeping the link without printing it (the answer's `location` header holds the link, which grants access):
   ```shell
   # CHECK 7.8: the download answers with a redirect; keep a fresh link, unprinted
   curl -sS "http://localhost:8000/api/v1/account/documents/$DOC_ID/download/" \
     -o /dev/null \
     -w '%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies
   LINK=$(curl -sS "http://localhost:8000/api/v1/account/documents/$DOC_ID/download/" \
     -o /dev/null \
     -w '%{redirect_url}' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies)
   ```
   - `-o /dev/null` drops the body; curl doesn't follow a redirect unless told to, so this is the app's own answer.
   - `-w '%{redirect_url}'` writes where the redirect points; `LINK=$( … )` keeps it. Each request signs a new link, valid for 60 seconds, so run the next blocks straight away.

   Expect `307`, and nothing from the second request. Show the link's harmless parts only:
   ```shell
   # CHECK 7.9: the link's parts, without its signature or credential
   python3 -c "import sys, urllib.parse as up; \
     p = up.urlsplit(sys.argv[1]); \
     q = up.parse_qs(p.query); \
     print('scheme:', p.scheme); \
     print('host:', p.netloc); \
     print('path:', p.path); \
     print('expires after:', q['X-Amz-Expires'][0], 'seconds')" \
     "$LINK"
   ```
   - `python3 -c "…" "$LINK"` splits the link with Python's `urllib.parse` (each ` \` joins the next line on, so Python sees one line) and prints four lines: its scheme, its host, its path (the file in the private bucket) and the `X-Amz-Expires` value. The signature and the credential are never printed.

   Expect `expires after: 60 seconds`, and a path ending `/users/e0000000-0000-4000-8000-000000000006/documents/`, a random name and `.pdf`:
   - **On AWS:** `scheme: https`, `host:` your private bucket's regional address, such as `fastapi-clean-example-fce-private.s3.af-south-1.amazonaws.com`, and `path: /users/…` (cycle 12e).
   - **On R2:** `scheme: https`, `host:` your account's `….r2.cloudflarestorage.com`, and `path:` your private bucket's name, then `/users/…`.
   - **On LocalStack:** `scheme: http`, `host: s3.localhost.localstack.cloud:4566`, `path: /private-files/users/…`.

   Fetch the link at once, with no cookie, as a browser does after the redirect, and compare it with the file sent:
   ```shell
   # CHECK 7.10: fetch the link at once, byte for byte
   rm -f /tmp/check-document-bucket.pdf
   curl -sS "$LINK" \
     -o /tmp/check-document-bucket.pdf \
     -w '%{http_code}\n'
   cmp /tmp/check-document.pdf /tmp/check-document-bucket.pdf && echo "same bytes"
   ```
   - `rm -f` first removes an earlier run's copy, as in step 7.6; `cmp` compares byte by byte.

   Expect `200`, then `same bytes`. The same file at the private bucket's plain address, with no signature at all, as anyone who learned its name would try:
   ```shell
   # CHECK 7.11: the private bucket refuses the file without a signature
   PLAIN_LINK=$(python3 -c "import sys, urllib.parse as up; \
     p = up.urlsplit(sys.argv[1]); \
     print(p.scheme + '://' + p.netloc + p.path)" \
     "$LINK")
   curl -sS "$PLAIN_LINK" \
     -o /dev/null \
     -w '%{http_code}\n'
   ```
   - `python3 -c "…" "$LINK"` keeps the link's scheme, host and path, the file's plain address, and drops everything after `?`, the signature included; `PLAIN_LINK=$( … )` keeps it.
   - `curl` asks for that plain address; `-o /dev/null` drops the error body.

   Expect the private bucket to serve nothing without a valid signature (FIL.D5.AT.J2.A1):
   - **On AWS:** `403`.
   - **On R2:** `400`.
   - **On LocalStack:** `200`: it lets anyone read any bucket, which is why the real buckets are checked too (Decision 40).

   Let the real link expire, then fetch it again: the wait stands in for a leaked link used a minute later (`AGENTS.md` Clause 9.4(c)):
   ```shell
   # CHECK 7.12: wait 65 seconds, then fetch the link again
   sleep 65
   curl -sS "$LINK" \
     -o /dev/null \
     -w '%{http_code}\n'
   ```
   - `sleep 65` waits 65 seconds, 5 past the link's 60; `-o /dev/null` drops the error body.

   Expect `403`: the link that gave the file in step 7.10 has stopped working. The picture and document stay in the bucket, for you to see in its console: on AWS in the S3 console, on R2 in the Cloudflare dashboard's R2 page, under `users/e0000000-0000-4000-8000-000000000006/` in each bucket.

   > **⚠ Before step 7.13, put `.secrets` back on the disk:**
   > - at the bottom: `STORAGE_BACKEND=local` and `LOCALSTACK_ENABLED=false`
   > - commented out: every AWS and every R2 `STORAGE_S3_*` line

   Restart the stack on the disk:
   ```shell
   # CHECK 7.13: restart the stack on the disk
   make down
   make upd
   ```
   Check what's running:
   ```shell
   # CHECK 7.14: the stack on the disk (repeat until the worker is healthy)
   make ps
   ```
   Expect the `app` line `Up` and no `localstack` line.

Human checks end here.
