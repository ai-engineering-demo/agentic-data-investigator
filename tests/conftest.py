def pytest_configure(config) -> None:
    config.addinivalue_line("markers", "integration: needs the mock-data-mcp container running at MCP_URL")
