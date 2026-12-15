# NCP 2 arms: results-6 against results-2

Exploratory (PROTOCOL-3.md, section 6). Statistic: the median of the three block medians, in µs; range: the smallest to the largest block median. A ratio below 1 means that the later SDKs are faster.

| Configuration | results-2 | results-6 | Ratio | Ranges overlap |
| --- | ---: | ---: | ---: | --- |
| `ncp2-python-python-pipe-n0` | 38.8 | 34.5 | 0.89 | yes |
| `ncp2-python-python-pipe-n127` | 49.2 | 58.5 | 1.19 | no |
| `ncp2-python-python-pipe-n1788` | 67.2 | 76.3 | 1.13 | yes |
| `ncp2-python-python-pipe-n87381` | 909 | 866 | 0.95 | no |
| `ncp2-python-python-pipe-nocheck-n0` | 37.2 | 38.8 | 1.04 | yes |
| `ncp2-python-python-pipe-nocheck-n127` | 47.9 | 61.9 | 1.29 | no |
| `ncp2-python-python-pipe-nocheck-n1788` | 57.4 | 62.9 | 1.10 | yes |
| `ncp2-python-python-pipe-nocheck-n87381` | 565 | 537 | 0.95 | no |
| `ncp2-python-python-tcp-n0` | 48.4 | 47.8 | 0.99 | yes |
| `ncp2-python-python-tcp-n127` | 59.8 | 67.2 | 1.12 | no |
| `ncp2-python-python-tcp-n1788` | 85.4 | 84.4 | 0.99 | yes |
| `ncp2-python-python-tcp-n87381` | 920 | 899 | 0.98 | yes |
| `ncp2-python-python-unix-n0` | 38.9 | 34.9 | 0.90 | yes |
| `ncp2-python-python-unix-n127` | 57.2 | 61 | 1.07 | yes |
| `ncp2-python-python-unix-n1788` | 70.2 | 75.4 | 1.07 | yes |
| `ncp2-python-python-unix-n87381` | 759 | 763 | 1.01 | yes |
| `ncp2-python-rust-pipe-n0` | 19.2 | 19.6 | 1.02 | yes |
| `ncp2-python-rust-pipe-n127` | 28.3 | 29.4 | 1.04 | yes |
| `ncp2-python-rust-pipe-n1788` | 44 | 45.1 | 1.03 | yes |
| `ncp2-python-rust-pipe-n87381` | 894 | 901 | 1.01 | yes |
| `ncp2-rust-python-pipe-n0` | 19.6 | 19.9 | 1.01 | yes |
| `ncp2-rust-python-pipe-n127` | 28.2 | 26.7 | 0.95 | yes |
| `ncp2-rust-python-pipe-n1788` | 48 | 43 | 0.90 | yes |
| `ncp2-rust-python-pipe-n87381` | 885 | 863 | 0.98 | yes |
| `ncp2-rust-rust-pipe-n0` | 9 | 9.67 | 1.07 | no |
| `ncp2-rust-rust-pipe-n127` | 13.9 | 14.9 | 1.07 | yes |
| `ncp2-rust-rust-pipe-n1788` | 32.5 | 33 | 1.02 | no |
| `ncp2-rust-rust-pipe-n87381` | 918 | 912 | 0.99 | yes |
| `ncp2-rust-rust-pipe-nocheck-n0` | 9.04 | 9.58 | 1.06 | yes |
| `ncp2-rust-rust-pipe-nocheck-n127` | 12.9 | 14 | 1.08 | no |
| `ncp2-rust-rust-pipe-nocheck-n1788` | 23.7 | 24.5 | 1.03 | no |
| `ncp2-rust-rust-pipe-nocheck-n87381` | 530 | 543 | 1.02 | yes |
| `ncp2-rust-rust-tcp-n0` | 27 | 25.2 | 0.94 | yes |
| `ncp2-rust-rust-tcp-n127` | 30.8 | 30.8 | 1.00 | yes |
| `ncp2-rust-rust-tcp-n1788` | 51.1 | 51.5 | 1.01 | yes |
| `ncp2-rust-rust-tcp-n87381` | 1.01e+03 | 964 | 0.95 | yes |
| `ncp2-rust-rust-unix-n0` | 9.46 | 10.2 | 1.08 | no |
| `ncp2-rust-rust-unix-n127` | 14.1 | 15.5 | 1.10 | yes |
| `ncp2-rust-rust-unix-n1788` | 33 | 33.6 | 1.02 | no |
| `ncp2-rust-rust-unix-n87381` | 872 | 823 | 0.94 | no |
