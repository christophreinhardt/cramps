# Gramps - a GTK+/GNOME based genealogy program
#
# User override: GeoPerson geocodes missing Residence places.
#

from gramps.version import major_version
from gramps.gen.const import GRAMPS_LOCALE as glocale

_ = glocale.translation.gettext

register(
    GENERAL,
    id="geoperson_residence_geocode",
    name=_("GeoPerson Residence Geocode"),
    description=_(
        "Geocode missing place coordinates for Residence events in GeoPerson "
        "(uses GeocodeGlib if available, otherwise HTTP)."
    ),
    version="0.1.0",
    gramps_target_version=major_version,
    status=STABLE,
    fname="geoperson_residence_geocode.py",
    load_on_reg=True,
)

register(
    TOOL,
    id="GeoPersonResidenceGeocodeTool",
    name=_("GeoPerson Residence Geocode (Run)"),
    description=_("Run Residence geocoding for the active person (debug)."),
    version="0.1.0",
    gramps_target_version=major_version,
    status=STABLE,
    fname="geoperson_residence_geocode.py",
    toolclass="GeoPersonResidenceGeocodeTool",
    optionclass="Options",
    tool_modes=[TOOL_MODE_GUI],
)
