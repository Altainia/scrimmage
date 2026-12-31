"""Runs `python -m robotpy ...` with the robot's NetworkTables server on $SCRIMMAGE_NT_HOST (port 5810), the loopback
address scrimmage gave this simulation, so robot programs running at once each have a port 5810 of their own.

Scrimmage launches every `<python> -m robotpy ...` robot command as `<python> <this file> -m robotpy ...`
(scrimmage.robotpy_nt.wrap): nothing for the team to change, and nothing for it to install, as this file needs only the
standard library and the robot's own ntcore. It starts the server before the robot program does (its own start then
does nothing: the server is already running), then runs robotpy as `-m` would. Should the start fail, the robot
serves on every address as usual. The lockstep extension does the same when it loads (scrimmage_lockstep.
serve_networktables): the second start does nothing either.

It lives in a folder of its own: run as a script, its folder comes first on sys.path until it puts the robot's folder
there, and nothing in it may hide a robot module.
"""

import os
import runpy
import sys

NT_HOST_ENV = "SCRIMMAGE_NT_HOST"   # scrimmage.nt_reader.NT_HOST_ENV
NT_PORT_ENV = "SCRIMMAGE_NT_PORT"   # scrimmage.robotpy_nt.NT_PORT_ENV: the config's [telemetry] nt_port, if not 5810


def main() -> None:
    sys.path[0] = os.getcwd()     # as `python -m robotpy` has it: the robot's folder, not this one
    args = sys.argv[1:]
    if args[:2] == ["-m", "robotpy"]:
        args = args[2:]
    host = os.environ.get(NT_HOST_ENV)
    if host:
        try:
            import ntcore

            port = int(os.environ.get(NT_PORT_ENV) or 5810)
            ntcore.NetworkTableInstance.get_default().start_server("networktables.json", host, "", port)
            print(f"scrimmage: NetworkTables serves on {host} ({NT_HOST_ENV})", flush=True)
        except Exception as e:  # never stops the robot program
            print(f"scrimmage: couldn't start NetworkTables on {host} ({NT_HOST_ENV}): {type(e).__name__}: {e}; the "
                  "robot program serves on every address", file=sys.stderr, flush=True)
    sys.argv = [sys.argv[0], *args]
    runpy.run_module("robotpy", run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
