"""Unit tests for ComputeInstanceCollector — Task 7 (collector)."""

from __future__ import annotations

from unittest.mock import MagicMock, call

import pytest

from cerip.discovery.gcp.collector import (
    ComputeCollectorError,
    ComputeInstanceCollector,
    _parse_instance,
)
from cerip.discovery.gcp.models import RawComputeInstance


def _make_auth() -> MagicMock:
    auth = MagicMock()
    auth.credentials = MagicMock()
    return auth


def _make_instance_dict(
    *,
    id: str = "1234567890",
    name: str = "vm-1",
    zone: str = "https://www.googleapis.com/compute/v1/projects/p/zones/us-central1-a",
    status: str = "RUNNING",
    machineType: str = "https://www.googleapis.com/compute/v1/projects/p/machineTypes/n1-standard-1",
    networkInterfaces: list | None = None,
    labels: dict | None = None,
    tags: dict | None = None,
) -> dict:
    return {
        "id": id,
        "name": name,
        "zone": zone,
        "status": status,
        "machineType": machineType,
        "networkInterfaces": networkInterfaces or [],
        "labels": labels or {},
        "tags": tags or {},
    }


class TestParseInstance:
    def test_extracts_short_zone(self):
        raw = _make_instance_dict()
        inst = _parse_instance(raw, "my-project")
        assert inst.zone == "us-central1-a"

    def test_extracts_short_machine_type(self):
        raw = _make_instance_dict()
        inst = _parse_instance(raw, "my-project")
        assert inst.machine_type == "n1-standard-1"

    def test_short_zone_passthrough(self):
        raw = _make_instance_dict(zone="europe-west1-b")
        inst = _parse_instance(raw, "my-project")
        assert inst.zone == "europe-west1-b"

    def test_tags_extracted_from_items(self):
        raw = _make_instance_dict(tags={"items": ["http-server", "https-server"]})
        inst = _parse_instance(raw, "my-project")
        assert inst.tags == ["http-server", "https-server"]

    def test_labels_extracted(self):
        raw = _make_instance_dict(labels={"env": "prod", "team": "security"})
        inst = _parse_instance(raw, "my-project")
        assert inst.labels == {"env": "prod", "team": "security"}

    def test_project_id_set_from_parameter(self):
        raw = _make_instance_dict()
        inst = _parse_instance(raw, "target-project")
        assert inst.project_id == "target-project"

    def test_raw_stored(self):
        raw = _make_instance_dict()
        inst = _parse_instance(raw, "p")
        assert inst.raw == raw

    def test_instance_id_as_string(self):
        raw = _make_instance_dict(id="9999")
        inst = _parse_instance(raw, "p")
        assert inst.instance_id == "9999"


