import json
import uuid
import mimetypes
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException

from app.core.config import settings

_bucket_ready = False


def _get_client():
    return boto3.client(
        "s3",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )


def _ensure_bucket_public(client):
    """Enable public-read on the bucket via bucket policy (ACLs disabled by default on new buckets)."""
    global _bucket_ready
    if _bucket_ready:
        return
    try:
        client.put_public_access_block(
            Bucket=settings.AWS_S3_BUCKET,
            PublicAccessBlockConfiguration={
                "BlockPublicAcls": False,
                "IgnorePublicAcls": False,
                "BlockPublicPolicy": False,
                "RestrictPublicBuckets": False,
            },
        )
        policy = json.dumps({
            "Version": "2012-10-17",
            "Statement": [{
                "Sid": "PublicReadGetObject",
                "Effect": "Allow",
                "Principal": "*",
                "Action": "s3:GetObject",
                "Resource": f"arn:aws:s3:::{settings.AWS_S3_BUCKET}/*",
            }],
        })
        client.put_bucket_policy(Bucket=settings.AWS_S3_BUCKET, Policy=policy)
        _bucket_ready = True
    except (BotoCoreError, ClientError):
        # If we lack permission to set the policy, uploads still succeed;
        # the bucket owner must configure public access manually.
        _bucket_ready = True


def upload_file_to_s3(file_bytes: bytes, filename: str, folder: str) -> str:
    """Upload bytes to S3 and return the public URL."""
    if not settings.AWS_S3_BUCKET:
        raise HTTPException(status_code=500, detail="S3 bucket not configured")

    ext = Path(filename).suffix.lower() if filename else ""
    key = f"{folder}/{uuid.uuid4().hex}{ext}"

    content_type = mimetypes.guess_type(filename)[0] if filename else None
    if not content_type:
        content_type = "application/octet-stream"

    try:
        client = _get_client()
        _ensure_bucket_public(client)
        client.put_object(
            Bucket=settings.AWS_S3_BUCKET,
            Key=key,
            Body=file_bytes,
            ContentType=content_type,
        )
    except (BotoCoreError, ClientError) as exc:
        raise HTTPException(status_code=500, detail=f"S3 upload failed: {exc}") from exc

    return f"https://{settings.AWS_S3_BUCKET}.s3.{settings.AWS_REGION}.amazonaws.com/{key}"
