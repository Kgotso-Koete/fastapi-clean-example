# File Storage (Disk / AWS S3 / Cloudflare R2)

!!! sourcefiles "Relevant Source Files/Folders"
    - [`src/app/base/core/common/ports/file_storage.py`](../../../../src/app/base/core/common/ports/file_storage.py) — `FileStorage`, the one **port** every stored file goes through: save, delete, delete an owner's folder, a public link, a private download
    - [`src/app/base/core/common/value_objects/`](../../../../src/app/base/core/common/value_objects/) — `StorageKey` (where a file is, never from its name), `StoredFileName` (the cleaned name a person sent) and `StoredFile` (what every stored file has in common)
    - [`src/app/shared/outbound/adapters/`](../../../../src/app/shared/outbound/adapters/) — `LocalDiskFileStorage` (the default), `S3CompatibleFileStorage` (AWS S3 and Cloudflare R2 alike) and `PillowFileInspector` (checks a file by its content)
    - [`src/app/shared/main/ioc/providers.py`](../../../../src/app/shared/main/ioc/providers.py) — which adapter `STORAGE_BACKEND` picks
    - [`src/app/base/inbound/http/public_files.py`](../../../../src/app/base/inbound/http/public_files.py) — `GET /files/{key}`, public pictures on disk
    - [`scripts/localstack/create_buckets.py`](../../../../scripts/localstack/create_buckets.py) — the bundled LocalStack's two buckets, in development
    - [`docs/plans/12-file-storage.md`](../../../plans/12-file-storage.md) — the plan, with every decision and its source

    > These links resolve when this page is opened as a raw `.md` file in an IDE like VS Code (cmd/ctrl-click follows them straight to the file) — they 404 in the browser here, since the rendered site doesn't serve the source tree itself. That's expected, not a bug.

## What is stored, and who may see it

- **Pictures** are public: a user's profile picture (at most one) and an organization's images (up to 10, the first being its logo). Anyone given a picture's link can open it; its random name means nobody can guess one.
- **Documents** are private: a user's own, and an organization's. Every download is checked when it's asked for: only the user, or a member of the organization.

Every file is kept byte for byte, as it was sent: no resizing, no thumbnail, its metadata kept. So a phone photo can still say where it was taken. A file is checked by its content, never its name: JPEG, PNG and WebP pictures, and PDFs too for documents. Nothing else is accepted.

## One setting names where files go

`STORAGE_BACKEND` picks where files go, behind the same port:

- **`local`, the default.** A folder on the server, `STORAGE_LOCAL_ROOT` (`var/storage`; in the Docker containers `/srv/storage`, on the `file_storage` volume, which outlives `make down`), with `public/` and `private/` inside. The app serves public pictures itself at `/files/public/…`, and sends a document's bytes after checking who asks. Nothing new to run.
- **`aws`, `r2` or `s3-compatible`: AWS S3, Cloudflare R2, or any other S3 service** (the bundled LocalStack, MinIO, Backblaze B2). One adapter serves all three; the name says which provider is meant, so a leftover setting from another provider is caught at start-up. Two buckets, one public and one private. A picture's link is `STORAGE_S3_PUBLIC_BASE_URL` plus its path. A download is a `307` redirect to a link that works for 60 seconds (`STORAGE_SIGNED_URL_TTL_S`), made after checking who asks.

A file's key says where it is: `public/users/<user_id>/images/<random>.jpg` or `private/organizations/<organization_id>/documents/<random>.pdf`. On disk that's its path under `var/storage`; on S3 the first part picks the bucket and the rest is the object's key in it.

