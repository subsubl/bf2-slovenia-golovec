# -*- coding: utf-8 -*-
# pylint: disable=C0103,C0111,F0401
from game.plugins import (
    plugin,
    limitKit,
    ticketLoss,
    NCOrifleData,
)

kitlimits = [
    plugin(limitKit, team=1, slot=3, kit="RE_LMG_Limited", limit=0.15),
    plugin(limitKit, team=1, slot=5, kit="RE_AntitankAssault_faustnik_Limited", limit=0.20),
    plugin(limitKit, team=2, slot=1, kit="GW_SMGAssault_Limited", limit=0.15),
    plugin(limitKit, team=2, slot=3, kit="GW_LMG_MG42_Limited", limit=0.12),
    plugin(limitKit, team=2, slot=5, kit="GW_AntitankAssault60m_Limited", limit=0.20),
]

tickets_cq = [plugin(ticketLoss, ticketLoss1=20, ticketLoss2=20)]

rifleNCO = [
    plugin(
        NCOrifleData,
        kits=("RE_NCO", "GW_NCO"),
        soldiers=("re_nco_soldier_telogrieka", "gcwhcamo_nco"),
    ),
]

gpm_cq = {
    16: tickets_cq + kitlimits + rifleNCO,
    32: tickets_cq + kitlimits + rifleNCO,
    64: tickets_cq + kitlimits + rifleNCO,
}

gpm_coop = {
    16: tickets_cq + rifleNCO,
    32: tickets_cq + rifleNCO,
    64: tickets_cq + rifleNCO,
}

sp1 = gpm_coop
sp2 = gpm_coop
sp3 = gpm_coop
