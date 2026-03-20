# Gramps - a GTK+/GNOME based genealogy program
#
# Gramplet: geocode all places and save coordinates.
#

from gramps.version import major_version
from gramps.gen.const import GRAMPS_LOCALE as glocale

_ = glocale.translation.gettext

register(
    GRAMPLET,
    id="PlaceGeocodeGramplet",
    name=_("Geocode Places"),
    description=_("Geocode all places and save missing coordinates."),
    version="0.1.0",
    gramps_target_version=major_version,
    status=STABLE,
    fname="place_geocode_gramplet.py",
    height=260,
    gramplet="PlaceGeocodeGramplet",
    gramplet_title=_("Geocode Places"),
)
