"""Sessions, stage evidence and explicit-stage prerequisites, with a fake Vivado.

Every case runs in a throwaway consumer whose path has spaces and a dollar
sign, and needs no Xilinx tools.
"""

import io
import os
import shlex
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from dutchman import cli
from dutchman.vivado import run as runner
from dutchman.shared.config import load_project
from dutchman.vivado.result_checks import (CURRENT, FAILED_STATUS, MISSING, RUNNING_STATUS,
                                             STALE, stage_status)
from dutchman.vivado.paths import VivadoPaths, required_products
from dutchman.shared.results import FAILED, SUCCESS, store
from dutchman.shared.build_directory import ProjectLock
from dutchman.vivado.run import session_progress

from helpers import vendor_root
from helpers import (EXAMPLES, FAKE_MARKERS, MINIMAL, REPO, TempConsumer, driver_sources,
                     record_chain, record_success)

# A fake vivado. It records the driver it ran, copies the driver's markers to
# its -log (see helpers.FAKE_MARKERS), appends FAKE_LOG_TEXT, writes "x" to each
# path listed in the file FAKE_TOUCH, writes each path in FAKE_EMPTY empty and
# exits FAKE_RC, or 1 when the driver's file name is FAKE_FAIL_DRIVER.
FAKE = textwrap.dedent("""\
    #!/bin/sh
    log=""; script=""
    while [ $# -gt 0 ]; do
      case "$1" in -log) log="$2"; shift;; -source) script="$2"; shift;; esac; shift
    done
    [ -n "$FAKE_CALLS" ] && printf '%s\\n' "$script" >> "$FAKE_CALLS"
    """) + FAKE_MARKERS + textwrap.dedent("""\
    echo "fake vivado ran display=${DISPLAY:-unset}" >> "$log"
    [ -n "$FAKE_LOG_TEXT" ] && printf '%s\\n' "$FAKE_LOG_TEXT" >> "$log"
    if [ -n "$FAKE_TOUCH" ]; then
      while IFS= read -r f; do
        mkdir -p "$(dirname "$f")"
        case "$f" in
          *route_timing.rpt)
            if [ -n "$FAKE_TIMING_REPORT" ]; then cp "$FAKE_TIMING_REPORT" "$f"; else echo x > "$f"; fi ;;
          *) echo x > "$f" ;;
        esac
      done < "$FAKE_TOUCH"
    fi
    if [ -n "$FAKE_EMPTY" ]; then
      while IFS= read -r f; do mkdir -p "$(dirname "$f")"; : > "$f"; done < "$FAKE_EMPTY"
    fi
    case "$script" in *"/$FAKE_FAIL_DRIVER") exit 1 ;; esac
    exit ${FAKE_RC:-0}
    """)


class SessionCase(TempConsumer):
    folder_name = "my consumer $x"

    def setUp(self):
        super().setUp()
        self.p = load_project(self.project())
        self.layout = VivadoPaths(os.path.join(self.root, "build"), self.p)
        self.exe = os.path.join(self._tmp, "bin", "vivado")
        os.makedirs(os.path.dirname(self.exe))
        Path(self.exe).write_text(FAKE)
        os.chmod(self.exe, 0o755)
        self.calls = os.path.join(self._tmp, "calls")

    def products(self, *stages, but=()):
        return [p for st in stages for _, p in required_products(self.layout, st) if p not in but]

    def listing(self, name, paths):
        path = os.path.join(self._tmp, name)
        Path(path).write_text("".join(p + "\n" for p in paths))
        return path

    def main(self, *args, touch=(), empty=(), **fake):
        environ = dict(os.environ, XILINX_VIVADO=vendor_root(self.exe), FAKE_CALLS=self.calls,
                       DISPLAY=":0")
        environ.pop("FAKE_STOP_AT", None)
        if touch:
            environ["FAKE_TOUCH"] = self.listing("touch", touch)
        if empty:
            environ["FAKE_EMPTY"] = self.listing("empty", empty)
        environ.update({f"FAKE_{k.upper()}": str(v) for k, v in fake.items()})
        out, err = io.StringIO(), io.StringIO()
        old, sys.stderr = sys.stderr, err
        try:
            rc = cli.main([*args, "--root", self.root], out=out, environ=environ)
        finally:
            sys.stderr = old
        return rc, out.getvalue(), err.getvalue()

    def vivado_calls(self):
        try:
            return Path(self.calls).read_text().splitlines()
        except FileNotFoundError:
            return []

    def status(self, stage):
        return stage_status(self.layout, stage)

    def latest(self, stage):
        return store(self.layout, stage).read().latest

    def snapshot(self):
        return {str(p): (p.read_bytes() if p.is_file() else None)
                for p in Path(self.root, "build").rglob("*")}

    def assert_replay_line(self, text, stage):
        line = next(row for row in text.splitlines() if row.strip().startswith("replay:"))
        argv = shlex.split(line.split("replay:", 1)[1])
        self.assertEqual(argv[0], "cd")
        self.assertEqual(argv[2], "&&")
        self.assertEqual(argv[3], self.exe)
        self.assertEqual(argv[argv.index("-source") + 1], self.layout.script(stage))
        replay_log = argv[argv.index("-log") + 1]
        self.assertNotEqual(os.path.basename(replay_log), f"{stage}.log")
        return argv


