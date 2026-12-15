"""Create the app's private Supabase Storage buckets from backend/.env."""

from supabase import create_client

from .config import get_settings


BUCKETS = (
    "customer-documents",
    "printing-uploads",
    "repair-images",
    "receipts",
    "business-documents",
    "invoices",
)
ALLOWED_MIME_TYPES = [
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "image/png",
    "image/jpeg",
    "image/webp",
]
MAX_FILE_SIZE = 10 * 1024 * 1024


def value(bucket: object, key: str):
    if isinstance(bucket, dict):
        return bucket.get(key)
    return getattr(bucket, key, None)


def main() -> None:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_storage_key:
        raise SystemExit(
            "Set SUPABASE_URL and SUPABASE_SECRET_KEY in backend/.env first."
        )

    storage = create_client(
        settings.supabase_url, settings.supabase_storage_key
    ).storage
    existing = {value(bucket, "id"): bucket for bucket in storage.list_buckets()}

    for bucket_id in BUCKETS:
        bucket = existing.get(bucket_id)
        if bucket is not None:
            if value(bucket, "public") is True:
                raise SystemExit(
                    f"Bucket {bucket_id!r} already exists and is public. Make it private in Supabase before using it."
                )
            storage.update_bucket(
                bucket_id,
                options={
                    "public": False,
                    "allowed_mime_types": ALLOWED_MIME_TYPES,
                    "file_size_limit": MAX_FILE_SIZE,
                },
            )
            print(f"Configured existing private bucket: {bucket_id}")
            continue

        storage.create_bucket(
            bucket_id,
            options={
                "public": False,
                "allowed_mime_types": ALLOWED_MIME_TYPES,
                "file_size_limit": MAX_FILE_SIZE,
            },
        )
        print(f"Created private bucket: {bucket_id}")

    print("Supabase Storage setup complete. All configured buckets are private.")


if __name__ == "__main__":
    main()
