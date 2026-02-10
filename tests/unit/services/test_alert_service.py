from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from app.common.exceptions import ConflictError, NotFoundError
from app.services.alert_service import AlertService


def _make_rule(**overrides: object) -> MagicMock:
    """Create a mock AlertRule with sensible defaults."""
    defaults = {
        "id": "ar_test_rule_id_00000000000",
        "name": "Test Rule",
        "metric_name": "http_request_duration_ms",
        "aggregation": "p95",
        "operator": "gt",
        "threshold": 500.0,
        "window": "5m",
        "tags_filter": {},
        "severity": "critical",
        "cooldown_minutes": 10,
        "enabled": True,
        "last_triggered_at": None,
        "created_at": datetime(2025, 1, 15, 10, 0, 0, tzinfo=UTC),
        "updated_at": datetime(2025, 1, 15, 10, 0, 0, tzinfo=UTC),
    }
    defaults.update(overrides)
    rule = MagicMock()
    for key, value in defaults.items():
        setattr(rule, key, value)
    return rule


def _make_history(**overrides: object) -> MagicMock:
    """Create a mock AlertHistory with sensible defaults."""
    defaults = {
        "id": "ah_test_hist_id_00000000000",
        "rule_id": "ar_test_rule_id_00000000000",
        "severity": "critical",
        "triggered_value": 523.4,
        "threshold": 500.0,
        "triggered_at": datetime(2025, 1, 15, 9, 15, 0, tzinfo=UTC),
        "resolved_at": None,
        "rule": _make_rule(),
    }
    defaults.update(overrides)
    entry = MagicMock()
    for key, value in defaults.items():
        setattr(entry, key, value)
    return entry


class TestCreateRule:
    def setup_method(self) -> None:
        self.alert_repo = MagicMock()
        self.analytics_repo = MagicMock()
        self.service = AlertService(self.alert_repo, self.analytics_repo)

    def test_creates_successfully(self) -> None:
        self.alert_repo.get_rule_by_name.return_value = None
        rule = _make_rule()
        self.alert_repo.create_rule.return_value = rule

        result = self.service.create_rule(
            {
                "name": "Test Rule",
                "metric_name": "http_request_duration_ms",
                "aggregation": "p95",
                "operator": "gt",
                "threshold": 500.0,
                "window": "5m",
                "severity": "critical",
            }
        )

        assert result["id"] == rule.id
        assert result["name"] == "Test Rule"
        assert result["condition"]["aggregation"] == "p95"
        assert result["condition"]["threshold"] == 500.0
        self.alert_repo.create_rule.assert_called_once()

    def test_conflict_on_duplicate_name(self) -> None:
        self.alert_repo.get_rule_by_name.return_value = _make_rule()

        with pytest.raises(ConflictError, match="already exists"):
            self.service.create_rule(
                {
                    "name": "Test Rule",
                    "metric_name": "http_request_duration_ms",
                    "aggregation": "p95",
                    "operator": "gt",
                    "threshold": 500.0,
                    "window": "5m",
                    "severity": "critical",
                }
            )

        self.alert_repo.create_rule.assert_not_called()


class TestUpdateRule:
    def setup_method(self) -> None:
        self.alert_repo = MagicMock()
        self.analytics_repo = MagicMock()
        self.service = AlertService(self.alert_repo, self.analytics_repo)

    def test_updates_successfully(self) -> None:
        existing = _make_rule(name="Old Name")
        self.alert_repo.get_rule_by_id.return_value = existing
        self.alert_repo.get_rule_by_name.return_value = None
        updated = _make_rule(name="New Name")
        self.alert_repo.update_rule.return_value = updated

        result = self.service.update_rule(existing.id, {"name": "New Name"})

        assert result["name"] == "New Name"
        self.alert_repo.update_rule.assert_called_once()

    def test_not_found(self) -> None:
        self.alert_repo.get_rule_by_id.return_value = None

        with pytest.raises(NotFoundError):
            self.service.update_rule("ar_nonexistent000000000000", {"name": "X"})

    def test_conflict_on_name_change(self) -> None:
        existing = _make_rule(name="Rule A")
        self.alert_repo.get_rule_by_id.return_value = existing
        self.alert_repo.get_rule_by_name.return_value = _make_rule(name="Rule B")

        with pytest.raises(ConflictError, match="already exists"):
            self.service.update_rule(existing.id, {"name": "Rule B"})

    def test_no_conflict_when_name_unchanged(self) -> None:
        existing = _make_rule(name="Same Name")
        self.alert_repo.get_rule_by_id.return_value = existing
        updated = _make_rule(name="Same Name")
        self.alert_repo.update_rule.return_value = updated

        result = self.service.update_rule(existing.id, {"name": "Same Name"})

        assert result["name"] == "Same Name"
        self.alert_repo.get_rule_by_name.assert_not_called()


