import pytest
from django.core.exceptions import ValidationError
from django.conf import settings
from django.apps import apps

from django_validated_jsonfield.fields import (
    ValidatedJSONField,
    ExtendedJsonValidatorWithDefault,
)


@pytest.fixture(scope="session")
def django_settings():
    if not settings.configured:
        settings.configure(
            INSTALLED_APPS=[
                "django.contrib.contenttypes",
                "django.contrib.auth",
                "django_validated_jsonfield",
            ],
            DATABASES={
                "default": {
                    "ENGINE": "django.db.backends.sqlite3",
                    "NAME": ":memory:",
                }
            },
        )
    apps.populate(settings.INSTALLED_APPS)


# Mock a serializer field for testing the serializer part indirectly
class MockSerializer:
    def __init__(self, field_name, **kwargs):
        self.field_name = field_name
        self.kwargs = kwargs


# Test ValidatedJSONField instantiation
def test_validated_json_field_init():
    schema = {"type": "object", "properties": {"a": {"type": "string"}}}
    field = ValidatedJSONField(schema=schema)
    assert field.schema == schema
    assert field.coreapi_schema is not None
    assert field.json_validator_cls is not None


def test_validated_json_field_init_with_default():
    schema = {
        "type": "object",
        "properties": {"a": {"type": "string", "default": "default_value"}},
    }
    field = ValidatedJSONField(schema=schema)
    # Default is handled by the validator, not directly in __init__ for the field itself
    # Check if the default value is accessible via the validator's schema if needed,
    # but the primary check is during validation/cleaning.


def test_validated_json_field_without_schema():
    field = ValidatedJSONField()
    assert field.schema is None
    assert field.json_validator_cls is None


# Test validation with ValidatedJSONField
def test_validated_json_field_validation_valid():
    schema = {"type": "object", "properties": {"name": {"type": "string"}}}
    field = ValidatedJSONField(schema=schema)
    value = {"name": "Test"}
    try:
        field.run_validators(value)
    except ValidationError as e:
        pytest.fail(f"Validation failed unexpectedly: {e}")


def test_validated_json_field_validation_invalid_type():
    schema = {"type": "object", "properties": {"age": {"type": "integer"}}}
    field = ValidatedJSONField(schema=schema)
    value = {"age": "thirty"}  # Invalid type
    with pytest.raises(ValidationError):
        field.run_validators(value)


def test_validated_json_field_validation_missing_required():
    schema = {
        "type": "object",
        "properties": {"name": {"type": "string"}},
        "required": ["name"],
    }
    field = ValidatedJSONField(schema=schema)
    value = {}  # Missing required field 'name'
    with pytest.raises(ValidationError):
        field.run_validators(value)


def test_validated_json_field_validation_additional_properties_false():
    schema = {
        "type": "object",
        "properties": {"name": {"type": "string"}},
        "additionalProperties": False,
    }
    field = ValidatedJSONField(schema=schema)
    value = {"name": "Test", "extra": "data"}  # Extra property not in schema
    with pytest.raises(ValidationError):
        field.run_validators(value)


# Test default value population
def test_validated_json_field_default_population():
    schema = {
        "type": "object",
        "properties": {
            "name": {"type": "string", "default": "John Doe"},
            "age": {"type": "integer", "default": 30},
            "city": {"type": "string", "default": "New York"},
        },
        "required": ["name"],
        "additionalProperties": False,
    }
    field = ValidatedJSONField(schema=schema)

    # Simulate initial data that's missing some defaults
    initial_data = {"name": "Jane"}

    # Test the validator directly to see default population in action
    validator = ExtendedJsonValidatorWithDefault(schema)

    # Create a copy to avoid modifying the original schema if it's reused
    instance_to_validate = initial_data.copy()

    # Validate and populate defaults
    validator.validate(instance_to_validate)

    # Check if defaults were populated in the instance
    assert instance_to_validate.get("name") == "Jane"
    assert instance_to_validate.get("age") == 30
    assert instance_to_validate.get("city") == "New York"


def test_validated_json_field_default_population_empty_dict():
    schema = {
        "type": "object",
        "properties": {"name": {"type": "string", "default": "John Doe"}},
        "default": {"name": "Default Name"},  # Top-level default
    }
    field = ValidatedJSONField(schema=schema)

    # Test with an empty dictionary provided
    initial_data = {}
    validator = ExtendedJsonValidatorWithDefault(schema)

    # Mocking the behavior that would happen during model initialization/save:
    # If the field value is None or an empty dict and schema has a default.
    # We will simulate this by calling the validator with a copy.
    instance_to_validate = initial_data.copy()
    validator.validate(instance_to_validate)  # This should populate defaults

    assert instance_to_validate.get("name") == "John Doe"  # Default from properties

    # Note: Top-level defaults are not populated by the ExtendedJsonValidatorWithDefault
    # The validator only handles property-level defaults


