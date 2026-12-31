# Stage 0a spike results: postflop-solver on this machine

Generated 2026-12-28 01:41 by `oracle/spike/report.py` from `oracle/spike/results.jsonl`.

Machine: AMD64 Family 25 Model 97 Stepping 2, AuthenticAMD, 16 logical CPUs, 47.2 GB RAM. Solver: b-inary/postflop-solver commit 9d1509f 2023-10-01, built with `target-cpu=native`, default-features off + rayon. Wrapper: `oracle/pfs-cli`.

Ranges are approximate HU ranges used only for sizing (see `run_spike.py`); they are not the project's preflop solution. Turn and river solves reuse the full starting ranges, which over-states hand counts slightly, so their numbers are conservative.

## 1. Tree size and memory (no solve)

`mem32` = 32-bit float storage, `mem16` = 16-bit compressed storage (the mode used for solving). Pots: 200bb SRP = 500 chips at the flop; 200bb 3-bet pot = 1,800; turn/river pots assume flop 75% bet-call and turn 66% bet-call.

| stack | menu | street | board | OOP hands | IP hands | mem32 GB | mem16 GB | build ms | root actions |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| 200bb_SRP | v1 | flop | Ks7h2d | 522 | 773 | 42.52 | 21.53 | 211 | Check Bet(165) Bet(375) |
| 200bb_SRP | v1 | turn | Ks7h2d2c | 515 | 760 | 0.05 | 0.03 | 5 | Check Bet(825) |
| 200bb_SRP | v1 | river | Ks7h2d2c3d | 507 | 743 | 0.00 | 0.00 | 0 | Check Bet(1450) Bet(2900) |
| 200bb_SRP | v1_raise_allin | flop | Ks7h2d | 522 | 773 | 4.61 | 2.34 | 115 | Check Bet(165) Bet(375) |
| 200bb_SRP | v1_raise_allin | turn | Ks7h2d2c | 515 | 760 | 0.01 | 0.01 | 4 | Check Bet(825) |
| 200bb_SRP | v1_raise_allin | river | Ks7h2d2c3d | 507 | 743 | 0.00 | 0.00 | 0 | Check Bet(1450) Bet(2900) |
| 200bb_SRP | v0_wide | flop | Ks7h2d | 522 | 773 | 365.16 | 184.86 | 1007 | Check Bet(165) Bet(330) Bet(500) Bet(750) |
| 200bb_SRP | v0_wide | turn | Ks7h2d2c | 515 | 760 | 0.32 | 0.16 | 5 | Check Bet(413) Bet(825) Bet(1250) Bet(1875) |
| 200bb_SRP | v0_wide | river | Ks7h2d2c3d | 507 | 743 | 0.00 | 0.00 | 0 | Check Bet(957) Bet(1914) Bet(2900) Bet(4350) |
| 200bb_3BP | v1 | flop | Ks7h2d | 139 | 216 | 4.24 | 2.22 | 71 | Check Bet(594) Bet(1350) |
| 200bb_3BP | v1 | turn | Ks7h2d2c | 138 | 213 | 0.01 | 0.00 | 1 | Check Bet(2970) |
| 200bb_3BP | v1 | river | Ks7h2d2c3d | 137 | 209 | 0.00 | 0.00 | 0 | Check Bet(5220) AllIn(14780) |
| 200bb_3BP | v1_raise_allin | flop | Ks7h2d | 139 | 216 | 1.23 | 0.64 | 45 | Check Bet(594) Bet(1350) |
| 200bb_3BP | v1_raise_allin | turn | Ks7h2d2c | 138 | 213 | 0.00 | 0.00 | 1 | Check Bet(2970) |
| 200bb_3BP | v1_raise_allin | river | Ks7h2d2c3d | 137 | 209 | 0.00 | 0.00 | 0 | Check Bet(5220) AllIn(14780) |
| 200bb_3BP | v0_wide | flop | Ks7h2d | 139 | 216 | 25.26 | 13.20 | 268 | Check Bet(594) Bet(1188) Bet(1800) Bet(2700) |
| 200bb_3BP | v0_wide | turn | Ks7h2d2c | 138 | 213 | 0.03 | 0.01 | 1 | Check Bet(1485) Bet(2970) Bet(4500) Bet(6750) |
| 200bb_3BP | v0_wide | river | Ks7h2d2c3d | 137 | 209 | 0.00 | 0.00 | 0 | Check Bet(3445) Bet(6890) AllIn(14780) |
| 100bb_SRP | v1 | flop | Ks7h2d | 522 | 773 | 25.42 | 12.87 | 176 | Check Bet(165) Bet(375) |
| 100bb_SRP | v1 | turn | Ks7h2d2c | 515 | 760 | 0.03 | 0.02 | 5 | Check Bet(825) |
| 100bb_SRP | v1 | river | Ks7h2d2c3d | 507 | 743 | 0.00 | 0.00 | 0 | Check Bet(1450) Bet(2900) |
| 100bb_SRP | v1_raise_allin | flop | Ks7h2d | 522 | 773 | 4.61 | 2.34 | 119 | Check Bet(165) Bet(375) |
| 100bb_SRP | v1_raise_allin | turn | Ks7h2d2c | 515 | 760 | 0.01 | 0.01 | 5 | Check Bet(825) |
| 100bb_SRP | v1_raise_allin | river | Ks7h2d2c3d | 507 | 743 | 0.00 | 0.00 | 0 | Check Bet(1450) Bet(2900) |
| 100bb_SRP | v0_wide | flop | Ks7h2d | 522 | 773 | 184.19 | 93.25 | 605 | Check Bet(165) Bet(330) Bet(500) Bet(750) |
| 100bb_SRP | v0_wide | turn | Ks7h2d2c | 515 | 760 | 0.19 | 0.10 | 5 | Check Bet(413) Bet(825) Bet(1250) Bet(1875) |
| 100bb_SRP | v0_wide | river | Ks7h2d2c3d | 507 | 743 | 0.00 | 0.00 | 0 | Check Bet(957) Bet(1914) Bet(2900) Bet(4350) |

