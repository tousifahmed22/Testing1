from fastapi import APIRouter, Depends, File, UploadFile

from app.core.deps import get_current_user
from app.core.s3 import upload_file_to_s3

router = APIRouter(prefix="/uploads", tags=["uploads"])


@router.post("/media")
async def upload_media(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
):
    """Upload a photo, video, or document to S3 and return its public URL."""
    data = await file.read()
    url = upload_file_to_s3(data, file.filename or "media", "media")
    return {"url": url}
