# Selecting Vivado

The consumer controls the executable and release. Source your chosen
installation’s settings in the shell running Make, or provide a wrapper
called `vivado` on `PATH`. Use `command -v vivado` and `vivado -version` in
that shell to check the selection yourself.

Dutchman passes the environment to the batch process with `DISPLAY` removed
and `DUTCHMAN_RUN_ID` set for stage markers. The optional `[tools] vivado`
string does not trigger discovery, matching or qualification warnings.
Generation and previews require no installation. Preview cannot verify
whether Vivado will launch or whether it will accept an external checkpoint.