### Flop-tree memory across 20 flops (200bb SRP, menu v1, mem16 GB)

| board | mem16 GB | mem32 GB |
|---|---:|---:|
| Ks7h2d | 21.53 | 42.52 |
| Ah8s3c | 21.24 | 41.95 |
| Qd9c4s | 21.47 | 42.39 |
| Jh7d2c | 21.91 | 43.27 |
| Tc8h4d | 21.49 | 42.43 |
| 9s6h2c | 21.94 | 43.34 |
| 7d5c2h | 22.25 | 43.95 |
| As5h5d | 13.52 | 26.69 |
| KdKc6h | 12.98 | 25.61 |
| 8h8s3d | 13.56 | 26.77 |
| Jc9c5c | 6.20 | 12.24 |
| Th9h6h | 6.15 | 12.14 |
| Qs8s2s | 6.22 | 12.29 |
| KhQhJd | 12.61 | 24.89 |
| Ts9s8c | 12.80 | 25.28 |
| 6d5s4h | 22.18 | 43.82 |
| AcKd9s | 20.32 | 40.10 |
| Jd3c3h | 14.04 | 27.73 |
| 2s2d7c | 14.16 | 27.97 |
| Ac9d4h | 21.15 | 41.75 |

min 6.15 GB, median 17.24 GB, max 22.25 GB. Monotone flops are the smallest (fewer suit-distinct runouts), rainbow flops the largest.

## 2. Solve time (16-bit compression)

Target exploitability 0.5% of the starting pot, max 2,000 iterations, all logical cores. `solve s` is the CFR loop only; `wall s` includes process start, tree build and allocation. `peak RSS` is the process peak resident memory measured by the harness.

| stack | menu | street | n boards | solve s p50 | solve s max | wall s p50 | peak RSS GB p50 | peak RSS GB max | exploitability % p50 |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| 200bb_SRP | v1 | flop | 2 | 340.1 | 416.4 | 341.0 | 9.51 | 12.81 | 0.49 |
| 200bb_SRP | v1_raise_allin | flop | 2 | 139.9 | 233.4 | 140.1 | 1.52 | 2.36 | 0.49 |
| 100bb_SRP | v1 | turn | 5 | 0.3 | 0.4 | 0.3 | 0.03 | 0.03 | 0.39 |
| 100bb_SRP | v1_raise_allin | turn | 5 | 0.1 | 0.2 | 0.2 | 0.02 | 0.02 | 0.47 |
| 200bb_3BP | v1 | turn | 5 | 0.1 | 0.1 | 0.1 | 0.01 | 0.01 | 0.44 |
| 200bb_3BP | v1_raise_allin | turn | 5 | 0.0 | 0.1 | 0.1 | 0.00 | 0.01 | 0.45 |
| 200bb_SRP | v1 | turn | 5 | 0.5 | 0.6 | 0.5 | 0.04 | 0.05 | 0.43 |
| 200bb_SRP | v1_raise_allin | turn | 5 | 0.3 | 0.3 | 0.3 | 0.02 | 0.02 | 0.47 |
| 100bb_SRP | v1 | river | 5 | 0.0 | 0.0 | 0.1 | 0.00 | 0.00 | 0.44 |
| 100bb_SRP | v1_raise_allin | river | 5 | 0.0 | 0.0 | 0.1 | 0.00 | 0.00 | 0.39 |
| 200bb_3BP | v1 | river | 5 | 0.0 | 0.0 | 0.1 | 0.00 | 0.00 | 0.33 |
| 200bb_3BP | v1_raise_allin | river | 5 | 0.0 | 0.0 | 0.1 | 0.00 | 0.00 | 0.33 |
| 200bb_SRP | v1 | river | 5 | 0.0 | 0.0 | 0.1 | 0.00 | 0.00 | 0.43 |
| 200bb_SRP | v1_raise_allin | river | 5 | 0.0 | 0.0 | 0.1 | 0.00 | 0.00 | 0.40 |

