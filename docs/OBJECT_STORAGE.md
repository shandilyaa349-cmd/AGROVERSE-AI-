# Private object storage

AGROVERSE uses a storage adapter so local development and production do not share the same durability assumptions.

- Development: `STORAGE_BACKEND=local` writes to `backend/storage_data` for deterministic local verification.
- Production: `STORAGE_BACKEND=s3`, `r2`, or `minio` uses a private S3-compatible bucket. Production refuses to use local filesystem storage.
- Uploads remain validated, tenant-scoped, private, and recorded in `stored_files` with a SHA-256 digest.
- The API issues a short-lived application download token after authorization. For S3-compatible storage, the authorized download endpoint then returns a short-lived S3 presigned `GET` redirect. The bucket is never public.

## Production configuration

```dotenv
APP_ENV=production
STORAGE_BACKEND=s3
S3_ENDPOINT_URL=https://<account>.r2.cloudflarestorage.com  # R2; leave empty for AWS S3
S3_BUCKET_NAME=agroverse-private
S3_ACCESS_KEY_ID=...
S3_SECRET_ACCESS_KEY=...
S3_REGION=auto                                      # use an AWS region for AWS S3
S3_PRESIGNED_URL_TTL_SECONDS=120
```

For MinIO, set `S3_ENDPOINT_URL` to the private MinIO endpoint and use a dedicated access key with access only to the bucket. Configure the bucket with private ACLs, encryption, versioning, lifecycle/retention, and backups according to the provider. Do not place these credentials in frontend variables or commit them to Git.

The application still performs the organization/role and quarantine checks before issuing any redirect. The maximum presigned lifetime is capped at five minutes and defaults to the existing 120-second download-token lifetime.