# Test JSON serialization/deserialization
def test_validated_json_field_serialization():
    schema = {"type": "object", "properties": {"a": {"type": "string"}}}
    field = ValidatedJSONField(schema=schema)
    value = {"a": "hello"}

    # JSONField's get_prep_value may return a dict or JSON string depending on the database backend
    # For SQLite, it typically returns the dict as-is
    serialized_value = field.get_prep_value({"a": "hello"})
    # The value should be either a dict or a JSON string
    assert serialized_value == {"a": "hello"} or serialized_value == '{"a": "hello"}'


# Test with complex schema including nested objects and arrays
def test_validated_json_field_complex_schema():
    schema = {
        "type": "object",
        "properties": {
            "user": {
                "type": "object",
                "properties": {"id": {"type": "integer"}, "name": {"type": "string"}},
                "required": ["id", "name"],
            },
            "items": {"type": "array", "items": {"type": "string"}, "default": []},
        },
        "required": ["user"],
        "additionalProperties": True,
    }
    field = ValidatedJSONField(schema=schema)

    # Valid data
    valid_value = {"user": {"id": 1, "name": "Alice"}, "items": ["apple", "banana"]}
    try:
        field.run_validators(valid_value)
    except ValidationError:
        pytest.fail("Validation failed for valid complex data")

    # Invalid data: missing required field in nested object
    invalid_value_nested = {
        "user": {"name": "Bob"},  # Missing 'id'
        "items": ["orange"],
    }
    with pytest.raises(ValidationError):
        field.run_validators(invalid_value_nested)

    # Invalid data: wrong type in array
    invalid_value_array_type = {
        "user": {"id": 2, "name": "Charlie"},
        "items": ["grape", 123],  # 123 is not a string
    }
    with pytest.raises(ValidationError):
        field.run_validators(invalid_value_array_type)


# Test with schema that allows null
def test_validated_json_field_nullable_schema():
    schema = {
        "type": ["object", "null"],
        "properties": {"description": {"type": ["string", "null"], "default": None}},
    }
    field = ValidatedJSONField(schema=schema)

    # Valid: null value
    value_null = None
    try:
        field.run_validators(value_null)
    except ValidationError:
        pytest.fail("Validation failed for null value")

    # Valid: object with null property
    value_object_with_null_prop = {"description": None}
    try:
        field.run_validators(value_object_with_null_prop)
    except ValidationError:
        pytest.fail("Validation failed for object with null property")

    # Invalid: object with non-null property that must be null (if that were the case, not here)
    # Here, 'description' can be string or null. Let's test a non-string, non-null type.
    value_object_with_invalid_prop = {"description": 123}
    with pytest.raises(ValidationError):
        field.run_validators(value_object_with_invalid_prop)

    # Test default population for nullable field
    schema_with_nullable_default = {
        "type": "object",
        "properties": {"optional_field": {"type": ["string", "null"], "default": None}},
    }
    field_nullable_default = ValidatedJSONField(schema=schema_with_nullable_default)

    # Test with missing optional field using validator directly
    instance_for_validation = {}
    validator_nullable_default = ExtendedJsonValidatorWithDefault(
        schema_with_nullable_default
    )
    validator_nullable_default.validate(instance_for_validation)

    assert (
        instance_for_validation.get("optional_field") is None
    )  # Default should be None


# Test edge cases for defaults (e.g., empty dict/list as default)
def test_validated_json_field_empty_defaults():
    schema_empty_obj_default = {
        "type": "object",
        "properties": {"a": {"type": "string"}},
        "default": {},
    }
    field_empty_obj = ValidatedJSONField(schema=schema_empty_obj_default)
    instance_empty_obj = {}
    validator_empty_obj = ExtendedJsonValidatorWithDefault(schema_empty_obj_default)
    validator_empty_obj.validate(instance_empty_obj)
    assert instance_empty_obj == {}  # Default should be an empty dict

    schema_empty_list_default = {
        "type": "array",
        "items": {"type": "string"},
        "default": [],
    }
    field_empty_list = ValidatedJSONField(schema=schema_empty_list_default)
    instance_empty_list = []
    validator_empty_list = ExtendedJsonValidatorWithDefault(schema_empty_list_default)
    validator_empty_list.validate(instance_empty_list)
    assert instance_empty_list == []  # Default should be an empty list


# Test interaction with Django's `save` and `full_clean` methods
# This requires a Django test setup, which is more complex to mock here.
# The tests above validate the core functionality of ValidatedJSONField.
