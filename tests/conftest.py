from pathlib import Path

import custom_components
import pytest

# pytest-homeassistant-custom-component imports its own (empty)
# custom_components package first; add this repo's integrations to it.
custom_components.__path__.append(str(Path(__file__).parent.parent / "custom_components"))


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def reset_whodid():
    from hawhodid import WhoDid

    WhoDid._instances.clear()
    yield
    WhoDid._instances.clear()
