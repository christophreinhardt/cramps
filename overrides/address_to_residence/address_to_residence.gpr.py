# Gramps - a GTK+/GNOME based genealogy program
#
# Addon: convert addresses into residence events with manual review.
#

from gramps.version import major_version

register(
    TOOL,
    id="AddressToResidence",
    name=_("Address to Residence Events"),
    description=_("Convert addresses into residence events with manual review."),
    version="0.1.0",
    gramps_target_version=major_version,
    status=STABLE,
    fname="address_to_residence.py",
    toolclass="Tool",
    optionclass="Options",
    tool_modes=[TOOL_MODE_GUI],
)

