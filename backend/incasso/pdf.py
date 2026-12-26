import base64
from collections import Counter, defaultdict
from datetime import datetime
from operator import attrgetter
from pathlib import Path

from jinja2 import Environment, PackageLoader, Template
from weasyprint import HTML

from core.db.models import Client, Incasso, Payment

__all__ = [
    "generate_incasso_pdf",
    "generate_riepilogo_pdf",
]

TEMPLATES_DIR = Path(__file__).parent / "templates"


def _format_money(amount: float) -> str:
    """
    Write an amount the Italian way

    :param amount: The amount in euros
    :return: The amount with two decimals, 1230.5 as "1.230,50"
    """
    return f"{amount:,.2f}".translate(str.maketrans(",.", ".,"))


def _load_template(template_name: str) -> Template:
    """
    Load a PDF template, escaping every value it prints: a client name with
    HTML in it must stay text, or WeasyPrint would fetch what it points to

    :param template_name: The file name in ``incasso/templates``
    :return: The template, ready to render
    """
    env = Environment(loader=PackageLoader("incasso", "templates"), autoescape=True)
    env.filters["money"] = _format_money
    return env.get_template(template_name)


def _group_by_client(payments: list[Payment]) -> dict[tuple[Client, str], Counter]:
    """
    Group the payments of an envelope by client and payment type, counting
    the payments of the same amount, so each client and type takes one line

    :param payments: The payments of the incasso, with their client loaded
    :return: For each ``(client, payment type)``, ordered by client code,
        how many payments there are of each amount

    Example: Rossi pays 50 € cash twice and a 30 € cheque, Bianchi pays
    20 € cash:
    >>>
    >>> {
    >>>     (<Client Rossi>, "contanti"): Counter({50.0: 2}),
    >>>     (<Client Rossi>, "assegno"): Counter({30.0: 1}),
    >>>     (<Client Bianchi>, "contanti"): Counter({20.0: 1}),
    >>> }
    >>>
    and the envelope prints "Rossi contanti 2 × € 50,00" and, on a new line,
    "Rossi assegno € 30,00".
    """
    lines = defaultdict(Counter)
    # Sorted by client, so the lines of a client sit next to each other.
    for p in sorted(payments, key=attrgetter("client_code")):
        lines[(p.client, p.type_of_payment.value)][p.amount] += 1
    return lines


def _get_html_for_envelope(incasso: Incasso) -> str:
    """
    Render the envelope of an incasso, with one line per client and payment
    type

    :param incasso: The incasso, with its payments and their clients
    :return: The HTML of the envelope
    """
    template = _load_template("busta.j2")
    ctx = {"incasso": incasso, "lines": _group_by_client(incasso.payments)}
    return template.render(**ctx)


def _get_html_for_riepologo(images: list[tuple[str, bytes]]) -> str:
    """
    :param images: The MIME type and the bytes of each image, as checked by
        `incasso.images.read_images`: the type comes from the content, never
        from the client
    """
    template = _load_template("riepilogo.j2")
    uri_list = [
        f"data:{mime_type};base64,{base64.b64encode(data).decode('ascii')}"
        for mime_type, data in images
    ]

    today = datetime.today().strftime("%d/%m/%Y")
    ctx = {
        "current_date": today,
        "uri_list": uri_list,
    }
    return template.render(**ctx)


def generate_incasso_pdf(incasso: Incasso) -> HTML:
    """
    Prepare the envelope of an incasso

    :param incasso: The incasso, with its payments and their clients
    :return: The document, ready for ``write_pdf``
    """
    # The base URL is where the templates find their fonts.
    return HTML(
        string=_get_html_for_envelope(incasso=incasso), base_url=f"{TEMPLATES_DIR}/"
    )


def generate_riepilogo_pdf(images: list[tuple[str, bytes]]) -> HTML:
    """
    Prepare the A4 summary with the images of an incasso

    :param images: The MIME type and the bytes of each image, already checked
    :return: The document, ready for ``write_pdf``
    """
    return HTML(
        string=_get_html_for_riepologo(images=images), base_url=f"{TEMPLATES_DIR}/"
    )
