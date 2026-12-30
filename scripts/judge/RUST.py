"""Rust for DMOJ (install in dmoj/executors; replaces the stock Cargo-based RUST executor).

rustc is called directly on the one submitted file: no Cargo, no crates, no build scripts. The
toolchain is the one scripts/judge/install_rust.sh puts on the judge; a `rustc:` line under
runtime in the judge config takes precedence. Compilation and execution use DMOJ's traced sandbox.
"""
import os

from dmoj.cptbox.filesystem_policies import RecursiveDir
from dmoj.executors.compiled_executor import CompiledExecutor

VERSION = '1.100.1'
DEFAULT_HOME = '/home/admin/toolchains/rust-%s' % VERSION
DEFAULT_RUSTC = DEFAULT_HOME + '/bin/rustc'
EDITION = '2024'


class Executor(CompiledExecutor):
    ext = 'rs'
    command = 'rustc'
    # rustc with LLVM is slow on its first build of a file; 30 s covers big programs on a busy judge.
    compiler_time_limit = 30
    compiler_read_fs = [RecursiveDir(DEFAULT_HOME)]
    test_program = '''\
use std::io::{self, Read};

fn main() {
    let mut s = String::new();
    io::stdin().read_to_string(&mut s).unwrap();
    print!("{}", s);
}
'''

    @classmethod
    def get_command(cls):
        command = cls.runtime_dict.get(cls.command)
        if command:
            return command
        return DEFAULT_RUSTC if os.path.isfile(DEFAULT_RUSTC) else None

    @classmethod
    def toolchain(cls):
        return os.path.dirname(os.path.dirname(os.path.realpath(cls.get_command())))

    def get_compiler_read_fs(self):
        fs = super().get_compiler_read_fs()
        # A toolchain named by a runtime line lives elsewhere.
        return fs if self.toolchain() == DEFAULT_HOME else fs + [RecursiveDir(self.toolchain())]

    def get_compile_env(self):
        env = os.environ.copy()
        env.update({'HOME': self._dir, 'RUST_BACKTRACE': '0', 'CARGO_HOME': self._dir})
        env.pop('RUSTFLAGS', None)
        return env

    def get_compile_args(self):
        return [self.get_command(), '--edition', EDITION, '-O', '-C', 'codegen-units=1',
                '-C', 'strip=symbols', '-C', 'debuginfo=0', '--cfg', 'ONLINE_JUDGE',
                # Relative to the submission folder, so error messages name only the file.
                '-o', self.get_compiled_file(), os.path.basename(self._code)]

    @classmethod
    def get_version_flags(cls, command):
        return ['--version']
