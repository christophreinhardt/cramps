"""GeoPerson: geocode missing Residence places."""

from __future__ import annotations

import logging
import sys

import gi
from gi.repository import GObject
from gi.repository import Gtk
import json
import time
import urllib.parse
import urllib.request

from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db import DbTxn
from gramps.gen.lib import EventType
from gramps.plugins.view.geoperson import GeoPerson
from gramps.gui.managedwindow import ManagedWindow
from gramps.gui.plug import tool

LOG = logging.getLogger("geoperson_residence_geocode")
_ = glocale.translation.sgettext

try:
    gi.require_version("GeocodeGlib", "1.0")
    from gi.repository import GeocodeGlib

    GEOCODEGLIB = True
except Exception:
    GEOCODEGLIB = False

_backend = None
_MAX_GEOCODE_PER_RUN = 25
_HTTP_DELAY_SEC = 1.0
_DEBUG = True


class Options(tool.ToolOptions):
    def __init__(self, name, person_id=None):
        tool.ToolOptions.__init__(self, name, person_id)


def load_on_reg(_dbstate, _uistate, _plugin):
    if getattr(sys, "_geoperson_residence_geocode_loaded", False):
        return
    sys._geoperson_residence_geocode_loaded = True
    _patch_geoperson_createmap()
    _patch_geoperson_menu()
    LOG.info("geoperson_residence_geocode loaded and patched GeoPerson")


def _patch_geoperson_createmap():
    original = GeoPerson._createmap

    def _patched_createmap(self, active, _orig=original):
        try:
            _geocode_missing_residence_places(self)
        except Exception:
            LOG.exception("Failed to geocode Residence places")
        return _orig(self, active)

    GeoPerson._createmap = _patched_createmap


def _patch_geoperson_menu():
    original = GeoPerson.add_specific_menu

    def _patched_add_specific_menu(self, menu, event, lat, lon, _orig=original):
        try:
            _orig(self, menu, event, lat, lon)
        except Exception:
            pass
        menu.append(Gtk.SeparatorMenuItem())
        item = Gtk.MenuItem(label=_("Run Residence Geocode (debug)"))
        item.connect("activate", _run_debug_geocode, self)
        item.show()
        menu.append(item)

    GeoPerson.add_specific_menu = _patched_add_specific_menu


def _run_debug_geocode(_menuitem, view):
    try:
        _geocode_missing_residence_places(view)
    except Exception:
        LOG.exception("Debug geocode failed")


def _geocode_missing_residence_places(view):
    if not GEOCODEGLIB:
        if not getattr(view, "_residence_geocode_http_warned", False):
            view._residence_geocode_http_warned = True
            LOG.warning("GeocodeGlib not available; falling back to HTTP geocoding")
    db = view.dbstate.db
    if db.readonly:
        return

    person_handle = view.uistate.get_active("Person")
    if not person_handle:
        return
    person = db.get_person_from_handle(person_handle)
    if not person:
        return

    geocoded = getattr(view, "_residence_geocode_count", 0)
    total_res = 0
    missing = 0
    geocoded = getattr(view, "_residence_geocode_count", 0)
    sample_title = ""
    for event_ref in person.get_event_ref_list():
        if not event_ref:
            continue
        event = db.get_event_from_handle(event_ref.ref)
        if not event or event.get_type() != EventType.RESIDENCE:
            continue
        total_res += 1
        place_handle = event.get_place_handle()
        if not place_handle:
            continue
        place = db.get_place_from_handle(place_handle)
        if not place:
            continue
        if _place_has_coords(place):
            continue
        missing += 1
        if not sample_title:
            sample_title = (place.get_title() or "").strip()
        if geocoded >= _MAX_GEOCODE_PER_RUN:
            return
        if _try_geocode_place(db, place):
            geocoded += 1
            view._residence_geocode_count = geocoded

    if _DEBUG:
        _show_debug_dialog(
            view,
            total_res=total_res,
            missing=missing,
            geocoded=geocoded,
            sample_title=sample_title,
        )


def _place_has_coords(place):
    lat = place.get_latitude()
    lon = place.get_longitude()
    return bool(lat and lon)


