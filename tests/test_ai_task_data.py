"""Test the AI task data generation that the fork adds to LiteLLM.

`scripts/check.sh` copies this file next to the upstream LiteLLM tests in a Home
Assistant core checkout, because it uses their fixtures.
"""

import base64
from collections.abc import Generator
from pathlib import Path
import re
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx2
from openai import APIConnectionError, AuthenticationError, BadRequestError, OpenAIError
from openai.types.chat import ChatCompletion, ChatCompletionMessage
from openai.types.chat.chat_completion import Choice
import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.components import ai_task, media_source
from homeassistant.components.litellm.const import DOMAIN
from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_USER, ConfigSubentryData
from homeassistant.const import CONF_API_KEY, CONF_MODEL, CONF_URL, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er, selector

from . import get_subentry_id, setup_integration
from .conftest import TEST_URL

ENTITY_ID = "ai_task.generator"
REQUEST = httpx2.Request("POST", f"{TEST_URL}/chat/completions")
NAME_STRUCTURE = probatio.Schema(
    {probatio.Required("name"): selector.selector({"text": {}})}
)


@pytest.fixture
async def data_entry(
    hass: HomeAssistant, mock_openai_client: AsyncMock
) -> MockConfigEntry:
    """Set up a LiteLLM entry with an AI task data subentry."""
    entry = MockConfigEntry(
        title="localhost:4000",
        domain=DOMAIN,
        data={CONF_URL: TEST_URL, CONF_API_KEY: "bla"},
        subentries_data=[
            ConfigSubentryData(
                data={CONF_MODEL: "generator"},
                subentry_id="GENERATE",
                subentry_type="ai_task_data",
                title="generator",
                unique_id=None,
            )
        ],
    )
    await setup_integration(hass, entry)
    return entry


@pytest.fixture
def attachment(tmp_path: Path, mime_type: str) -> Generator[Path]:
    """Resolve every media source to a file of the given MIME type."""
    path = tmp_path / "attachment.bin"
    path.write_bytes(b"content")
    with patch(
        "homeassistant.components.media_source.async_resolve_media",
        return_value=media_source.PlayMedia(
            url="http://example.com/attachment", mime_type=mime_type, path=path
        ),
    ):
        yield path


def _respond(client: AsyncMock, content: str) -> None:
    """Make the proxy answer with the given text."""
    client.chat.completions.create.return_value = ChatCompletion(
        id="chatcmpl-1",
        choices=[
            Choice(
                finish_reason="stop",
                index=0,
                message=ChatCompletionMessage(content=content, role="assistant"),
            )
        ],
        created=1700000000,
        model="generator",
        object="chat.completion",
    )


async def _generate(
    hass: HomeAssistant, task_name: str = "Test Task", **kwargs: Any
) -> ai_task.GenDataTaskResult:
    """Run a data generation task on the LiteLLM entity."""
    return await ai_task.async_generate_data(
        hass,
        task_name=task_name,
        entity_id=ENTITY_ID,
        instructions="Generate test data",
        **kwargs,
    )


def _json_schema(client: AsyncMock) -> dict[str, Any]:
    """Return the JSON schema of the last request."""
    response_format = client.chat.completions.create.call_args.kwargs["response_format"]
    assert response_format["type"] == "json_schema"
    return response_format["json_schema"]


@pytest.mark.usefixtures("data_entry")
async def test_entity(
    device_registry: dr.DeviceRegistry, entity_registry: er.EntityRegistry
) -> None:
    """Test the entity and device keep the identifiers of the older plugin."""
    entity = entity_registry.async_get(ENTITY_ID)
    assert entity
    assert entity.unique_id == "GENERATE"
    assert entity.config_subentry_id == "GENERATE"
    assert entity.device_id
    device = device_registry.async_get(entity.device_id)
    assert device
    assert device.identifiers == {(DOMAIN, "GENERATE")}


@pytest.mark.usefixtures("data_entry")
async def test_generate_text(
    hass: HomeAssistant, mock_openai_client: AsyncMock
) -> None:
    """Test generating plain text."""
    result = await _generate(hass)

    assert result.data == "Hello, how can I help you?"
    kwargs = mock_openai_client.chat.completions.create.call_args.kwargs
    assert kwargs["model"] == "generator"
    assert kwargs["messages"][-2] == {"role": "user", "content": "Generate test data"}
    assert "response_format" not in kwargs
    assert "tools" not in kwargs