### Runs that met the target

| stack | menu | street | board | solve s | wall s | exploitability % | mem16 GB | peak RSS GB | avg equity (first actor) |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| 200bb_SRP | v1 | river | Ks7h2d2c3d | 0.0 | 0.1 | 0.49 | 0.00 | 0.00 | 0.479 |
| 200bb_SRP | v1 | river | Jc9c5c2c3d | 0.0 | 0.1 | 0.43 | 0.00 | 0.00 | 0.507 |
| 200bb_SRP | v1 | river | As5h5d2c3d | 0.0 | 0.1 | 0.36 | 0.00 | 0.00 | 0.487 |
| 200bb_SRP | v1 | river | Ts9s8c2c3d | 0.0 | 0.1 | 0.30 | 0.00 | 0.00 | 0.512 |
| 200bb_SRP | v1 | river | Qd9c4s2c3d | 0.0 | 0.1 | 0.46 | 0.00 | 0.00 | 0.494 |
| 200bb_SRP | v1_raise_allin | river | Ks7h2d2c3d | 0.0 | 0.1 | 0.40 | 0.00 | 0.00 | 0.479 |
| 200bb_SRP | v1_raise_allin | river | Jc9c5c2c3d | 0.0 | 0.1 | 0.38 | 0.00 | 0.00 | 0.507 |
| 200bb_SRP | v1_raise_allin | river | As5h5d2c3d | 0.0 | 0.1 | 0.37 | 0.00 | 0.00 | 0.487 |
| 200bb_SRP | v1_raise_allin | river | Ts9s8c2c3d | 0.0 | 0.1 | 0.47 | 0.00 | 0.00 | 0.512 |
| 200bb_SRP | v1_raise_allin | river | Qd9c4s2c3d | 0.0 | 0.1 | 0.50 | 0.00 | 0.00 | 0.494 |
| 100bb_SRP | v1 | river | Ks7h2d2c3d | 0.0 | 0.1 | 0.45 | 0.00 | 0.00 | 0.479 |
| 100bb_SRP | v1 | river | Jc9c5c2c3d | 0.0 | 0.1 | 0.39 | 0.00 | 0.00 | 0.507 |
| 100bb_SRP | v1 | river | As5h5d2c3d | 0.0 | 0.1 | 0.34 | 0.00 | 0.00 | 0.487 |
| 100bb_SRP | v1 | river | Ts9s8c2c3d | 0.0 | 0.1 | 0.44 | 0.00 | 0.00 | 0.512 |
| 100bb_SRP | v1 | river | Qd9c4s2c3d | 0.0 | 0.1 | 0.49 | 0.00 | 0.00 | 0.494 |
| 100bb_SRP | v1_raise_allin | river | Ks7h2d2c3d | 0.0 | 0.1 | 0.48 | 0.00 | 0.00 | 0.479 |
| 100bb_SRP | v1_raise_allin | river | Jc9c5c2c3d | 0.0 | 0.1 | 0.41 | 0.00 | 0.00 | 0.507 |
| 100bb_SRP | v1_raise_allin | river | As5h5d2c3d | 0.0 | 0.1 | 0.38 | 0.00 | 0.00 | 0.487 |
| 100bb_SRP | v1_raise_allin | river | Ts9s8c2c3d | 0.0 | 0.1 | 0.39 | 0.00 | 0.00 | 0.512 |
| 100bb_SRP | v1_raise_allin | river | Qd9c4s2c3d | 0.0 | 0.1 | 0.37 | 0.00 | 0.00 | 0.494 |
| 200bb_3BP | v1 | river | Ks7h2d2c3d | 0.0 | 0.1 | 0.29 | 0.00 | 0.00 | 0.649 |
| 200bb_3BP | v1 | river | Jc9c5c2c3d | 0.0 | 0.1 | 0.39 | 0.00 | 0.00 | 0.560 |
| 200bb_3BP | v1 | river | As5h5d2c3d | 0.0 | 0.1 | 0.30 | 0.00 | 0.00 | 0.540 |
| 200bb_3BP | v1 | river | Ts9s8c2c3d | 0.0 | 0.1 | 0.33 | 0.00 | 0.00 | 0.506 |
| 200bb_3BP | v1 | river | Qd9c4s2c3d | 0.0 | 0.1 | 0.40 | 0.00 | 0.00 | 0.575 |
| 200bb_3BP | v1_raise_allin | river | Ks7h2d2c3d | 0.0 | 0.1 | 0.29 | 0.00 | 0.00 | 0.649 |
| 200bb_3BP | v1_raise_allin | river | Jc9c5c2c3d | 0.0 | 0.1 | 0.39 | 0.00 | 0.00 | 0.560 |
| 200bb_3BP | v1_raise_allin | river | As5h5d2c3d | 0.0 | 0.1 | 0.30 | 0.00 | 0.00 | 0.540 |
| 200bb_3BP | v1_raise_allin | river | Ts9s8c2c3d | 0.0 | 0.1 | 0.33 | 0.00 | 0.00 | 0.506 |
| 200bb_3BP | v1_raise_allin | river | Qd9c4s2c3d | 0.0 | 0.1 | 0.40 | 0.00 | 0.00 | 0.575 |
| 200bb_SRP | v1 | turn | Ks7h2d2c | 0.5 | 0.6 | 0.41 | 0.03 | 0.04 | 0.495 |
| 200bb_SRP | v1 | turn | Jc9c5c2c | 0.3 | 0.3 | 0.44 | 0.02 | 0.03 | 0.507 |
| 200bb_SRP | v1 | turn | As5h5d2c | 0.5 | 0.5 | 0.41 | 0.03 | 0.04 | 0.520 |
| 200bb_SRP | v1 | turn | Ts9s8c2c | 0.4 | 0.5 | 0.43 | 0.02 | 0.04 | 0.516 |
| 200bb_SRP | v1 | turn | Qd9c4s2c | 0.6 | 0.7 | 0.44 | 0.03 | 0.05 | 0.503 |
| 200bb_SRP | v1_raise_allin | turn | Ks7h2d2c | 0.3 | 0.3 | 0.47 | 0.01 | 0.02 | 0.495 |
| 200bb_SRP | v1_raise_allin | turn | Jc9c5c2c | 0.2 | 0.2 | 0.47 | 0.00 | 0.01 | 0.507 |
| 200bb_SRP | v1_raise_allin | turn | As5h5d2c | 0.3 | 0.3 | 0.49 | 0.01 | 0.02 | 0.520 |
| 200bb_SRP | v1_raise_allin | turn | Ts9s8c2c | 0.2 | 0.3 | 0.47 | 0.01 | 0.02 | 0.516 |
| 200bb_SRP | v1_raise_allin | turn | Qd9c4s2c | 0.3 | 0.4 | 0.50 | 0.01 | 0.02 | 0.503 |
| 100bb_SRP | v1 | turn | Ks7h2d2c | 0.3 | 0.3 | 0.39 | 0.02 | 0.03 | 0.495 |
| 100bb_SRP | v1 | turn | Jc9c5c2c | 0.2 | 0.3 | 0.39 | 0.01 | 0.02 | 0.507 |
| 100bb_SRP | v1 | turn | As5h5d2c | 0.3 | 0.4 | 0.38 | 0.02 | 0.03 | 0.520 |
| 100bb_SRP | v1 | turn | Ts9s8c2c | 0.2 | 0.3 | 0.41 | 0.02 | 0.03 | 0.516 |
| 100bb_SRP | v1 | turn | Qd9c4s2c | 0.4 | 0.4 | 0.40 | 0.02 | 0.03 | 0.503 |
| 100bb_SRP | v1_raise_allin | turn | Ks7h2d2c | 0.1 | 0.2 | 0.50 | 0.01 | 0.02 | 0.495 |
| 100bb_SRP | v1_raise_allin | turn | Jc9c5c2c | 0.1 | 0.2 | 0.47 | 0.00 | 0.01 | 0.507 |
| 100bb_SRP | v1_raise_allin | turn | As5h5d2c | 0.1 | 0.2 | 0.47 | 0.01 | 0.02 | 0.520 |
| 100bb_SRP | v1_raise_allin | turn | Ts9s8c2c | 0.1 | 0.2 | 0.44 | 0.01 | 0.02 | 0.516 |
| 100bb_SRP | v1_raise_allin | turn | Qd9c4s2c | 0.2 | 0.3 | 0.48 | 0.01 | 0.02 | 0.503 |
| 200bb_3BP | v1 | turn | Ks7h2d2c | 0.1 | 0.1 | 0.45 | 0.00 | 0.01 | 0.641 |
| 200bb_3BP | v1 | turn | Jc9c5c2c | 0.0 | 0.1 | 0.45 | 0.00 | 0.00 | 0.557 |
| 200bb_3BP | v1 | turn | As5h5d2c | 0.1 | 0.1 | 0.36 | 0.00 | 0.01 | 0.582 |
| 200bb_3BP | v1 | turn | Ts9s8c2c | 0.1 | 0.1 | 0.39 | 0.00 | 0.01 | 0.509 |
| 200bb_3BP | v1 | turn | Qd9c4s2c | 0.1 | 0.1 | 0.44 | 0.00 | 0.01 | 0.585 |
| 200bb_3BP | v1_raise_allin | turn | Ks7h2d2c | 0.0 | 0.1 | 0.42 | 0.00 | 0.00 | 0.641 |
| 200bb_3BP | v1_raise_allin | turn | Jc9c5c2c | 0.0 | 0.1 | 0.46 | 0.00 | 0.00 | 0.557 |
| 200bb_3BP | v1_raise_allin | turn | As5h5d2c | 0.0 | 0.1 | 0.45 | 0.00 | 0.00 | 0.582 |
| 200bb_3BP | v1_raise_allin | turn | Ts9s8c2c | 0.0 | 0.1 | 0.41 | 0.00 | 0.00 | 0.509 |
| 200bb_3BP | v1_raise_allin | turn | Qd9c4s2c | 0.1 | 0.1 | 0.45 | 0.00 | 0.01 | 0.585 |
| 200bb_SRP | v1 | flop | Jc9c5c | 263.9 | 264.6 | 0.48 | 6.20 | 6.22 | 0.521 |
| 200bb_SRP | v1 | flop | Ts9s8c | 416.4 | 417.3 | 0.49 | 12.80 | 12.81 | 0.512 |
| 200bb_SRP | v1_raise_allin | flop | Ks7h2d | 233.4 | 233.7 | 0.50 | 2.34 | 2.36 | 0.499 |
| 200bb_SRP | v1_raise_allin | flop | Jc9c5c | 46.4 | 46.6 | 0.48 | 0.68 | 0.68 | 0.521 |

