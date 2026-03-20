# Gramps - a GTK+/GNOME based genealogy program
#
# User override: press Enter in any editor entry to trigger OK.
#

from gramps.version import major_version

register(
    GENERAL,
    id="editorsenterok",
    name=_("Editors Enter = OK"),
    description=_("Pressing Enter in editor fields triggers OK."),
    version="0.1.0",
    gramps_target_version=major_version,
    status=STABLE,
    fname="editorsenterok.py",
    load_on_reg=True,
)

