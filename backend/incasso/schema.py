from datetime import datetime
from typing import Any
from enum import Enum

from pydantic import ConfigDict, BaseModel, Field, model_validator
from pydantic_core import from_json

from core.db.models import TypeOfMedia


class TypeOfPaymentEnum(str, Enum):  # noqa: UP042, switch to StrEnum is on the checklist
    check: str = "check"
    cash: str = "cash"


class JsonStringModel(BaseModel):
    """`BaseModel` subclass used to validate objects passed to API as JSON strings.

    The primary use case is treating one of the form fields as JSON payload. We need to do that
    in case of endpoints that accept both file and rich set of input parameters. We cannot receive
    both file and JSON body because they use conflicting Content-Type header. It is
    "multipart/form-data" for the former and "application/json" for the latter. If we require
    a client to send a file, we have to use the data sent in form for input parameters.

    Theoretically we could use several form fields to gather all the required input parameters.
    However, some of them are nested in their nature and forms don't support that. That's why we
    consider it better to just use one form field and process its content as JSON payload.

    If a form field model inherits from this class, we will get API documentation and input
    validation - just the way we get it for JSON body defined with `BaseModel`.
    """

    @model_validator(mode="before")
    @classmethod
    def convert_json_string_into_dictionary(cls, data: Any) -> Any:
        """
        Parse the form field as JSON before the fields are validated

        :param data: The raw form field, or data already parsed
        :raise ValueError: When the string is not valid JSON, NaN and
            Infinity included
        :return: The parsed data, or ``data`` itself when not a string
        """
        if isinstance(data, str):
            try:
                # NaN and Infinity are not money, and the 422 that echoes
                # them could not be written as JSON.
                return from_json(data, allow_inf_nan=False)
            except ValueError as e:
                raise ValueError("Input should be a valid JSON string") from e
        return data


class PaymentFromForm(BaseModel):
    client_code: int
    type_of_payment: TypeOfPaymentEnum
    # Also refuses "nan" and "inf" sent as strings, which lax mode would parse.
    amount: float = Field(gt=0, allow_inf_nan=False)

    model_config = ConfigDict(from_attributes=True)


class PaymentListModel(JsonStringModel):
    # An envelope with nobody on it means nothing.
    payment_list: list[PaymentFromForm] = Field(min_length=1)


class Payment(BaseModel):
    id: int
    type_of_payment: TypeOfPaymentEnum
    amount: float
    document_id: int
    client_id: int

    model_config = ConfigDict(from_attributes=True)


class IncassoDocument(BaseModel):
    """A generated document (envelope or A4 scan) with a recap of its incasso"""

    id: int
    incasso_id: int
    type_of_media: TypeOfMedia
    creation_date: datetime
    payments_count: int
    total: float
