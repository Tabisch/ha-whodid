# ha-whodid

Get userid from context objects, even if the context itself does not have a userid provided.

## How it works
After creating the WhoDid instance, all events will be monitored. \
For every event, the context id is stored together with its user id and parent id (in a bounded cache, oldest entries are dropped first). \
Automations and scripts create a new context whose parent id points to the context that triggered them. `getUserId` follows this parent chain back to its root, so a user is found even through several automations/scripts in a row. \
If the root has neither a user nor a parent, the change came from a device or integration and `None` is returned right away.

`getOrigin(context)` (or `getOriginById(context_id)`) returns the full picture: `kind` (`"user"`, `"system"` for device/integration, or `"unknown"` if the chain could not be followed), `user_id`, and `chain`, the automations/scripts that were passed through.

All integrations using this package will share a single instance. \
This is done to save memory.

## Home Assistant integration: check who started an automation
This repo also contains a small integration, `whodid`, that exposes the resolver as an action you can use in automations and scripts.

**Install:** add this repo to HACS as a custom repository (type: Integration), install **WhoDid**, restart, then add it under Settings > Devices & services.

**Condition `whodid.started_by`**: restrict an automation to certain people. In the UI it shows up as **Started by person** in the **And if** section (and as a condition block inside **Then do**). It follows the chain through other automations and scripts, so if Alice toggles a switch that runs automation A, which triggers automation B, B's condition still sees Alice. Changes from devices or integrations never match.

```yaml
conditions:
  - condition: whodid.started_by
    options:
      persons:
        - person.alice
        - person.bob
```

Wrap it in a `not` condition to block certain people instead.

**Action `whodid.resolve`** returns:

| key | value |
| --- | --- |
| `kind` | `user` (a person started it), `system` (a device/integration), or `unknown` |
| `user_id` | Home Assistant user id, or `null` |
| `user_name` | name of that user, or `null` |
| `person` | `person.*` entity linked to that user, or `null` |
| `chain` | automations/scripts passed through, newest first |

Without `context_id`, it resolves the automation/script that calls it, through any number of automations and scripts in between. Pass `context_id` to resolve something else, e.g. `{{ trigger.to_state.context.id }}`.

Example: only continue if Alice started this, directly or through other automations:
```yaml
actions:
  - action: whodid.resolve
    response_variable: who
  - condition: template
    value_template: "{{ who.person == 'person.alice' }}"
  - action: notify.mobile_app_alice_phone
    data:
      message: "Started by {{ who.user_name }} via {{ who.chain | join(' > ') }}"
```

## Python library
### Example code
```
from hawhodid import WhoDid

  async def handle_servicecall(call: ServiceCall):
      whodidInstance = WhoDid(hass=call.hass)

      userid = await whodidInstance.getUserId(context=call.context)

      if userid == None:
          return

      origin = await whodidInstance.getOrigin(context=call.context)
      # Origin(kind="user", user_id="...", chain=["automation.b", "script.s"])
```

This best to put `WhoDid(hass=hass)` into the `setup` or `async_setup` function of your integration to ensure that all events from the beginning are accounted for.

## Work in progress
This is a bare bones implementation, that i made for my own integrations. \
I only made this to prevent code duplication and reduce memory usage. \
If you need something for you or any bugs, just create an issue or provide a solution with a PR. \
Both are appreciated.

## Releasing
1. Bump `version` in `pyproject.toml` (and the `hawhodid==` requirement and `version` in `custom_components/whodid/manifest.json`) and merge to `main`.
2. Either run the **Tag main** workflow (Actions tab, run on `main`), which tags `main` as `v<version>` and publishes it, or create a branch/tag named `v<version>` (e.g. `v0.0.2`) yourself.

The `Publish to PyPI` workflow runs only for those two cases, never on pushes or merges to `main`. It fails if the ref name does not match the `pyproject.toml` version. It uses the `PYPI_PASSWORD` secret (a PyPI API token).
