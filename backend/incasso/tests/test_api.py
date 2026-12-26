import io
import json
import os
from datetime import datetime

import pypdfium2
import pypdfium2.raw as pdfium_c
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from core.db.models import (
    Client,
    Incasso,
    Media,
    Payment,
    TypeOfMedia,
    TypeOfPayment,
    User,
)
from core.domain import API_PREFIX
from core.main import app
from incasso import services
from incasso.images import MAX_IMAGE_BYTES, MAX_IMAGES
from incasso.pdf import (
    _get_html_for_envelope,
    _get_html_for_riepologo,
    generate_incasso_pdf,
    generate_riepilogo_pdf,
)
from incasso.tests.conftest import TEST_CLIENT_CODE

client = TestClient(app)

CREATE_URL = f"{API_PREFIX}/incassi"
LIST_URL = f"{API_PREFIX}/incassi/documents"

# The smallest valid PNG: a single transparent pixel.
PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000100e221bc330000000049454e44ae426082"
)


def payment_form(*payments: dict) -> dict:
    return {"list_of_payment": json.dumps({"payment_list": list(payments)})}


def a_payment(**overrides) -> dict:
    return {
        "client_code": TEST_CLIENT_CODE,
        "type_of_payment": "cash",
        "amount": 120.5,
    } | overrides


def test_create_incasso_requires_authentication():
    response = client.post(CREATE_URL, data=payment_form(a_payment()))

    assert response.status_code == 401


def test_create_incasso_takes_the_user_from_the_session(
    auth_headers, db_session, test_user, generated_dir
):
    response = client.post(
        CREATE_URL,
        data=payment_form(a_payment(), a_payment(type_of_payment="check", amount=80)),
        files=[("list_of_images", ("ricevuta.png", PNG_BYTES, "image/png"))],
        headers=auth_headers,
    )

    assert response.status_code == 201
    incasso = db_session.scalars(
        select(Incasso).where(Incasso.user_id == test_user.id)
    ).one()
    assert sorted(p.amount for p in incasso.payments) == [80, 120.5]
    assert len(incasso.media) == 2
    assert all(os.path.isfile(m.pdf_path) for m in incasso.media)
    assert {os.path.dirname(m.pdf_path) for m in incasso.media} == {
        f"{generated_dir}/busta",
        f"{generated_dir}/riepilogo",
    }


def test_envelope_prints_the_payment_type_in_italian(auth_headers, monkeypatch):
    html = []

    def spy(incasso):
        html.append(_get_html_for_envelope(incasso))
        return generate_incasso_pdf(incasso)

    monkeypatch.setattr("incasso.services.generate_incasso_pdf", spy)

    response = client.post(
        CREATE_URL,
        data=payment_form(a_payment(), a_payment(type_of_payment="check")),
        headers=auth_headers,
    )

    assert response.status_code == 201
    assert "contanti" in html[0]
    assert "assegno" in html[0]


def test_envelope_groups_the_payments_by_client_and_type():
    rossi = Client(code=1, name="rossi")
    bianchi = Client(code=2, name="bianchi")
    payments = [
        Payment(
            client_code=1, client=rossi, type_of_payment=TypeOfPayment.cash, amount=50
        ),
        Payment(
            client_code=2,
            client=bianchi,
            type_of_payment=TypeOfPayment.check,
            amount=30,
        ),
        Payment(
            client_code=1, client=rossi, type_of_payment=TypeOfPayment.cash, amount=50
        ),
        Payment(
            client_code=1, client=rossi, type_of_payment=TypeOfPayment.check, amount=50
        ),
    ]
    incasso = Incasso(creation_date=datetime(2026, 12, 20), payments=payments)

    # HTML collapses whitespace, and so does the check.
    html = " ".join(_get_html_for_envelope(incasso).split())

    assert html.count("<li>") == 3
    assert (
        "<span>rossi</span> <span>contanti</span> "
        "<span class='amount'>2 &times; &#8364; 50,00</span>" in html
    )
    assert (
        "<span>rossi</span> <span>assegno</span> "
        "<span class='amount'>&#8364; 50,00</span>" in html
    )
    assert (
        "<span>bianchi</span> <span>assegno</span> "
        "<span class='amount'>&#8364; 30,00</span>" in html
    )
    # Rossi (code 1) first, both lines together, though Bianchi paid between.
    assert html.index("<span>rossi</span> <span>assegno") < html.index("bianchi")


# What most printers leave blank along the edges is about 5mm.
PRINT_MARGIN = 9 / 25.4 * 72


