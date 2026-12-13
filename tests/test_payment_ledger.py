# tests/test_payment_ledger.py
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.modules.biller_catalog.dtos import (
    BillerDTO,
    BillerServiceDTO,
    InputFieldDTO,
)
from app.modules.biller_integration.base import (
    InquiryResult,
    PaymentOutcome,
    PaymentResult,
)
from app.modules.ledger.dtos import (
    BalanceBucket,
    BalanceDTO,
    CreateLedgerEntryDTO,
    EntryType,
    LedgerEntryDTO,
)
from app.modules.ledger.service import LedgerService
from app.modules.payments.dtos import (
    CreatePaymentDTO,
    PaymentDTO,
    PaymentStatus,
)
from app.modules.payments.service import (
    InsufficientBalanceError,
    InvalidPaymentError,
    PaymentForbiddenError,
    PaymentNotFoundError,
    PaymentService,
)
from app.modules.payments.states import (
    InvalidPaymentTransitionError,
    can_transition,
    ensure_transition,
    get_payment_state,
)
from app.modules.user.dtos import Role, UserDTO, VerificationLevel
from app.modules.wallet.dtos import WalletDTO
from app.modules.wallet.service import (
    WalletAccessDeniedError,
    WalletNotFoundError,
)

CUSTOMER_ID = uuid.uuid4()
OTHER_CUSTOMER_ID = uuid.uuid4()
ADMIN_ID = uuid.uuid4()
WALLET_ID = uuid.uuid4()
BILLER_ID = uuid.uuid4()
SERVICE_ID = uuid.uuid4()
PAYMENT_ID = uuid.uuid4()
NOW = datetime.now(UTC)


def make_user(user_id=CUSTOMER_ID, role=Role.Customer):
    return UserDTO(
        user_id=user_id,
        full_name="Test User",
        email="test@mail.com",
        phone_number="01001234567",
        role=role,
        verification_level=VerificationLevel.Basic,
        created_at=NOW,
    )


def make_payment(status=PaymentStatus.FundsHeld, meter_number="1234567890"):
    return PaymentDTO(
        payment_id=PAYMENT_ID,
        payment_reference="PAY-TEST123",
        customer_id=CUSTOMER_ID,
        wallet_id=WALLET_ID,
        service_id=SERVICE_ID,
        input_values={"meter_number": meter_number},
        amount=Decimal("200.00"),
        fee=Decimal("2.50"),
        status=status,
        created_at=NOW,
    )


class FakePaymentRepository:
    def __init__(self, payment=None, create_result="payment"):
        self.payment = payment or make_payment()
        self.create_result = create_result
        self.created = None
        self.list_args = None

    def create_and_hold(self, **kwargs):
        self.created = kwargs
        if self.create_result is None:
            return None, False
        if self.create_result == "existing":
            return self.payment, False

        dto = kwargs["dto"]
        self.payment = make_payment(
            meter_number=dto.input_values["meter_number"]
        ).model_copy(
            update={
                "amount": dto.amount,
                "fee": kwargs["fee"],
                "payment_reference": kwargs["payment_reference"],
            }
        )
        return self.payment, True

    def mark_sent_to_biller(self, payment_id):
        self.payment = self.payment.model_copy(
            update={"status": PaymentStatus.SentToBiller}
        )
        return self.payment

    def complete_payment(self, payment_id, biller_reference):
        self.payment = self.payment.model_copy(
            update={
                "status": PaymentStatus.Completed,
                "biller_reference": biller_reference,
                "completed_at": NOW,
            }
        )
        return self.payment

    def fail_payment(self, payment_id):
        self.payment = self.payment.model_copy(
            update={"status": PaymentStatus.Failed}
        )
        return self.payment

    def refund_payment(self, payment_id):
        self.payment = self.payment.model_copy(
            update={"status": PaymentStatus.Refunded}
        )
        return self.payment

    def mark_unknown(self, payment_id):
        self.payment = self.payment.model_copy(
            update={"status": PaymentStatus.Unknown}
        )
        return self.payment

    def get_payment(self, payment_id):
        if payment_id != PAYMENT_ID:
            return None
        return self.payment

    def list_payments(self, customer_id=None, limit=100, offset=0):
        self.list_args = (customer_id, limit, offset)
        return [self.payment]


