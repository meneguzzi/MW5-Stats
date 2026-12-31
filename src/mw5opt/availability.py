"""What --year leaves out, and warnings about requests that do not fit the year.

The years come from the game data: the IntroDate of weapons and heat sinks and the YearAvailable of armor and
structure. Mechs have no date, but the equipment a mech comes with tells when it cannot have existed yet.
An explicit request (--heatsinks double) and the mech's own heat sinks win over the year, with a warning.
"""
from . import model
from .heatsinks import HS_NAME

HS_YEAR = {'Single': 2022, 'Double': 3040, 'Double.Clan': 3040}   # IntroDate of the game's heat-sink assets
CLAN_INVASION = 3049    # before it, Clan equipment does not fit an Inner Sphere campaign


def in_year(w, year):
    """Whether weapon record w is available in `year`; no year, or a weapon without a date, passes."""
    return year is None or w['year'] is None or w['year'] <= year


def heatsink_types(arg, types, year, chassis):
    """The heat-sink `types` of --heatsinks `arg` to use in `year`: 'mixed' leaves out types that come later,
    unless the chassis comes with them; any other value names its types explicitly and keeps them."""
    if year is None or arg != 'mixed':
        return types
    return [t for t in types if HS_YEAR[t] <= year or t == chassis]


def stock_years(mech):
    """{equipment name: year} for the dated equipment that the mech comes with: its heat-sink type, armor,
    structure and stock weapons."""
    out = {HS_NAME[mech['heatsink']] + ' heat sinks': HS_YEAR[mech['heatsink']]} if mech['heatsink'] in HS_YEAR else {}
    out.update(model.stock_equipment_years(mech))
    return out


def warnings(mech, stock, year, arg, types, weapons):
    """The inconsistencies between `year` and the mech, the heat sinks in use and the weapons, as text.
    stock: stock_years(mech); types: the heat-sink types in use; weapons: the records the search may use."""
    if year is None:
        return []
    out = []
    late = sorted(((y, n) for n, y in stock.items() if y and y > year), reverse=True)
    if late:
        shown = ', '.join(f'{n} ({y})' for y, n in late[:4]) + (f' and {len(late) - 4} more' if len(late) > 4 else '')
        out.append(f"{mech['key']} comes with equipment from after {year}, so the mech is probably not available "
                   f'then: {shown}')
    for t in types:
        if HS_YEAR[t] > year:
            why = 'the mech comes with them' if t == mech['heatsink'] else f'--heatsinks {arg} asks for them'
            out.append(f'{HS_NAME[t]} heat sinks appear in {HS_YEAR[t]}, after {year}; using them because {why}')
    if year < CLAN_INVASION and any(w['techbase'] == 'Clan' for w in weapons):
        out.append(f'--year barely restricts Clan weapons, because the game data dates most of them to 2300; the '
                   f'Clans reach the Inner Sphere in {CLAN_INVASION}')
    return out
