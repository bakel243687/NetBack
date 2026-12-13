# NetBack release history
## Alpha 7.4 | Hackathon candidate

Use `netback baseline` on the intended healthy connection to store the current gateway and metric, profile, endpoint and peer identities in a separate per-user reference. Replacing it does not alter repair settings. A competing route remains blocked. When the saved route metric worsens and the endpoint moves to a better-ranked peer, the result is `route_priority_drift`. Missing or mismatched references and ties yield `route_conflict`. A device-bound TCP probe supplies separate evidence. The GUI shows local evidence instead of sending route conflicts to an AI service.

Use `netback diagnose --json` for structured guidance. Run `netback recheck` only when you want NetworkManager to reassess connectivity. It may change route preference under its own policy. NetBack never pins metrics. Check the resulting route and diagnosis. DNS reachability on a displaced interface remains unknown.


The source commits and annotated tags reconstruct 15 available snapshots. Dates below refer to the saved archives in UTC. Git records the import time. Alpha 7 has two additional lab revisions with the same application version. Each application tag contains the original unzipped source tree. Use the matching QA ZIP for historical testing.

Compare two releases with `git diff v0.1.0-alpha.7.2.2 v0.1.0-alpha.7.2.3 -- netback tests lab`.

## Alpha 7.3.1 · Desktop palette

Black canvas, charcoal panels, rounded buttons and tabs, themed scrollbars, compact loopback state.

## Alpha 7.3 · Desktop overview and DNS evidence

Automatic read-only scan, explicit saved target, route metric labels, separate AI and activity panels, scored history and validated drift summaries.

## Alpha 7.2.6 · Smart Scan

Show trusted diagnosis alongside host results and include anonymized probe outcomes in model requests. No change to repair logic.

## Alpha 7.2.5 · Gemini Smart Scan

Adds Google Gemini to read-only CLI and desktop scans with separate provider keys. Repair and suppression logic are unchanged.

## Alpha 7.2.4 · DNS rollback and path verification

Restore the prior DNS fields on the active device using its version ID. Keep the timed checkpoint as fallback. Check the selected route after probing. Capture the DNS and path before cleanup, restore dual-link test DNS without reconnecting the adapter, and check post-cleanup health and routing.

## QA history

- 7.2.3 adds dual Ethernet checks, peer sampling and automatic cleanup.
- 7.2.2 adds offline and live learning tests.
- 7.2.1 includes injection, forced rollback, crash testing and the register.

## Alpha 7.2.3 · Verify selected DNS paths with a second Ethernet link

Separates host and link observations, checks peer state and handles automatic metric changes of 20,000 on an otherwise matching path. DHCP reactivation still requires a single link.

`v0.1.0-alpha.7.2.3` · Python `0.1.0a7.post5` · 2026-12-13 UTC

## Alpha 7.2.2 · Wait for reactivation and report rollback differences

Adds bounded restoration checks, score visibility, retention checks and test DNS conflict detection and expiry.

`v0.1.0-alpha.7.2.2` · Python `0.1.0a7.post4` · 2026-12-12 UTC

## Alpha 7.2.1 · Add configurable DNS and DHCP repair preferences

Adds CLI and desktop settings, DNS enablement, DHCP triggers and backward-compatible policy handling.

`v0.1.0-alpha.7.2.1` · Python `0.1.0a7.post3` · 2026-12-11 UTC

## Alpha 7.2 · Detect overlapping checkpoints and retry baseline probes

Extends the checkpoint creation timeout, checks existing coverage and adds diagnostic retries in the injector.

`v0.1.0-alpha.7.2` · Python `0.1.0a7.post2` · 2026-12-11 UTC

## Alpha 7.1 · Verify the approved resolver through the selected path

Checks the route and source address for direct DNS probes and validates the primary resolver during enrollment.

`v0.1.0-alpha.7.1` · Python `0.1.0a7.post1` · 2026-12-11 UTC

## Alpha 7-user-test · Add a baseline test for everyday users

Lab revision of Alpha 7. Updates the manual steps and adds the baseline-only path to the injector.

`v0.1.0-alpha.7-user-test` · Python `0.1.0a7` · 2026-12-11 UTC

## Alpha 7-labfix · Fix DNS parsing in the Alpha 7 injector

Lab revision of Alpha 7. The fault script handles pipe-separated DNS values.

`v0.1.0-alpha.7-labfix` · Python `0.1.0a7` · 2026-12-11 UTC

## Alpha 7 · Add online Smart Scan and model selection

Supports off, local and online providers, model choice and session credentials. The repair engine retains control of changes.

`v0.1.0-alpha.7` · Python `0.1.0a7` · 2026-12-10 UTC

## Alpha 6 · Add read-only network scans and local explanations

Introduces host-wide assessment and optional Ollama explanations without requiring a saved repair profile.

`v0.1.0-alpha.6` · Python `0.1.0a6` · 2026-12-10 UTC

## Alpha 5.1 · Preserve DNS order across nmcli output formats

Shares resolver parsing across collection, setup and the GUI, including pipe-separated lists.

`v0.1.0-alpha.5.1` · Python `0.1.0a5.post1` · 2026-12-10 UTC

## Alpha 5 · Add a desktop interface and network activity feed

Adds the GUI, desktop launcher, adapter event tracking and VM fault injection scripts.

`v0.1.0-alpha.5` · Python `0.1.0a5` · 2026-12-10 UTC

## Alpha 4 · Discover adapters and enroll trusted profiles

Adds interactive setup, saved connection settings and CLI device selection.

`v0.1.0-alpha.4` · Python `0.1.0a4` · 2026-12-10 UTC

## Alpha 3 · Add DHCP recovery, DNS trials and repair history

Introduces SQLite outcome tracking, suppression, Debian packaging, lab services and the project guide.

`v0.1.0-alpha.3` · Python `0.1.0a3` · 2026-12-08 UTC

## Alpha 2 · Preview and apply checkpointed DNS repair

Adds the NetworkManager adapter, temporary DNS recovery, rollback and a process-loss exercise.

`v0.1.0-alpha.2` · Python `0.1.0a2` · 2026-12-08 UTC

## Alpha 1 · Collect IPv4 evidence and diagnose connectivity faults

Introduces the CLI, device and route checks, five replay fixtures and the VirtualBox lab.

`v0.1.0-alpha.1` · Python `0.1.0a1` · 2026-12-08 UTC
