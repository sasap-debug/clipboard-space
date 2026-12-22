from __future__ import annotations

import asyncio
import secrets
import threading

from dbus_next import DBusError, Message, MessageType, Variant
from dbus_next.aio import MessageBus
from PySide6.QtCore import QObject, Signal


PORTAL_SERVICE = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
PORTAL_INTERFACE = "org.freedesktop.portal.GlobalShortcuts"
REQUEST_INTERFACE = "org.freedesktop.portal.Request"
SHORTCUT_ID = "hide"
DEFAULT_TRIGGER = "CTRL+ALT+H"


class GlobalShortcut(QObject):
    activated = Signal()
    failed = Signal(str)

    def __init__(self, activate, failed, parent=None) -> None:
        super().__init__(parent)
        self.activated.connect(activate)
        self.failed.connect(failed)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop_event: asyncio.Event | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if (
            self._loop is not None
            and not self._loop.is_closed()
            and self._stop_event is not None
        ):
            self._loop.call_soon_threadsafe(self._stop_event.set)

    def _run(self) -> None:
        asyncio.run(self._serve())

    @staticmethod
    async def _add_match_rule(bus: MessageBus, rule: str) -> None:
        reply = await bus.call(
            Message(
                destination="org.freedesktop.DBus",
                path="/org/freedesktop/DBus",
                interface="org.freedesktop.DBus",
                member="AddMatch",
                signature="s",
                body=[rule],
            )
        )
        if reply.message_type == MessageType.ERROR:
            details = reply.body[0] if reply.body else reply.error_name
            raise RuntimeError(f"Could not subscribe to KDE shortcut events: {details}")

    async def _portal_request(
        self,
        bus: MessageBus,
        pending: dict[str, asyncio.Future[list]],
        received: dict[str, list],
        member: str,
        signature: str,
        body: list,
    ) -> list:
        reply = await bus.call(
            Message(
                destination=PORTAL_SERVICE,
                path=PORTAL_PATH,
                interface=PORTAL_INTERFACE,
                member=member,
                signature=signature,
                body=body,
            )
        )
        if reply.message_type == MessageType.ERROR:
            details = reply.body[0] if reply.body else reply.error_name
            raise RuntimeError(f"KDE shortcut portal {member} failed: {details}")
        if not reply.body or not isinstance(reply.body[0], str):
            raise RuntimeError(f"KDE shortcut portal {member} returned no request path.")

        request_path = reply.body[0]
        cached = received.pop(request_path, None)
        if cached is not None:
            return cached
        future = asyncio.get_running_loop().create_future()
        pending[request_path] = future
        try:
            return await asyncio.wait_for(future, timeout=120)
        finally:
            pending.pop(request_path, None)

    async def _serve(self) -> None:
        bus = None
        try:
            self._loop = asyncio.get_running_loop()
            self._stop_event = asyncio.Event()
            bus = await MessageBus().connect()
            pending: dict[str, asyncio.Future[list]] = {}
            received: dict[str, list] = {}
            session_handle: str | None = None
            sender = bus.unique_name.lstrip(":").replace(".", "_")
            request_prefix = f"{PORTAL_PATH}/request/{sender}/"

            def handle_message(message: Message) -> bool:
                nonlocal session_handle
                if (
                    message.message_type == MessageType.SIGNAL
                    and message.interface == REQUEST_INTERFACE
                    and message.member == "Response"
                    and message.path is not None
                    and message.path.startswith(request_prefix)
                ):
                    future = pending.get(message.path)
                    if future is None:
                        received[message.path] = message.body
                    elif not future.done():
                        future.set_result(message.body)
                    return False
                if (
                    message.message_type == MessageType.SIGNAL
                    and message.path == PORTAL_PATH
                    and message.interface == PORTAL_INTERFACE
                    and message.member == "Activated"
                    and len(message.body) >= 2
                    and message.body[0] == session_handle
                    and message.body[1] == SHORTCUT_ID
                ):
                    self.activated.emit()
                return False

            await self._add_match_rule(
                bus,
                "type='signal',sender='org.freedesktop.portal.Desktop',"
                "interface='org.freedesktop.portal.Request',member='Response'"
            )
            await self._add_match_rule(
                bus,
                "type='signal',sender='org.freedesktop.portal.Desktop',"
                "path='/org/freedesktop/portal/desktop',"
                "interface='org.freedesktop.portal.GlobalShortcuts',"
                "member='Activated'"
            )
            bus.add_message_handler(handle_message)

            request_token = secrets.token_hex(8)
            session_token = "clipboard_space_" + secrets.token_hex(8)
            session_response = await self._portal_request(
                bus,
                pending,
                received,
                "CreateSession",
                "a{sv}",
                [
                    {
                        "handle_token": Variant("s", request_token),
                        "session_handle_token": Variant("s", session_token),
                    }
                ],
            )
            if session_response[0] != 0:
                raise RuntimeError("KDE did not create a global shortcut session.")
            session_variant = session_response[1].get("session_handle")
            session_handle = (
                session_variant.value if isinstance(session_variant, Variant) else None
            )
            if not session_handle:
                raise RuntimeError("KDE returned a shortcut session without a handle.")

            bind_response = await self._portal_request(
                bus,
                pending,
                received,
                "BindShortcuts",
                "oa(sa{sv})sa{sv}",
                [
                    session_handle,
                    [
                        [
                            SHORTCUT_ID,
                            {
                                "description": Variant("s", "Hide Clipboard Space"),
                                "preferred_trigger": Variant("s", DEFAULT_TRIGGER),
                            },
                        ]
                    ],
                    "",
                    {},
                ],
            )
            if bind_response[0] != 0:
                raise RuntimeError("KDE did not register the global shortcut.")
            await self._stop_event.wait()
        except (DBusError, OSError, RuntimeError, asyncio.TimeoutError) as error:
            self.failed.emit(f"Global shortcut unavailable: {error}")
        finally:
            if bus is not None:
                bus.disconnect()
