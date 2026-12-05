# Dutchman plan status

The requirements and the phased implementation plan are shared Claude docs:

- [Dutchman requirements (restart draft)](https://claude.ai/artifact/6RYQVL5v4jfJkCwXZNPbL9)
- [Dutchman implementation plan](https://claude.ai/artifact/Lk8FcvUKL8LgvPtQu6wiob)

| Phase | Status | Evidence |
| --- | --- | --- |
| 0 Vendor spikes | Done 2026-11-27, all four passed on Vivado/Vitis 2025.2 | Results table in the plan doc; datashard page mem-8a1953e1897c48b7a51374e0265a079c |
| 1 Foundation | Done 2026-11-28: exit gate met | 73 tool-free unit tests; `make hw` built both example projects natively, timing met; datashard page mem-3ef104500f694d54a6ed85842277a25b |
| 2 Hardware flow | Next | |
| 3 Re-entry and status | Not started | |
| 4 Firmware and v0.1 | Not started | |

## Phase 0 corrections carried into the code

- The synth stage ends with `open_run synth_1` and `write_checkpoint`; the
  project run's own checkpoint has the IP as black boxes.
- Firmware (Phase 4) must check the Vitis `app.build()` return value and
  remove the old ELF first: a failed build returns 1, Vitis exits 0 and the
  old ELF stays.

## Retarget to Vivado 2026.2 and single-session `make hw` (2026-11-29)

- The qualified version is now 2026.2 (adapter `v2026_2`), on the-closet; the
  2025.2 adapter is gone. The Phase 0 results above were on 2025.2.
- `make hw` runs `scripts/<attempt>/hw.tcl`, which sources every stage script
  in one Vivado session. Stages still write their checkpoints. The project
  stays open from project to synth, and the routed/placed design stays open
  from opt to bitstream; opt always reopens synth.dcp, because in project
  mode `write_hw_platform -include_bit` looks for impl_1's bitstream and
  fails. `[build] hw_session = "per_stage"` restores one process per stage;
  single-stage targets always use a fresh process.
- Measured on the-closet (20 threads, clean build, `make hw`):

  | Demo | per_stage | single | Saved |
  | --- | --- | --- | --- |
  | blinky | 250 s | 127 s | 49% |
  | ps_gpio | 330 s | 234 s | 29% |

  Both modes met timing with identical route WNS/WHS (blinky 5.436/0.252 ns,
  ps_gpio 3.671/0.098 ns). A bare Vivado start is about 4 s here, so most of
  the saving is per-process design and part loading, not launch.

## Phase 1 notes for Phase 2

- `make hw` runs every stage in order each time; skipping unchanged stages is
  Phase 3.
- The runner deletes a stage's declared outputs before it runs, and success
  needs exit status 0 plus every output present.
- The PS7 example shows the Digilent preset's PSU-1 to PSU-4 DDR DQS
  critical warnings; they are not gated yet.
