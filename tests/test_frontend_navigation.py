from pathlib import Path


def test_header_contains_home_and_configuration_navigation():
    app_jsx = Path('frontend/src/App.jsx').read_text(encoding='utf-8')
    assert "Home</button>" in app_jsx
    assert "Configuration</button>" in app_jsx
