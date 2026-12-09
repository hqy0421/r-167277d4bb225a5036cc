# ReleaseSample

ReleaseSample is an isolated browser performance laboratory for a dispatch-manifest application. Two packaged implementations (classic scanning and indexed aggregation) perform the same deterministic business operation. Engineers collect measurements, compare matched browser conditions, and decide which edition serves a local preview channel.

## Requirements and local entry points

Windows with Python 3.10+ and Node.js 20+, plus an installed Chromium browser (Chrome or Edge). The server and all collectors use Python's standard library and browser APIs. There are no third-party dependencies. The npm lockfile records the empty dependency graph.

From the directory containing this README, run:

```powershell
npm run build
npm test
npm run test:browser
```

The build stages the runnable modules and browser assets in `dist/` and produces their content digests. Start either the source or the staged application using the same command from its directory.

```powershell
python -m desk.cli serve --port 8756
```

Open <http://127.0.0.1:8756/>. Register an experiment, issue a ticket, open the collection tab and return to review the result. Repeat until the collection schedule reports the minimum met. Review the browser conditions, phase costs and each sample's resource timings. A withdrawal removes that observation from subsequent decisions.

The same operations can run from a terminal. The demo starts an ephemeral loopback HTTP server and opens a fresh local Chromium profile for every attempt.

```powershell
python -m desk.cli demo --config samples/dispatch.json
python -m desk.cli list
python -m desk.cli review EXPERIMENT-ID
python -m desk.cli capture EXPERIMENT-ID --width 1280 --height 900
python -m desk.cli promote EXPERIMENT-ID trial 0
python -m desk.cli history trial
python -m desk.cli rollback trial REVISION
python -m desk.cli archive EXPERIMENT-ID --out .local/evidence.json
```

Replace the ID with the experiment from `list` and the revision with the current channel revision. The default store is `.local/experiments.sqlite3`. Pass `--data PATH` before the subcommand to select a separate store. Pass `--browser PATH` to demo, capture or the browser probe when Chrome/Edge is unavailable in a standard location. In the GUI, trial and stable preview links use the build selected by the channel's current revision. Promotion re-evaluates the current experiment inside a write transaction. It requires the channel's current build to match the reference.

## Measurements and evidence

Each capture tab loads the ticket recipe from the service. From the measured start, it dynamically imports the assigned build, generates the same deterministic consignment batch, computes the manifest, commits its table, then waits for two real animation frames. It records the operation marks, Chromium conditions, the Long Tasks observer and same-origin Resource Timing entries completed in that window. Byte totals use transfer size, including the response overhead Chromium reports. The blocking estimate sums the overlap of each long task's over-50ms tail with the operation window.

Foreground visibility is part of the evidence contract. The capture page timestamps its opening `document.visibilityState` and every `visibilitychange` transition on the same `performance.now()` clock as the operation marks, and the server clips the resulting hidden intervals to the measured `[start, end]` window. A sample enters the comparison and a promotion only when the trace proves the tab remained foreground-visible for the entire measurement. A measurement that starts hidden is excluded with reason `page initially hidden`; one that starts visible but loses foreground and returns is excluded as `interrupted` with the exact lost ranges — both on the measurement clock and as milliseconds after the start — and reason `foreground lost during measurement`. Excluded tickets do not fill a cohort deficit: the collection schedule stays `ready` and issues a fresh comparable ticket, including when the operation is started again after a switch. A visibility change after the window ends is clipped out and does not affect the completed evidence. Records from before this instrument existed carry no visibility trace; they validate successfully but are classified `unknown` with reason `visibility evidence missing`, preserved in the archive and drilldown and held out of the comparison — never silently accepted as visible and never hard-rejected as corrupt.

The evidence download (`GET /api/archive/<experiment>`, or `python -m desk.cli archive EXPERIMENT-ID --out evidence.json`) includes a `visibility` ledger with one row for every ticket, including excluded and legacy ones: the visibility status, the exclusion reason, whether a trace exists, the measurement window and the clipped foreground-loss ranges. Each archived ticket also carries its raw transition events and a `visibility_review` annotation. The workbench omission detail and the sample drilldown show the same status pill, reason and per-loss ranges.

The current comparison chooses the largest supported group of comparable observations that has coverage of both arms. Its release calculation uses each arm's median and the configured absolute plus percentage margin. The review shows alternative groups, omitted attempts and the per-arm range of observations. Timeouts remain recorded. A fresh Chrome profile per automatic run is used to keep the local cold-loading workflow reproducible. Manual collecting uses the currently active browser conditions.

The sample configurations and browser probe run only the bundled dispatch application. The probe uses actual Chromium observations for three scenes and opens the promoted and reverted pages in Chromium to verify the active build.
