"""Strict configuration inputs. No operational defaults are inferred from UI fixtures."""
import math
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from rest_framework import serializers

POLICY_KEYS = frozenset({"schedule", "timezone", "visibility", "capacity", "timeout", "closing", "remote", "distance", "arrival", "remoteLimit"})
BUSINESS_KEYS = POLICY_KEYS | {"brand", "description", "instructions", "payment", "features"}
DAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")
FEATURES = {"Appointments", "Packages & offers", "Preferred staff", "Remote joining", "Customer feedback"}
TIME = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d\Z")


def invalid(key, message):
    raise serializers.ValidationError({key: message})


def validate_values(values, keys):
    if not isinstance(values, dict):
        raise serializers.ValidationError("Expected an object of configuration values.")
    unknown = set(values) - keys
    if unknown:
        raise serializers.ValidationError({"unknown": sorted(unknown)})
    for key, value in values.items():
        if key in {"brand", "description", "instructions"}:
            if not isinstance(value, str) or len(value) > (100 if key == "brand" else 300):
                invalid(key, "Invalid text length.")
        elif key in {"capacity", "timeout", "arrival", "remoteLimit"}:
            if type(value) is not int or not 1 <= value <= 1000000:
                invalid(key, "Use a positive whole number up to 1000000.")
        elif key == "distance":
            if type(value) not in (int, float) or not 0 < value <= 1000000 or not math.isfinite(value):
                invalid(key, "Use a positive finite number up to 1000000.")
        elif key == "remote":
            if type(value) is not bool:
                invalid(key, "Use a boolean.")
        elif key == "timezone":
            if not isinstance(value, str) or len(value) > 100 or value.startswith(('/', '.')):
                invalid(key, "Use an IANA timezone.")
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError):
                invalid(key, "Unknown IANA timezone.")
        elif key in {"visibility", "closing", "payment"}:
            options = {"visibility": ("public", "link", "hidden"), "closing": ("finish", "review"), "payment": ("before", "after")}
            if value not in options[key]:
                invalid(key, "Unsupported choice.")
        elif key == "features":
            if not isinstance(value, list) or len(value) > len(FEATURES) or any(not isinstance(v, str) or v not in FEATURES for v in value) or len(set(value)) != len(value):
                invalid(key, "Use unique supported feature names.")
        elif key == "schedule":
            if not isinstance(value, list) or len(value) != 7:
                invalid(key, "Provide exactly seven weekday records.")
            seen = set()
            for row in value:
                if not isinstance(row, dict) or set(row) != {"day", "open", "from", "to", "last"} or not isinstance(row['day'], str) or row['day'] not in DAYS or row['day'] in seen or type(row['open']) is not bool:
                    invalid(key, "Invalid or duplicate weekday record.")
                seen.add(row['day'])
                if any(not isinstance(row[k], str) or not TIME.fullmatch(row[k]) for k in ('from', 'to', 'last')):
                    invalid(key, "Times must use HH:MM.")
                if row['open'] and (not row['from'] <= row['last'] <= row['to'] or row['from'] >= row['to']):
                    invalid(key, "Opening must precede closing; last admission must be within hours.")
    return values


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict):
            raise serializers.ValidationError("Expected a JSON object.")
        unknown = set(data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({"unknown": sorted(unknown)})
        return super().to_internal_value(data)


class BusinessConfigurationInput(StrictSerializer):
    revision = serializers.IntegerField(min_value=0)
    values = serializers.JSONField()

    def validate_values(self, values):
        return validate_values(values, BUSINESS_KEYS)


class BranchConfigurationInput(StrictSerializer):
    revision = serializers.IntegerField(min_value=0)
    values = serializers.JSONField(required=False, default=dict)
    reset = serializers.ListField(child=serializers.ChoiceField(choices=sorted(POLICY_KEYS)), required=False, default=list, max_length=len(POLICY_KEYS))

    def validate_values(self, values):
        return validate_values(values, POLICY_KEYS)

    def validate(self, attrs):
        if set(attrs['values']) & set(attrs['reset']) or len(set(attrs['reset'])) != len(attrs['reset']):
            raise serializers.ValidationError("Reset and override keys must be distinct.")
        return attrs


class SynchronizationInput(StrictSerializer):
    revision = serializers.IntegerField(min_value=0)
    branch_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), min_length=1, max_length=100)
    values = serializers.JSONField()
    apply = serializers.BooleanField(default=False)

    def validate_branch_ids(self, values):
        if len(values) != len(set(values)):
            raise serializers.ValidationError("Duplicate branches are not allowed.")
        return values

    def validate_values(self, values):
        result = validate_values(values, POLICY_KEYS)
        if not result:
            raise serializers.ValidationError("Choose at least one setting.")
        return result
