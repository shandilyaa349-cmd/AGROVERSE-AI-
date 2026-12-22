"""Restrict outbound Python connections to the disposable QA database."""
import os
import sys


def guard(event, args):
    if event == "socket.connect":
        address = args[1]
        if not isinstance(address, tuple) or address[:2] != ("127.0.0.1", int(os.environ["PHASE4_PG_PORT"])):
            # Windows asyncio creates its own connected socket pair on an ephemeral port.
            frame = sys._getframe(1)
            while frame:
                if (frame.f_code.co_name == "_fallback_socketpair" and
                        frame.f_globals.get("__name__") == "socket" and
                        isinstance(address, tuple) and address[0] == "127.0.0.1"):
                    return
                frame = frame.f_back
            raise OSError("Phase 4 outbound connection blocked")
    if event == "socket.getaddrinfo" and args[0] not in ("127.0.0.1", "localhost", None):
        raise OSError("Phase 4 external DNS blocked")


sys.addaudithook(guard)