@pytest.mark.parametrize(
    ("clients", "name", "pages"),
    [
        (1, "Rossi", 1),
        (24, "Rossi", 1),
        (25, "Rossi", 2),
        (80, "Rossi", 4),
        (30, "Autocarrozzeria Fratelli Bianchi e Figli di Mario SNC", None),
        (30, "R" * 90, None),
    ],
    ids=["one", "full", "one too many", "many", "long names", "unbreakable names"],
)
def test_envelope_prints_every_line_inside_the_margins(clients, name, pages):
    payments = [
        Payment(
            client_code=code,
            client=Client(code=code, name=f"#{name}"),
            type_of_payment=TypeOfPayment.check,
            amount=123456.78,
        )
        for code in range(clients)
    ]
    incasso = Incasso(creation_date=datetime(2026, 12, 20), payments=payments)

    pdf = pypdfium2.PdfDocument(generate_incasso_pdf(incasso).write_pdf())

    printed = 0
    for page in pdf:
        width, height = page.get_size()
        text_page = page.get_textpage()
        text = text_page.get_text_range()
        printed += text.count("#")
        assert "SAVINCAR" in text
        assert "LODI SRL" in text
        for index in range(text_page.count_chars()):
            left, bottom, right, top = text_page.get_charbox(index)
            if left == right:
                continue  # a space
            assert left >= PRINT_MARGIN and right <= width - PRINT_MARGIN
            assert bottom >= PRINT_MARGIN and top <= height - PRINT_MARGIN
    assert printed == clients
    assert pages is None or len(pdf) == pages


def test_envelope_escapes_the_client_name():
    evil = Client(code=1, name='<img src="http://example.com/x">')
    payment = Payment(
        client_code=1, client=evil, type_of_payment=TypeOfPayment.cash, amount=1
    )
    incasso = Incasso(creation_date=datetime(2026, 12, 20), payments=[payment])

    html = _get_html_for_envelope(incasso)

    assert "<img" not in html
    assert "&lt;img" in html


def test_create_incasso_refuses_an_unknown_client(auth_headers, db_session, test_user):
    response = client.post(
        CREATE_URL,
        data=payment_form(a_payment(), a_payment(client_code=TEST_CLIENT_CODE + 1)),
        headers=auth_headers,
    )

    assert response.status_code == 404
    assert_nothing_saved(db_session, test_user)


def test_create_incasso_saves_nothing_when_a_pdf_fails(
    auth_headers, db_session, test_user, generated_dir, monkeypatch
):
    """The envelope is written, the summary fails: no row and no file stays"""

    class BrokenSummary:
        def write_pdf(self, target):
            # A file broken halfway must go as well.
            with open(target, "wb") as f:
                f.write(b"%PDF-")
            raise OSError("disk full at /secret/path")

    monkeypatch.setattr(
        "incasso.services.generate_riepilogo_pdf", lambda images: BrokenSummary()
    )

    response = client.post(
        CREATE_URL,
        data=payment_form(a_payment()),
        files=[a_png()],
        headers=auth_headers,
    )

    assert response.status_code == 500
    assert "secret" not in response.text
    assert_nothing_saved(db_session, test_user)
    assert not [f for f in generated_dir.rglob("*") if f.is_file()]


def test_create_incasso_ignores_a_token_in_the_query(auth_headers, db_session):
    """The token belongs to the header: a query token must not pick the user"""
    response = client.post(
        f"{CREATE_URL}?token=not-a-real-token",
        data=payment_form(a_payment()),
        headers=auth_headers,
    )

    assert response.status_code == 201


def a_png(name: str = "ricevuta.png") -> tuple:
    return ("list_of_images", (name, PNG_BYTES, "image/png"))


def test_create_incasso_accepts_a_jpeg(auth_headers):
    jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 64

    response = client.post(
        CREATE_URL,
        data=payment_form(a_payment()),
        files=[("list_of_images", ("assegno.jpg", jpeg, "image/jpeg"))],
        headers=auth_headers,
    )

    assert response.status_code == 201


def test_create_incasso_refuses_an_empty_payment_list(
    auth_headers, db_session, test_user
):
    response = client.post(CREATE_URL, data=payment_form(), headers=auth_headers)

    assert response.status_code == 422
    assert_nothing_saved(db_session, test_user)


@pytest.mark.parametrize("amount", [0, -10, float("nan"), float("inf"), "nan", "inf"])
def test_create_incasso_refuses_an_amount_that_is_not_money(
    auth_headers, db_session, test_user, amount
):
    response = client.post(
        CREATE_URL, data=payment_form(a_payment(amount=amount)), headers=auth_headers
    )

    assert response.status_code == 422
    assert_nothing_saved(db_session, test_user)


