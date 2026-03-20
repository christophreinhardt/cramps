"""Gramplet to geocode places and save coordinates."""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

from gi.repository import Gtk, GLib

from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db import DbTxn
from gramps.gen.display.place import displayer as place_displayer
from gramps.gen.plug import Gramplet

_ = glocale.translation.gettext


class PlaceGeocodeGramplet(Gramplet):
    def init(self):
        self._running = False
        self._queue = []
        self._processed = 0
        self._updated = 0
        self._skipped = 0
        self._failed = 0
        self._last_request_ts = 0.0

        try:
            self.gui.WIDGET = self._build_ui()
            self.gui.get_container_widget().remove(self.gui.textview)
            self.gui.get_container_widget().add(self.gui.WIDGET)
            self.gui.WIDGET.show_all()
        except Exception as e:
            fallback = Gtk.Label(label="PlaceGeocodeGramplet error: %s" % e)
            self.gui.get_container_widget().remove(self.gui.textview)
            self.gui.get_container_widget().add(fallback)
            fallback.show()

    def db_changed(self):
        self.main()

    def main(self):
        self._update_status()

    def _build_ui(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)

        opts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.only_missing = Gtk.CheckButton(label=_("Only missing coordinates"))
        self.only_missing.set_active(True)
        opts.pack_start(self.only_missing, False, False, 0)

        self.preview_each = Gtk.CheckButton(label=_("Preview each result"))
        self.preview_each.set_active(False)
        opts.pack_start(self.preview_each, False, False, 0)

        self.delay_spin = Gtk.SpinButton.new_with_range(0.5, 5.0, 0.5)
        self.delay_spin.set_value(1.0)
        opts.pack_start(Gtk.Label(label=_("Delay (s)")), False, False, 0)
        opts.pack_start(self.delay_spin, False, False, 0)

        self.limit_spin = Gtk.SpinButton.new_with_range(1, 10000, 1)
        self.limit_spin.set_value(500)
        opts.pack_start(Gtk.Label(label=_("Max per run")), False, False, 0)
        opts.pack_start(self.limit_spin, False, False, 0)

        box.pack_start(opts, False, False, 0)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.start_btn = Gtk.Button(label=_("Start"))
        self.start_btn.connect("clicked", self._on_start)
        self.stop_btn = Gtk.Button(label=_("Stop"))
        self.stop_btn.connect("clicked", self._on_stop)
        self.stop_btn.set_sensitive(False)
        btns.pack_start(self.start_btn, False, False, 0)
        btns.pack_start(self.stop_btn, False, False, 0)
        box.pack_start(btns, False, False, 0)

        self.status = Gtk.Label(label=_("Idle"))
        self.status.set_xalign(0.0)
        box.pack_start(self.status, False, False, 0)

        self.liststore = Gtk.ListStore(str, str)
        view = Gtk.TreeView(model=self.liststore)
        view.append_column(Gtk.TreeViewColumn(_("Place"), Gtk.CellRendererText(), text=0))
        view.append_column(Gtk.TreeViewColumn(_("Status"), Gtk.CellRendererText(), text=1))
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        scroller.add(view)
        box.pack_start(scroller, True, True, 0)

        return box

    def _on_start(self, _btn):
        if self._running:
            return
        self._prepare_queue()
        if not self._queue:
            self.status.set_text(_("No places to process."))
            return
        self._running = True
        self.start_btn.set_sensitive(False)
        self.stop_btn.set_sensitive(True)
        self._processed = self._updated = self._skipped = self._failed = 0
        self.liststore.clear()
        GLib.idle_add(self._process_next)

    def _on_stop(self, _btn):
        self._running = False
        self.start_btn.set_sensitive(True)
        self.stop_btn.set_sensitive(False)
        self._update_status()

    def _prepare_queue(self):
        self._queue = []
        only_missing = self.only_missing.get_active()
        limit = int(self.limit_spin.get_value())
        for handle in self.dbstate.db.iter_place_handles():
            place = self.dbstate.db.get_place_from_handle(handle)
            if not place:
                continue
            if only_missing and place.get_latitude() and place.get_longitude():
                continue
            title = place.get_title() or place_displayer.display(self.dbstate.db, place)
            if not title:
                continue
            self._queue.append(place.handle)
            if len(self._queue) >= limit:
                break

    def _process_next(self):
        if not self._running:
            return False
        if not self._queue:
            self._running = False
            self.start_btn.set_sensitive(True)
            self.stop_btn.set_sensitive(False)
            self._update_status(done=True)
            return False

        handle = self._queue.pop(0)
        place = self.dbstate.db.get_place_from_handle(handle)
        if not place:
            self._skipped += 1
            self._processed += 1
            self._update_status()
            return True

        title = place.get_title() or place_displayer.display(self.dbstate.db, place)
        ok = self._geocode_place(place, title)
        self._processed += 1
        if ok is True:
            self._updated += 1
            self.liststore.append((title, _("Updated")))
        elif ok is False:
            self._failed += 1
            self.liststore.append((title, _("Failed")))
        else:
            self._skipped += 1
            self.liststore.append((title, _("Skipped")))

        self._update_status()
        return True

    def _geocode_place(self, place, query):
        if not query:
            return None
        delay = float(self.delay_spin.get_value())
        now = time.time()
        wait = self._last_request_ts + delay - now
        if wait > 0:
            time.sleep(wait)
        self._last_request_ts = time.time()

        try:
            q = urllib.parse.urlencode({"q": query, "format": "json", "limit": 1})
            url = "https://nominatim.openstreetmap.org/search?" + q
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "GrampsPlaceGeocodeGramplet/0.1",
                },
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if not data:
                return False
            lat = data[0].get("lat")
            lon = data[0].get("lon")
            display_name = data[0].get("display_name", "")
            if not lat or not lon:
                return False
            if self.preview_each.get_active():
                if not self._confirm_preview(query, display_name, lat, lon):
                    return None
            place.set_latitude(str(lat))
            place.set_longitude(str(lon))
            with DbTxn(_("Geocode place"), self.dbstate.db) as trans:
                self.dbstate.db.commit_place(place, trans)
            return True
        except Exception:
            return False

    def _confirm_preview(self, query, display_name, lat, lon):
        msg = _("Search: %s") % query
        if display_name:
            msg += "\n" + _("Result: %s") % display_name
        msg += "\n" + _("Latitude: %s") % lat
        msg += "\n" + _("Longitude: %s") % lon
        dialog = Gtk.MessageDialog(
            transient_for=self.uistate.window,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.YES_NO,
            text=_("Apply this geocode result?"),
        )
        dialog.format_secondary_text(msg)
        resp = dialog.run()
        dialog.destroy()
        return resp == Gtk.ResponseType.YES

    def _update_status(self, done=False):
        if done:
            self.status.set_text(
                _("Done. Updated %(u)d, failed %(f)d, skipped %(s)d.")
                % {"u": self._updated, "f": self._failed, "s": self._skipped}
            )
        elif self._running:
            self.status.set_text(
                _("Processed %(p)d. Updated %(u)d, failed %(f)d, skipped %(s)d. Remaining %(r)d.")
                % {
                    "p": self._processed,
                    "u": self._updated,
                    "f": self._failed,
                    "s": self._skipped,
                    "r": len(self._queue),
                }
            )
        else:
            self.status.set_text(_("Idle"))