class FakeCatalogService:
    def __init__(self, biller_active=True, service_active=True):
        self.biller_active = biller_active
        self.service_active = service_active

    def get_service(self, service_id):
        return BillerServiceDTO(
            service_id=SERVICE_ID,
            biller_id=BILLER_ID,
            name="Electricity Bill",
            is_active=self.service_active,
            min_amount=Decimal("5.00"),
            max_amount=Decimal("10000.00"),
            input_fields=[
                InputFieldDTO(
                    field_id=uuid.uuid4(),
                    service_id=SERVICE_ID,
                    field_name="meter_number",
                    label="Meter Number",
                    is_required=True,
                    validation_rule=r"^[0-9]{10}$",
                )
            ],
        )

    def get_biller(self, biller_id):
        return BillerDTO(
            biller_id=BILLER_ID,
            name="ElectroCo",
            is_active=self.biller_active,
            services=[],
        )


class FakeWalletRepository:
    def __init__(self, wallet=None):
        self.wallet = wallet

    def get_by_user_id(self, user_id):
        if self.wallet is not None:
            return self.wallet
        return WalletDTO(
            wallet_id=WALLET_ID,
            user_id=user_id,
            created_at=NOW,
        )


class FakeBillerAdapter:
    def __init__(self, outcome):
        self.outcome = outcome

    def inquiry(self, account):
        return InquiryResult(amount_due=Decimal("200.00"))

    def pay(self, account, amount, reference):
        if self.outcome == PaymentOutcome.PAID:
            return PaymentResult(
                outcome=self.outcome,
                reference="FAKE-" + reference,
            )
        return PaymentResult(outcome=self.outcome, reason="fake")


class FakeAdapterFactory:
    def __init__(self, outcome=PaymentOutcome.PAID):
        self.outcome = outcome

    def get_adapter(self, biller_name):
        return FakeBillerAdapter(self.outcome)


def make_payment_service(
    repository=None,
    catalog=None,
    wallet_repository=None,
    outcome=PaymentOutcome.PAID,
):
    return PaymentService(
        repository or FakePaymentRepository(),
        catalog or FakeCatalogService(),
        wallet_repository or FakeWalletRepository(),
        adapter_factory=FakeAdapterFactory(outcome),
    )


def payment_dto(meter_number="1234567890", amount="200.00"):
    return CreatePaymentDTO(
        service_id=SERVICE_ID,
        amount=Decimal(amount),
        input_values={"meter_number": meter_number},
    )


# Payment tests


def test_payment_completed():
    repository = FakePaymentRepository()
    service = make_payment_service(repository)

    payment = service.create_payment(
        make_user(),
        payment_dto(),
        "payment-completed-1",
    )

    assert payment.status == PaymentStatus.Completed
    assert payment.amount == Decimal("200.00")
    assert payment.fee == Decimal("2.50")
    assert payment.total_amount == Decimal("202.50")
    assert payment.biller_reference.startswith("FAKE-PAY-")
    assert repository.created["idempotency_key"] == "payment-completed-1"


def test_payment_failed():
    service = make_payment_service(outcome=PaymentOutcome.REFUSED)

    payment = service.create_payment(
        make_user(),
        payment_dto(meter_number="1234560000"),
        "payment-failed-1",
    )

    assert payment.status == PaymentStatus.Refunded
    assert payment.biller_reference is None


def test_payment_unknown():
    service = make_payment_service(outcome=PaymentOutcome.TIMEOUT)

    payment = service.create_payment(
        make_user(),
        payment_dto(meter_number="1234569999"),
        "payment-unknown-1",
    )

    assert payment.status == PaymentStatus.Unknown
    assert payment.biller_reference is None


def test_payment_insufficient_balance():
    repository = FakePaymentRepository(create_result=None)
    service = make_payment_service(repository)

    with pytest.raises(InsufficientBalanceError):
        service.create_payment(
            make_user(),
            payment_dto(),
            "payment-insufficient-1",
        )


def test_payment_rejects_invalid_meter_number():
    service = make_payment_service()

    with pytest.raises(InvalidPaymentError, match="invalid format"):
        service.create_payment(
            make_user(),
            payment_dto(meter_number="123"),
            "payment-invalid-1",
        )