def test_create_incasso_refuses_a_file_that_is_not_an_image(
    auth_headers, db_session, test_user
):
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><image href="http://x/"/></svg>'

    response = client.post(
        CREATE_URL,
        data=payment_form(a_payment()),
        # The declared type lies: only the bytes count.
        files=[("list_of_images", ("ricevuta.png", svg, "image/png"))],
        headers=auth_headers,
    )

    assert response.status_code == 422
    assert_nothing_saved(db_session, test_user)


def test_create_incasso_refuses_an_image_too_large(auth_headers, db_session, test_user):
    too_large = PNG_BYTES + b"\x00" * MAX_IMAGE_BYTES

    response = client.post(
        CREATE_URL,
        data=payment_form(a_payment()),
        files=[("list_of_images", ("grande.png", too_large, "image/png"))],
        headers=auth_headers,
    )

    assert response.status_code == 413
    assert_nothing_saved(db_session, test_user)


def test_create_incasso_refuses_too_many_images(auth_headers, db_session, test_user):
    response = client.post(
        CREATE_URL,
        data=payment_form(a_payment()),
        files=[a_png(f"{i}.png") for i in range(MAX_IMAGES + 1)],
        headers=auth_headers,
    )

    assert response.status_code == 422
    assert_nothing_saved(db_session, test_user)


def test_summary_uses_the_detected_image_type():
    html = _get_html_for_riepologo([("image/png", PNG_BYTES)])

    assert "data:image/png;base64," in html


def a_jpeg(width: int, height: int) -> tuple[str, bytes]:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "red").save(buffer, "JPEG")
    return ("image/jpeg", buffer.getvalue())


def images_per_page(images: list[tuple[str, bytes]]) -> list[int]:
    """How many images each page of the summary shows whole, none cut off"""
    pdf = pypdfium2.PdfDocument(generate_riepilogo_pdf(images).write_pdf())
    counts = []
    for page in pdf:
        width, height = page.get_size()
        boxes = [
            image.get_bounds()
            for image in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE])
        ]
        counts.append(
            sum(
                0 <= left and right <= width and 0 <= bottom and top <= height
                for left, bottom, right, top in boxes
            )
        )
    return counts


@pytest.mark.parametrize(
    ("images", "per_page"),
    [
        ([a_jpeg(1700, 1000)], [1]),
        ([a_jpeg(1700, 1000)] * 4, [3, 1]),
        ([a_jpeg(1680, 700)] * 5, [4, 1]),
        ([a_jpeg(1700, 1000)] * 2 + [a_jpeg(1680, 700)] * 3, [3, 2]),
        ([a_jpeg(1000, 1700)] * 4, [3, 1]),
        ([a_jpeg(1700, 1000)] * MAX_IMAGES, [3] * (MAX_IMAGES // 3)),
    ],
    ids=["one receipt", "receipts", "cheques", "mixed", "portrait", "the most"],
)
def test_summary_shows_every_image_and_no_blank_page(images, per_page):
    assert images_per_page(images) == per_page


def test_summary_puts_one_image_per_row():
    """Portrait images are narrow enough to sit side by side: they must not"""
    images = [a_jpeg(1000, 1700)] * 3
    page = pypdfium2.PdfDocument(generate_riepilogo_pdf(images).write_pdf())[0]
    boxes = [
        image.get_bounds()
        for image in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE])
    ]
    rows = sorted(((bottom, top) for _, bottom, _, top in boxes), reverse=True)

    assert len(rows) == 3
    assert all(
        above_bottom > below_top
        for (above_bottom, _), (_, below_top) in zip(rows, rows[1:], strict=False)
    )


def test_summary_prints_the_footer_on_every_page():
    pdf = pypdfium2.PdfDocument(
        generate_riepilogo_pdf([a_jpeg(1700, 1000)] * 4).write_pdf()
    )

    assert len(pdf) == 2
    for number, page in enumerate(pdf, start=1):
        width, height = page.get_size()
        # Only the bottom margin, and not what a printer leaves blank.
        footer = page.get_textpage().get_text_bounded(
            PRINT_MARGIN, 20, width - PRINT_MARGIN, 14 / 25.4 * 72
        )
        assert "SAVINCAR di Savini Alfonso" in footer
        assert f"Generato il {datetime.today():%d/%m/%Y}" in footer
        assert f"Pagina {number} di 2" in footer


def assert_nothing_saved(db_session, test_user) -> None:
    assert not db_session.scalars(
        select(Incasso).where(Incasso.user_id == test_user.id)
    ).all()
    assert not db_session.scalars(
        select(Payment).where(Payment.client_code == TEST_CLIENT_CODE)
    ).all()


