"""Facts about US states: their names, and the ZIP codes they use."""

STATE_NAMES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
    "district of columbia": "DC", "florida": "FL", "georgia": "GA", "hawaii": "HI",
    "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "puerto rico": "PR", "rhode island": "RI",
    "south carolina": "SC", "south dakota": "SD", "tennessee": "TN", "texas": "TX",
    "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}

# First three ZIP digits used by each state.
STATE_ZIPS = {
    "AL": "350-369", "AK": "995-999", "AZ": "850-865", "AR": "716-729 755",
    "CA": "900-961", "CO": "800-816", "CT": "060-069", "DC": "200-205",
    "DE": "197-199", "FL": "320-349", "GA": "300-319 398-399", "HI": "967-968",
    "IA": "500-528", "ID": "832-838", "IL": "600-629", "IN": "460-479",
    "KS": "660-679", "KY": "400-427", "LA": "700-714", "MA": "010-027 055",
    "MD": "206-219", "ME": "039-049", "MI": "480-499", "MN": "550-567",
    "MO": "630-658", "MS": "386-397", "MT": "590-599", "NC": "269-289",
    "ND": "580-588", "NE": "680-693", "NH": "030-039", "NJ": "070-089",
    "NM": "870-884", "NV": "889-898", "NY": "005 063 100-149", "OH": "430-459",
    "OK": "730-749", "OR": "970-979", "PA": "150-196", "PR": "006-009",
    "RI": "028-029", "SC": "290-299", "SD": "570-577", "TN": "370-385",
    "TX": "733 750-799 885", "UT": "840-847", "VA": "201 220-246",
    "VT": "050-059", "WA": "980-994", "WI": "530-549", "WV": "247-268",
    "WY": "820-831",
}


def zip_is_in_state(zip_code: str, state: str) -> bool:
    """Does '75236' belong in 'TX'? Compares only the first three digits."""
    start = zip_code[:3]
    for part in STATE_ZIPS[state].split():
        low, _, high = part.partition("-")
        if low <= start <= (high or low):
            return True
    return False
