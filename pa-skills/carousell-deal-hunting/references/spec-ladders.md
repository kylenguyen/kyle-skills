# Spec ladders — what the market looked like

Reference points for judging a listing at a glance. They are **not targets or thresholds**: Carousell prices move with
the DRAM spot market and launch cycles, so re-derive the comparable set inside every scan and date it. Use this file
only to sanity-check whether a live price is plausible, or to explain "25% under like-for-like" to Kyle.

## Mini PCs (snapshot, Nov 2026, Singapore)

| class | typical complete price |
|---|---|
| N100 / N150 box, 12-16GB, 500GB-1TB | S$400-440 new |
| ex-corporate HP/Lenovo/Dell tiny or micro, i5 6th-7th gen, 8GB/256GB | S$190-270 |
| ex-corporate tiny, i5-10th gen, 16GB | S$600 |
| AMD 6600H/6800U, 16GB/512GB | S$600-800 |
| AMD 8745H/7840HS/8845HS, 16GB/512GB | S$430-630 |
| barebone (no RAM/SSD/OS), GMKtec 3500U / 7840HS / 8845HS | S$215 / 420 / 560 |
| barebone ASUS NUC, Ultra 7 | S$858 |
| UM890 Pro 8945HS 32GB/1TB | S$899 |

Worked barebone trap: a "Minisforum UM870 Slim 8745H + 500GB SSD, S$426" reads like a steal against a 16GB/512GB
8745HS at S$629, but the description says "listing price is without RAM" - +24GB brings it to S$736, and 2x16GB to
S$868. Always complete a barebone (RAM + SSD + OS licence) before comparing it to a finished unit.

Another shape to expect: a machine that is complete except one part ("+ 500GB NVMe, RAM not included"). Price the
missing part from the same scan's RAM prices, not from retail.

## RAM (snapshot, Nov 2026, Singapore)

| class | typical price | per GB |
|---|---|---|
| DDR4 SODIMM 8GB (2133-3200) | S$35-50 | ~4.4-6.2 |
| DDR4 SODIMM 16GB single or 2x8 | S$75-110 | ~4.7-6.9 |
| DDR4 SODIMM 32GB (2x16) | S$180-190 | ~5.6-5.9 |
| DDR5 SODIMM 8GB (5600) | S$88-99 | ~11-12 |
| DDR5 SODIMM 16GB (4800 single / 2x8) | S$165-260 | ~10-16 |
| DDR5 SODIMM 32GB (2x16) | S$450+ | ~14+ |
| DDR5 UDIMM 32GB (2x16) 6000 CL30 | ~S$199 at the low end | ~6.2 |

DDR5 runs roughly 2.5-3x DDR4 per GB, so a DDR5 listing that prices like DDR4 is either a typo, a per-stick price, or
bait. Speed tiers matter within a generation: 2133/2400 DDR4 is a different product from 3200, and 4800 DDR5 from
5600/6000 - a 2133 kit is only a bargain against other 2133 kits unless the discount covers the downgrade.

## MacBook Air (snapshot, 14 Nov 2026, Singapore)

Apple SG list: 13" Air M5 from S$1,899, 15" Air M5 from S$2,199.

| class | live Carousell floor |
|---|---|
| 15" M4, 16/256, used, no warranty | S$1,150-1,432 (a 17-20% spread, not 25) |
| 15" M4, 16/256, warranty left | S$1,499 |
| 15" M4, 16/512 | S$1,450-1,549 |
| 15" M4, 24/512 + AppleCare to 2028 | S$1,950 |
| 15" M4, 32/256 + AppleCare to 2028 | S$1,899 |
| 15" M5, 16/256-512, brand new/sealed | S$1,900-2,099 (11-14% under the S$2,199 list) |
| 15" M5, 24/512 renewed | S$2,098 |
| 15" M2 / M3, 8/256 | S$850-1,300 |

Used M-series Air pricing is tight at the floor: a 15% gap is already notable, and a genuine 25% gap usually means
no warranty plus a battery in the 80s, or a bait listing. Judge RAM/SSD tier first - a 16/256 M4 at S$1,399 is not
comparable with a 24/512 M5 at S$1,950.

## Reading a price against the ladder

- More than ~25-30% under the cheapest live like-for-like: candidate, verify on the PDP.
- 10-25% under: near miss, report the arithmetic in one line, do not headline it.
- More than ~50% under, or under every rung by a wide margin: bait test first (per-stick, barebone, multi-variant,
  price anecdote, dead unit, zero-review account).
