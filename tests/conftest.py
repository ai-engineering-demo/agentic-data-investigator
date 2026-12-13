def pytest_configure(config) -> None:
    config.addinivalue_line("markers", "integration: needs the final-sub container running at MCP_URL")
