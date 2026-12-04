# Watchlist categories

The searches below are the ones `carousell_sweep.py --category <name>` runs, in order, until the category has
5 searches and 50 fresh listings (Kyle's minimum). They live in `scripts/carousell_deal.py` (`CATEGORIES`); this
file explains them. A new category is a repo change (tell Kyle); a one-off item is `--query` on a sweep.

Brand and model searches pay: the generic search surfaces fresh private sellers, the model search returns a
tight comparable set. Search words AND-match, so keep each search to two or three words.

## minipc — Mini PC

Every kind, not one spec (Kyle): N100/N150/N305 fanless boxes, ex-corporate tiny/micro desktops
(ThinkCentre Tiny, OptiPlex Micro, EliteDesk/ProDesk Mini, 6th-14th gen i5/i7), AMD 5500U-8945HS and AI 9 boxes,
Intel NUC and clones, Minisforum / Beelink / GMKtec / Aoostar.

Searches: `mini pc`, `minisforum`, `beelink`, `gmktec`, `thinkcentre tiny`, `optiplex micro`, `elitedesk mini`,
`intel nuc`.

Like-for-like: same CPU (model number, or Intel tier + generation: an i5-8500T is `i5-8th`), same RAM GB, same
SSD tier (500 and 512 GB are one tier), and complete vs barebone. A barebone is compared only after adding the
same sweep's prices for RAM, an SSD and a Windows licence. Not mini PCs: mini-ITX builds, servers, cases,
eGPU docks, and anything else "mini" (albums, toys, dashcams).

## macbook — MacBook Air 15" M4/M5

The 15.3" Air with an M4 or M5. There has been no 15" MacBook Pro since 2021: a "15-inch MacBook Pro" is a 2019 or
older Intel machine (the board flags it `INTEL?`). 13" Air and 14"/16" Pro M4/M5 count only as context when no 15"
of the same chip is live, labelled as a different size.

Searches: `macbook air 15 m4`, `macbook air 15 m5`, `macbook air 15`, `macbook air m4`, `macbook air m5`,
`macbook air 15 inch`, `macbook m4`.

Like-for-like: line (Air/Pro), screen size, chip, RAM GB (16 base / 24 / 32), SSD (256 base / 512 / 1TB). RAM and
SSD swing the price more than the chip. On the PDP also record warranty or AppleCare left, battery cycle count,
and whether box and charger are included. Accessories (cases, sleeves, chargers alone) are dropped.

## ddr5 — DDR5 SODIMM (laptop RAM)

Searches: `ddr5 sodimm`, `ddr5 laptop ram`, `ddr5 notebook ram`, `ddr5 5600 sodimm`, `ddr5 4800 sodimm`,
`ddr5 32gb laptop`, `ddr5 16gb laptop`.

Like-for-like: total GB counting kits (2x16GB = 32GB), and form factor: CSODIMM/CAMM is not plain SODIMM, desktop
DIMM and ECC/RDIMM server sticks are off-category. Speed is shown, not grouped: 4800 vs 5600 vs 6400 matters, so
a cheap 4800 stick is a deal only if the gap covers the downgrade. Laptops and mini PCs that merely list their
DDR5 RAM are off-category.

## ddr4 — DDR4 SODIMM (laptop RAM)

Searches: `ddr4 sodimm`, `ddr4 laptop ram`, `16gb ddr4 laptop`, `8gb ddr4 laptop`, `32gb ddr4 sodimm`,
`ddr4 3200 sodimm`, `ddr4 2666 sodimm`.

Like-for-like as DDR5. 2133/2400 is a different product from 3200. A 2x8 kit is worth about 10% over two loose
8GB sticks.
