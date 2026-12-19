//! Second reader for the four local observations per trial. No Python or NCP dependency.
#![forbid(unsafe_code)]

use std::fs;
use std::io::{Cursor, Read};
use std::path::Path;

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
struct Event {
    sender: u32,
    grid: i64,
    bits: u64,
}

fn take<const N: usize>(input: &mut Cursor<Vec<u8>>) -> [u8; N] {
    let mut buffer = [0; N];
    input.read_exact(&mut buffer).expect("short column");
    buffer
}

fn read_events(input: &mut Cursor<Vec<u8>>, voltage: bool) -> Vec<Event> {
    let n = u32::from_le_bytes(take(input));
    assert!(n <= 20_000_000, "unexpected size");
    let mut output = Vec::new();
    for _ in 0..n {
        let sender = u32::from_le_bytes(take(input));
        assert!(sender > 0 && sender <= if voltage { 20 } else { 10000 });
        output.push(Event {
            sender,
            grid: 0,
            bits: 0,
        });
    }
    assert_eq!(u32::from_le_bytes(take(input)), n, "time count");
    for event in &mut output {
        event.grid = i64::from_le_bytes(take(input));
        assert!((1..=20000).contains(&event.grid));
    }
    assert_eq!(u32::from_le_bytes(take(input)), n, "value count");
    for event in &mut output {
        event.bits = u64::from_le_bytes(take(input));
        assert!(f64::from_bits(event.bits).is_finite());
    }
    output.sort_unstable();
    output
}

fn pair(reader: &mut Cursor<Vec<u8>>) -> [Vec<Event>; 2] {
    [read_events(reader, false), read_events(reader, true)]
}

fn complete(reader: &Cursor<Vec<u8>>) -> bool {
    reader.position() == reader.get_ref().len() as u64
}

fn compare(baseline: &[Vec<Event>; 2], observed: &[Vec<Event>; 2], arm: &str, step: usize) {
    for k in 0..2 {
        assert!(
            baseline[k] == observed[k],
            "{arm}, record type {k}, step {step}"
        );
    }
}

fn read(path: &Path) -> Cursor<Vec<u8>> {
    Cursor::new(fs::read(path).expect("capture missing"))
}

fn trial(folder: &Path, index: usize) -> usize {
    let mut direct = read(&folder.join("whole.bin"));
    let whole = pair(&mut direct);
    assert!(complete(&direct) && !whole[0].is_empty());
    assert_eq!(whole[1].len(), 399800);
    for (i, event) in whole[1].iter().enumerate() {
        assert_eq!(event.sender as usize, 1 + i / 19990);
        assert_eq!(event.grid as usize, 1 + i % 19990);
    }
    let mut reference = read(&folder.join("stepped.bin"));
    let mut python = read(&folder.join("python.bin"));
    let mut rust = read(&folder.join("rust.bin"));
    let mut all = [Vec::new(), Vec::new()];
    let (mut steps, mut quiet, mut peak) = (0, 0_usize, 0);
    while !complete(&reference) {
        steps += 1;
        let mut current = pair(&mut reference);
        compare(&current, &pair(&mut python), "python", steps);
        compare(&current, &pair(&mut rust), "rust", steps);
        quiet += usize::from(current[0].is_empty());
        peak = peak.max(current[0].len());
        for k in 0..2 {
            all[k].append(&mut current[k]);
        }
    }
    assert!(complete(&python) && complete(&rust), "extra replies");
    assert!(matches!(steps, 400 | 2000), "reply count");
    for group in &mut all {
        group.sort_unstable();
    }
    compare(&whole, &all, "direct", 0);
    let differing = all[0].iter().filter(|e| e.bits != 0).count();
    println!(
        "{index},{steps},{},{},{differing},{quiet},{peak}",
        all[0].len(),
        all[1].len()
    );
    steps
}

fn main() {
    let args: Vec<_> = std::env::args_os().collect();
    assert_eq!(args.len(), 2, "expected the campaign directory");
    let root = Path::new(&args[1]);
    let cases = fs::read_dir(root)
        .expect("campaign")
        .map(|e| e.expect("entry").path())
        .filter(|p| p.is_dir())
        .count();
    assert_eq!(cases, 576, "trial directories");
    println!("case,replies,spikes,vm,offset_bits_nonzero,quiet,peak");
    let mut n = 0;
    for i in 0..cases {
        n += trial(&root.join(format!("{i:04}")), i);
    }
    assert_eq!(n, 691200, "total step count per host");
}