class ExplicitStageTests(SessionCase):
    def test_route_with_current_place_and_phys_opt_disabled_runs_route_alone(self):
        self.assertFalse(self.p.step("phys_opt").enabled)
        ids = record_chain(self.layout, "bitstream")
        rc, out, _ = self.main("route", "--dry-run")
        self.assertEqual(rc, 0)
        self.assertIn(f"uses:    place run {ids['place']} (current)", out)
        self.assertEqual([row.split()[1] for row in out.splitlines() if row.strip().startswith("RUN ")],
                         ["route"])
        rc, out, err = self.main("route", touch=self.products("route"))
        self.assertEqual(rc, 0, out + err)
        calls = self.vivado_calls()
        self.assertEqual([os.path.basename(c) for c in calls], ["route.tcl"])
        self.assertEqual(driver_sources(calls[0]), [self.layout.script("route")])
        place = self.status("place")
        self.assertEqual((place.status, place.run_id), (CURRENT, ids["place"]))
        route = self.latest("route")
        self.assertEqual(route["state"], SUCCESS)
        self.assertEqual(route["upstream_run_ids"], {"place": ids["place"]})
        self.assertEqual(route["effective_inputs"]["session"], "explicit")
        self.assertEqual(self.status("route").status, CURRENT)
        # The old bitstream consumed the previous route run: no longer eligible.
        bit = self.status("bitstream")
        self.assertEqual(bit.status, STALE)
        self.assertIn("has since been rerun", bit.reason)

    def test_route_with_phys_opt_enabled_uses_the_phys_opt_result(self):
        self.p = load_project(self.project(config=MINIMAL + "[phys_opt]\n"
                                                            "enabled = true\n"))
        self.layout = VivadoPaths(os.path.join(self.root, "build"), self.p)
        ids = record_chain(self.layout, "phys_opt")
        rc, out, err = self.main("route", touch=self.products("route"))
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.latest("route")["upstream_run_ids"], {"phys_opt": ids["phys_opt"]})
        # A place rerun makes phys_opt, and so route, ineligible.
        record_success(self.layout, "place", content=b"new place\n")
        rc, out, err = self.main("route", "--dry-run")
        self.assertEqual(rc, 2)
        self.assertIn("route needs a current phys_opt result", out)
        self.assertIn("place run", out)

    def test_stale_place_blocks_route_without_mutation(self):
        def changed_place():
            Path(self.layout.checkpoint("place")).write_bytes(b"replaced by hand\n")

        def failed_place():
            results = store(self.layout, "place")
            run = results.start(effective_inputs={}, producer={"tool": "test"},
                                upstream_run_ids={"opt": self.latest("opt")["run_id"]}, git={})
            results.finish(run, state=FAILED, outputs={}, metrics={}, evidence_paths={})

        def interrupted_place():
            store(self.layout, "place").start(
                effective_inputs={}, producer={"tool": "test"},
                upstream_run_ids={"opt": self.latest("opt")["run_id"]}, git={})

        def opt_rerun():
            record_success(self.layout, "opt", content=b"new opt\n")

        def corrupt_place():
            Path(store(self.layout, "place").path).write_text("{not json")

        def unrecorded_place():
            os.remove(store(self.layout, "place").path)

        cases = {"changed checkpoint": (changed_place, STALE, "changed since the run"),
                 "failed rerun": (failed_place, FAILED_STATUS, "failed"),
                 "interrupted rerun": (interrupted_place, RUNNING_STATUS, "interrupted"),
                 "upstream rerun": (opt_rerun, STALE, "has since been rerun"),
                 "no evidence": (unrecorded_place, MISSING, "no recorded result"),
                 "corrupt evidence": (corrupt_place, STALE, "result record is corrupt")}
        for name, (spoil, status, reason) in cases.items():
            with self.subTest(name):
                record_chain(self.layout, "bitstream")
                spoil()
                self.assertEqual(self.status("place").status, status)
                before = self.snapshot()
                for dry in ((), ("--dry-run",)):
                    rc, out, err = self.main("route", *dry, touch=self.products("route"))
                    self.assertEqual(rc, 2, out + err)
                    self.assertIn("route needs a current place result", out + err)
                    self.assertIn(reason, out + err)
                    self.assertIn("make place PROJECT=demo", out + err)
                    self.assertEqual(self.snapshot(), before)
                    self.assertEqual(self.vivado_calls(), [])

    def test_crash_after_route_dcp_leaves_place_current_route_failed_bit_ineligible(self):
        ids = record_chain(self.layout, "bitstream")
        rc, out, err = self.main("route", touch=[self.layout.checkpoint("route")],
                                 stop_at="route", rc=1)
        self.assertEqual(rc, 1, out + err)
        self.assertEqual((self.status("place").status, self.status("place").run_id),
                         (CURRENT, ids["place"]))
        self.assertEqual(self.status("route").status, FAILED_STATUS)
        self.assertEqual(self.status("bitstream").status, STALE)
        # The failed route's checkpoint is there for diagnosis only.
        self.assertTrue(os.path.isfile(self.layout.checkpoint("route")))
        history = store(self.layout, "route").read()
        self.assertEqual([r["state"] for r in history.records], [SUCCESS, FAILED])
        self.assertEqual(history.last_success["run_id"], ids["route"])
        # The failure names the stage, its log, its script and a replay.
        self.assertIn("route FAILED (the session stopped during route (exit status 1))", out)
        log = next(row.split("log:", 1)[1].strip() for row in out.splitlines()
                   if row.strip().startswith("log:") and "FAILED" not in row)
        self.assertTrue(log.startswith(os.path.join(self.layout.root, "logs") + os.sep))
        self.assertTrue(os.path.isfile(log))
        self.assertIn(f"script: {self.layout.script('route')}", out)
        self.assert_replay_line(out, "route")
        # bit is blocked until route succeeds again; route itself may rerun.
        rc, out, err = self.main("bit", touch=self.products("bitstream"))
        self.assertEqual(rc, 2)
        self.assertIn("bitstream needs a current route result", err)
        self.assertIn("failed", err)
        rc, out, err = self.main("route", "--dry-run")
        self.assertEqual(rc, 0, err)

    def test_zero_exit_with_absent_or_empty_report_fails_the_producer(self):
        drc = self.layout.report("route", "drc")
        for name, kw, why in (("absent", dict(touch=self.products("route", but=(drc,))),
                               "was not written"),
                              ("empty", dict(touch=self.products("route", but=(drc,)),
                                             empty=[drc]), "is empty")):
            with self.subTest(name):
                record_chain(self.layout, "place")
                rc, out, err = self.main("route", **kw)
                self.assertEqual(rc, 1, out + err)
                self.assertIn(f"required product {drc} {why}", out)
                self.assertEqual(self.status("route").status, FAILED_STATUS)
                self.assertEqual(self.status("place").status, CURRENT)

    def test_hook_failure_fails_the_stage_even_with_every_product_written(self):
        record_chain(self.layout, "place")
        rc, out, err = self.main("route", touch=self.products("route"), stop_at="route", rc=1,
                                 log_text="ERROR: [Common 17-39] 'source' failed: route.post hook")
        self.assertEqual(rc, 1)
        self.assertEqual(self.latest("route")["state"], FAILED)
        self.assertEqual(self.latest("route")["outputs"], {})

    def test_nonzero_exit_after_the_stage_marker_still_fails(self):
        record_chain(self.layout, "place")
        rc, out, _ = self.main("route", touch=self.products("route"), rc=3)
        self.assertEqual(rc, 1)
        self.assertIn("exit status 3 after the stage's own Tcl finished", out)
        self.assertEqual(self.status("route").status, FAILED_STATUS)

    def test_interrupted_session_records_failure_and_kills_nothing_else(self):
        ids = record_chain(self.layout, "place")
        real_popen = subprocess.Popen

        def interrupt_vivado(argv, *args, **kwargs):
            if argv[0] == self.exe:
                raise KeyboardInterrupt
            return real_popen(argv, *args, **kwargs)

        with mock.patch.object(runner.subprocess, "Popen", side_effect=interrupt_vivado):
            with self.assertRaises(KeyboardInterrupt):
                self.main("route")
        self.assertEqual(self.latest("route")["state"], FAILED)
        self.assertEqual(self.status("place").run_id, ids["place"])
        self.assertEqual(self.status("place").status, CURRENT)

    def test_output_is_shown_while_vivado_runs_and_an_interrupt_stops_it(self):
        pid_file = Path(self._tmp, "pid")
        # sleep outlasts the test, so the line can only be seen while it runs.
        Path(self.exe).write_text(
            f"#!/bin/sh\necho $$ > '{pid_file}'\necho 'INFO: early line'\nexec sleep 60\n")

        class Terminal(io.StringIO):
            def write(self, text):
                if "early line" in text:
                    raise KeyboardInterrupt
                return super().write(text)

        environ = dict(os.environ, XILINX_VIVADO=vendor_root(self.exe))
        with self.assertRaises(KeyboardInterrupt):
            cli.main(["project", "--root", self.root], out=Terminal(), environ=environ)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid_file.read_text()), 0)
        self.assertEqual(self.latest("project")["state"], FAILED)

    def test_all_output_is_shown_and_saved(self):
        text = Path(self.exe).read_text()
        Path(self.exe).write_text(text.replace("#!/bin/sh\n", "#!/bin/sh\necho 'INFO: a line'\n"))
        rc, out, err = self.main("project", touch=self.products("project"))
        self.assertEqual(rc, 0, out + err)
        self.assertIn("INFO: a line\n", out)
        console = Path(self.latest("project")["evidence_paths"]["console"]).read_text()
        self.assertEqual(console, "INFO: a line\n")

    def test_vivado_launch_error_reports_remedy_and_fails_prepared_stages(self):
        Path(self.exe).write_text("invalid executable\n")

        rc, out, err = self.main("hw")

        self.assertEqual(rc, 2, out + err)
        self.assertIn(self.exe, err)
        self.assertIn("Exec format error", err)
        self.assertIn("settings64.sh", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(self.vivado_calls(), [])
        for stage in ("project", "synth", "opt", "place", "route", "bitstream"):
            with self.subTest(stage=stage):
                self.assertEqual(self.latest(stage)["state"], FAILED)
                self.assertEqual(self.latest(stage)["outputs"], {})

    def test_hard_kill_leaves_running_record_that_is_never_current(self):
        record_chain(self.layout, "route")
        # A writer killed outright never finishes its record.
        store(self.layout, "route").start(
            effective_inputs={}, producer={"tool": "test"},
            upstream_run_ids={"place": self.latest("place")["run_id"]}, git={})
        self.assertEqual(self.status("route").status, RUNNING_STATUS)
        rc, _, err = self.main("bit")
        self.assertEqual(rc, 2)
        self.assertIn("interrupted", err)
        # The next route run retires the abandoned record as failed.
        rc, out, err = self.main("route", touch=self.products("route"))
        self.assertEqual(rc, 0, out + err)
        self.assertEqual([r["state"] for r in store(self.layout, "route").read().records],
                         [SUCCESS, FAILED, SUCCESS])

    def test_stale_or_foreign_markers_never_certify_a_stage(self):
        record_chain(self.layout, "place")
        foreign = ("DUTCHMAN: 20200101-000000-aaaaaa route starting\n"
                   "DUTCHMAN: 20200101-000000-aaaaaa route complete\n"
                   "DUTCHMAN: route finished")
        rc, out, _ = self.main("route", touch=self.products("route"), no_markers=1,
                               log_text=foreign)
        self.assertEqual(rc, 1)
        self.assertIn("no completion marker for this run", out)
        self.assertEqual(self.status("route").status, FAILED_STATUS)

    def test_manual_replay_never_certifies_a_result(self):
        record_chain(self.layout, "place")
        rc, out, _ = self.main("route", touch=[self.layout.checkpoint("route")],
                               stop_at="route", rc=1)
        self.assertEqual(rc, 1)
        argv = self.assert_replay_line(out, "route")
        line = next(row for row in out.splitlines() if row.strip().startswith("replay:"))
        env = dict(os.environ, FAKE_TOUCH=self.listing("touch", self.products("route")))
        proc = subprocess.run(line.split("replay:", 1)[1], shell=True, env=env,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(os.path.isfile(argv[argv.index("-log") + 1]))
        self.assertEqual(self.status("route").status, FAILED_STATUS)
        rc, _, err = self.main("bit")
        self.assertEqual(rc, 2)
        # After a good route, a replay that rewrites its checkpoint makes it stale.
        rc, out, err = self.main("route", touch=self.products("route"))
        self.assertEqual(rc, 0, out + err)
        Path(self.layout.checkpoint("route")).write_bytes(b"replayed\n")
        self.assertEqual(self.status("route").status, STALE)
        rc, _, err = self.main("bit")
        self.assertEqual(rc, 2)
        self.assertIn("changed since the run", err)

    def test_each_session_has_its_own_log_and_driver(self):
        record_chain(self.layout, "place")
        logs = []
        for _ in range(2):
            rc, out, err = self.main("route", touch=self.products("route"))
            self.assertEqual(rc, 0, out + err)
            logs.append(next(row.split("log:", 1)[1].strip() for row in out.splitlines()
                             if row.strip().startswith("log:")))
        self.assertNotEqual(logs[0], logs[1])
        self.assertNotEqual(os.path.dirname(logs[0]), os.path.dirname(logs[1]))
        first = Path(logs[0]).read_text()
        self.assertIn(os.path.basename(os.path.dirname(logs[0])), first)
        self.assertNotIn(os.path.basename(os.path.dirname(logs[1])), first)
        calls = self.vivado_calls()
        self.assertEqual(len(set(calls)), 2)

    def test_success_record_keeps_logs_reports_and_identities(self):
        ids = record_chain(self.layout, "place")
        rc, out, err = self.main("route", touch=self.products("route"))
        self.assertEqual(rc, 0, out + err)
        record = self.latest("route")
        self.assertEqual(set(record["outputs"]),
                         {k for k, _ in required_products(self.layout, "route")})
        self.assertEqual(record["producer"]["executable"], self.exe)
        self.assertNotIn("adapter", record["producer"])
        self.assertEqual(record["upstream_run_ids"], {"place": ids["place"]})
        for name in ("log", "driver", "script", "report_timing", "report_drc"):
            path = record["evidence_paths"][name]
            self.assertTrue(path.startswith(str(store(self.layout, "route").path.parent)), name)
            self.assertTrue(os.path.isfile(path), name)
        self.assertIn(record["run_id"], record["evidence_paths"]["log"])


class SingleSessionTests(SessionCase):
    def test_preparation_failure_finalizes_only_records_already_started(self):
        prior = record_chain(self.layout, "bitstream")
        blocked = self.layout.checkpoint("synth")
        remove_owned = runner.remove_owned

        def fail_on_synth(ws, path):
            if path == blocked:
                raise runner.DutchmanError("injected preparation failure")
            remove_owned(ws, path)

        with mock.patch.object(runner, "remove_owned", side_effect=fail_on_synth):
            rc, out, err = self.main("hw")

        self.assertEqual(rc, 2, out + err)
        self.assertIn("injected preparation failure", out + err)
        self.assertEqual(self.vivado_calls(), [])
        for stage in ("project", "synth"):
            record = self.latest(stage)
            self.assertNotEqual(record["run_id"], prior[stage])
            self.assertEqual(record["state"], FAILED)
            self.assertEqual(record["outputs"], {})
            evidence = record["evidence_paths"]
            self.assertIn("driver", evidence)
            self.assertIn("script", evidence)
            self.assertNotIn("log", evidence)
            self.assertNotIn("console", evidence)
        for kind in ("report_utilization", "report_timing"):
            evidence_path = self.latest("synth")["evidence_paths"][kind]
            self.assertEqual(Path(evidence_path).read_bytes(), b"product\n")
        for path in self.products("project"):
            self.assertFalse(os.path.exists(path), path)
        self.assertEqual(Path(blocked).read_bytes(), b"product\n")
        for stage in ("opt", "place", "route", "bitstream"):
            self.assertEqual(self.latest(stage)["run_id"], prior[stage])
            self.assertEqual(self.latest(stage)["state"], SUCCESS)
            for path in self.products(stage):
                self.assertEqual(Path(path).read_bytes(), b"product\n")

    def test_chain_verifies_each_stage_independently(self):
        timing = self.layout.report("place", "timing")
        stages = ("project", "synth", "opt", "place", "route", "bitstream")
        rc, out, err = self.main("hw", touch=self.products(*stages, but=(timing,)))
        self.assertEqual(rc, 1, out + err)
        self.assertEqual([os.path.basename(c) for c in self.vivado_calls()], ["hw.tcl"])
        for st in ("project", "synth", "opt"):
            self.assertEqual(self.status(st).status, CURRENT, st)
        for st in ("place", "route", "bitstream"):
            self.assertEqual(self.latest(st)["state"], FAILED, st)
        self.assertIn(f"hw FAILED at place (required product {timing} was not written)", out)
        self.assertIn("verified before the failure: project, synth, opt", out)
        self.assertIn("stage:  place", out)
        self.assert_replay_line(out, "place")
        # Only verified predecessors survive: route and bitstream had their markers
        # and products, but their predecessor failed, so neither is current.
        for st in ("route", "bitstream"):
            self.assertTrue(os.path.isfile(self.layout.checkpoint("route")))
            self.assertEqual(self.status(st).status, FAILED_STATUS, st)

    def test_session_stopping_during_route_keeps_earlier_stages(self):
        prior = record_chain(self.layout, "bitstream")
        stages = ("project", "synth", "opt", "place")
        rc, out, _ = self.main("hw", touch=self.products(*stages) + [self.layout.checkpoint("route")],
                               stop_at="route", rc=1)
        self.assertEqual(rc, 1)
        ids = {st: self.status(st) for st in stages}
        self.assertTrue(all(s.current for s in ids.values()), ids)
        self.assertEqual(self.status("route").status, FAILED_STATUS)
        self.assertEqual(self.status("bitstream").status, FAILED_STATUS)
        bit = self.latest("bitstream")
        self.assertNotEqual(bit["run_id"], prior["bitstream"])
        self.assertEqual(bit["outputs"], {})
        self.assertIn("log", bit["evidence_paths"])
        for path in self.products("bitstream"):
            self.assertFalse(os.path.exists(path), path)
        rc, _, err = self.main("bit")
        self.assertEqual(rc, 2)
        # route resumes from the verified place without repeating earlier stages.
        open(self.calls, "w").close()
        rc, out, err = self.main("route", touch=self.products("route"))
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(driver_sources(self.vivado_calls()[0]), [self.layout.script("route")])
        self.assertEqual(self.latest("route")["upstream_run_ids"],
                         {"place": ids["place"].run_id})

    def test_successful_chain_links_every_stage_to_its_predecessor(self):
        stages = ("project", "synth", "opt", "place", "route", "bitstream")
        rc, out, err = self.main("hw", touch=self.products(*stages))
        self.assertEqual(rc, 0, out + err)
        previous = None
        for st in stages:
            record = self.latest(st)
            self.assertEqual(record["state"], SUCCESS, st)
            self.assertEqual(record["effective_inputs"]["session"], "single")
            self.assertEqual(record["upstream_run_ids"], {previous: self.latest(previous)["run_id"]}
                             if previous else {})
            self.assertEqual(self.status(st).status, CURRENT, st)
            previous = st
        logs = {self.latest(st)["effective_inputs"]["driver"] for st in stages}
        self.assertEqual(len(logs), 1)

    def test_exit_failure_after_every_marker_fails_only_the_last_stage(self):
        stages = ("project", "synth", "opt", "place", "route", "bitstream")
        rc, out, _ = self.main("hw", touch=self.products(*stages), rc=1)
        self.assertEqual(rc, 1)
        for st in stages[:-1]:
            self.assertEqual(self.status(st).status, CURRENT, st)
        self.assertEqual(self.status("bitstream").status, FAILED_STATUS)

    def test_per_stage_sessions_share_a_run_folder_with_one_log_each(self):
        self.p = load_project(self.project(config=MINIMAL + '[build]\nhw_session = "per_stage"\n'))
        self.layout = VivadoPaths(os.path.join(self.root, "build"), self.p)
        stages = ("project", "synth", "opt", "place", "route", "bitstream")
        rc, out, err = self.main("hw", touch=self.products(*stages))
        self.assertEqual(rc, 0, out + err)
        calls = self.vivado_calls()
        self.assertEqual([os.path.basename(c) for c in calls], [f"{s}.tcl" for s in stages])
        self.assertEqual(len({os.path.dirname(c) for c in calls}), 1)
        logs = sorted(os.listdir(os.path.dirname(self.latest("route")["evidence_paths"]["log"])))
        run_logs = os.path.join(self.layout.root, "logs",
                                os.path.basename(os.path.dirname(calls[0])))
        self.assertEqual(sorted(f for f in os.listdir(run_logs) if f.endswith(".log")),
                         sorted(f"{s}.log" for s in stages))
        self.assertTrue(logs)
        for st in stages:
            self.assertEqual(self.latest(st)["effective_inputs"]["session"], "per_stage")
            self.assertEqual(self.status(st).status, CURRENT, st)


def _timing_report(wns, whs, tns="0.000", failing="0"):
    return (
        "------------------------------------------------------------------------------------------------\n"
        "| Design Timing Summary\n"
        "| ---------------------\n"
        "------------------------------------------------------------------------------------------------\n"
        "\n"
        "    WNS(ns)      TNS(ns)  TNS Failing Endpoints  TNS Total Endpoints      WHS(ns)      THS(ns)\n"
        "    -------      -------  ---------------------  -------------------      -------      -------\n"
        f"     {wns:>6}       {tns:>6}                     {failing:>2}                   27       {whs:>6}        0.000\n"
    )


class TimingReportingTests(SessionCase):
    def write_timing(self, text):
        path = os.path.join(self._tmp, "timing.rpt")
        Path(path).write_text(text, encoding="utf-8")
        return path

    def test_negative_slack_records_metrics_retains_reports_and_reaches_bitstream_in_both_modes(self):
        rpt = self.write_timing(_timing_report("-0.327", "0.248", tns="-4.120", failing="3"))
        stages = ("project", "synth", "opt", "place", "route", "bitstream")
        for mode in ("single", "per_stage"):
            with self.subTest(mode=mode):
                root_dir = os.path.join(self._tmp, f"mode-{mode}")
                os.makedirs(root_dir, exist_ok=True)
                cfg = MINIMAL + f'[build]\nhw_session = "{mode}"\n'
                self.p = load_project(self.project(config=cfg))
                self.layout = VivadoPaths(os.path.join(self.root, f"build-{mode}"), self.p)
                open(self.calls, "w").close()
                rc, out, err = self.main("hw", "--build-dir", os.path.join(self.root, f"build-{mode}"),
                                         touch=self.products(*stages), timing_report=rpt)
                self.assertEqual(rc, 0, out + err)
                route = self.latest("route")
                self.assertEqual(route["metrics"], {"wns": -0.327, "whs": 0.248})
                for key in ("report_timing", "report_route_status", "report_drc"):
                    self.assertTrue(os.path.isfile(route["evidence_paths"][key]), (mode, key))
                self.assertEqual(self.status("bitstream").status, CURRENT)
                self.assertIn("timing: WNS -0.327 ns, WHS 0.248 ns", out)
                for kind in ("timing", "route_status", "drc"):
                    self.assertIn(self.layout.report("route", kind), out)
                calls = [os.path.basename(c) for c in self.vivado_calls()]
                if mode == "single":
                    self.assertEqual(calls, ["hw.tcl"])
                    self.assertIn(self.layout.script("bitstream"), driver_sources(self.vivado_calls()[0]))
                else:
                    self.assertEqual(calls, [f"{s}.tcl" for s in stages])

    def test_fatal_bitstream_drc_fails_bitstream_and_keeps_route_metrics_in_both_modes(self):
        rpt = self.write_timing(_timing_report("-0.327", "0.248", tns="-4.120", failing="3"))
        early = ("project", "synth", "opt", "place", "route")
        for mode in ("single", "per_stage"):
            with self.subTest(mode=mode):
                cfg = MINIMAL + f'[build]\nhw_session = "{mode}"\n'
                self.p = load_project(self.project(config=cfg))
                build_dir = os.path.join(self.root, f"drc-{mode}")
                self.layout = VivadoPaths(build_dir, self.p)
                open(self.calls, "w").close()
                kw = dict(rc=1, stop_at="bitstream") if mode == "single" else dict(fail_driver="bitstream.tcl")
                rc, out, err = self.main("hw", "--build-dir", build_dir,
                                         touch=self.products(*early), timing_report=rpt,
                                         log_text="ERROR: [DRC NSTD-1] Unspecified I/O Standard", **kw)
                self.assertEqual(rc, 1, out + err)
                self.assertEqual(self.status("route").status, CURRENT)
                self.assertEqual(self.latest("route")["metrics"], {"wns": -0.327, "whs": 0.248})
                self.assertEqual(self.status("bitstream").status, FAILED_STATUS)
                self.assertIn("bitstream", out)
                self.assertIn("timing: WNS -0.327 ns, WHS 0.248 ns", out)

    def test_unavailable_timing_metrics_are_reported_explicitly(self):
        rpt = self.write_timing("no summary table\n")
        record_chain(self.layout, "place")
        rc, out, err = self.main("route", touch=self.products("route"), timing_report=rpt)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.latest("route")["metrics"], {})
        self.assertIn("timing: WNS unavailable, WHS unavailable", out)


class TargetRecordTests(SessionCase):
    """A stage that would run must have records that can accept a new run."""

    SPOIL = {"corrupt": ("{not json", "evidence", "is corrupt"),
             "unknown_schema": ('{"schema": 99}\n', "evidence", "is unknown schema")}

    def spoil(self, stage, kind):
        Path(store(self.layout, stage).path).write_text(self.SPOIL[kind][0])

    def test_corrupt_or_unknown_target_records_block_preview_and_execution(self):
        stages = ("project", "synth", "opt", "place", "route", "bitstream")
        for form in (("route",), ("hw",)):
            for kind in self.SPOIL:
                with self.subTest(form=form, kind=kind):
                    record_chain(self.layout, "bitstream")
                    self.spoil("route", kind)
                    before = self.snapshot()
                    for dry in (("--dry-run",), ()):
                        rc, out, err = self.main(*form, *dry, touch=self.products(*stages))
                        self.assertEqual(rc, 2, out + err)
                        self.assertIn(f"route result record {store(self.layout, 'route').path} "
                                      f"{self.SPOIL[kind][2]}", out + err)
                        self.assertIn("fresh build root", out + err)
                        self.assertEqual(self.snapshot(), before)
                        self.assertEqual(self.vivado_calls(), [])
                    os.remove(store(self.layout, "route").path)

    def test_runner_refuses_spoiled_records_before_any_write(self):
        from dutchman.vivado.generate import generate_all
        from dutchman.shared.build_directory import workspace_writer
        for kind in self.SPOIL:
            with self.subTest(kind):
                record_chain(self.layout, "bitstream")
                self.spoil("route", kind)
                before = self.snapshot()
                with workspace_writer(os.path.dirname(self.layout.root), self.p) as ws:
                    with self.assertRaisesRegex(runner.DutchmanError, "Nothing was run"):
                        runner.run_vivado_session(
                            self.layout,
                            ws,
                            "20261226-000000-abcdef",
                            generate_all(self.layout),
                            chain=True,
                            vivado=self.exe,
                            mode="single",
                            out=io.StringIO(),
                        )
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(self.vivado_calls(), [])
                os.remove(store(self.layout, "route").path)

    def test_empty_products_are_never_current_even_when_mutable(self):
        record_success(self.layout, "project", content=b"")
        status = self.status("project")
        self.assertEqual(status.status, STALE)
        self.assertIn("is empty", status.reason)
        rc, out, _ = self.main("synth", "--dry-run")
        self.assertEqual(rc, 2)
        self.assertIn("synth needs a current project result", out)

    def test_missing_input_still_explains_the_predecessor_record(self):
        record_chain(self.layout, "place")
        results = store(self.layout, "place")
        run = results.start(effective_inputs={}, producer={"tool": "test"},
                            upstream_run_ids={"opt": self.latest("opt")["run_id"]}, git={})
        results.finish(run, state=FAILED, outputs={}, metrics={}, evidence_paths={})
        os.remove(self.layout.checkpoint("place"))
        before = self.snapshot()
        rc, out, err = self.main("route")
        self.assertEqual(rc, 2)
        self.assertIn("which does not exist", err)
        self.assertIn(f"Its record says the last place run {run.run_id} failed", err)
        self.assertIn("make place PROJECT=demo", err)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.vivado_calls(), [])


