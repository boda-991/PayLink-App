import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

from app.modules.reconciliation.service import (
    DifferenceType,
    ReconciliationService,
    SettlementEntry,
)

from app.modules.payments.dtos import PaymentStatus


def make_payment(status, reference="PAY-1", amount="200.00"):
    return SimpleNamespace(
        payment_id=uuid.uuid4(),
        payment_reference=reference,
        status=status,
        amount=Decimal(amount),
    )


def entry(reference="PAY-1", amount="200.00"):
    return SettlementEntry(reference=reference, amount=Decimal(amount))


def make_service():
    repository = Mock()
    published = []
    service = ReconciliationService(
        repository, lambda name, payment: published.append(name)
    )
    return service, repository, published


def called(repository):
    return [call[0] for call in repository.method_calls]


def test_case_7_failed_payment_listed_by_the_biller_is_flagged_only():
    service, repository, published = make_service()
    payment = make_payment(PaymentStatus.Failed)

    report = service.reconcile([entry()], [payment])

    assert [d.type for d in report.differences] == [
        DifferenceType.PAID_AT_BILLER_BUT_FAILED_HERE
    ]
    assert report.differences[0].reference == "PAY-1"
    assert called(repository) == []
    assert published == []


def test_case_7_also_covers_refunded_payments():
    service, repository, _ = make_service()
    payment = make_payment(PaymentStatus.Refunded)

    report = service.reconcile([entry()], [payment])

    assert len(report.differences) == 1
    assert called(repository) == []


def test_unknown_payment_listed_by_the_biller_is_completed():
    service, repository, published = make_service()
    payment = make_payment(PaymentStatus.Unknown)

    report = service.reconcile([entry()], [payment])

    repository.complete_payment.assert_called_once_with(
        payment.payment_id, biller_reference="PAY-1"
    )
    assert report.completed == ["PAY-1"]
    assert published == ["PaymentCompleted"]


def test_unknown_payment_missing_from_the_file_is_failed_then_refunded():
    service, repository, published = make_service()
    payment = make_payment(PaymentStatus.Unknown)

    report = service.reconcile([], [payment])

    assert called(repository) == ["fail_payment", "refund_payment"]
    assert report.failed == ["PAY-1"]
    assert published == ["PaymentFailed", "PaymentRefunded"]


def test_unknown_payment_with_a_different_amount_is_flagged_and_untouched():
    service, repository, _ = make_service()
    payment = make_payment(PaymentStatus.Unknown, amount="200.00")

    report = service.reconcile([entry(amount="150.00")], [payment])

    assert report.differences[0].type == DifferenceType.AMOUNT_MISMATCH
    assert called(repository) == []


def test_matching_completed_payment_is_counted():
    service, repository, _ = make_service()
    payment = make_payment(PaymentStatus.Completed)

    report = service.reconcile([entry()], [payment])

    assert report.matched == 1
    assert report.differences == []
    assert called(repository) == []


def test_completed_payment_missing_from_the_file_is_flagged():
    service, repository, _ = make_service()
    payment = make_payment(PaymentStatus.Completed)

    report = service.reconcile([], [payment])

    assert report.differences[0].type == (
        DifferenceType.COMPLETED_HERE_BUT_MISSING_AT_BILLER
    )
    assert called(repository) == []


def test_payment_we_have_never_seen_is_flagged():
    service, repository, _ = make_service()

    report = service.reconcile([entry("PAY-X")], [])

    assert report.differences[0].type == (
        DifferenceType.UNKNOWN_TO_PAYLINK
    )
    assert called(repository) == []