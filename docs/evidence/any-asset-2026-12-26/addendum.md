# Addendum, fixed 2026-12-26 after part A and before any sector fund bar was fetched

Part A: E5 INDUSTRY passed (alpha +4.33% a year, both halves positive); E1 to E4 did not. E5 uses published
portfolios nobody can buy. This tests the same rule in funds that can be bought.

## Part C (judged; two tests, Holm-corrected)
Whole families as they are listed, so that no fund is picked by its record. yfinance adjusted closes to 2025-10-31.
- C1 iShares US sector and industry: IYE IYF IYG IYH IYJ IYK IYM IYR IYT IYW IYZ IAI IAK IAT IEO IEZ IHE IHF IHI ITA ITB
- C2 SPDR: XLB XLE XLF XLI XLK XLP XLU XLV XLY XLRE XLC and XAR XBI XES XHB XHE XHS XME XOP XPH XRT XSD XSW XTL XTN KBE KRE KIE
Rule as E5: best fifth of the eligible funds (10 of 49 rounded: round(n x 10/49), at least 2) by return over sessions 252 to 21
back, equal weight, monthly, traded one session late, 10 bps a dollar. Start: first month with at least 9 eligible funds.
Judged on market-model alpha against SPY, same blocks, draws and seed, two-sided. SHOWN iff Holm p < 0.05 and alpha > 0 in the
full window and in both halves of it (split at 2015-12-31). Known limits: closed funds are missing; industry funds overlap.
Power, stated first: with 20-25 years and about 9% tracking error, an alpha of 3.7% a year has t near 1.9 to 2.0, so
NOT SHOWN is close to an even chance even if the effect is real. The size and sign are therefore reported with the interval.

## Checks of E5 (not judged; looking for an error or a fragile result)
Alpha by decade and for 2000-2025 with its interval; five more sessions of delay; 30 bps a dollar; 3, 5, 15, 20 industries; look-backs of
6 and 9 months; against the equal-weighted 49 industries; after removing Ken French's stock momentum factor; a placebo that ranks
industries at random (200 draws) through the same code.
