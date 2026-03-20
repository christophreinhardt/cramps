# Gramps - a GTK+/GNOME based genealogy program
#
# User override: add a compact birth/death row to the Person editor.
#

from gramps.version import major_version

register(
    GENERAL,
    id="editpersonvitalsrow",
    name=_("EditPerson Vitals Row"),
    description=_("Adds birth/death date and place fields to the Person editor."),
    version="0.1.0",
    gramps_target_version=major_version,
    status=STABLE,
    fname="editpersonvitalsrow.py",
    load_on_reg=True,
)

