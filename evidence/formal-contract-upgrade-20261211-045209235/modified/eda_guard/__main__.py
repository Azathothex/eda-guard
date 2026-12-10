"""Allow ``python -m eda_guard`` to invoke the replay CLI."""

from .cli import main

raise SystemExit(main())