### Follow-up flop runs (flop policy questions)

Q1: does a 1% target make 200bb flops tractable? Q2: 100bb flops. Q3: 200bb 3-bet-pot flops. Q4: 8 vs 16 threads. The run was stopped after Q1's first board on 2026-10-16 evening when the owner redirected the solver work to the GPU.

| question | stack | board | target % | threads | outcome | solve s | wall s | exploitability % | mem16 GB | peak RSS GB |
|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|
| Q1 200bb SRP rainbow @1% | 200bb_SRP | Ks7h2d | 1.0 | 16 | solved | 583.7 | 585.7 | 0.91 | 21.53 | 21.55 |

## 3. GPU solves (GTOpen CUDA engine, RTX 5070 Ti 16 GB)

GTOpen (`third_party/GTOpen`, commit b69ea07) with `SOLVER_GPU=1`, f32 arenas, DCFR, target 0.5% pot, max 3,000 iterations, same ranges and boards as the CPU runs. Menus differ from v1 where noted because the v1 tree (two flop sizes for both players, 2.5x re-raise chains, all-in always offered) is 9.1M nodes / 44 GB in f32 and does not fit the card; see the config files in `oracle/spike/gpu/`. `solve s` is per board including tree build and upload. nvidia-smi samples whole-card memory for each batch. The peak and baseline use MiB. The solver estimates VRAM in MB. N/A indicates missing data.

