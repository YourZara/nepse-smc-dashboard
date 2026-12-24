"""Investable universe rules for the SMC watchlist.

Mutual fund schemes are excluded from the scan, the CSV export, snapshots and
the score backtest because the dashboard owner does not trade them. The set
below is every active NEPSE mutual fund scheme as of 2026-12-22, taken from
the exchange's ``/api/nots/security?nonDelisted=true`` security master
(``securityName`` containing Fund / Scheme / Yojana and not a company name
ending in "Limited").

Notes:
- Companies whose tickers merely resemble fund codes are *not* in the set,
  e.g. NMBMF (NMB Microfinance), SWMF (Suryodaya Womi Laghubitta) and
  NFS (Nepal Finance).
- Debentures (e.g. SBID2090) and promoter shares (e.g. HBLPO) are not mutual
  funds and are intentionally left in the universe.
- When NEPSE lists a new mutual fund scheme, add its symbol here. Excluding
  funds can be temporarily disabled for debugging with ``SMC_INCLUDE_FUNDS=1``.
"""
from __future__ import annotations

import os
import re

# Active NEPSE mutual fund schemes (security master as of 2026-12-22).
MUTUAL_FUND_SYMBOLS: frozenset[str] = frozenset({
    "C30MF",    # Citizens Super 30 Mutual Fund
    "CSY",      # Citizens Santulit Yojana
    "GBIMESY2", # Global IME Sammunat Yojana -2
    "GIBF1",    # Global IME Balanced Fund-1
    "GSY",      # Garima Samriddhi Yojana
    "HLICF",    # HLI Large Cap Fund
    "KDBY",     # Kumari Dhanabriddhi Yojana
    "KEF",      # Kumari Equity Fund
    "KSY",      # Kumari Sabal Yojana
    "LVF2",     # Laxmi Value Fund 2
    "MBLEF",    # MBL Equity Fund
    "MMF1",     # Mega Mutual Fund -1
    "MNMF1",    # Muktinath Mutual Fund 1
    "MNMF2",    # Muktinath Mutual Fund 2
    "NBF2",     # NABIL BALANCED FUND-2
    "NBF3",     # Nabil Balanced Fund-3
    "NIBLGF",   # NIBL Growth Fund
    "NIBLSTF",  # NIBL Stable Fund
    "NIBSF2",   # NIBL Samriddhi Fund -2
    "NICBF",    # NIC Asia Balanced Fund
    "NICEF",    # NIC ASIA Equity Opportunity Fund
    "NICFC",    # NIC Asia Flexi CAP Fund
    "NICGF2",   # NIC ASIA Growth Fund-2
    "NICSF",    # NIC Asia Select Fund 30
    "NMBHF2",   # NMB Hybrid Fund L- II
    "NSIF2",    # NMB Sulav Investment Fund - 2
    "NSY",      # Nepal Life Samriddhi Lagani Yojana
    "PRSF",     # Prabhu Smart Fund
    "PSF",      # Prabhu Select Fund
    "RMF1",     # RBB Mutual Fund 1
    "RMF2",     # RBB Mutual Fund 2
    "RSY",      # Reliable Samriddhi Yojana
    "RSY2",     # Reliable Samriddhi Yojana -2
    "SAEF2",    # Sanima Equity Fund-2
    "SAGF",     # Sanima Growth Fund
    "SBCF",     # Sunrise Bluechip Fund
    "SEF",      # Siddhartha Equity Fund
    "SEF2",     # Siddhartha Equity Fund 2
    "SFEF",     # Sunrise Focused Equity Fund
    "SFMF",     # Sunrise First Mutual Fund
    "SIGS2",    # Siddhartha Investment Growth Scheme - 2
    "SIGS3",    # Siddhartha Investment Growth Scheme 3
    "SLCF",     # Sanima Large Cap Fund
})


# Equity tickers that happen to end in P/PO (not promoter shares).
_EQUITY_SUFFIX_EXCEPTIONS = frozenset({"NADEP"})


def classify_symbol(symbol: str) -> str:
    """Best-effort instrument class from the ticker alone.

    Returns ``mutual_fund``, ``promoter``, ``debenture`` or ``equity``.
    Debentures/bonds carry a series number (e.g. SBID2090, PBD93, GBILD84/85);
    promoter shares use the PO/P suffix (e.g. HBLPO, CZBILP). This is a
    labelling aid for optional UI filtering, not a trading classification.
    """
    s = str(symbol).upper()
    if s in MUTUAL_FUND_SYMBOLS:
        return "mutual_fund"
    if s.endswith(("PO", "P")) and s not in _EQUITY_SUFFIX_EXCEPTIONS:
        return "promoter"
    if re.search(r"\d", s):
        return "debenture"
    return "equity"


def include_funds() -> bool:
    """Debug escape hatch: SMC_INCLUDE_FUNDS=1 keeps mutual funds in the scan."""
    return os.environ.get("SMC_INCLUDE_FUNDS", "").strip().lower() in {"1", "true", "yes"}


def is_mutual_fund(symbol: str) -> bool:
    return str(symbol).upper() in MUTUAL_FUND_SYMBOLS


def filter_universe(symbols, *, include: bool | None = None):
    """Return the symbols/series with mutual funds removed (unless opted in)."""
    keep_funds = include_funds() if include is None else include
    if keep_funds:
        return symbols
    return symbols[~symbols.astype(str).str.upper().isin(MUTUAL_FUND_SYMBOLS)]
