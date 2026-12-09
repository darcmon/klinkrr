from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from fastapi.responses import StreamingResponse

from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.session import get_db
from backend.dependencies import OwnerContext, get_current_admin, get_owner_context
from backend.models.admin_user import AdminUser
from backend.services import scoping
from backend.services.content_disposition import content_disposition
from backend.schemas.file_version import VersionArchiveResponse, FileVersionResponse
from backend.services.approval_service import approval_service
from backend.services.file_service import file_service

router = APIRouter(prefix="/admin", tags=["archive"])


@router.get("/locations/{slug}/versions", response_model=VersionArchiveResponse)
async def list_versions(
    slug: str,
    status: str | None = Query(None),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    context: OwnerContext = Depends(get_owner_context),
):
    location = await scoping.get_location(db, slug=slug, **context.owner)
    if not location:
        raise HTTPException(status_code=404, detail="Location not found")
    versions, total = await approval_service.get_versions_for_location(
        db=db,
        location_id=location.id,
        status=status,
        page=page,
        per_page=per_page,
    )

    return VersionArchiveResponse(
        location_slug=location.slug,
        location_display_name=location.display_name,
        public_path=f"{context.path_prefix}/{location.slug}",
        versions=versions,
        total=total,
        page=page,
        per_page=per_page,
    )


@router.get("/versions/{version_id}/download")
async def download_version(
    version_id: UUID,
    db: AsyncSession = Depends(get_db),
    context: OwnerContext = Depends(get_owner_context),
):
    version = await scoping.get_version(db, version_id=version_id, **context.owner)
    if not version:
        raise HTTPException(status_code=404, detail="Version not found")

    if version.kind == "link":
        raise HTTPException(
            status_code=400,
            detail="Link versions do not have a downloadable file",
        )
    return StreamingResponse(
        file_service.stream_file(version.s3_key),
        media_type=version.content_type,
        headers={
            "Content-Disposition": content_disposition(
                "attachment", version.original_filename
            ),
        },
    )


@router.delete("/versions/{version_id}", status_code=204)
async def delete_version(
    version_id: UUID,
    db: AsyncSession = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
    context: OwnerContext = Depends(get_owner_context),
):
    version = await scoping.get_version(db, version_id=version_id, **context.owner)
    if not version:
        raise HTTPException(status_code=404, detail="Version not found")
    if version.uploaded_by_id != admin.id and not context.can("manage_locations"):
        raise HTTPException(
            status_code=403,
            detail="You can only delete versions you uploaded",
        )

    try:
        await approval_service.soft_delete_version(db=db, version_id=version_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
