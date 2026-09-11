import asyncio

import pytest

from canary.schemas import CaptureRequest
from helpers import create_test_app, create_test_session, make_test_settings


@pytest.mark.asyncio
@pytest.mark.parametrize("blocked_send", [False, True], ids=["idle", "sending"])
async def test_disconnect_releases_subscription_without_another_collection_event(tmp_path, blocked_send):
    app = create_test_app(make_test_settings(tmp_path))
    async with app.router.lifespan_context(app):
        runtime = app.state.runtime
        session = create_test_session(runtime.db, CaptureRequest(device_id="test-phone", app_id="com.test.app", groups=["cpu"]))
        runtime.db.update_session_status(session["id"], status="finished")
        incoming = asyncio.Queue()
        outgoing = asyncio.Queue()
        sending = asyncio.Event()
        send_started = asyncio.Event()
        send_released = asyncio.Event()

        async def send(message):
            if blocked_send and message["type"] == "websocket.send" and sending.is_set():
                send_started.set()
                try:
                    await asyncio.Future()  # Transport has stalled while sending a live event.
                finally:
                    send_released.set()
            await outgoing.put(message)

        scope = {
            "type": "websocket", "asgi": {"version": "3.0", "spec_version": "2.4"},
            "path": f"/ws/sessions/{session['id']}", "root_path": "", "scheme": "ws",
            "query_string": b"", "headers": [], "server": ("testserver", 80), "client": ("testclient", 123),
        }
        await incoming.put({"type": "websocket.connect"})
        connection = asyncio.create_task(app(scope, incoming.get, send))
        try:
            assert (await asyncio.wait_for(outgoing.get(), 1))["type"] == "websocket.accept"
            assert '"type":"snapshot"' in (await asyncio.wait_for(outgoing.get(), 1))["text"]
            assert runtime.event_bus.subscriber_count(session["id"]) == 1
            if blocked_send:
                sending.set()
                runtime.event_bus.publish(session["id"], {"type": "metric", "value": 1})
                await asyncio.wait_for(send_started.wait(), 1)
            await incoming.put({"type": "websocket.disconnect", "code": 1000})
            done, _ = await asyncio.wait({connection}, timeout=1)
            assert runtime.event_bus.subscriber_count(session["id"]) == 0, "A disconnected browser must not retain a collection subscription"
            assert connection in done, "The ASGI connection must finish after disconnect"
            await connection
            if blocked_send:
                assert send_released.is_set(), "Blocked outbound work must be cancelled and awaited"
        finally:
            connection.cancel()
            await asyncio.gather(connection, return_exceptions=True)
