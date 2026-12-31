# LiteLLM for Home Assistant, with data generation

Home Assistant's built-in [LiteLLM](https://www.home-assistant.io/integrations/litellm)
integration, plus the `ai_task.generate_data` action that it does not have yet.

Based on **Home Assistant 2026.12.4**. It uses the same domain, `litellm`, so it
replaces the built-in integration while it is installed. Home Assistant logs a
warning about that; it is intended.

## What differs from the built-in integration

- **AI task** subentry (`ai_task_data`) with a `generate_data` entity: plain text,
  structured output, and image and PDF attachments.
- `schema.py` changes output schemas to what strict providers accept. Optional
  fields become nullable, and `uniqueItems` and formats such as `entity_id` are
  removed.
- PDFs are sent as `file` parts, because OpenAI models reject them as `image_url`.
- `manifest.json` has a `version` and this repository's links, and `openai` is a
  minimum version instead of a pin, as custom integrations require.
- `translations/en.json` is generated from `strings.json`.

Conversation, `ai_task.evaluate`, speech-to-text, text-to-speech and
re-authentication are the built-in code, unchanged.

Free-form `object` selectors (without `fields`) do not work with OpenAI models in
structured output, because strict mode does not allow them.

## Installation

1. In HACS, open **Custom repositories** and add
   `https://github.com/solarnz/litellm-hacs` with category **Integration**.
2. Install **LiteLLM** and restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration > LiteLLM**.

Or copy `custom_components/litellm` into `config/custom_components/` and restart.

An entry made by `luismalves/litellm-hass` 0.1.x keeps working, with the same
entities.

## Merging a later Home Assistant version

The commit `litellm: import built-in integration from Home Assistant 2026.12.4`
is an unmodified copy of the built-in files. To move to a new version:

1. Get the upstream changes between the two versions, and apply them here:

   ```sh
   git -C CORE diff 2026.12.4 NEW_TAG -- homeassistant/components/litellm > litellm.diff
   git apply -3 -p4 --directory=custom_components/litellm litellm.diff
   ```

2. Set `version` in `manifest.json` to `NEW_TAG.1`, and update the version in this
   file and in `hacs.json`.
3. Check out `NEW_TAG` in a core checkout that you can throw away, activate its
   virtualenv, and run `scripts/check.sh CORE`. It regenerates
   `translations/en.json`, then runs ruff, hassfest, the upstream tests and the
   tests in `tests/`.

If the built-in integration gains `generate_data`, this fork is no longer needed.

## License

Apache-2.0. Derived from [Home Assistant Core](https://github.com/home-assistant/core)
and [luismalves/litellm-hass](https://github.com/luismalves/litellm-hass).
