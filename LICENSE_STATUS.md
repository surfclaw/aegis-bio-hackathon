# Licence

The project's own files are licensed under the Apache License, Version 2.0
(`LICENSE`, `NOTICE`).

| Files | Licence |
|---|---|
| Everything not listed below | Apache-2.0 (`LICENSE`) |
| `rtl/p5_9/third_party/pavona/` | Apache-2.0, unmodified upstream files; upstream `LICENSE` and `NOTICE` kept beside them |
| bio-sim files copied into `sw/` (listed in `THIRD_PARTY_NOTICES.md`) | Apache-2.0, unmodified; `LICENSES/bio-sim-LICENSE` |
| `tools/bio-sim-patch/`, `tools/p5_13/bio-sim-seed/` | Apache-2.0; patches whose context lines are upstream bio-sim text |
| `LICENSES/` | licence texts of tools used, kept for reference; the tools are not redistributed |

Generated files (constants, Hardcaml Verilog output, `.rs` listings,
expected-result files, the two stored pre-fix firmware binaries, run
records) are produced from the project's own sources and carry the same
licence. `SBOM.spdx.json` lists every file with its SHA-256, its licence
and whether it is own source, generated or third-party.