class PerStageCrashTests(SessionCase):
    def test_crash_after_route_dcp_in_per_stage_hw(self):
        self.p = load_project(self.project(config=MINIMAL + '[build]\nhw_session = "per_stage"\n'))
        self.layout = VivadoPaths(os.path.join(self.root, "build"), self.p)
        prior = record_chain(self.layout, "bitstream")
        early = ("project", "synth", "opt", "place")
        rc, out, _ = self.main("hw", touch=self.products(*early) + [self.layout.checkpoint("route")],
                               fail_driver="route.tcl")
        self.assertEqual(rc, 1)
        self.assertEqual([os.path.basename(c) for c in self.vivado_calls()],
                         [f"{s}.tcl" for s in early + ("route",)])
        place = self.status("place")
        self.assertEqual(place.status, CURRENT)
        self.assertEqual(self.latest("route")["upstream_run_ids"], {"place": place.run_id})
        records = store(self.layout, "route").read().records
        self.assertEqual([r["state"] for r in records], [SUCCESS, FAILED])
        self.assertIn("route FAILED", out)
        self.assertEqual(self.status("bitstream").status, STALE)
        self.assertEqual(self.latest("bitstream")["run_id"], prior["bitstream"])
        self.assertEqual(self.latest("bitstream")["state"], SUCCESS)
        for path in self.products("bitstream"):
            self.assertEqual(Path(path).read_bytes(), b"product\n")
        rc, _, err = self.main("bit")
        self.assertEqual(rc, 2)
        self.assertIn("route", err)
        # route reruns alone from the same verified place.
        open(self.calls, "w").close()
        rc, out, err = self.main("route", touch=self.products("route"))
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(self.status("place").run_id, place.run_id)
        self.assertEqual([r["state"] for r in store(self.layout, "route").read().records],
                         [SUCCESS, FAILED, SUCCESS])
        self.assertEqual(self.latest("route")["upstream_run_ids"], {"place": place.run_id})


