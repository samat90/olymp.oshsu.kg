# Rust 1.100 for submissions

`RUST.py` replaces the stock DMOJ Rust executor, which builds with Cargo and needs a crate registry.
Here rustc compiles the one submitted file directly: edition 2024, `-O`, `--cfg ONLINE_JUDGE`,
standard library only, no Cargo, crates or build scripts. Compilation (30 s limit) and execution
use DMOJ's traced sandbox. The code runner of the editor uses the same executor; `mod name;` there
reads `name.rs` from the same folder.

## Installation is automatic

Every deploy runs `scripts/server/sync_judge.sh`, which:

1. pipes `install_rust.sh` to the judge over SSH. As admin, without root, it downloads rustc and
   rust-std 1.100.1 from static.rust-lang.org, checks their SHA-256 and installs them in
   `/home/admin/toolchains/rust-1.100.1`. When the toolchain is already there it does nothing;
   after a failed download it waits 6 hours before the next try; during an olympiad or grading it
   waits for a quiet moment;
2. copies `RUST.py` to `~/judge-server/dmoj/executors/` and restarts the judges and the runner.

No `runtime:` line is needed in the judge YAML: the executor finds the toolchain by itself.
A `rustc:` line there takes precedence.

## Checks

```sh
cd ~/judge-server && venv/bin/python /path/to/scripts/judge/test_rust_executor.py
```

It covers A+B, collections, fast I/O, edition 2024 syntax, threads, Unicode, panics, stack
overflow, compile errors, external crates (refused), CPU/wall-time and memory limits, private
files, writes, network and child processes. Then `/runtimes/` lists `rustc 1.100.1`.

Website migration `0262_rust_language` adds the RUST language to every problem.