class TestDeleteRule:
    def setup_method(self) -> None:
        self.alert_repo = MagicMock()
        self.analytics_repo = MagicMock()
        self.service = AlertService(self.alert_repo, self.analytics_repo)

    def test_deletes_successfully(self) -> None:
        existing = _make_rule()
        self.alert_repo.get_rule_by_id.return_value = existing

        self.service.delete_rule(existing.id)

        self.alert_repo.delete_rule.assert_called_once_with(existing)

    def test_not_found(self) -> None:
        self.alert_repo.get_rule_by_id.return_value = None

        with pytest.raises(NotFoundError):
            self.service.delete_rule("ar_nonexistent000000000000")


class TestListRules:
    def setup_method(self) -> None:
        self.alert_repo = MagicMock()
        self.analytics_repo = MagicMock()
        self.service = AlertService(self.alert_repo, self.analytics_repo)

    def test_returns_paginated(self) -> None:
        rules = [_make_rule(id=f"ar_{i:026d}") for i in range(3)]
        self.alert_repo.list_rules.return_value = {"items": rules, "total": 3}

        result = self.service.list_rules()

        assert len(result["items"]) == 3
        assert result["pagination"]["total"] == 3
        assert result["pagination"]["page"] == 1
        assert result["pagination"]["pages"] == 1

    def test_passes_filters(self) -> None:
        self.alert_repo.list_rules.return_value = {"items": [], "total": 0}

        self.service.list_rules(severity="critical", enabled=True, page=2, per_page=25)

        call_kwargs = self.alert_repo.list_rules.call_args[1]
        assert call_kwargs["severity"] == "critical"
        assert call_kwargs["enabled"] is True
        assert call_kwargs["page"] == 2
        assert call_kwargs["per_page"] == 25

    def test_list_item_format(self) -> None:
        rule = _make_rule()
        self.alert_repo.list_rules.return_value = {"items": [rule], "total": 1}

        result = self.service.list_rules()
        item = result["items"][0]

        expected_keys = {
            "id",
            "name",
            "metric_name",
            "severity",
            "enabled",
            "last_triggered_at",
            "created_at",
        }
        assert set(item.keys()) == expected_keys


class TestGetAlertHistory:
    def setup_method(self) -> None:
        self.alert_repo = MagicMock()
        self.analytics_repo = MagicMock()
        self.service = AlertService(self.alert_repo, self.analytics_repo)

    def test_returns_paginated(self) -> None:
        entries = [_make_history()]
        self.alert_repo.list_history.return_value = {"items": entries, "total": 1}

        result = self.service.get_alert_history()

        assert len(result["items"]) == 1
        assert result["pagination"]["total"] == 1

    def test_history_item_format(self) -> None:
        entry = _make_history()
        self.alert_repo.list_history.return_value = {"items": [entry], "total": 1}

        result = self.service.get_alert_history()
        item = result["items"][0]

        expected_keys = {
            "id",
            "rule_id",
            "rule_name",
            "severity",
            "triggered_at",
            "resolved_at",
            "value",
            "threshold",
            "condition",
        }
        assert set(item.keys()) == expected_keys
        assert item["condition"] == "p95 > 500.0 over 5m"

    def test_passes_filters(self) -> None:
        self.alert_repo.list_history.return_value = {"items": [], "total": 0}
        now = datetime.now(UTC)
        start = now - timedelta(hours=1)

        self.service.get_alert_history(
            rule_id="ar_test_rule_id_00000000000",
            severity="critical",
            start=start,
            end=now,
            page=2,
            per_page=25,
        )

        call_kwargs = self.alert_repo.list_history.call_args[1]
        assert call_kwargs["rule_id"] == "ar_test_rule_id_00000000000"
        assert call_kwargs["severity"] == "critical"
        assert call_kwargs["page"] == 2


