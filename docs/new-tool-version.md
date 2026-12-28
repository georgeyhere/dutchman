# Testing a new Vivado release

Source the release in your shell and confirm the selection with
`vivado -version`. Review changes to the commands in `vivado/ops.py`.
Install the board files described in {doc}`example`.

Use a separate root for each comparison. For example, run both demos with
the new environment.

```sh
make -C examples/zybo_demo generate PROJECT=all DUTCHMAN_BUILD_DIR=trial
make -C examples/zybo_demo build PROJECT=all DUTCHMAN_BUILD_DIR=trial
```

Inspect timing, DRCs, checkpoints, bitstreams and hardware handoffs. Test
a partial build, an external checkpoint with the wrong device and recovery
after an interrupted run. Verify that standalone IP and block designs leave
consumer files untouched. Record the release and observations in the
qualification evidence. Dutchman does not enforce a version list.
