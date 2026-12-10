# `eda_guard` pre-approval prototype

This isolated Python draft extends the observed Protel 2.0 netlist parser with:

- explicit one-to-one snapshot identity and property / `pin_net_change` diffs;
- exact ECO authorization tuples: `(component, field, from, to)`;
- a `DividerContract` evaluated with `Decimal`, including explicit ideal-source,
  unloaded-model, tolerance, output-range, and endpoint-partition assumptions; and
- a combined `PASS` / `REJECT` / `BLOCKED` result gate.

`python -m eda_guard` is the prototype's own offline replay CLI, not the
`lceda-pro` command. It consumes exported netlist files plus explicit JSON
contract/identity inputs; native-editor export automation is a separate pending
integration step.

It is only a local research prototype. It does not change EDA projects, infer
component identity, verify a real replacement device or BOM, invoke EDA DRC/ERC,
run SPICE, measure hardware, or constitute a release/engineering sign-off.

Run the replay tests from the project root:

```powershell
& 'C:\Users\Lenovo\.codex\tools\ic-student\python\Scripts\python.exe' `
  -m unittest discover -s '.\product_draft\tests' -v
```

The same baseline replay is available through a machine-readable CLI:

```powershell
Set-Location 'D:\Apps\codex++\projects\eda-proof-preflight\product_draft'
& 'C:\Users\Lenovo\.codex\tools\ic-student\python\Scripts\python.exe' -m eda_guard `
  --baseline '..\evidence\baseline-final\divider.net' `
  --candidate '..\evidence\baseline-final\divider.net' `
  --contract '.\cases\divider_contract.json' `
  --identity '.\cases\identity-baseline.json' `
  --authorization '.\cases\authorization-empty.json' `
  --pretty --output '.\cases\baseline-report.json'
```

The report schema is `eda_guard.report/v1`; it binds both input SHA-256 values
and records findings, exact ECO changes, numerical results, and scope limits.
Exit codes are `0` PASS, `2` REJECT, `3` BLOCKED, and `4` malformed or missing
input. The report does not claim native ERC/DRC, SPICE, physical measurement, or
engineering sign-off.

The baseline test replays `evidence/baseline-final/divider.net`. The 1 kΩ and
pin-miswire inputs are explicitly synthetic in-memory candidates; the named
miswire fixture authorizes the exact R2 pin transfer, then verifies that the
design's topology rule independently rejects it.

Topology is compared as an unordered partition of endpoint sets; changing only
human-readable net labels does not create a pin move or fail the contract.
