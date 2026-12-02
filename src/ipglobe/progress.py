"""One progress event interface for terminal and future graphical clients."""

import time

from rich.console import Console
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)


class Reporter:
    def __init__(self, quiet=False):
        self.console = Console(stderr=True, highlight=False)
        self.quiet = quiet
        self.progress = Progress(
            SpinnerColumn(),
            TextColumn("{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            DownloadColumn(),
            TransferSpeedColumn(),
            TextColumn("elapsed"),
            TimeElapsedColumn(),
            TextColumn("remaining"),
            TimeRemainingColumn(),
            console=self.console,
            disable=quiet or not self.console.is_terminal,
            refresh_per_second=5,
            redirect_stdout=False,
            redirect_stderr=False,
        )
        self.last_log = {}

    def __enter__(self):
        self.progress.start()
        return self

    def __exit__(self, *exc):
        self.progress.stop()

    def message(self, message):
        if not self.quiet:
            self.console.print(message, markup=False)

    def task(self, description, total=None, completed=0):
        self.message(description)
        return self.progress.add_task(description, total=total, completed=completed)

    def advance(self, task, amount):
        self.progress.advance(task, amount)

    def update(self, task, **kwargs):
        self.progress.update(task, **kwargs)

    def finish(self, task):
        self.progress.update(task, visible=False)

    def importing(self, source, count):
        now = time.monotonic()
        if now - self.last_log.get(source, 0) > 5:
            self.message(f"Importing {source}: {count:,} records processed")
            self.last_log[source] = now