def test_payment_rejects_missing_required_input():
    service = make_payment_service()
    dto = CreatePaymentDTO(
        service_id=SERVICE_ID,
        amount=Decimal("200.00"),
        input_values={},
    )

    with pytest.raises(InvalidPaymentError, match="meter_number is required"):
        service.create_payment(
            make_user(),
            dto,
            "payment-missing-input-1",
        )


def test_payment_rejects_inactive_service():
    service = make_payment_service(
        catalog=FakeCatalogService(service_active=False)
    )

    with pytest.raises(InvalidPaymentError, match="not active"):
        service.create_payment(
            make_user(),
            payment_dto(),
            "payment-inactive-1",
        )


def test_admin_cannot_create_payment():
    service = make_payment_service()

    with pytest.raises(PaymentForbiddenError):
        service.create_payment(
            make_user(ADMIN_ID, Role.Admin),
            payment_dto(),
            "payment-admin-1",
        )


def test_customer_cannot_read_another_customers_payment():
    service = make_payment_service()

    with pytest.raises(PaymentForbiddenError):
        service.get_payment(
            make_user(OTHER_CUSTOMER_ID),
            PAYMENT_ID,
        )


def test_admin_can_read_any_payment():
    service = make_payment_service()

    payment = service.get_payment(
        make_user(ADMIN_ID, Role.Admin),
        PAYMENT_ID,
    )

    assert payment.payment_id == PAYMENT_ID


def test_payment_not_found():
    service = make_payment_service()

    with pytest.raises(PaymentNotFoundError):
        service.get_payment(make_user(), uuid.uuid4())


def test_customer_payment_list_is_scoped_to_customer():
    repository = FakePaymentRepository()
    service = make_payment_service(repository)

    service.list_payments(make_user(), limit=500, offset=-1)

    assert repository.list_args == (CUSTOMER_ID, 100, 0)


def test_admin_payment_list_is_not_scoped():
    repository = FakePaymentRepository()
    service = make_payment_service(repository)

    service.list_payments(
        make_user(ADMIN_ID, Role.Admin),
        limit=20,
        offset=5,
    )

    assert repository.list_args == (None, 20, 5)


@pytest.mark.parametrize(
    ("biller_name", "service_name", "amount", "expected_fee"),
    [
        ("ElectroCo", "Electricity Bill", "200", "2.50"),
        ("AquaCo", "Water Bill", "200", "2.50"),
        ("NetCo", "Internet", "200", "2.00"),
        ("NetCo", "Internet", "201", "4.00"),
        ("TopUpNet", "Mobile Top-up", "100", "1.50"),
        ("TopUpNet", "Mobile Top-up", "10", "1.00"),
    ],
)
def test_payment_fee_rules(
    biller_name,
    service_name,
    amount,
    expected_fee,
):
    service = make_payment_service()

    fee = service._calculate_fee(
        biller_name,
        service_name,
        Decimal(amount),
    )

    assert fee == Decimal(expected_fee)


def test_payment_repeat_returns_original_without_biller_call():
    repository = FakePaymentRepository(create_result="existing")
    service = make_payment_service(repository)

    payment = service.create_payment(
        make_user(), payment_dto(), "same-key"
    )

    assert payment.status == PaymentStatus.FundsHeld
    assert repository.payment.status == PaymentStatus.FundsHeld


# Ledger tests


class FakeLedgerRepository:
    def __init__(self):
        self.balance_wallet_id = None
        self.history_args = None

    def get_balance(self, wallet_id):
        self.balance_wallet_id = wallet_id
        return BalanceDTO(
            wallet_id=wallet_id,
            available=Decimal("245.00"),
            held=Decimal("52.50"),
        )

    def list_entries(self, wallet_id, limit=100, offset=0):
        self.history_args = (wallet_id, limit, offset)
        return [
            LedgerEntryDTO(
                entry_id=uuid.uuid4(),
                wallet_id=wallet_id,
                entry_type=EntryType.Hold,
                balance_bucket=BalanceBucket.Held,
                amount=Decimal("52.50"),
                payment_id=PAYMENT_ID,
                reason="Payment funds held",
                created_at=NOW,
            )
        ]


