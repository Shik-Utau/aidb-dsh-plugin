"""Read original paired-output MD evidence; no calculation preparation."""
from math import isfinite
import re

TEMPERATURE = re.compile(
    r"^[ \t]*kin\.[ \t]+lattice[ \t]+EKIN_LAT[ \t]*=.*?\(temperature[ \t]+([0-9]+(?:\.[0-9]+)?)[ \t]+K\)",
    re.M,
)
SEED = re.compile(r"^[ \t]*RANDOM_SEED[ \t]*=[ \t]*(\d+)[ \t]+(\d+)[ \t]+(\d+)[ \t]*$", re.M)

def _valid_seed(seed):
    return (
        isinstance(seed, (tuple, list)) and len(seed) == 3
        and all(type(value) is int for value in seed)
        and 0 <= seed[0] < 900_000_000 and 0 <= seed[1] < 1_000_000 and seed[2] >= 0
    )


def _number(value, *, minimum=0, positive=False):
    return type(value) in (int, float) and isfinite(value) and (value > minimum if positive else value >= minimum)



def observed_temperature(section):
    matches = TEMPERATURE.findall(section)
    if len(matches) == 1 and _number(value := float(matches[0])):
        return value
    return None


def md_initial_seed(incar, before_first_integration):
    seed = incar.get("RANDOM_SEED")
    if not _valid_seed(seed):
        return None
    match = SEED.search(before_first_integration)
    return list(seed) if match and tuple(map(int, match.groups())) == tuple(seed) else None
