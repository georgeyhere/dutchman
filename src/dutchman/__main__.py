import signal

from .cli import interrupted, main

signal.signal(signal.SIGTERM, interrupted)
raise SystemExit(main())
