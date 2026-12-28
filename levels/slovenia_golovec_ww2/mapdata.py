# -*- coding: utf-8 -*-
# pylint: disable=C0103,C0111,F0401
from game.plugins import (
    plugin,
    limitKit,
    ticketLoss,
    NCOrifleData,
    push,
    teamSPs,
    disableSPs,
)

kitlimits = [
    plugin(limitKit, team=1, slot=3, kit="RE_LMG_Limited", limit=0.15),
    plugin(limitKit, team=1, slot=5, kit="RE_AntitankAssault_faustnik_Limited", limit=0.20),
    plugin(limitKit, team=2, slot=1, kit="GW_SMGAssault_Limited", limit=0.15),
    plugin(limitKit, team=2, slot=3, kit="GW_LMG_MG42_Limited", limit=0.12),
    plugin(limitKit, team=2, slot=5, kit="GW_AntitankAssault60m_Limited", limit=0.20),
]

tickets_push = [plugin(ticketLoss, ticketLoss1=20, ticketLoss2=9999)]

push_chain = [
    plugin(
        push,
        source="CP_64_slovenia_golovec_ww2_partisan_hq",
        target="CP_64_slovenia_golovec_ww2_zadvor",
        attacker=1,
    ),
    plugin(
        push,
        source="CP_64_slovenia_golovec_ww2_zadvor",
        target="CP_64_slovenia_golovec_ww2_zadvor_bridge",
        attacker=1,
    ),
    plugin(
        push,
        source="CP_64_slovenia_golovec_ww2_zadvor_bridge",
        target="CP_64_slovenia_golovec_ww2_vevce_east, CP_64_slovenia_golovec_ww2_papirnica_vevce",
        attacker=1,
    ),
    plugin(
        push,
        source="CP_64_slovenia_golovec_ww2_vevce_east, CP_64_slovenia_golovec_ww2_papirnica_vevce",
        target="CP_64_slovenia_golovec_ww2_vevce_north",
        attacker=1,
    ),
]

spawns = [plugin(teamSPs)]
disable_AI = [plugin(disableSPs)]

rifleNCO = [
    plugin(
        NCOrifleData,
        kits=("RE_NCO", "GW_NCO"),
        soldiers=("re_nco_soldier_telogrieka", "gcwhcamo_nco"),
    ),
]

gpm_cq = {
    16: tickets_push + kitlimits + rifleNCO + push_chain + spawns,
    32: tickets_push + kitlimits + rifleNCO + push_chain + spawns,
    64: tickets_push + kitlimits + rifleNCO + push_chain + spawns,
}

gpm_coop = {
    16: tickets_push + rifleNCO + push_chain + spawns + disable_AI,
    32: tickets_push + rifleNCO + push_chain + spawns + disable_AI,
    64: tickets_push + rifleNCO + push_chain + spawns + disable_AI,
}

sp1 = gpm_coop
sp2 = gpm_coop
sp3 = gpm_coop