class TestCheckRules:
    def setup_method(self) -> None:
        self.alert_repo = MagicMock()
        self.analytics_repo = MagicMock()
        self.cache_repo = MagicMock()
        self.cache_repo._redis = MagicMock()
        self.cache_repo._redis.exists.return_value = False
        self.service = AlertService(
            self.alert_repo,
            self.analytics_repo,
            self.cache_repo,
        )

    def test_triggers_when_threshold_exceeded(self) -> None:
        rule = _make_rule(operator="gt", threshold=500.0)
        self.alert_repo.get_active_rules.return_value = [rule]
        self.alert_repo.get_unresolved_alerts.return_value = []
        self.analytics_repo.get_metric_aggregate.return_value = 600.0
        entry = _make_history()
        self.alert_repo.create_history_entry.return_value = entry

        result = self.service.check_rules()

        assert result["checked"] == 1
        assert result["triggered"] == 1
        self.alert_repo.create_history_entry.assert_called_once()
        entry_data = self.alert_repo.create_history_entry.call_args[0][0]
        assert entry_data["triggered_value"] == 600.0
        assert entry_data["threshold"] == 500.0
        self.alert_repo.update_last_triggered.assert_called_once()

    def test_no_trigger_when_below_threshold(self) -> None:
        rule = _make_rule(operator="gt", threshold=500.0)
        self.alert_repo.get_active_rules.return_value = [rule]
        self.alert_repo.get_unresolved_alerts.return_value = []
        self.analytics_repo.get_metric_aggregate.return_value = 400.0

        result = self.service.check_rules()

        assert result["triggered"] == 0
        self.alert_repo.create_history_entry.assert_not_called()

    def test_skips_rule_in_cooldown(self) -> None:
        rule = _make_rule(
            operator="gt",
            threshold=500.0,
            cooldown_minutes=10,
            last_triggered_at=datetime.now(UTC) - timedelta(minutes=5),
        )
        self.alert_repo.get_active_rules.return_value = [rule]
        self.alert_repo.get_unresolved_alerts.return_value = []

        result = self.service.check_rules()

        assert result["checked"] == 1
        assert result["triggered"] == 0
        self.analytics_repo.get_metric_aggregate.assert_not_called()

    def test_triggers_after_cooldown_expires(self) -> None:
        rule = _make_rule(
            operator="gt",
            threshold=500.0,
            cooldown_minutes=10,
            last_triggered_at=datetime.now(UTC) - timedelta(minutes=15),
        )
        self.alert_repo.get_active_rules.return_value = [rule]
        self.alert_repo.get_unresolved_alerts.return_value = []
        self.analytics_repo.get_metric_aggregate.return_value = 600.0
        self.alert_repo.create_history_entry.return_value = _make_history()

        result = self.service.check_rules()

        assert result["triggered"] == 1

    def test_skips_when_no_data(self) -> None:
        rule = _make_rule()
        self.alert_repo.get_active_rules.return_value = [rule]
        self.alert_repo.get_unresolved_alerts.return_value = []
        self.analytics_repo.get_metric_aggregate.return_value = None

        result = self.service.check_rules()

        assert result["triggered"] == 0
        self.alert_repo.create_history_entry.assert_not_called()

    def test_skips_rule_with_unresolved_alert(self) -> None:
        rule = _make_rule()
        unresolved = _make_history(rule_id=rule.id)
        self.alert_repo.get_active_rules.return_value = [rule]
        self.alert_repo.get_unresolved_alerts.return_value = [unresolved]
        self.analytics_repo.get_metric_aggregate.return_value = 600.0

        result = self.service.check_rules()

        assert result["triggered"] == 0
        self.analytics_repo.get_metric_aggregate.assert_not_called()

    def test_duplicate_history_entry_skips_trigger(self) -> None:
        """When create_history_entry returns None (DB duplicate), don't count as triggered."""
        rule = _make_rule(operator="gt", threshold=500.0)
        self.alert_repo.get_active_rules.return_value = [rule]
        self.alert_repo.get_unresolved_alerts.return_value = []
        self.analytics_repo.get_metric_aggregate.return_value = 600.0
        self.alert_repo.create_history_entry.return_value = None

        result = self.service.check_rules()

        assert result["checked"] == 1
        assert result["triggered"] == 0
        self.alert_repo.create_history_entry.assert_called_once()
        self.alert_repo.update_last_triggered.assert_not_called()

    def test_skips_rule_when_idempotency_key_exists(self) -> None:
        """When Redis idempotency key exists, skip the rule entirely."""
        rule = _make_rule(operator="gt", threshold=500.0)
        self.alert_repo.get_active_rules.return_value = [rule]
        self.alert_repo.get_unresolved_alerts.return_value = []
        self.cache_repo._redis.exists.return_value = True

        result = self.service.check_rules()

        assert result["checked"] == 1
        assert result["triggered"] == 0
        self.analytics_repo.get_metric_aggregate.assert_not_called()
        self.alert_repo.create_history_entry.assert_not_called()

    def test_sets_idempotency_key_after_check(self) -> None:
        """After checking a rule (trigger or not), set the Redis idempotency key."""
        rule = _make_rule(operator="gt", threshold=500.0, cooldown_minutes=15)
        self.alert_repo.get_active_rules.return_value = [rule]
        self.alert_repo.get_unresolved_alerts.return_value = []
        self.analytics_repo.get_metric_aggregate.return_value = 400.0

        self.service.check_rules()

        self.cache_repo._redis.set.assert_called()
        call_args = self.cache_repo._redis.set.call_args
        assert call_args[0][0].startswith(f"alert_check:{rule.id}:")
        assert call_args[1]["ex"] == 15 * 60

    def test_works_without_cache_repo(self) -> None:
        """Graceful fallback when cache_repo is None."""
        service = AlertService(self.alert_repo, self.analytics_repo, cache_repo=None)
        rule = _make_rule(operator="gt", threshold=500.0)
        self.alert_repo.get_active_rules.return_value = [rule]
        self.alert_repo.get_unresolved_alerts.return_value = []
        self.analytics_repo.get_metric_aggregate.return_value = 600.0
        self.alert_repo.create_history_entry.return_value = _make_history()

        result = service.check_rules()

        assert result["triggered"] == 1

    def test_all_operators(self) -> None:
        test_cases = [
            ("gt", 500.0, 600.0, True),
            ("gt", 500.0, 500.0, False),
            ("gte", 500.0, 500.0, True),
            ("gte", 500.0, 499.0, False),
            ("lt", 500.0, 400.0, True),
            ("lt", 500.0, 500.0, False),
            ("lte", 500.0, 500.0, True),
            ("lte", 500.0, 501.0, False),
            ("eq", 500.0, 500.0, True),
            ("eq", 500.0, 501.0, False),
        ]

        for operator, threshold, value, should_trigger in test_cases:
            self.alert_repo.reset_mock()
            self.analytics_repo.reset_mock()
            self.cache_repo._redis.exists.return_value = False

            rule = _make_rule(operator=operator, threshold=threshold)
            self.alert_repo.get_active_rules.return_value = [rule]
            self.alert_repo.get_unresolved_alerts.return_value = []
            self.analytics_repo.get_metric_aggregate.return_value = value
            if should_trigger:
                self.alert_repo.create_history_entry.return_value = _make_history()

            result = self.service.check_rules()

            assert result["triggered"] == (1 if should_trigger else 0), (
                f"operator={operator}, threshold={threshold}, value={value}: "
                f"expected triggered={should_trigger}"
            )

    def test_multiple_rules_mixed(self) -> None:
        rule_a = _make_rule(id="ar_a0000000000000000000000000", operator="gt", threshold=500.0)
        rule_b = _make_rule(id="ar_b0000000000000000000000000", operator="lt", threshold=100.0)
        self.alert_repo.get_active_rules.return_value = [rule_a, rule_b]
        self.alert_repo.get_unresolved_alerts.return_value = []
        self.analytics_repo.get_metric_aggregate.side_effect = [600.0, 200.0]
        self.alert_repo.create_history_entry.return_value = _make_history()

        result = self.service.check_rules()

        assert result["checked"] == 2
        assert result["triggered"] == 1  # only rule_a triggers


