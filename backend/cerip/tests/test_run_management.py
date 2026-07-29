"""Tests for discovery run delete operations."""
import uuid
import pytest
from cerip.tests.fakes import FakeDiscoveryRunRepository, FakeAssetRepository, FakeAssetHistoryRepository
from cerip.inventory.service import InventoryService
from cerip.models.enums import DiscoveryStatus


def make_svc():
    return InventoryService(FakeAssetRepository(), FakeAssetHistoryRepository(), FakeDiscoveryRunRepository())


def test_delete_run_returns_false_for_missing():
    svc = make_svc()
    assert svc.delete_run(uuid.uuid4()) == False


def test_delete_run_removes_existing():
    svc = make_svc()
    run = svc.start_run(provider="gcp", account_id="proj")
    assert svc.delete_run(run.id) == True
    assert svc.get_run(run.id) is None


def test_delete_all_returns_count():
    svc = make_svc()
    svc.start_run(provider="gcp", account_id="proj-1")
    svc.start_run(provider="gcp", account_id="proj-2")
    count = svc.delete_all_runs()
    assert count == 2
    assert svc.list_runs() == []


def test_delete_all_returns_zero_when_empty():
    svc = make_svc()
    assert svc.delete_all_runs() == 0


def test_delete_run_twice_returns_false_second_time():
    svc = make_svc()
    run = svc.start_run(provider="gcp", account_id="proj")
    assert svc.delete_run(run.id) == True
    assert svc.delete_run(run.id) == False


def test_count_assets_by_provider_returns_empty_dict_when_no_assets():
    svc = make_svc()
    assert svc.count_assets_by_provider() == {}


def test_count_assets_by_region_returns_empty_dict_when_no_assets():
    svc = make_svc()
    assert svc.count_assets_by_region() == {}


def test_count_public_assets_returns_zero_when_no_assets():
    svc = make_svc()
    assert svc.count_public_assets() == 0


def test_list_distinct_regions_returns_empty_when_no_assets():
    svc = make_svc()
    assert svc.list_distinct_regions() == []
