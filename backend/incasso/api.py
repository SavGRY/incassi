import io
import logging
import os
import zipfile

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
import pypdfium2
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from starlette.responses import FileResponse, Response

from core.db.database import get_db
from core.deps import CurrentUser, get_current_user
from core.db.models import Incasso, Media, TypeOfMedia
from incasso import services
from incasso.images import read_images
from incasso.schema import IncassoDocument, PaymentListModel

logger = logging.getLogger(__name__)

# 72 dpi times this: an A4 page becomes about 300x420 px, sharp on a card.
PREVIEW_SCALE = 0.5
router = APIRouter(
    prefix="/incassi",
    tags=["incasso"],
    dependencies=[Depends(get_current_user)],
)


@router.post(path="", status_code=status.HTTP_201_CREATED)
def create_incasso(
    user: CurrentUser,
    list_of_payment: PaymentListModel = Form(...),
    list_of_images: list[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    """
    API that saves an incasso with its payments and generates its documents

    :param user: The current user from the request
    :param list_of_payment: The payments, as a JSON form field
    :param list_of_images: The photos or scans of the receipts and cheques
    :param db: The db session, defaults to Depends(get_db)
    :raise HTTPException: 404 for an unknown client, 413/422 for a bad image,
        500 when the documents cannot be generated
    :return: A message with the number of payments saved
    """
    # Every check on the images runs before anything is written.
    images = read_images(list_of_images or [])
    payments = list_of_payment.payment_list
    services.create_incasso(db=db, user=user, payments=payments, images=images)
    return {"message": f"Incasso successfully created with {len(payments)} payments"}


@router.get(path="/documents", response_model=list[IncassoDocument])
def list_incasso_documents(
    user: CurrentUser,
    limit: int | None = Query(default=None, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """
    API that lists the documents of the incassi visible to the caller (all of
    them for an administrator), newest first

    :param user: The current user from the request
    :param limit: How many documents to return, all of them when omitted
    :param db: The db session, defaults to Depends(get_db)
    :return: The documents, empty when there is none
    """
    media_list = db.scalars(
        select(Media)
        .options(selectinload(Media.incasso).selectinload(Incasso.payments))
        .where(services.visible_to(Media, user), Media.incasso_id.is_not(None))
        .order_by(Media.creation_date.desc(), Media.id.desc())
        .limit(limit)
    ).all()
    return [
        IncassoDocument(
            id=m.id,
            incasso_id=m.incasso_id,
            type_of_media=m.type_of_media,
            creation_date=m.creation_date,
            payments_count=len(m.incasso.payments),
            total=sum(p.amount for p in m.incasso.payments),
        )
        for m in media_list
    ]


@router.get(
    path="/documents/{media_id}/preview",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
)
def preview_media(
    user: CurrentUser,
    media_id: int,
    db: Session = Depends(get_db),
):
    """
    API that renders the first page of a document visible to the caller as a PNG

    :param user: The current user from the request
    :param media_id: The document to preview
    :param db: The db session, defaults to Depends(get_db)
    :return: The PNG, 404 when the document is not visible to the caller or
        its file is gone
    """
    media = services.get_media(db, user, media_id)
    if not os.path.isfile(media.pdf_path):
        logger.warning("The file %s of media %s is gone", media.pdf_path, media.id)
        raise HTTPException(status_code=404, detail="Document not found")

    pdf = pypdfium2.PdfDocument(media.pdf_path)

    try:
        image = pdf[0].render(scale=PREVIEW_SCALE).to_pil()
    finally:
        pdf.close()

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return Response(
        content=buffer.getvalue(),
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.get(
    path="/{incasso_id}/documents",
    status_code=status.HTTP_200_OK,
    response_class=FileResponse,
    response_description="The generated incasso pdf",
)
def download_incasso(
    user: CurrentUser,
    incasso_id: int,
    db: Session = Depends(get_db),
    type_of_download: str = "",
):
    """
    API that downloads the documents of one type of an incasso visible to the
    caller

    :param user: The current user from the request
    :param incasso_id: The incasso whose documents are downloaded
    :param db: The db session, defaults to Depends(get_db)
    :param type_of_download: The type of document, as a ``TypeOfMedia`` value
    :raise HTTPException: 404 for an unknown type, an incasso not visible to the
        caller, or one without documents of that type
    :return: The PDF, or a zip when there are several
    """
    # The column stores the enum *member*, so the raw string has to be resolved
    # first: comparing the column against a bare value raises a LookupError.
    try:
        media_type = TypeOfMedia(type_of_download)
    except ValueError:
        raise HTTPException(
            status_code=404,
            detail=f"Type of download {type_of_download} not found",
        )

    # The incasso must be visible to the caller, otherwise anyone authenticated
    # could download everybody else's documents by guessing an id.
    incasso = services.get_incasso(db, user, incasso_id)

    media_list = [m for m in incasso.media if m.type_of_media == media_type]

    if not media_list:
        raise HTTPException(status_code=404, detail="No file found for this incasso")

    if len(media_list) > 1:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
            for m in media_list:
                name = os.path.basename(m.pdf_path)
                with open(m.pdf_path, "rb") as f:
                    zip_file.writestr(name, f.read())

        return Response(
            content=buffer.getvalue(),
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="incasso_{incasso_id}.zip"'
            },
        )

    media = media_list[0]
    return FileResponse(
        path=media.pdf_path,
        filename=os.path.basename(media.pdf_path),
        media_type="application/pdf",
    )


@router.delete(path="/{incasso_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_incasso(
    user: CurrentUser,
    incasso_id: int,
    db: Session = Depends(get_db),
) -> None:
    """
    API that deletes an incasso visible to the caller, with its payments and
    all its documents

    :param user: The current user from the request
    :param incasso_id: The incasso to delete
    :param db: The db session, defaults to Depends(get_db)
    :raise HTTPException: 404 when the incasso is not visible to the caller,
        500 when it cannot be deleted
    """
    services.delete_incasso(db=db, user=user, incasso_id=incasso_id)
