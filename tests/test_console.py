"""Vivado's console output relayed to the terminal during a run."""

import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dutchman import cli
from dutchman.vivado.console import QUIET_SECONDS, ConsoleRelay
from helpers import vendor_root
from test_runner import SessionCase

RUN = "20261227-143045-382648"


class ConsoleRelayTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "hw.stdout")
        Path(self.path).touch()
        self.now = 100.0
        self.out = io.StringIO()
        self.relay = ConsoleRelay(
            self.path, RUN, "blinky", ["synth", "opt"], self.out, clock=lambda: self.now
        )
        self.addCleanup(self.relay.close)

    def write(self, data):
        with open(self.path, "ab") as stream:
            stream.write(data)

    def shown(self):
        text = self.out.getvalue()
        self.out.seek(0)
        self.out.truncate()
        return text

    def test_lines_appear_as_written_and_partial_lines_wait(self):
        self.write(b"INFO: one\nINFO: tw")
        self.relay.poll()
        self.assertEqual(self.shown(), "INFO: one\n")
        self.write(b"o\n")
        self.relay.poll()
        self.assertEqual(self.shown(), "INFO: two\n")
        self.write(b"last words")
        self.relay.close()
        self.assertEqual(self.shown(), "last words\n")

    def test_stage_markers_become_timed_progress_lines(self):
        self.write(f"DUTCHMAN: {RUN} synth starting\n".encode())
        self.relay.poll()
        self.assertEqual(self.shown(), "dutchman: blinky: synth started (stage 1 of 2)\n")
        self.now += 72
        self.write(f"DUTCHMAN: synth finished\nDUTCHMAN: {RUN} synth complete\n".encode())
        self.relay.poll()
        self.assertEqual(self.shown(), "dutchman: blinky: synth finished in 1m 12s\n")

    def test_markers_of_other_runs_pass_through(self):
        self.write(b"DUTCHMAN: other synth starting\n")
        self.relay.poll()
        self.assertEqual(self.shown(), "DUTCHMAN: other synth starting\n")

    def test_quiet_stretches_report_that_the_stage_is_still_running(self):
        self.write(f"DUTCHMAN: {RUN} synth starting\n".encode())
        self.relay.poll()
        self.shown()
        self.now += QUIET_SECONDS - 1
        self.relay.poll()
        self.assertEqual(self.shown(), "")
        self.now += 1
        self.relay.poll()
        self.relay.poll()
        self.assertEqual(self.shown(), "dutchman: blinky: synth still running (30s)\n")
        self.now += QUIET_SECONDS
        self.relay.poll()
        self.assertEqual(self.shown(), "dutchman: blinky: synth still running (1m 00s)\n")

    def test_quiet_before_the_first_stage_names_vivado(self):
        self.now += QUIET_SECONDS
        self.relay.poll()
        self.assertEqual(self.shown(), "dutchman: blinky: Vivado still running (30s)\n")

    def test_characters_the_terminal_cannot_show_do_not_stop_the_build(self):
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="ascii")
        relay = ConsoleRelay(self.path, RUN, "blinky", ["synth"], out)
        self.write("5 µs \n".encode() + b"\xff\n")
        relay.close()
        self.assertEqual(raw.getvalue(), b"5 ?s \n?\n")


class LiveOutputTests(SessionCase):
    def test_output_reaches_the_terminal_before_vivado_exits(self):
        """The fake waits for a file that only appears once its first line was shown."""
        gate = os.path.join(self._tmp, "gate")
        text = (
            Path(self.exe)
            .read_text()
            .replace(
                "#!/bin/sh\n",
                "#!/bin/sh\necho 'INFO: early line'\n"
                f"n=0; while [ ! -e '{gate}' ]; do n=$((n+1)); [ $n -gt 100 ] && exit 9;"
                " sleep 0.1; done\necho 'INFO: late line'\n",
            )
        )
        Path(self.exe).write_text(text)

        class Terminal(io.StringIO):
            def write(self, data):
                if "early line" in data:
                    Path(gate).touch()
                return super().write(data)

        out = Terminal()
        environ = dict(
            os.environ,
            XILINX_VIVADO=vendor_root(self.exe),
            FAKE_TOUCH=self.listing("touch", self.products("project")),
        )
        rc = cli.main(["project", "--root", self.root], out=out, environ=environ)
        self.assertEqual(rc, 0, out.getvalue())
        self.assertIn("INFO: late line\n", out.getvalue())
        console = Path(self.latest("project")["evidence_paths"]["console"]).read_text()
        self.assertIn("INFO: early line\nINFO: late line\n", console)

    def test_interrupt_stops_vivado_and_fails_the_stage(self):
        pid_file = os.path.join(self._tmp, "pid")
        Path(self.exe).write_text(f"#!/bin/sh\necho $$ > '{pid_file}'\nexec sleep 60\n")

        def interrupt(relay):
            if os.path.exists(pid_file) and Path(pid_file).read_text().strip():
                raise KeyboardInterrupt

        with mock.patch.object(ConsoleRelay, "poll", interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.main("project")
        with self.assertRaises(ProcessLookupError):
            os.kill(int(Path(pid_file).read_text()), 0)
        self.assertEqual(self.latest("project")["state"], "failed")


del SessionCase  # do not collect the shared base again

if __name__ == "__main__":
    unittest.main()
