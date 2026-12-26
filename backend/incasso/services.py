"""Business logic of the incassi: saving one with its payments and documents."""

import logging
import os
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, select, true
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from core.db.models import (
    Client,
    Incasso,
    Media,
    Payment,
    TypeOfMedia,
    TypeOfPayment,
    User,
)
from incasso.pdf import generate_incasso_pdf, generate_riepilogo_pdf
from incasso.schema import PaymentFromForm

__all__ = [
    "PDF_BASE_PATH",
    "create_incasso",
    "delete_incasso",
    "get_incasso",
    "get_media",
    "visible_to",
]

logger = logging.getLogger(__name__)

PDF_BASE_PATH = "./generated"


def visible_to(model: type[Incasso] | type[Media], user: User) -> ColumnElement[bool]:
    """
    The ownership filter of every query on incassi and media: a driver sees
    only their own rows, an administrator sees everyone's

    :param model: The model queried, ``Incasso`` or ``Media``
    :param user: The user making the request
    :return: The condition to put in the query's ``where``
    """
    return true() if user.is_superuser else model.user_id == user.id


def create_incasso(
    db: Session,
    user: User,
    payments: list[PaymentFromForm],
    images: list[tuple[str, bytes]],
) -> Incasso:
    """
    Save an incasso with its payments, its envelope and, when there are
    images, its A4 summary, in a single transaction: either everything is
    saved or nothing is, and the PDFs written are removed on failure

    :param db: The session of the request
    :param user: The driver the incasso belongs to
    :param payments: The payments, at least one
    :param images: The checked images of the summary, as returned by
        ``incasso.images.read_images``
    :raise HTTPException: 404 when a client code does not exist, 500 when the
        documents cannot be generated or saved
    :return: The saved incasso
    """
    client_codes = {p.client_code for p in payments}
    client_in_db = set(
        db.scalars(select(Client.code).where(Client.code.in_(client_codes)))
    )
    missing = sorted(client_codes - client_in_db)
    if missing:
        logger.warning(
            "User %s tried to create an incasso with unknown clients %s",
            user.id,
            missing,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Clients {', '.join(list(map(str, missing)))} not found",
        )

    # Read before the try: after a rollback the user is expired.
    user_id = user.id
    written: list[str] = []
    try:
        incasso = Incasso(
            user=user,
            creation_date=datetime.now(),
            payments=[
                Payment(
                    # The model enum, as a reload would give: the envelope
                    # prints its Italian value.
                    type_of_payment=TypeOfPayment[p.type_of_payment.value],
                    amount=p.amount,
                    client_code=p.client_code,
                )
                for p in payments
            ],
        )
        db.add(incasso)
        # The id names the PDFs, and the envelope reads the payments' clients.
        db.flush()

        documents = [(TypeOfMedia.envelope, "busta", generate_incasso_pdf(incasso))]
        if images:
            documents.append(
                (TypeOfMedia.scan, "riepilogo", generate_riepilogo_pdf(images))
            )

        day = incasso.creation_date.strftime("%Y-%m-%d")
        for type_of_media, folder, pdf in documents:
            os.makedirs(f"{PDF_BASE_PATH}/{folder}", exist_ok=True)
            path = f"{PDF_BASE_PATH}/{folder}/incasso_{incasso.id}_{day}.pdf"
            # Listed first, so a file broken halfway is removed as well.
            written.append(path)
            pdf.write_pdf(target=path)
            logger.debug("Incasso %s: wrote %s", incasso.id, path)
            incasso.media.append(
                Media(
                    creation_date=incasso.creation_date,
                    pdf_path=path,
                    type_of_media=type_of_media,
                    user=user,
                )
            )

        incasso_id = incasso.id
        db.commit()
    except Exception:
        for path in written:
            if os.path.exists(path):
                os.remove(path)
                logger.warning("Removed %s of the incasso not saved", path)
        db.rollback()
        logger.exception("Could not create the incasso for user %s", user_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not create the incasso",
        ) from None

    logger.info(
        "User %s created incasso %s: %d payments, total %.2f €, %d images, "
        "documents %s",
        user_id,
        incasso_id,
        len(payments),
        sum(p.amount for p in payments),
        len(images),
        written,
    )
    return incasso


def get_media(db: Session, user: User, media_id: int) -> Media:
    """
    Get a media visible to the user. Its file may be gone from the disk: who
    needs it has to check

    :param db: The session of the request
    :param user: The user making the request
    :param media_id: The media to get
    :raise HTTPException: 404 when the media is not visible to the user
    :return: The media
    """
    media = db.scalar(
        select(Media).where(Media.id == media_id, visible_to(Media, user))
    )
    if not media:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document not found"
        )
    return media


def get_incasso(db: Session, user: User, incasso_id: int) -> Incasso:
    """
    Get an incasso visible to the user

    :param db: The session of the request
    :param user: The user making the request
    :param incasso_id: The incasso to get
    :raise HTTPException: 404 when the incasso is not visible to the user
    :return: The incasso, with its documents in ``media``
    """
    incasso = db.scalar(
        select(Incasso).where(Incasso.id == incasso_id, visible_to(Incasso, user))
    )
    if not incasso:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Incasso not found"
        )
    return incasso


def delete_incasso(db: Session, user: User, incasso_id: int) -> None:
    """
    Delete an incasso with its payments, its documents and their media
    The deletes have CASCADE on the models

    :param db: The session of the request
    :param user: The user making the request
    :param incasso_id: The incasso to delete
    :raise HTTPException: 404 when the incasso is not visible to the user, 500
        when it cannot be deleted
    """
    # Read before the commit: afterwards the user is expired.
    user_id = user.id
    try:
        incasso = get_incasso(db, user, incasso_id)
        paths = [m.pdf_path for m in incasso.media]

        # deleting cascade on media and payment
        db.delete(incasso)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Could not delete incasso %s", incasso_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not delete the incasso",
        ) from None

    for path in paths:
        try:
            os.remove(path)
        except OSError as error:
            logger.error("Could not remove %s: %s", path, error)

    logger.info("User %s deleted incasso %s", user_id, incasso_id)
