"""Runs `superset-extensions dev`, passing its file watcher only real changes outside node_modules.

On Linux, watchdog also reports files being opened and closed. The CLI rebuilds on any event, and a
build opens hundreds of files under frontend/node_modules, so in a container every build set off
the next one. (On a Mac, FSEvents reports only changes, so the CLI behaves there as it is.)
"""

from watchdog.events import FileSystemEventHandler

from superset_extensions_cli.cli import app

_CHANGES = {"created", "modified", "moved", "deleted"}
_dispatch = FileSystemEventHandler.dispatch


def _dispatch_changes(self, event):
    if event.event_type in _CHANGES and "/node_modules/" not in event.src_path:
        _dispatch(self, event)


FileSystemEventHandler.dispatch = _dispatch_changes
app(["dev"])