def test_list_documents_requires_authentication():
    response = client.get(LIST_URL)

    assert response.status_code == 401


def test_list_documents_returns_the_newest_first_with_a_recap(auth_headers):
    client.post(CREATE_URL, data=payment_form(a_payment()), headers=auth_headers)
    client.post(
        CREATE_URL,
        data=payment_form(a_payment(), a_payment(type_of_payment="check", amount=80)),
        files=[a_png()],
        headers=auth_headers,
    )

    response = client.get(LIST_URL, headers=auth_headers)

    assert response.status_code == 200
    documents = response.json()
    assert [d["type_of_media"] for d in documents] == ["scan", "busta", "busta"]
    assert documents[0]["incasso_id"] == documents[1]["incasso_id"]
    assert documents[0]["payments_count"] == 2
    assert documents[0]["total"] == 200.5
    assert documents[2]["total"] == 120.5


def test_list_documents_honours_the_limit(auth_headers):
    client.post(
        CREATE_URL,
        data=payment_form(a_payment()),
        files=[a_png()],
        headers=auth_headers,
    )

    response = client.get(f"{LIST_URL}?limit=1", headers=auth_headers)

    assert len(response.json()) == 1


def test_list_documents_hides_the_other_users_documents(auth_headers, db_session):
    other = User(email="incasso-other@example.com", password="x", is_active=True)
    incasso = Incasso(user=other, creation_date=datetime.now())
    incasso.media = [Media(user=other, pdf_path="", type_of_media=TypeOfMedia.envelope)]
    db_session.add(incasso)
    db_session.commit()

    try:
        response = client.get(LIST_URL, headers=auth_headers)
        assert response.json() == []
    finally:
        db_session.delete(incasso)
        db_session.delete(other)
        db_session.commit()


def preview_url(media_id: int) -> str:
    return f"{API_PREFIX}/incassi/documents/{media_id}/preview"


def test_preview_renders_the_first_page_as_png(auth_headers):
    client.post(CREATE_URL, data=payment_form(a_payment()), headers=auth_headers)
    document = client.get(LIST_URL, headers=auth_headers).json()[0]

    response = client.get(preview_url(document["id"]), headers=auth_headers)

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")


def test_preview_requires_authentication():
    response = client.get(preview_url(1))

    assert response.status_code == 401


def test_preview_hides_the_other_users_documents(auth_headers, db_session):
    client.post(CREATE_URL, data=payment_form(a_payment()), headers=auth_headers)
    own_id = client.get(LIST_URL, headers=auth_headers).json()[0]["id"]
    other = User(email="preview-other@example.com", password="x", is_active=True)
    incasso = Incasso(user=other, creation_date=datetime.now())
    media = Media(user=other, pdf_path="", type_of_media=TypeOfMedia.envelope)
    incasso.media = [media]
    db_session.add(incasso)
    db_session.commit()
    # A real file, so only the ownership check can refuse it.
    media.pdf_path = db_session.get(Media, own_id).pdf_path
    db_session.commit()

    try:
        response = client.get(preview_url(media.id), headers=auth_headers)
        assert response.status_code == 404
    finally:
        db_session.delete(incasso)
        db_session.delete(other)
        db_session.commit()


def test_administrator_sees_the_other_users_documents(
    auth_headers, db_session, test_user
):
    client.post(CREATE_URL, data=payment_form(a_payment()), headers=auth_headers)
    own_media = db_session.get(
        Media, client.get(LIST_URL, headers=auth_headers).json()[0]["id"]
    )
    other = User(email="admin-other@example.com", password="x", is_active=True)
    incasso = Incasso(user=other, creation_date=datetime.now())
    # A real file, so the preview and the download can serve it.
    media = Media(
        user=other, pdf_path=own_media.pdf_path, type_of_media=TypeOfMedia.envelope
    )
    incasso.media = [media]
    db_session.add(incasso)
    test_user.is_superuser = True
    db_session.commit()

    try:
        listed = client.get(LIST_URL, headers=auth_headers).json()
        assert media.id in [d["id"] for d in listed]
        preview = client.get(preview_url(media.id), headers=auth_headers)
        assert preview.status_code == 200
        download = client.get(
            f"{API_PREFIX}/incassi/{incasso.id}/documents",
            params={"type_of_download": "busta"},
            headers=auth_headers,
        )
        assert download.status_code == 200
    finally:
        db_session.delete(incasso)
        db_session.delete(other)
        db_session.commit()


def delete_url(incasso_id: int) -> str:
    return f"{API_PREFIX}/incassi/{incasso_id}"


