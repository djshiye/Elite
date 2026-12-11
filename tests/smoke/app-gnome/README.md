# Elite in a real GNOME Shell

The installed Elite app runs in a real GNOME Shell on Wayland, headless, and is driven the way a person
would use it. CI runs it on every system Elite packages for: Fedora 44 and 45, Ubuntu 26.04 and 26.10,
and Arch.

    tests/smoke/app-gnome/run.sh [setup glass main frames warm hidpi plain]

Run it as root inside a throwaway system (container, VM or chroot) that has Elite's package installed.
`run.sh` lists what else it needs. Each part gets a fresh GNOME Shell. `check.py` says what each part
checks.

## Bounds

The constants in `check.py` set these bounds:

| What | Bound |
| --- | --- |
| Page changes (frames part, two fresh launches after a warm-up) | 95th percentile frame 33 ms or less in each launch. No frame over 100 ms. Each click 50 ms or less in its better launch. |
| Memory with every page made (main) | Elite's own share 330 MB or less: the app's Pss less a bare Qt Quick window's (`bare.py`) on the same system. |
| Start-up with Qt's compiled-QML cache warm (warm) | Elite's own share of the time to its first frame 0.9 s or less: its time less a bare Qt Quick window's first frame in the same session (`bare.py --first-frame`, the better of two). The whole time is 1.5 s or less. |

The memory and start-up bounds use a bare Qt Quick window measured in the same job, so each bound
means the same on every distribution and on a slow CI runner as on a fast one. Measured on
2026-12-11 on five systems, three CI runs each:

- Elite's first frame took 0.56 to 1.05 s.
- The bare window's took 0.20 to 0.38 s.
- Elite's own share was 0.32 to 0.67 s, and 0.60 to 0.74 s on a busier bench.

The 0.9 s bound is about a fifth above the bench's slowest share (0.74 s) and a third above CI's (0.67 s).

## When a part fails

The test then notes, for GNOME Shell and for each app still running:

- every thread's state and the kernel call it is waiting in;
- the app's Python stacks, which it prints on SIGUSR1 under its test hooks.

A Shell that hasn't ended 10 s after SIGTERM is killed. A stuck session therefore fails its part
instead of running out the job's time.
