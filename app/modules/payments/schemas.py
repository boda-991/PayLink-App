# app/modules/payments/schemas.py
from pydantic import ConfigDict

from app.modules.payments.dtos import CreatePaymentDTO, PaymentDTO


class CreatePaymentRequest(CreatePaymentDTO):
    """POST /payments request body."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "service_id": (
                    "7ee57779-b74d-4bc1-8531-9b3c9745b515"
                ),
                "amount": "200.00",
                "input_values": {
                    "meter_number": "1234567890"
                },
            }
        }
    )


class PaymentResponse(PaymentDTO):
    """One payment in an API response."""