@pytest.mark.usefixtures("data_entry")
async def test_generate_structured_data(
    hass: HomeAssistant, mock_openai_client: AsyncMock
) -> None:
    """Test strict schemas, with optional fields, enums and nested objects."""
    _respond(mock_openai_client, '{"name": "Rex", "size": null}')

    result = await _generate(
        hass,
        structure=probatio.Schema(
            {
                probatio.Required("name"): selector.selector({"text": {}}),
                probatio.Required("kind"): selector.selector(
                    {"select": {"options": ["cat", "dog"]}}
                ),
                probatio.Optional("size"): selector.selector(
                    {"select": {"options": ["small", "large"]}}
                ),
                probatio.Optional("age"): selector.selector(
                    {"number": {"min": 0, "max": 30}}
                ),
                probatio.Optional("tags"): selector.selector(
                    {"select": {"options": ["a", "b"], "multiple": True}}
                ),
                probatio.Required("sensor"): selector.selector({"entity": {}}),
                probatio.Required("born"): selector.selector({"date": {}}),
                probatio.Required("toys"): selector.selector(
                    {
                        "object": {
                            "multiple": True,
                            "fields": {
                                "label": {"selector": {"text": {}}, "required": True},
                                "new": {"selector": {"boolean": {}}},
                            },
                        }
                    }
                ),
            }
        ),
    )

    assert result.data == {"name": "Rex", "size": None}
    assert _json_schema(mock_openai_client) == {
        "name": "test_task",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "kind": {"type": "string", "enum": ["cat", "dog"]},
                "size": {
                    "type": ["string", "null"],
                    "enum": ["small", "large", None],
                },
                "age": {"type": ["number", "null"], "minimum": 0, "maximum": 30},
                "tags": {
                    "type": ["array", "null"],
                    "items": {"type": "string", "enum": ["a", "b"]},
                },
                "sensor": {"type": "string"},
                "born": {"type": "string", "format": "date"},
                "toys": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "new": {"type": ["boolean", "null"]},
                        },
                        "required": ["label", "new"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": [
                "name",
                "kind",
                "sensor",
                "born",
                "toys",
                "size",
                "age",
                "tags",
            ],
            "additionalProperties": False,
        },
    }


@pytest.mark.usefixtures("data_entry")
@pytest.mark.parametrize(
    ("task_name", "expected"),
    [
        pytest.param("Weather Forecast", "weather_forecast", id="spaces"),
        pytest.param("!!! ???", "unknown", id="symbols"),
        pytest.param("a" * 80, "a" * 64, id="long"),
        pytest.param("Prévision 天气", None, id="unicode"),
    ],
)
async def test_structure_name(
    hass: HomeAssistant,
    mock_openai_client: AsyncMock,
    task_name: str,
    expected: str | None,
) -> None:
    """Test free text task names become valid JSON schema names."""
    _respond(mock_openai_client, '{"name": "x"}')

    await _generate(hass, task_name, structure=NAME_STRUCTURE)

    name = _json_schema(mock_openai_client)["name"]
    assert re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name)
    assert expected is None or name == expected


@pytest.mark.usefixtures("data_entry")
async def test_invalid_json(hass: HomeAssistant, mock_openai_client: AsyncMock) -> None:
    """Test a structured response that is not JSON."""
    _respond(mock_openai_client, "not JSON")

    with pytest.raises(HomeAssistantError, match="LiteLLM structured response"):
        await _generate(hass, structure=NAME_STRUCTURE)


@pytest.mark.usefixtures("data_entry")
@pytest.mark.parametrize(
    ("mime_type", "expected"),
    [
        pytest.param(
            "image/jpeg",
            {
                "type": "image_url",
                "image_url": {"url": "data:image/jpeg;base64,Y29udGVudA=="},
            },
            id="image",
        ),
        pytest.param(
            "application/pdf",
            {
                "type": "file",
                "file": {
                    "filename": "attachment.bin",
                    "file_data": "data:application/pdf;base64,Y29udGVudA==",
                },
            },
            id="pdf",
        ),
    ],
)
async def test_attachments(
    hass: HomeAssistant,
    mock_openai_client: AsyncMock,
    attachment: Path,
    expected: dict[str, Any],
) -> None:
    """Test attachments are sent with the instructions."""
    assert base64.b64encode(attachment.read_bytes()) == b"Y29udGVudA=="

    await _generate(
        hass,
        attachments=[
            {"media_content_id": "media-source://media/a", "media_content_type": ""}
        ],
    )

    messages = mock_openai_client.chat.completions.create.call_args.kwargs["messages"]
    assert messages[-2] == {
        "role": "user",
        "content": [{"type": "text", "text": "Generate test data"}, expected],
    }