class TestComputeInstanceCollector:
    def _make_collector_with_service(self, items_by_page: list[dict]) -> tuple:
        """
        Build a collector wired with a mock GCP compute service.

        items_by_page: list of aggregatedList response dicts, one per page.
        The mock simulates pagination via nextPageToken.
        """
        auth = _make_auth()

        responses = list(items_by_page)
        call_count = [0]

        def mock_execute():
            resp = responses[call_count[0]]
            call_count[0] += 1
            return resp

        mock_request = MagicMock()
        mock_request.execute.side_effect = mock_execute

        mock_instances = MagicMock()
        mock_instances.aggregatedList.return_value = mock_request
        # For subsequent pages (pageToken calls), return the same mock_request
        mock_instances.aggregatedList.return_value = mock_request

        mock_service = MagicMock()
        mock_service.instances.return_value = mock_instances

        collector = ComputeInstanceCollector(auth)

        import unittest.mock as mock_module
        patcher = mock_module.patch(
            "cerip.discovery.gcp.collector.gcp_discovery",
            create=True,
        )

        return collector, mock_service, mock_request, mock_instances

    def test_empty_project_returns_empty_list(self):
        auth = _make_auth()
        collector = ComputeInstanceCollector(auth)

        mock_service = MagicMock()
        mock_service.instances.return_value.aggregatedList.return_value.execute.return_value = {
            "items": {},
        }

        import cerip.discovery.gcp.collector as col_module
        from unittest.mock import patch

        with patch.object(col_module, "_build_service", return_value=mock_service, create=True):
            # Call _paginate directly to avoid googleapiclient import
            result = collector._paginate(mock_service, "empty-project")

        assert result == []

    def test_single_page_returns_all_instances(self):
        auth = _make_auth()
        collector = ComputeInstanceCollector(auth)

        raw1 = _make_instance_dict(id="1", name="vm-1")
        raw2 = _make_instance_dict(id="2", name="vm-2")

        mock_service = MagicMock()
        mock_service.instances.return_value.aggregatedList.return_value.execute.return_value = {
            "items": {
                "zones/us-central1-a": {"instances": [raw1, raw2]},
            },
        }

        result = collector._paginate(mock_service, "my-project")
        assert len(result) == 2
        ids = {r.instance_id for r in result}
        assert ids == {"1", "2"}

    def test_pagination_collects_all_pages(self):
        auth = _make_auth()
        collector = ComputeInstanceCollector(auth)

        raw1 = _make_instance_dict(id="1", name="vm-1")
        raw2 = _make_instance_dict(id="2", name="vm-2")

        page1_response = {
            "items": {"zones/us-central1-a": {"instances": [raw1]}},
            "nextPageToken": "token-abc",
        }
        page2_response = {
            "items": {"zones/us-central1-b": {"instances": [raw2]}},
        }

        call_count = [0]
        responses = [page1_response, page2_response]

        mock_request = MagicMock()

        def execute():
            resp = responses[call_count[0]]
            call_count[0] += 1
            return resp

        mock_request.execute.side_effect = execute

        mock_service = MagicMock()
        mock_service.instances.return_value.aggregatedList.return_value = mock_request

        result = collector._paginate(mock_service, "my-project")
        assert len(result) == 2
        assert call_count[0] == 2

    def test_zone_with_no_instances_key_is_skipped(self):
        auth = _make_auth()
        collector = ComputeInstanceCollector(auth)

        mock_service = MagicMock()
        mock_service.instances.return_value.aggregatedList.return_value.execute.return_value = {
            "items": {
                "zones/us-central1-a": {
                    "warning": {"code": "NO_RESULTS_ON_PAGE", "message": "No instances."}
                },
            },
        }

        result = collector._paginate(mock_service, "my-project")
        assert result == []

    def test_collect_raises_on_empty_project_id(self):
        auth = _make_auth()
        collector = ComputeInstanceCollector(auth)
        with pytest.raises(ValueError, match="project_id must not be empty"):
            collector.collect("")

    def test_collect_raises_on_whitespace_project_id(self):
        auth = _make_auth()
        collector = ComputeInstanceCollector(auth)
        with pytest.raises(ValueError, match="project_id must not be empty"):
            collector.collect("   ")

    def test_collect_wraps_api_error_as_collector_error(self):
        auth = _make_auth()
        collector = ComputeInstanceCollector(auth)

        import sys
        from types import ModuleType
        from unittest.mock import patch

        fake_googleapiclient = ModuleType("googleapiclient")
        fake_discovery = ModuleType("googleapiclient.discovery")
        fake_errors = ModuleType("googleapiclient.errors")
        fake_errors.HttpError = type("HttpError", (Exception,), {})
        fake_discovery.build = MagicMock(side_effect=Exception("quota exceeded"))
        fake_googleapiclient.discovery = fake_discovery

        with patch.dict(
            sys.modules,
            {
                "googleapiclient": fake_googleapiclient,
                "googleapiclient.discovery": fake_discovery,
                "googleapiclient.errors": fake_errors,
            },
        ):
            with pytest.raises(ComputeCollectorError, match="quota exceeded"):
                collector.collect("my-project")
