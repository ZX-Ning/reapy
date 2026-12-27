"""
Activate ``reapy`` server.

Running this ReaScript from inside REAPER sets the ``reapy`` server
that receives and executes API calls requests from outside. It will
automatically be run when importing ``reapy`` from outside, if it is
enabled.
"""

import pathlib
import sys

# Resolve this checkout before any globally installed copy.
script = globals().get("__file__") or str(pathlib.Path(sys.path[0]) / "activate_reapy_server.py")
reapy_path = pathlib.Path(script).resolve().parents[2]
sys.path.insert(0, str(reapy_path))
try:
    import reapy
finally:
    sys.path.pop(0)
if pathlib.Path(reapy.__file__).resolve().parent != reapy_path / "reapy":
    raise RuntimeError("Another reapy package is already loaded. Restart REAPER.")

from reapy.tools.network import Server


def run_main_loop():
    # Get new connections
    SERVER.accept()
    # Process API call requests
    requests = SERVER.get_requests()
    results = SERVER.process_requests(requests)
    SERVER.send_results(results)
    # Run main_loop again
    reapy.defer(run_main_loop)


def get_new_reapy_server():
    server_port = reapy.config.REAPY_SERVER_PORT
    server = Server(server_port)
    reapy.set_ext_state("reapy", "server_port", server_port)
    return server


if __name__ == "__main__":
    SERVER = get_new_reapy_server()
    run_main_loop()
    reapy.at_exit(reapy.delete_ext_state, "reapy", "server_port")