!!! figure "One download, either backend"
    ```mermaid
    %%{init: {"theme": "default", "themeVariables": {"fontSize": "14px"}, "flowchart": {"nodeSpacing": 20, "rankSpacing": 16, "padding": 10, "useMaxWidth": false}}}%%
    flowchart LR
        route["GET …/documents/{id}/download/"] --> check["Is it yours,\nor your organization's?"]
        check -->|no| notfound["404"]
        check -->|yes| port{"STORAGE_BACKEND?"}
        port -->|local, default| bytes["200: the file,\nas an attachment"]
        port -->|aws, r2, s3-compatible| link["307: a link to the\nprivate bucket, 60 s"]

        linkStyle default stroke-width:3px,stroke:#333333
    ```

## Why two buckets

Neither AWS nor R2 makes single files public. New AWS buckets are created with ACLs disabled, so "public" belongs to a whole bucket, made readable with a bucket policy. R2 doesn't implement ACLs at all, and exposes a bucket publicly through a custom domain or its `r2.dev` address. One bucket made public would expose the private documents in it too, so documents get a bucket of their own, which is never made public.

## Setting up AWS S3

Before you start, choose a **region**: where AWS keeps the files, written as a code such as `af-south-1` (Cape Town) or `eu-west-1` (Ireland). Pick the one nearest your users, and one your privacy law allows (POPIA s72 governs sending personal information abroad; see [Privacy](../security/privacy-operator-duties.md)). Some regions, Cape Town among them, "are opt-in Regions that must be enabled before you can use them" ([AWS: opt-in Regions](https://docs.aws.amazon.com/accounts/latest/reference/manage-acct-regions.html#manage-acct-regions-regional-availability)): if yours is one, enable it first under your account name, top right, then **Account**, then **AWS Regions**.

1. **Create the two buckets.** Open `https://s3.console.aws.amazon.com/s3/buckets`, choose your region in the top bar, then **Create bucket**, twice. Bucket names "must be unique across all AWS accounts", 3 to 63 characters of lowercase letters, numbers, dots and hyphens ([AWS: bucket naming rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html#general-purpose-bucket-names)), so add something of your own, for example `myapp-files-public` and `myapp-files-private`. Leave every other option as it is.
2. **Make only the public bucket readable.** Open the public bucket, then the **Permissions** tab.
    - Under **Block public access (bucket settings)**, choose **Edit**, untick **Block all public access**, save, and type `confirm`. AWS's own page says only that these settings "override" a public bucket policy, not that a new bucket starts with them on; if the policy below saves without this step, skip it.
    - Under **Bucket policy**, choose **Edit** and paste this, with your public bucket's name in place of `myapp-files-public`. Keep it on several lines, as here: a value broken across two lines by the terminal is invalid JSON.

        ```
        {
          "Version": "2012-10-17",
          "Statement": [
            {
              "Effect": "Allow",
              "Principal": "*",
              "Action": "s3:GetObject",
              "Resource": "arn:aws:s3:::myapp-files-public/*"
            }
          ]
        }
        ```

    - It lets anyone read any file in that bucket, and nothing else: nobody can list, upload or delete. The bucket now shows **Publicly accessible**.
    - **Leave the private bucket exactly as it was**, every block on. Its documents are only ever reached through the app's 60-second links.
3. **Make a user for the app, not your own login.** AWS says: "Do NOT use your account's root credentials to create access keys" ([AWS: access keys](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_access-keys.html)). Open `https://console.aws.amazon.com/iam/home#/users`, then **Create user**, name it (for example `myapp-files`), and leave console access off.
4. **Give it only what the app needs** ("grant only the permissions required to perform a task", [AWS: least privilege](https://docs.aws.amazon.com/IAM/latest/UserGuide/best-practices.html#grant-least-privilege)). On the user's **Permissions** tab, choose **Add permissions**, then **Create inline policy**, then **JSON**, and paste this with your two bucket names:

    ```
    {
      "Version": "2012-10-17",
      "Statement": [
        {
          "Effect": "Allow",
          "Action": ["s3:PutObject", "s3:GetObject", "s3:DeleteObject"],
          "Resource": ["arn:aws:s3:::myapp-files-public/*", "arn:aws:s3:::myapp-files-private/*"]
        },
        {
          "Effect": "Allow",
          "Action": "s3:ListBucket",
          "Resource": ["arn:aws:s3:::myapp-files-public", "arn:aws:s3:::myapp-files-private"]
        }
      ]
    }
    ```

    - The app saves, reads (for its download links) and deletes files, and lists an owner's folder to delete it with its owner. Deleting many files at once needs only `s3:DeleteObject` ([AWS: DeleteObjects](https://docs.aws.amazon.com/AmazonS3/latest/API/API_DeleteObjects.html)). The other three actions' names weren't found in the AWS pages read for this guide; plan 12's real-bucket check is what shows the policy is enough.
5. **Create its access key, and copy both values before you close the page.** On the user's **Security credentials** tab, choose **Create access key**, then **Application running outside AWS**, then **Create access key**.
    - **Warning:** "The secret access key can be retrieved only at the time you create it" ([AWS: access keys](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_access-keys.html)). Copy the **Access key** and the **Secret access key** straight into `.secrets`, or choose **Download .csv file**, before you choose **Done**. If you lose the secret, delete the key and create another.
6. **Fill in `.secrets`** with your region and bucket names. The public address is the bucket's own, in AWS's form `https://bucket-name.s3.region-code.amazonaws.com` ([AWS: virtual-hosted-style access](https://docs.aws.amazon.com/AmazonS3/latest/userguide/VirtualHosting.html#virtual-hosted-style-access)):

    ```
    STORAGE_BACKEND=aws
    STORAGE_S3_ENDPOINT_URL=
    STORAGE_S3_REGION=af-south-1
    STORAGE_S3_PUBLIC_BUCKET=myapp-files-public
    STORAGE_S3_PRIVATE_BUCKET=myapp-files-private
    STORAGE_S3_PUBLIC_BASE_URL=https://myapp-files-public.s3.af-south-1.amazonaws.com
    STORAGE_S3_ACCESS_KEY_ID=paste-the-access-key-here
    STORAGE_S3_SECRET_ACCESS_KEY=paste-the-secret-access-key-here
    ```

    - `STORAGE_S3_ENDPOINT_URL` stays empty: boto3 works out AWS's address from the region. An endpoint with `aws` stops the app at start-up, since it would send your AWS keys elsewhere.
    - A CloudFront address in front of the public bucket can be the public address instead.
7. Run `make down`, then `make upd`.

## Setting up Cloudflare R2

R2 has no regions to pick from a list: a new bucket's location is "set to Automatic by default", with optional hints (`wnam`, `enam`, `weur`, `eeur`, `apac`, `oc`) and jurisdictions (`eu`, `fedramp`, `us`). A jurisdiction keeps the data inside it, and "Once an R2 bucket is created, the jurisdiction cannot be changed" ([R2: data location](https://developers.cloudflare.com/r2/reference/data-location/#available-jurisdictions)). A bucket in a jurisdiction has its own endpoint, with `.eu.`, `.fedramp.` or `.us.` before `r2.cloudflarestorage.com` ([R2: S3 API](https://developers.cloudflare.com/r2/api/s3/api/)). Downloads cost nothing: "There are no charges for egress for any storage class" ([R2: pricing](https://developers.cloudflare.com/r2/pricing/)).

1. **Create the two buckets.** In the Cloudflare dashboard, open **R2 Object Storage** from the left menu, then **Create bucket**, twice, for example `myapp-files-public` and `myapp-files-private`. Choose the same location for both.
2. **Make only the public bucket readable.** Open the public bucket, then **Settings**, then **Public Development URL**, then **Enable**; type `allow` and choose **Allow**. Copy the address it shows, `https://pub-…r2.dev`: it is `STORAGE_S3_PUBLIC_BASE_URL`, with no `/` at the end.
    - **Warning:** the `r2.dev` address "is rate-limited and should only be used for development purposes"; "For production use, add your domain to Cloudflare instead", under the same bucket's **Settings**, **Custom Domains** ([R2: public buckets](https://developers.cloudflare.com/r2/buckets/public-buckets/)). The custom domain is then the public address.
    - **Never enable either on the private bucket.**
    - An `r2.dev` address may not open on your network at all: in plan 12's checks, the home router gave no address for it all day, while Cloudflare's DNS (1.1.1.1) and Google's (8.8.8.8) both did. Try another network, or another DNS server, before suspecting the app; a deployment uses its own domain instead.
3. **Create an API token for the app.** On the R2 overview page, choose **Manage API tokens**, then **Create API token**. Give it **Object Read & Write**, and under the buckets it applies to choose **only** your two buckets ([R2: API tokens](https://developers.cloudflare.com/r2/api/tokens/#permissions)). Then **Create API Token**.
4. **Copy the two S3 values before you leave the page.** The page shows a **Token value**, an **Access Key ID** and a **Secret Access Key**. The app needs only the last two: the token value is for Cloudflare's own API.
    - **Warning:** you can't see the Secret Access Key again after this page ([R2: API tokens](https://developers.cloudflare.com/r2/api/tokens/)). Copy it into `.secrets` now. If you lose it, create a new token.
5. **Find your account's endpoint.** It is `https://<ACCOUNT_ID>.r2.cloudflarestorage.com` ([R2: S3 API](https://developers.cloudflare.com/r2/api/s3/api/)). The **S3 API** address on a bucket's **Settings** page is this, followed by `/` and the bucket's name; drop that last part.
    - **Warning:** put `.eu.` (or `.fedramp.`, `.us.`) in the endpoint only if your buckets were created in that jurisdiction. A mismatch makes R2 answer `NoSuchBucket` for buckets that exist, and the app's seed stops at start-up; plan 12's real-bucket check met exactly this.
6. **Fill in `.secrets`:**

    ```
    STORAGE_BACKEND=r2
    STORAGE_S3_ENDPOINT_URL=https://your-account-id.r2.cloudflarestorage.com
    STORAGE_S3_REGION=auto
    STORAGE_S3_PUBLIC_BUCKET=myapp-files-public
    STORAGE_S3_PRIVATE_BUCKET=myapp-files-private
    STORAGE_S3_PUBLIC_BASE_URL=https://pub-your-id.r2.dev
    STORAGE_S3_ACCESS_KEY_ID=paste-the-access-key-id-here
    STORAGE_S3_SECRET_ACCESS_KEY=paste-the-secret-access-key-here
    ```

    - With `r2` the app always signs for R2's region, `auto` ([R2: bucket region](https://developers.cloudflare.com/r2/api/s3/api/#bucket-region)), whatever `STORAGE_S3_REGION` says; an empty endpoint stops the app at start-up.
    - R2's download links can't use a custom domain ([R2: presigned URLs](https://developers.cloudflare.com/r2/api/s3/presigned-urls/#custom-domains)). That's fine: documents always use the endpoint's address, never the public one.
7. Run `make down`, then `make upd`.

**Keep both providers' settings in `.secrets`?** Put each block in, and comment out (`#` in front of every line) the one you aren't using: `.env` takes the last value of each name.

## Trying S3 locally: the bundled LocalStack

In development, LocalStack stands in for S3, so the S3 path can be tried without a cloud account.

1. Make a free LocalStack account. Its free plan is for non-commercial use only, so a commercial project leaves this off or buys a plan.
2. Copy your **Developer Token** from `https://app.localstack.cloud/workspace/auth-tokens`, and add both lines to `.secrets`:

    ```
    LOCALSTACK_AUTH_TOKEN=paste-your-developer-token-here
    LOCALSTACK_ENABLED=true
    ```

3. Run `make down`, then `make upd`. `make upd` also starts the `localstack` container (the `localstack` profile), and points the S3 settings at it, overriding any in `.secrets`: `STORAGE_BACKEND=s3-compatible`, the address `http://s3.localhost.localstack.cloud:4566`, the buckets `public-files` and `private-files`, and LocalStack's own keys, `test` and `test`. A start-up script makes the two buckets.

The app and your browser both reach LocalStack at `s3.localhost.localstack.cloud:4566`: inside Docker a network alias gives that name to the container, and on your machine LocalStack's public DNS points it at `localhost`. A download link is signed for that address, so a link made by the app works in your browser. A router with DNS rebind protection may block that name.

LocalStack checks download links like AWS does: a changed signature or a link older than 60 seconds is refused with `403`. It can't show everything a real bucket does: it lets anyone read any bucket, private ones included, and it keeps no files once its container is recreated. Try a real bucket before going live. It is for development only: `make upd` refuses `LOCALSTACK_ENABLED=true` with `ENVIRONMENT=production`.

## Seeing what is stored

**The files.** On disk, the folders themselves. In Docker they are inside the `app` container, so list them there, with your `APP_SERVICE_NAME` after `-p` (it names the stack) and `-T` to print plainly:

```
docker compose -p fast-api-clean-template exec -T app \
  ls -R /srv/storage
```

On LocalStack, each bucket answers a plain listing, for example:

```
curl -s http://s3.localhost.localstack.cloud:4566/public-files
```

On AWS or R2, their own consoles.

**The rows.** Each file has a row in one of four tables, one per kind of owner. This query lists them all, newest first, in Adminer (`http://localhost:8080`, development) or `psql`:

```sql
SELECT 'user_images' AS kind, id, storage_key, filename, content_type, size_bytes, created_at
FROM user_images
UNION ALL
SELECT 'organization_images', id, storage_key, filename, content_type, size_bytes, created_at
FROM organization_images
UNION ALL
SELECT 'user_documents', id, storage_key, filename, content_type, size_bytes, created_at
FROM user_documents
UNION ALL
SELECT 'organization_documents', id, storage_key, filename, content_type, size_bytes, created_at
FROM organization_documents
ORDER BY created_at DESC;
```

A row's `storage_key` is the file's path under the storage folder on disk (`/srv/storage` in Docker), so the two can be matched by eye.

**Files that outlive their row.** A file is written before its row and deleted after it, so a crash in between can leave a file no row points at. It is harmless, since nothing links to it, and shows up in the folder or bucket with no row in the query above.

## Files leave with their owner

Deleting an account or an organization deletes its rows (`ON DELETE CASCADE`) and, through the outbox, every file in its folder in both places, `users/<user_id>` or `organizations/<organization_id>`. With Celery on, the worker does it a few seconds later, and a crash can't lose it (see [Domain Events & Outbox](../core-patterns/domain-events-outbox.md)).

## `env.example`'s file storage variables

| Variable | Default | Notes |
|---|---|---|
| `STORAGE_BACKEND` | `local` | `local`, `aws`, `r2` or `s3-compatible`; anything else stops the app at start-up |
| `STORAGE_LOCAL_ROOT` | `var/storage` | the folder, with `public/` and `private/` inside |
| `STORAGE_IMAGE_MAX_BYTES` | `5242880` | 5 MiB per picture; bigger gets `413` |
| `STORAGE_DOCUMENT_MAX_BYTES` | `10485760` | 10 MiB per document; bigger gets `413` |
| `STORAGE_DOCUMENTS_MAX` | `10` | documents per user or organization; one more gets `409` |
| `ORGANIZATION_IMAGES_MAX` | `10` | images per organization, an Organizations setting; one more gets `409` |
| `STORAGE_SIGNED_URL_TTL_S` | `60` | how long a download link works, with `aws`, `r2` or `s3-compatible` |
| `STORAGE_S3_*` | empty | the endpoint, region, two buckets and public address, above; the two keys in `.secrets` |
| `LOCALSTACK_ENABLED` | `false` | `true` starts the bundled LocalStack (development only) |