class ProgressTests(unittest.TestCase):
    def log(self, text):
        import tempfile
        f = tempfile.NamedTemporaryFile("w", delete=False, suffix=".log")
        f.write(text)
        f.close()
        self.addCleanup(os.remove, f.name)
        return f.name

    def test_markers_must_belong_to_the_run_and_follow_the_order(self):
        run = "20261226-000000-abcdef"
        log = self.log(f"DUTCHMAN: other opt starting\n"
                       f"DUTCHMAN: {run} opt starting\nDUTCHMAN: opt finished\n"
                       f"DUTCHMAN: {run} opt complete\n"
                       f"DUTCHMAN: {run} route starting\n"     # place skipped: stop here
                       f"DUTCHMAN: {run} place starting\n")
        self.assertEqual(session_progress(log, run, ["opt", "place", "route"]),
                         (["opt"], ["opt"]))
        self.assertEqual(session_progress("/nonexistent/log", run, ["opt"]), ([], []))


class LockTests(SessionCase):
    def test_second_lock_fails_clearly(self):
        with ProjectLock(self.layout.lock, self.p.name):
            code = ("import sys; sys.path.insert(0, %r)\n"
                    "from dutchman.shared.build_directory import ProjectLock\n"
                    "from dutchman.shared.errors import DutchmanError\n"
                    "try:\n    ProjectLock(%r, 'demo').__enter__()\nexcept DutchmanError as e:\n"
                    "    print(e); sys.exit(3)\n") % (REPO, self.layout.lock)
            proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 3)
        self.assertIn("Another build of 'demo' is running", proc.stdout)

    def test_tool_runs_without_display(self):
        record_chain(self.layout, "place")
        rc, out, err = self.main("route", touch=self.products("route"))
        self.assertEqual(rc, 0, out + err)
        self.assertIn("display=unset", Path(self.latest("route")["evidence_paths"]["log"]).read_text())


