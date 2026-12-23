# dsh-comsol

DSH plugin: drive **COMSOL Multiphysics** models end to end from any chat -
open a model in the visible desktop, read/modify parameters, rebuild the mesh,
tune the solver, run steady **or time-dependent** studies with live progress,
load results into the desktop plot, evaluate numbers and export images.

Toggling the plugin in the DSH plugin panel enables/disables the `comsol-dsh`
skill for every workspace; the skill is the single entry point and the plugin
carries everything it needs.

## Install (any DSH user)

In the DSH plugin panel, install from:

```
github:Twofruitsgrape/dsh-comsol
```

(or the repository URL). DSH fetches the bundle with pnpm, mounts it through
`cordis.patch.yml`, and the skill appears in new sessions. Restart DSH after
installing.

Requirements on the machine:

- **COMSOL Multiphysics 6.0 - 6.4** with a valid license (fully verified on **6.2** and **6.4**)
- **Python 3.10+** with the `mcp` package: `pip install mcp`
  (plus `MPh>=1.4` and `tomlkit` if you prefer `pip install -e assets/engine`)
- Windows desktop session (the COMSOL window is shown live; headless works too)

When several COMSOL releases are installed, the runners prefer the newest release
in the verified 6.0-6.4 range instead of silently choosing a newer, unverified one.
Use `--version 6.2` or `--version 6.4` (or `COMSOL_MCP_VERSION`) to pin a release;
6.5+ is opt-in and currently outside the tested range.

## What ships inside

```
index.js                 skill provider; name/description parsed from the
                         SKILL.md frontmatter (single source of truth)
cordis.patch.yml         plugin mount + the panel toggle target
assets/comsol-dsh/       the skill: SKILL.md playbook, run_workflow.py (steady),
                         run_transient.py (time-varying BC -> transient solve),
                         offline tests
assets/engine/           the comsol-mcp MCP server (Python), vendored: no
                         external checkout or pip install needed
```

`index.js` imports only `node:` builtins and declares no dependencies, so DSH
upgrades can never break plugin loading through version resolution.

## Quick start

```powershell
# offline preflight (starts nothing)
python assets/comsol-dsh/scripts/run_workflow.py --model "<abs>.mph" --home "<dir>" --check
# steady workflow: params (optional) -> solve -> plot -> save; existing mesh/solver settings stay unchanged
python assets/comsol-dsh/scripts/run_workflow.py --model "<abs>.mph" --home "<dir>" --set-param I=200[A] --save-as "<out>.mph"
# opt in explicitly to mesh refinement and/or a stricter solver tolerance
python assets/comsol-dsh/scripts/run_workflow.py --model "<abs>.mph" --home "<dir>" --refine-mesh --tweak-solver
# transient workflow: time-varying BC -> Time Dependent study -> solve -> results on screen
python assets/comsol-dsh/scripts/run_transient.py --model "<abs>.mph" --home "<dir>" --save-as "<out>.mph" --allow-code
```

Full playbook, hard rules and field-tested COMSOL 6.2 traps:
[assets/comsol-dsh/SKILL.md](assets/comsol-dsh/SKILL.md).

## Verified

COMSOL 6.2 / 6.4 + MPh 1.4 + Python 3.12 on the busbar electro-thermal case:
steady solve `T` 337.7-349.8 K; transient ramp `Tbc(t)=293.15+60(1-e^(-t/15))`
on the convective ambient, 61 time steps, maxT 293.15 -> 307.90 K; zero
leftover locks/processes; the offline suite now covers 44 skill + 74 engine tests
(including ownership, snapshot failure, unique temp tags and live-progress timing).

The transient runner validates a finite multi-step series and the response
direction implied by `--delta-k`; its printed columns are labelled with `--expr`.
It preserves pre-existing function/study tags by stopping on a collision and uses
collision-free temporary export tags and CSV names. `run_workflow.py --no-close`
now holds the owned desktop session open and cleans up after you close it.

Known COMSOL 6.2 / 6.4 behaviour seen in real validation: when `createAutoSequences`
is unavailable, the transient runner rolls back its optional solver-sequence
prebuild and lets `study.run()` create the sequence. The solve still succeeds,
but the requested transient `--rtol`, `--initstep`, and `--maxstep` values are
not applied on that fallback path; inspect the `SOLVER:` line in the run log.

Real-machine validation on 2026-12-23 against COMSOL 6.2 and 6.4 also caught and fixed
things unit mocks missed: the MPh client backend must be pinned together
with the server release, the real SWT desktop needs two WM_CLOSE requests and a
native control-ID match for the localized "No" button, and a transient
"server busy" during plot listing must be retried rather than converted to an
empty plot list. COMSOL 6.4 additionally relaunches `ComsolUI.exe` and exposes a
larger `ActiproWindowChromeShadow` helper window; the engine now discovers the
new UI only when its command line targets the session's own port and filters
the shadow before sending close requests.

## License

MIT - see [LICENSE](LICENSE). COMSOL is a trademark of COMSOL AB; this project
is not affiliated with or endorsed by COMSOL AB.
