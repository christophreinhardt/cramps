# Gramps - a GTK+/GNOME based genealogy program
#
# User override: add a free-text place input to the Event editor.
#

from gramps.version import major_version

register(
    GENERAL,
    id="editeventplaceinput",
    name=_("EditEvent Place Text Input"),
    description=_("Adds a text field to enter the event place directly."),
    version="0.1.0",
    gramps_target_version=major_version,
    status=STABLE,
    fname="editeventplaceinput.py",
    load_on_reg=True,
)

