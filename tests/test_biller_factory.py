import pytest

from app.modules.biller_integration.aquaco import AquaCoAdapter
from app.modules.biller_integration.base import BillerError
from app.modules.biller_integration.electroco import ElectroCoAdapter
from app.modules.biller_integration.factory import BillerAdapterFactory
from app.modules.biller_integration.topupnet import TopUpNetAdapter


def test_electroco_name_returns_electroco_adapter():
    adapter = BillerAdapterFactory().get_adapter("ElectroCo")
    assert isinstance(adapter, ElectroCoAdapter)
    assert adapter.base_url == "http://localhost:8001"


def test_aquaco_name_returns_aquaco_adapter():
    adapter = BillerAdapterFactory().get_adapter("AquaCo")
    assert isinstance(adapter, AquaCoAdapter)
    assert adapter.base_url == "http://localhost:8002"


def test_topupnet_name_returns_topupnet_adapter():
    adapter = BillerAdapterFactory().get_adapter("TopUpNet")
    assert isinstance(adapter, TopUpNetAdapter)
    assert adapter.base_url == "http://localhost:8003"
    assert adapter.callback_url == "http://localhost:8000/billers/topupnet/callback"


def test_name_matching_is_case_insensitive():
    factory = BillerAdapterFactory()
    assert isinstance(factory.get_adapter("electroco"), ElectroCoAdapter)
    assert isinstance(factory.get_adapter("ELECTROCO"), ElectroCoAdapter)
    assert isinstance(factory.get_adapter("  AquaCo  "), AquaCoAdapter)


def test_unknown_biller_raises():
    with pytest.raises(BillerError, match="No adapter for biller"):
        BillerAdapterFactory().get_adapter("UnknownCo")


def test_custom_urls_are_used():
    factory = BillerAdapterFactory(
        electroco_url="http://electroco:9001",
        aquaco_url="http://aquaco:9002",
        topupnet_url="http://topupnet:9003",
        topupnet_callback_url="http://app:8000/billers/topupnet/callback",
    )
    assert factory.get_adapter("ElectroCo").base_url == "http://electroco:9001"
    assert factory.get_adapter("AquaCo").base_url == "http://aquaco:9002"
    topupnet = factory.get_adapter("TopUpNet")
    assert topupnet.base_url == "http://topupnet:9003"
    assert topupnet.callback_url == "http://app:8000/billers/topupnet/callback"
def test_factory_reads_urls_from_environment(monkeypatch):
    monkeypatch.setenv("ELECTROCO_URL", "http://mock-electroco:8001")
    monkeypatch.setenv("AQUACO_URL", "http://mock-aquaco:8002")
    monkeypatch.setenv("TOPUPNET_URL", "http://mock-topupnet:8003")

    factory = BillerAdapterFactory()

    assert factory._electroco_url == "http://mock-electroco:8001"
    assert factory._aquaco_url == "http://mock-aquaco:8002"
    assert factory._topupnet_url == "http://mock-topupnet:8003"