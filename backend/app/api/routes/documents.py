import uuid

from fastapi import APIRouter, HTTPException, Request, Response, UploadFile, status

from app.api.deps import AppSettings, CurrentUser, DbSession, Limiter
from app.api.rate_limiting import enforce_rate_limit
from app.ingestion.pdf import looks_like_pdf
from app.schemas.chat import PageOut
from app.schemas.documents import DocumentOut
from app.services import documents as service
from app.worker import notify_worker

router = APIRouter(prefix="/documents", tags=["documents"])

NOT_FOUND = "Document not found."


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    file: UploadFile,
    request: Request,
    user: CurrentUser,
    db: DbSession,
    limiter: Limiter,
    settings: AppSettings,
) -> DocumentOut:
    await enforce_rate_limit(
        limiter,
        "upload",
        f"user:{user.id}",
        settings.upload_max_attempts,
        settings.upload_window_seconds,
    )

    # Read one byte past the limit to tell "exactly at the limit" from "over it".
    data = await file.read(settings.max_upload_bytes + 1)
    await file.close()
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"The file is larger than {settings.max_upload_mb} MB.",
        )
    # The declared content type and file extension are chosen by the client; only the
    # file's own header is checked.
    if not looks_like_pdf(data):
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Only PDF files can be uploaded."
        )

    try:
        document = await service.create_document(
            db, user, file.filename or "", data, settings.max_documents_per_user
        )
    except service.DuplicateDocumentError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="You have already uploaded this file."
        ) from None
    except service.DocumentLimitError:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f"You can keep up to {settings.max_documents_per_user} documents. "
            "Delete some to upload more.",
        ) from None

    await db.commit()
    await notify_worker(request.app.state.redis)
    return DocumentOut.model_validate(document)


@router.get("")
async def list_documents(user: CurrentUser, db: DbSession) -> list[DocumentOut]:
    return [DocumentOut.model_validate(d) for d in await service.list_documents(db, user)]


@router.get("/{document_id}")
async def get_document(document_id: uuid.UUID, user: CurrentUser, db: DbSession) -> DocumentOut:
    document = await service.get_document(db, user, document_id)
    # 404 rather than 403 for other users' documents, so ids cannot be probed.
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return DocumentOut.model_validate(document)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    if not await service.delete_document(db, user, document_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{document_id}/retry", status_code=status.HTTP_202_ACCEPTED)
async def retry_document(
    document_id: uuid.UUID, request: Request, user: CurrentUser, db: DbSession
) -> DocumentOut:
    document = await service.requeue_document(db, user, document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    await db.commit()
    await notify_worker(request.app.state.redis)
    return DocumentOut.model_validate(document)


@router.get("/{document_id}/pages/{page_number}")
async def get_page(
    document_id: uuid.UUID, page_number: int, user: CurrentUser, db: DbSession
) -> PageOut:
    """The cleaned text of one page, for showing a cited passage in context.

    Citations open this text view rather than the uploaded PDF itself: uploaded files
    are never served back, so a hostile PDF cannot be delivered to a browser.
    """
    document = await service.get_document(db, user, document_id)
    if document is None or document.page_count is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    text = await service.get_page_text(db, user, document_id, page_number)
    if text is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Page not found.")
    return PageOut(
        document_id=document.id,
        document_name=document.filename,
        page_number=page_number,
        page_count=document.page_count,
        text=text,
    )