@pytest.mark.usefixtures("data_entry")
@pytest.mark.parametrize(
    ("mime_type", "exists", "message"),
    [
        pytest.param("video/mp4", True, "received video/mp4", id="type"),
        pytest.param("image/png", False, "Unable to read attachment", id="missing"),
    ],
)
async def test_attachment_errors(
    hass: HomeAssistant,
    mock_openai_client: AsyncMock,
    attachment: Path,
    exists: bool,
    message: str,
) -> None:
    """Test unsupported and unreadable attachments never reach the proxy."""
    if not exists:
        attachment.unlink()

    with pytest.raises(HomeAssistantError, match=message):
        await _generate(
            hass,
            attachments=[
                {"media_content_id": "media-source://media/a", "media_content_type": ""}
            ],
        )

    mock_openai_client.chat.completions.create.assert_not_called()


@pytest.mark.usefixtures("data_entry")
@pytest.mark.parametrize(
    ("side_effect", "available"),
    [
        pytest.param(OpenAIError("boom"), True, id="api"),
        pytest.param(
            BadRequestError(
                "bad", response=httpx2.Response(400, request=REQUEST), body=None
            ),
            True,
            id="status",
        ),
        pytest.param(APIConnectionError(request=REQUEST), False, id="connection"),
    ],
)
async def test_errors(
    hass: HomeAssistant,
    mock_openai_client: AsyncMock,
    side_effect: Exception,
    available: bool,
) -> None:
    """Test API errors, and that only a lost connection makes it unavailable."""
    mock_openai_client.chat.completions.create.side_effect = side_effect

    with pytest.raises(HomeAssistantError, match="Error talking to API"):
        await _generate(hass)

    state = hass.states.get(ENTITY_ID)
    assert state
    assert (state.state != STATE_UNAVAILABLE) is available


@pytest.mark.usefixtures("data_entry")
async def test_auth_error_starts_reauth(
    hass: HomeAssistant, mock_openai_client: AsyncMock
) -> None:
    """Test a rejected key asks for a new one."""
    error = AuthenticationError(
        "bad key", response=httpx2.Response(401, request=REQUEST), body=None
    )
    mock_openai_client.chat.completions.create.side_effect = error
    mock_openai_client.with_options.return_value.models.list.side_effect = error

    with pytest.raises(HomeAssistantError, match="Error talking to API"):
        await _generate(hass)
    await hass.async_block_till_done()

    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]


@pytest.mark.usefixtures("mock_openai_client", "mock_models")
@pytest.mark.parametrize("proxy_models", [("gpt-4o", "o3-pro", "decider", "alias")])
@pytest.mark.parametrize(
    "proxy_model_modes",
    [{"gpt-4o": "chat", "o3-pro": "responses", "decider": "decisions"}],
)
async def test_subentry_flow(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test creating an AI task data subentry and changing its model."""
    await setup_integration(hass, mock_config_entry)

    result = await hass.config_entries.subentries.async_init(
        (mock_config_entry.entry_id, "ai_task_data"), context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["data_schema"].schema["model"].config["options"] == [
        {"value": model, "label": model} for model in ("gpt-4o", "o3-pro", "alias")
    ]

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_MODEL: "gpt-4o"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "gpt-4o"
    assert result["data"] == {CONF_MODEL: "gpt-4o"}

    subentry_id = get_subentry_id(mock_config_entry, "ai_task_data")
    result = await mock_config_entry.start_subentry_reconfigure_flow(hass, subentry_id)
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {CONF_MODEL: "o3-pro"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    subentry = mock_config_entry.subentries[subentry_id]
    assert subentry.title == "o3-pro"
    assert subentry.data == {CONF_MODEL: "o3-pro"}


async def test_subentry_flow_not_loaded(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test the flow aborts when the main entry is not loaded."""
    mock_config_entry.add_to_hass(hass)

    result = await hass.config_entries.subentries.async_init(
        (mock_config_entry.entry_id, "ai_task_data"), context={"source": SOURCE_USER}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "entry_not_loaded"
