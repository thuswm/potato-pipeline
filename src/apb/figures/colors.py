"""The house colours, without matplotlib (spec 13 §3.4).

Kept apart from :mod:`apb.figures.style` so tools that draw without matplotlib (the FE
view, spec 14) use the same colours without loading it.
"""

#: Okabe-Ito colours: distinguishable for colour-blind readers and in grey print.
#: Yellow is last, it is weak on white paper.
COLORS: tuple[str, ...] = (
    "#0072B2",  # blue
    "#E69F00",  # orange
    "#009E73",  # bluish green
    "#D55E00",  # vermillion
    "#56B4E9",  # sky blue
    "#CC79A7",  # reddish purple
    "#000000",  # black
    "#F0E442",  # yellow
)