class MissingWalletRepository:
    def get_by_user_id(self, user_id):
        return None


def test_ledger_entry_accepts_signed_amounts():
    hold_out = CreateLedgerEntryDTO(
        wallet_id=WALLET_ID,
        entry_type=EntryType.Hold,
        balance_bucket=BalanceBucket.Available,
        amount=Decimal("-202.50"),
        payment_id=PAYMENT_ID,
        reason="Payment funds held",
    )
    hold_in = CreateLedgerEntryDTO(
        wallet_id=WALLET_ID,
        entry_type=EntryType.Hold,
        balance_bucket=BalanceBucket.Held,
        amount=Decimal("202.50"),
        payment_id=PAYMENT_ID,
        reason="Payment funds held",
    )

    assert hold_out.amount + hold_in.amount == Decimal(0)


def test_ledger_entry_rejects_zero_amount():
    with pytest.raises(ValidationError):
        CreateLedgerEntryDTO(
            wallet_id=WALLET_ID,
            entry_type=EntryType.TopUp,
            balance_bucket=BalanceBucket.Available,
            amount=Decimal(0),
            reason="Top-up by card",
        )


def test_balance_defaults_to_zero():
    balance = BalanceDTO(wallet_id=WALLET_ID)

    assert balance.available == Decimal(0)
    assert balance.held == Decimal(0)


def test_owner_can_read_balance():
    repository = FakeLedgerRepository()
    service = LedgerService(repository, FakeWalletRepository())

    balance = service.get_balance(CUSTOMER_ID, make_user())

    assert balance.available == Decimal("245.00")
    assert balance.held == Decimal("52.50")
    assert repository.balance_wallet_id == WALLET_ID


def test_admin_can_read_another_users_balance():
    repository = FakeLedgerRepository()
    service = LedgerService(repository, FakeWalletRepository())

    balance = service.get_balance(
        CUSTOMER_ID,
        make_user(ADMIN_ID, Role.Admin),
    )

    assert balance.wallet_id == WALLET_ID


def test_customer_cannot_read_another_users_balance():
    service = LedgerService(
        FakeLedgerRepository(),
        FakeWalletRepository(),
    )

    with pytest.raises(WalletAccessDeniedError):
        service.get_balance(
            CUSTOMER_ID,
            make_user(OTHER_CUSTOMER_ID),
        )


def test_owner_can_read_ledger_history():
    repository = FakeLedgerRepository()
    service = LedgerService(repository, FakeWalletRepository())

    history = service.get_history(
        CUSTOMER_ID,
        make_user(),
        limit=20,
        offset=5,
    )

    assert len(history) == 1
    assert history[0].entry_type == EntryType.Hold
    assert history[0].balance_bucket == BalanceBucket.Held
    assert repository.history_args == (WALLET_ID, 20, 5)


def test_missing_wallet_raises_not_found():
    service = LedgerService(
        FakeLedgerRepository(),
        MissingWalletRepository(),
    )

    with pytest.raises(WalletNotFoundError):
        service.get_balance(CUSTOMER_ID, make_user())


# Payment State pattern tests


def test_payment_state_allows_valid_transitions():
    assert can_transition(
        PaymentStatus.Initiated,
        PaymentStatus.FundsHeld,
    )
    assert can_transition(
        PaymentStatus.FundsHeld,
        PaymentStatus.SentToBiller,
    )
    assert can_transition(
        PaymentStatus.SentToBiller,
        PaymentStatus.Completed,
    )
    assert can_transition(
        PaymentStatus.Unknown,
        PaymentStatus.Completed,
    )
    assert can_transition(
        PaymentStatus.Failed,
        PaymentStatus.Refunded,
    )


def test_payment_state_rejects_invalid_transition():
    with pytest.raises(InvalidPaymentTransitionError):
        ensure_transition(
            PaymentStatus.Completed,
            PaymentStatus.Failed,
        )


def test_terminal_payment_states_have_no_transitions():
    for status in (
        PaymentStatus.Completed,
        PaymentStatus.Refunded,
        PaymentStatus.Rejected,
    ):
        assert get_payment_state(status).allowed_transitions == frozenset()