# Offline pressure-probe qualification (#331)

`noema_orin.pressure_probe_fixture` consumes two snapshots from a trusted fixture. It subtracts the Linux PSI `some` and `full` cumulative microsecond totals and divides by the same-boot monotonic interval. Percentages are distinct from swap rates and memory availability. A missing, malformed, mismatched, stale, future, reset or impossible interval produces `UNKNOWN`, never zero. Caller-supplied age and maximum-interval bounds are test policy, not selected operating thresholds.

`read_fixture_pressure` runs a trusted one-process Python fixture without credentials or a shell. It bounds stdout to 4 KiB and applies an external monotonic wait budget, kills a wedged fixture, and reaps before returning. It is not a sandbox or an exact bound on process spawning or uninterruptible kernel I/O. The fixture format cannot authenticate arbitrary inputs or running kernel provenance. This is not wired to a host probe, `RolloutRuntime`, or the live CLI.

Acceptance: same-boot worked example (25% some, 5% full); reject missing or impossible counters, ordering/freshness failures, oversized/malformed worker output, and a sleeping worker after the external deadline. No board access, kernel builds, installation, or admission thresholds approved by this slice. Parent #330 remains open.
