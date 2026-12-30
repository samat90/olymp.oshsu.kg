"""Run with the judge-server virtualenv on the judge before enabling RUST:
    cd ~/judge-server && venv/bin/python /path/to/scripts/judge/test_rust_executor.py
Needs the toolchain from install_rust.sh and RUST.py copied into dmoj/executors."""
import subprocess

from dmoj.error import CompileError
from dmoj.executors.RUST import DEFAULT_RUSTC, VERSION, Executor

# No runtime line in the judge config: the executor finds the toolchain of install_rust.sh by itself.
Executor.runtime_dict = {}
assert Executor.get_command() == DEFAULT_RUSTC, Executor.get_command()


def run(name, source, data=b'', time=2, memory=65536, cached=False):
    executor = Executor(name, source.encode(), cached=cached)
    process = executor.launch(time=time, wall_time=5, memory=memory,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = process.communicate(data)
    print(name, 'exit=', process.returncode, 'time=', round(process.execution_time, 3),
          'memory=', process.max_memory, 'TLE=', process.is_tle, 'MLE=', process.is_mle,
          'sandbox=', bool(process.protection_fault), flush=True)
    return process, out, err


assert Executor.run_self_test()
assert Executor.get_runtime_versions() == [('rustc', tuple(map(int, VERSION.split('.'))))], \
    Executor.get_runtime_versions()

A_PLUS_B = '''use std::io::{self, Read};
fn main() {
    let mut s = String::new();
    io::stdin().read_to_string(&mut s).unwrap();
    let v: Vec<i64> = s.split_whitespace().map(|x| x.parse().unwrap()).collect();
    println!("{}", v[0] + v[1]);
}
'''
COLLECTIONS = '''use std::collections::{BTreeMap, BinaryHeap, HashMap, HashSet, VecDeque};
fn main() {
    let mut h = BinaryHeap::new();
    for x in [5, 1, 9, 3] { h.push(x); }
    let mut m: HashMap<&str, i32> = HashMap::new();
    *m.entry("a").or_insert(0) += 2;
    let s: HashSet<i32> = (1..=10).filter(|x| x % 2 == 0).collect();
    let b: BTreeMap<i32, i32> = (1..4).map(|x| (x, x * x)).collect();
    let mut d = VecDeque::from(vec![1, 2]);
    d.push_front(0);
    println!("{} {} {} {:?} {:?}", h.pop().unwrap(), m["a"], s.len(), b, d);
}
'''
FAST_IO = '''use std::io::{self, BufRead, BufWriter, Write};
fn main() {
    let stdin = io::stdin();
    let out = io::stdout();
    let mut out = BufWriter::new(out.lock());
    let mut lines = stdin.lock().lines();
    let n: usize = lines.next().unwrap().unwrap().trim().parse().unwrap();
    let mut total: u64 = 0;
    for _ in 0..n { total += lines.next().unwrap().unwrap().trim().parse::<u64>().unwrap(); }
    writeln!(out, "{}", total).unwrap();
}
'''
for name, source, data, answer in [
    ('a_plus_b', A_PLUS_B, b'20 22\n', b'42'),
    ('collections', COLLECTIONS, b'', b'9 2 5 {1: 1, 2: 4, 3: 9} [0, 1, 2]'),
    ('fast_io', FAST_IO, b'3\n1\n2\n3\n', b'6'),
    ('edition_2024', 'fn main() { let v = vec![1u128, 2, 3]; let s: u128 = v.iter().sum(); '
                     'let r = if let Some(x) = v.first() && *x == 1 { s << 100 } else { 0 }; println!("{r}"); }',
     b'', str(6 << 100).encode()),
    ('online_judge_cfg', 'fn main() { if cfg!(ONLINE_JUDGE) { println!("judge"); } }', b'', b'judge'),
    ('threads', 'fn main() { let h = std::thread::spawn(|| 40 + 2); println!("{}", h.join().unwrap()); }', b'', b'42'),
    ('unicode', 'fn main() { println!("Кыргызча / Русский"); }', b'', 'Кыргызча / Русский'.encode()),
]:
    process, out, err = run(name, source, data)
    assert process.returncode == 0 and out.strip() == answer, (name, out, err)

for _ in range(2):
    process, out, err = run('cached', 'fn main() { println!("42"); }', cached=True)
    assert process.returncode == 0 and out.strip() == b'42'

process, _, err = run('panic', 'fn main() { let v: Vec<i32> = Vec::new(); println!("{}", v[3]); }')
assert process.returncode != 0 and b'index out of bounds' in err, err
process, _, err = run('stack_overflow', 'fn f(n: u64) -> u64 { let a = std::hint::black_box([n; 64]); '
                                        'if n == 0 { 0 } else { a[1] + f(n - 1) } } '
                                        'fn main() { println!("{}", f(std::hint::black_box(100_000_000))); }',
                      memory=262144)
assert process.returncode != 0, err

try:
    Executor('bad_syntax', b'fn main() { let x: i32 = "a"; }')
except CompileError as error:
    assert b'mismatched types' in bytes(str(error), 'utf-8'), error
    print('compile_error: PASS')
else:
    raise AssertionError('Invalid Rust compiled')

try:
    Executor('extern_crate', b'use rand::Rng; fn main() {}')
except CompileError:
    print('no_crates: PASS')
else:
    raise AssertionError('An external crate compiled')

process, _, _ = run('time_limit', 'fn main() { let mut x = 0u64; loop { x = std::hint::black_box(x + 1); } }', time=0.2)
assert process.is_tle
process, _, _ = run('wall_limit', 'fn main() { std::thread::sleep(std::time::Duration::from_secs(60)); }', time=0.2)
assert process.is_tle
# Like C++, a failed allocation under the memory limit ends the program (abort) or is counted as MLE.
process, _, err = run('memory_limit', 'fn main() { let mut v: Vec<Vec<u8>> = Vec::new(); '
                                      'loop { v.push(vec![1u8; 4 << 20]); } }')
assert process.is_mle or (process.returncode != 0 and b'memory allocation' in err), err

for name, path in [('other_process', '/proc/1/status'), ('read_private', '/home/admin/judge-config/judge.yml'),
                   ('read_toolchain', DEFAULT_RUSTC)]:
    process, out, _ = run(name, 'fn main() { match std::fs::read("%s") { Ok(_) => println!("ESCAPED"), '
                                'Err(_) => println!("BLOCKED") } }' % path)
    assert b'ESCAPED' not in out and (b'BLOCKED' in out or process.protection_fault), (name, out)
process, out, _ = run('write_outside', 'fn main() { match std::fs::write("/tmp/olymp-sandbox-must-not-exist", "bad") '
                                       '{ Ok(_) => println!("ESCAPED"), Err(_) => println!("BLOCKED") } }')
assert b'ESCAPED' not in out
process, out, _ = run('network', 'fn main() { match std::net::TcpStream::connect("1.1.1.1:80") '
                                 '{ Ok(_) => println!("ESCAPED"), Err(_) => println!("BLOCKED") } }')
assert b'ESCAPED' not in out
process, out, _ = run('spawn', 'fn main() { match std::process::Command::new("/usr/bin/true").status() '
                               '{ Ok(_) => println!("ESCAPED"), Err(_) => println!("BLOCKED") } }')
assert b'ESCAPED' not in out

print('All Rust compiler, runtime, resource-limit and isolation checks passed.')