def _get_backend():
    global _backend
    if _backend is None:
        if not GEOCODEGLIB:
            return None
        try:
            _backend = GeocodeGlib.Nominatim.get_gnome()
        except Exception:
            _backend = GeocodeGlib.Nominatim.new("gramps")
    return _backend


def _try_geocode_place(db, place):
    title = (place.get_title() or "").strip()
    if not title:
        return False
    try:
        backend = _get_backend()
        if backend is None:
            return _http_fallback_geocode(db, place, title)
        val = GObject.Value()
        val.init(GObject.TYPE_STRING)
        val.set_string(title)
        params = {"q": val}
        results = backend.forward_search(params, None)
        if not results:
            return _http_fallback_geocode(db, place, title)
        loc = _extract_location(results[0])
        if not loc:
            return _http_fallback_geocode(db, place, title)
        lat = loc.get_latitude()
        lon = loc.get_longitude()
        if lat is None or lon is None:
            return _http_fallback_geocode(db, place, title)
        return _commit_place_coords(db, place, lat, lon)
    except Exception:
        LOG.exception("Geocode failed for place: %s", title)
        return _http_fallback_geocode(db, place, title)


def _extract_location(result):
    try:
        return result.get_location()
    except Exception:
        pass
    try:
        return result.location
    except Exception:
        pass
    try:
        return result.get_property("location")
    except Exception:
        pass
    return None


def _http_fallback_geocode(db, place, title):
    try:
        time.sleep(_HTTP_DELAY_SEC)
        query = urllib.parse.urlencode(
            {
                "q": title,
                "format": "json",
                "limit": 1,
            }
        )
        url = "https://nominatim.openstreetmap.org/search?" + query
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "GrampsGeoPerson/0.1 (geoperson residence geocode)",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if not data:
            return False
        lat = data[0].get("lat")
        lon = data[0].get("lon")
        if lat is None or lon is None:
            return False
        return _commit_place_coords(db, place, lat, lon)
    except Exception:
        LOG.exception("HTTP geocode failed for place: %s", title)
        return False


def _commit_place_coords(db, place, lat, lon):
    place.set_latitude(str(lat))
    place.set_longitude(str(lon))
    with DbTxn(_("Geocode place"), db) as trans:
        db.commit_place(place, trans)
    return True


def _show_debug_dialog(view, total_res, missing, geocoded, sample_title):
    try:
        parent = getattr(view.uistate, "window", None)
    except Exception:
        parent = None
    msg = (
        "Residence events: {total}\n"
        "Missing coords: {missing}\n"
        "Geocoded this run: {geocoded}\n"
        "Sample place title: {sample}"
    ).format(
        total=total_res,
        missing=missing,
        geocoded=geocoded,
        sample=sample_title or "-",
    )
    dialog = Gtk.MessageDialog(
        transient_for=parent,
        modal=True,
        message_type=Gtk.MessageType.INFO,
        buttons=Gtk.ButtonsType.OK,
        text="GeoPerson Residence Geocode Debug",
    )
    dialog.format_secondary_text(msg)
    dialog.run()
    dialog.destroy()


class GeoPersonResidenceGeocodeTool(tool.Tool, ManagedWindow):
    def __init__(self, dbstate, user, options_class, name, callback=None):
        self.dbstate = dbstate
        self.uistate = user.uistate
        self.callback = callback
        tool.Tool.__init__(self, dbstate, options_class, name)
        ManagedWindow.__init__(self, self.uistate, [], self.__class__)
        win = Gtk.Window(title=_("GeoPerson Residence Geocode (Run)"))
        win.set_default_size(360, 80)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        box.set_margin_start(10)
        box.set_margin_end(10)
        box.pack_start(Gtk.Label(label=_("Running geocode...")), False, False, 0)
        win.add(box)
        win.show_all()
        self.set_window(win, None, _("GeoPerson Residence Geocode (Run)"))
        self.show()

        _patch_geoperson_createmap()
        _patch_geoperson_menu()
        dummy = _DummyView(self.dbstate, self.uistate)
        _geocode_missing_residence_places(dummy)

        try:
            win.destroy()
        except Exception:
            pass
        self.close()


class _DummyView:
    def __init__(self, dbstate, uistate):
        self.dbstate = dbstate
        self.uistate = uistate
        self._residence_geocode_count = 0
        self._residence_geocode_http_warned = False
