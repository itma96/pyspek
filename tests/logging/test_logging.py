import os
import json
import logging
import asyncio
import pytest
import pytest_asyncio
from pyspek.logging.handlers import TCPLogstashHandler


class MockTCPServer:
    def __init__(self):
        self._server = None
        self.received = None
        self.port = None

    async def _handle_client(self, reader, writer):
        try:
            data = await reader.read(4096)
            if data:
                self.received = data
            writer.close()
        finally:
            await writer.wait_closed()

    async def start(self):
        self._server = await asyncio.start_server(self._handle_client, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self):
        self._server.close()
        await self._server.wait_closed()


@pytest_asyncio.fixture
async def mock_tcp_server():
    server = MockTCPServer()
    await server.start()
    yield server
    await server.stop()


@pytest.mark.asyncio
async def test_tcp_logstash_handler(mock_tcp_server):

    # Initialize the logger
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    handler = TCPLogstashHandler("127.0.0.1", mock_tcp_server.port, "test")
    logger.addHandler(handler)

    # Send a test log message
    logger.info("Test log message")
    logger.handlers[0].flush()

    # Close the logger and handler
    handler.close()
    logger.removeHandler(handler)

    # Wait for the mock server to receive the message
    await asyncio.sleep(1)

    raw = mock_tcp_server.received.decode("utf-8").strip()
    parsed = json.loads(raw)

    assert parsed["message"] == "Test log message"
    assert parsed["level"] == "INFO"
    assert parsed["tag"] == "test"