def create_and_get_id(auth_headers) -> int:
    """Create an incasso with both documents and return its id"""
    client.post(
        CREATE_URL,
        data=payment_form(a_payment()),
        files=[a_png()],
        headers=auth_headers,
    )
    return client.get(LIST_URL, headers=auth_headers).json()[0]["incasso_id"]


@pytest.fixture
def other_incasso(db_session):
    """An incasso of another user, deleted on teardown"""
    other = User(email="delete-other@example.com", password="x", is_active=True)
    incasso = Incasso(user=other, creation_date=datetime.now())
    incasso.media = [Media(user=other, pdf_path="", type_of_media=TypeOfMedia.envelope)]
    db_session.add(incasso)
    db_session.commit()
    incasso_id, other_id = incasso.id, other.id

    yield incasso_id

    db_session.rollback()
    db_session.expire_all()
    for row in (db_session.get(Incasso, incasso_id), db_session.get(User, other_id)):
        if row:
            db_session.delete(row)
    db_session.commit()


def test_delete_requires_authentication():
    assert client.delete(delete_url(1)).status_code == 401


def test_delete_removes_the_incasso_its_payments_and_its_files(
    auth_headers, db_session, test_user, generated_dir
):
    incasso_id = create_and_get_id(auth_headers)
    assert len([f for f in generated_dir.rglob("*") if f.is_file()]) == 2

    response = client.delete(delete_url(incasso_id), headers=auth_headers)

    assert response.status_code == 204
    assert_nothing_saved(db_session, test_user)
    assert client.get(LIST_URL, headers=auth_headers).json() == []
    assert not [f for f in generated_dir.rglob("*") if f.is_file()]


def test_delete_works_when_a_file_is_already_gone(
    auth_headers, db_session, test_user, generated_dir
):
    incasso_id = create_and_get_id(auth_headers)
    next(generated_dir.rglob("*.pdf")).unlink()

    response = client.delete(delete_url(incasso_id), headers=auth_headers)

    assert response.status_code == 204
    assert_nothing_saved(db_session, test_user)
    assert not list(generated_dir.rglob("*.pdf"))


def test_delete_hides_the_other_users_incassi(auth_headers, db_session, other_incasso):
    response = client.delete(delete_url(other_incasso), headers=auth_headers)

    assert response.status_code == 404
    assert db_session.scalar(select(Incasso.id).where(Incasso.id == other_incasso))


def test_administrator_deletes_the_other_users_incassi(
    auth_headers, db_session, test_user, other_incasso
):
    test_user.is_superuser = True
    db_session.commit()

    response = client.delete(delete_url(other_incasso), headers=auth_headers)

    assert response.status_code == 204
    assert not db_session.scalar(select(Incasso.id).where(Incasso.id == other_incasso))


def test_delete_keeps_the_files_when_the_commit_fails(
    auth_headers, db_session, test_user, generated_dir, monkeypatch
):
    incasso_id = create_and_get_id(auth_headers)

    def broken_commit():
        raise OperationalError("DELETE", {}, Exception("secret"))

    monkeypatch.setattr(db_session, "commit", broken_commit)
    with pytest.raises(HTTPException) as error:
        services.delete_incasso(db_session, test_user, incasso_id)
    monkeypatch.undo()

    assert error.value.status_code == 500
    assert "secret" not in error.value.detail
    assert db_session.get(Incasso, incasso_id)
    assert len(list(generated_dir.rglob("*.pdf"))) == 2


def test_delete_works_on_an_incasso_with_only_the_envelope(
    auth_headers, db_session, test_user, generated_dir
):
    client.post(CREATE_URL, data=payment_form(a_payment()), headers=auth_headers)
    incasso_id = client.get(LIST_URL, headers=auth_headers).json()[0]["incasso_id"]

    response = client.delete(delete_url(incasso_id), headers=auth_headers)

    assert response.status_code == 204
    assert_nothing_saved(db_session, test_user)
    assert not list(generated_dir.rglob("*.pdf"))


def test_download_hides_the_other_users_incassi(auth_headers, other_incasso):
    response = client.get(
        f"{API_PREFIX}/incassi/{other_incasso}/documents",
        params={"type_of_download": "busta"},
        headers=auth_headers,
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Incasso not found"


def test_preview_answers_404_when_the_file_is_gone(auth_headers, generated_dir):
    create_and_get_id(auth_headers)
    document = client.get(LIST_URL, headers=auth_headers).json()[0]
    for pdf in generated_dir.rglob("*.pdf"):
        pdf.unlink()

    response = client.get(preview_url(document["id"]), headers=auth_headers)

    assert response.status_code == 404