class TestResolveAlerts:
    def setup_method(self) -> None:
        self.alert_repo = MagicMock()
        self.analytics_repo = MagicMock()
        self.service = AlertService(self.alert_repo, self.analytics_repo)

    def test_resolves_when_condition_no_longer_met(self) -> None:
        rule = _make_rule(operator="gt", threshold=500.0)
        alert = _make_history(rule=rule)
        self.alert_repo.get_unresolved_alerts.return_value = [alert]
        self.analytics_repo.get_metric_aggregate.return_value = 400.0

        result = self.service.resolve_alerts()

        assert result["resolved"] == 1
        self.alert_repo.resolve_alert.assert_called_once()

    def test_keeps_unresolved_when_still_triggered(self) -> None:
        rule = _make_rule(operator="gt", threshold=500.0)
        alert = _make_history(rule=rule)
        self.alert_repo.get_unresolved_alerts.return_value = [alert]
        self.analytics_repo.get_metric_aggregate.return_value = 600.0

        result = self.service.resolve_alerts()

        assert result["resolved"] == 0
        self.alert_repo.resolve_alert.assert_not_called()

    def test_resolves_when_rule_disabled(self) -> None:
        rule = _make_rule(enabled=False)
        alert = _make_history(rule=rule)
        self.alert_repo.get_unresolved_alerts.return_value = [alert]

        result = self.service.resolve_alerts()

        assert result["resolved"] == 1
        self.analytics_repo.get_metric_aggregate.assert_not_called()

    def test_resolves_when_no_data(self) -> None:
        rule = _make_rule(operator="gt", threshold=500.0)
        alert = _make_history(rule=rule)
        self.alert_repo.get_unresolved_alerts.return_value = [alert]
        self.analytics_repo.get_metric_aggregate.return_value = None

        result = self.service.resolve_alerts()

        assert result["resolved"] == 1

    def test_resolves_when_rule_deleted(self) -> None:
        alert = _make_history(rule=None)
        self.alert_repo.get_unresolved_alerts.return_value = [alert]

        result = self.service.resolve_alerts()

        assert result["resolved"] == 1