class CliTests(TempConsumer):
    def setUp(self):
        super().setUp()
        self.project("prj/a", MINIMAL.replace('"demo"', '"alpha"'))
        self.project("prj/b", MINIMAL.replace('"demo"', '"beta"'))

    def main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        old = sys.stderr
        sys.stderr = err
        try:
            rc = cli.main(list(args) + ["--root", self.root], out=out, environ={"XILINX_VIVADO": getattr(self, "vendor", "")})
        finally:
            sys.stderr = old
        return rc, out.getvalue(), err.getvalue()

    def test_list(self):
        rc, out, _ = self.main("list")
        self.assertEqual(rc, 0)
        self.assertIn("alpha", out)

    def test_generate_all(self):
        rc, out, _ = self.main("generate", "--project", "all")
        self.assertEqual(rc, 0)
        self.assertTrue(os.path.isfile(os.path.join(self.root, "build/alpha/scripts/project.tcl")))
        self.assertTrue(os.path.isfile(os.path.join(self.root, "build/beta/scripts/route.tcl")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "build/alpha/scripts/hw.tcl")))

    def test_later_phase_commands_say_so(self):
        rc, _, err = self.main("status")
        self.assertEqual(rc, 2)
        self.assertIn("Phase 3", err)

    def test_stage_without_tools_explains_setup(self):
        rc, _, err = self.main("place", "--project", "alpha")
        self.assertEqual(rc, 2)
        self.assertIn("Cannot find vivado 2026.2", err)

    def install_fake(self, version="2026.2"):
        exe = os.path.join(self.root, "x", version, "Vivado", "bin", "vivado")
        os.makedirs(os.path.dirname(exe), exist_ok=True)
        with open(exe, "w") as f:
            f.write(FAKE)
        os.chmod(exe, 0o755)
        self.vendor = vendor_root(exe, version)

    def calls_for_hw(self, project):
        self.install_fake()
        calls = os.path.join(self.root, "calls.txt")
        old = dict(os.environ)
        os.environ["FAKE_CALLS"] = calls
        os.environ["XILINX_VIVADO"] = self.vendor
        try:
            out, err = io.StringIO(), io.StringIO()
            sys.stderr, saved = err, sys.stderr
            try:
                rc = cli.main(["hw", "--project", project, "--root", self.root], out=out)
            finally:
                sys.stderr = saved
        finally:
            os.environ.clear()
            os.environ.update(old)
        with open(calls) as f:
            return rc, [os.path.basename(line.strip()) for line in f], out.getvalue()

    def test_hw_runs_one_session_by_default(self):
        rc, calls, out = self.calls_for_hw("alpha")
        self.assertEqual(rc, 1)  # the fake writes no outputs
        self.assertEqual(calls, ["hw.tcl"])
        self.assertIn("alpha: hw FAILED at project (required product", out)

    def test_hw_per_stage_runs_a_process_per_stage(self):
        self.project("prj/c", MINIMAL.replace('"demo"', '"gamma"') + '[build]\nhw_session = "per_stage"\n')
        rc, calls, _ = self.calls_for_hw("gamma")
        self.assertEqual(rc, 1)
        self.assertEqual(calls, ["project.tcl"])  # stops at the first stage's missing outputs

    def test_stage_needs_previous_checkpoint(self):
        self.install_fake()
        rc, _, err = self.main("place", "--project", "alpha")
        self.assertEqual(rc, 2)
        self.assertIn("place needs", err)
        self.assertIn("make opt", err)

    def test_unqualified_version(self):
        self.project("prj/c", MINIMAL.replace('"demo"', '"gamma"').replace("2026.2", "2025.1"))
        self.install_fake()
        rc, _, err = self.main("project", "--project", "gamma")
        self.assertEqual(rc, 2, err)
        self.assertIn("requires 2025.1", err)
        self.assertIn("2026.2", err)
        build = Path(self.root) / "build"
        self.assertFalse(build.exists())

        self.install_fake("2025.1")
        product = build / "gamma" / "project" / "gamma.xpr"
        touch_list = self.write("touch.txt", str(product) + "\n")
        env = {**os.environ, "XILINX_VIVADO": self.vendor, "FAKE_TOUCH": touch_list}
        out = io.StringIO()
        err = io.StringIO()
        with mock.patch("sys.stderr", err):
            rc = cli.main(
                ["project", "--project", "gamma", "--root", self.root],
                out=out,
                environ=env,
            )
        messages = out.getvalue() + err.getvalue()
        self.assertEqual(rc, 0, messages)
        self.assertIn("2025.1", messages)
        self.assertIn("not qualified", messages)
        self.assertTrue(product.is_file())

    def test_single_stage_run_preserves_expanded_project_tcl(self):
        # Single-stage operations load scoped configs with unvalidated project
        # sources; they must not overwrite scripts/project.tcl with unexpanded globs.
        cfg = MINIMAL.replace('"demo"', '"globber"').replace('"rtl/top.v"', '"rtl/*.v"')
        self.project("prj/globber", cfg, files=("rtl/top.v", "c/a.xdc"))
        rc, _, err = self.main("generate", "--project", "globber")
        self.assertEqual(rc, 0, err)
        project_tcl = os.path.join(self.root, "build", "globber", "scripts", "project.tcl")
        with open(project_tcl, encoding="utf-8") as f:
            before = f.read()
        self.assertIn("rtl/top.v", before)
        self.assertNotIn("rtl/*.v", before)
        # Seed a verified project result so `synth` passes preflight and runs.
        self.install_fake()
        touch_list = self.write("touch.txt", os.path.join(
            self.root, "build", "globber", "project", "globber.xpr") + "\n")
        env = {**os.environ, "XILINX_VIVADO": self.vendor, "FAKE_TOUCH": touch_list}
        rc = cli.main(["project", "--project", "globber", "--root", self.root],
                      out=io.StringIO(), environ=env)
        self.assertEqual(rc, 0)
        rc, _, _ = self.main("synth", "--project", "globber")
        self.assertEqual(rc, 1)  # fake writes no synth outputs
        with open(project_tcl, encoding="utf-8") as f:
            after = f.read()
        self.assertEqual(after, before)

    def test_clean_removes_build_folder_contents(self):
        self.main("generate", "--project", "alpha")
        rc, _, _ = self.main("clean", "--project", "alpha")
        self.assertEqual(rc, 0)
        # The ownership marker and the lock stay, so the folder remains owned.
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, "build/alpha"))),
                         [".dutchman-workspace", ".lock"])