| config | board | iterations | exploitability % | solve s | EV OOP / IP (pot share) | measured peak GPU MiB | baseline MiB | estimated VRAM MB |
|---|---|---:|---:|---:|---|---:|---:|---:|
| var_H_r1_oop75_ip3375_t66_r50100.json | Ks7h2d | 160 | 0.410 | 26.2 | 213.6 / 286.4 | 15830.0 | 544.0 | N/A |
| var_H_r1_oop75_ip3375_t66_r50100.json | Jc9c5c | 140 | 0.445 | 11.4 | 231.2 / 268.8 | 15830.0 | 544.0 | N/A |
| var_H_r1_oop75_ip3375_t66_r50100.json | As5h5d | 160 | 0.447 | 25.9 | 236.1 / 263.9 | 15830.0 | 544.0 | N/A |
| var_H_r1_oop75_ip3375_t66_r50100.json | Ts9s8c | 140 | 0.486 | 12.5 | 226.3 / 273.7 | 15830.0 | 544.0 | N/A |
| var_H_r1_oop75_ip3375_t66_r50100.json | Qd9c4s | 140 | 0.432 | 21.2 | 210.6 / 289.4 | 15830.0 | 544.0 | N/A |
| var_I_r2_oop75_ip75_t66_r100.json | Ks7h2d | 240 | 0.452 | 28.8 | 216.8 / 283.2 | 12823.0 | 497.0 | N/A |
| var_I_r2_oop75_ip75_t66_r100.json | Jc9c5c | 180 | 0.472 | 9.5 | 234.2 / 265.8 | 12823.0 | 497.0 | N/A |
| var_I_r2_oop75_ip75_t66_r100.json | As5h5d | 180 | 0.446 | 23.9 | 236.7 / 263.3 | 12823.0 | 497.0 | N/A |
| var_I_r2_oop75_ip75_t66_r100.json | Ts9s8c | 160 | 0.480 | 13.7 | 229.6 / 270.4 | 12823.0 | 497.0 | N/A |
| var_I_r2_oop75_ip75_t66_r100.json | Qd9c4s | 240 | 0.443 | 28.1 | 212.1 / 287.9 | 12823.0 | 497.0 | N/A |
| v1_200bb_3BP_r10.json | Ks7h2d | 200 | 0.481 | 18.5 | 1337.2 / 462.8 | 9831.0 | 515.0 | N/A |
| v1_200bb_3BP_r10.json | Jc9c5c | 240 | 0.460 | 8.6 | 961.5 / 838.5 | 9831.0 | 515.0 | N/A |
| v1_200bb_3BP_r10.json | As5h5d | 220 | 0.435 | 18.6 | 1009.0 / 791.0 | 9831.0 | 515.0 | N/A |
| v1_200bb_3BP_r10.json | Ts9s8c | 200 | 0.419 | 11.4 | 897.5 / 902.5 | 9831.0 | 515.0 | N/A |
| v1_200bb_3BP_r10.json | Qd9c4s | 260 | 0.484 | 26.5 | 1076.7 / 723.3 | 9831.0 | 515.0 | N/A |
| server:v1g_r100 | Ks7h2d | 130 | 0.481 | 11.4 | nan / nan | N/A | N/A | 10025.6 |
| server:v1g_r100 | Qd9c4s | 120 | 0.470 | 10.6 | nan / nan | N/A | N/A | 10001.2 |
| server:v1g | Jc9c5c | 130 | 0.487 | 10.9 | nan / nan | N/A | N/A | 17436.5 |
| server:v1g | Qd9c4s | 130 | 0.476 | 85.8 | nan / nan | N/A | N/A | 17336.7 |

| config | n boards | solve s p50 | solve s max | exploitability % p50 |
|---|---:|---:|---:|---:|
| server:v1g | 2 | 48.3 | 85.8 | 0.48 |
| server:v1g_r100 | 2 | 11.0 | 11.4 | 0.48 |
| v1_200bb_3BP_r10.json | 5 | 18.5 | 26.5 | 0.46 |
| var_H_r1_oop75_ip3375_t66_r50100.json | 5 | 21.2 | 26.2 | 0.45 |
| var_I_r2_oop75_ip75_t66_r100.json | 5 | 23.9 | 28.8 | 0.45 |

### Runs without a confirmed target result

| stack | menu | street | board | outcome | mem16 GB | wall s |
|---|---|---|---|---|---:|---:|
| 200bb_SRP | v1 | flop | Ks7h2d | timeout | 0.00 | 482 |
| 200bb_SRP | v1 | flop | As5h5d | timeout | 0.00 | 481 |
| 200bb_SRP | v1 | flop | Qd9c4s | timeout | 0.00 | 481 |

