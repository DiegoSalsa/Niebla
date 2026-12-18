# Niebla benchmarks · Mediciones

[README](../README.md) · [Español](../README.es.md)

Measured on a Samsung Galaxy Book4 with Intel Core i5-1335U, Intel integrated graphics, and 16 GB of RAM. The reference software is Fedora 45, Plasma and KWin 6.8.4, and Wayland. These are measurements from one machine and workload. Estimating incremental overhead would require a matching stock Plasma session and repeated runs.

## CPU and RAM

A **60.02-second** sample on 18 December 2026 used the primary Wayland session on AC with Niebla 1.4.0, regular open apps and no MPRIS playback. CPU is a percentage of one logical core averaged over the interval. RAM is the process's proportional share of resident memory (PSS) at the final sample.

| Process | CPU | RAM (PSS) |
| --- | ---: | ---: |
| Niebla system service | 0.03% | 20.77 MiB |
| Plasma Shell | 0.15% | 228.34 MiB |
| KWin Wayland | 15.49% | Unavailable to the user sampler |

The Plasma and KWin rows cover their full processes, including the shell and compositor, so their totals cannot be attributed solely to Niebla. In an earlier six-second sample, opening Niebla Settings showed **73.79 MiB PSS** and **0.17% of a core** for that app. [v1.4 process sample](benchmarks/galaxy-book4-v1.4-processes.csv) · [Earlier app sample](benchmarks/galaxy-book4-phase4-processes.csv)

## Battery and runtime

A separate run on Niebla 1.4.0 collected **119 samples over 10 minutes** in Balanced mode with the charger disconnected. The internal display stayed on at 100% brightness. Background desktop processes ran normally and wallpaper animation used its default battery pause.

| Metric | Observed value |
| --- | ---: |
| Battery charge | 80% → 77% |
| Charge drawn | 0.113 Ah |
| Mean current from the charge-counter change | 0.678 A |
| Median instantaneous battery power | 10.27 W |

The firmware reported **3.635 Ah** at full charge. Using the measured charge-counter slope yields an **80% to 20% estimate of about 3 h 13 min** at the same discharge rate. The measured interval lasted ten minutes. The extrapolation assumes a steady workload and brightness over the remaining battery range. [v1.4 screen-on discharge samples](benchmarks/galaxy-book4-v1.4-discharge.csv)

An earlier A/B/A test recorded **33 discharge readings per stage** at 100% display brightness. Fedora confirmed the charger was physically disconnected. Power is measured from the battery current and voltage.

| Stage | Power profile | Median | Interquartile range |
| --- | --- | ---: | ---: |
| A1 | Balanced | 12.42 W | 11.42–13.05 W |
| B | Power Saver | 12.36 W | 10.87–12.95 W |
| A2 | Balanced | 11.15 W | 10.96–11.76 W |

The two Balanced stages varied more than either comparison with Power Saver, so the profile comparison is inconclusive. [Earlier A/B/A battery samples](benchmarks/galaxy-book4-discharge-aba.csv)

## Reproduce

Keep screen brightness, refresh rate, open apps, Wi-Fi and power profile fixed between runs. Record whether the animated wallpaper is visible or paused. Measure video playback or sustained builds as separate workloads.

```bash
./tools/measure.py 60 normal_session > process-sample.csv
ls /sys/class/power_supply
./tools/battery.py /sys/class/power_supply/BAT1 --seconds 600 > battery-sample.csv
```

Replace `BAT1` with your battery name. Run the battery logger while physically unplugged and verify that the display stays on. It reads counters from sysfs and stops if the battery stops discharging. Drivers expose different counters. Empty columns identify unavailable metrics. For a direct autonomy figure, start from a recorded charge level and use the same fixed workload until the target charge level is reached. Report the total elapsed time alongside the start and end percentages.