class MakeTests(unittest.TestCase):
    """The Make fragment works from any folder."""

    def test_make_list_from_another_folder(self):
        for args in (["-C", EXAMPLES], ["-f", os.path.join(EXAMPLES, "Makefile")]):
            proc = subprocess.run(["make", "--no-print-directory", *args, "list"], cwd="/",
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("blinky", proc.stdout)

    def test_make_reports_errors_with_nonzero_exit(self):
        proc = subprocess.run(
            ["make", "-C", EXAMPLES, "generate", "PROJECT=no_such_project"],
            capture_output=True, text=True,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("No project named 'no_such_project'", proc.stderr)

    def test_make_does_not_override_unimplemented_consumer_targets(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "Makefile").write_text(
                f"include {REPO}/dutchman.mk\n"
                "sim:\n\t@echo consumer-sim-ran\n"
                "test:\n\t@echo consumer-test-ran\n"
                "sw:\n\t@echo consumer-sw-ran\n"
                "all:\n\t@echo consumer-all-ran\n"
                "status:\n\t@echo consumer-status-ran\n",
                encoding="utf-8",
            )
            for target in ("sim", "test", "sw", "all", "status"):
                with self.subTest(target=target):
                    proc = subprocess.run(
                        ["make", "--no-print-directory", "-C", tmp, target],
                        capture_output=True, text=True,
                    )
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    self.assertEqual(proc.stdout.strip(), f"consumer-{target}-ran")
                    self.assertNotIn("overriding recipe", proc.stderr)


if __name__ == "__main__":
    unittest.main()
