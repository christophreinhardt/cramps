"""Runtime part for EditEvent Place Text Input (loaded via load_on_reg)."""

from __future__ import annotations

import logging
import re
import sys

from gi.repository import Gtk

from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.db import DbTxn
from gramps.gen.lib import Place
from gramps.gui.editors.editevent import EditEvent
from gramps.gui.editors.editeventref import EditEventRef

LOG = logging.getLogger("editeventplaceinput")
_ = glocale.translation.sgettext


def load_on_reg(_dbstate, _uistate, _plugin):
    if getattr(sys, "_editeventplaceinput_loaded", False):
        return
    sys._editeventplaceinput_loaded = True

    _patch_setup_fields(EditEvent, mode="event")
    _patch_save(EditEvent)

    _patch_setup_fields(EditEventRef, mode="eventref")
    _patch_ok_clicked(EditEventRef)
    LOG.info("editeventplaceinput loaded and patched EditEvent")


def _norm_place_title(text: str) -> str:
    text = (text or "").strip()
    text = re.sub(r"\s+", " ", text)
    return text.casefold()


def _find_place_by_title(db, title_text: str):
    """Return first Place matching title (case-insensitive), else None."""
    needle = _norm_place_title(title_text)
    if not needle:
        return None
    try:
        for place in db.iter_places():
            if _norm_place_title(place.get_title()) == needle:
                return place
    except Exception:
        # Fallback for db backends without iter_places
        try:
            for handle in db.iter_place_handles():
                place = db.get_place_from_handle(handle)
                if place and _norm_place_title(place.get_title()) == needle:
                    return place
        except Exception:
            pass
    return None


def _get_event_obj(editor):
    # EditEvent uses .obj; EditEventRef uses .source (the Event).
    if hasattr(editor, "obj"):
        return editor.obj
    if hasattr(editor, "source"):
        return editor.source
    return None


def _get_current_place_title(editor) -> str:
    event_obj = _get_event_obj(editor)
    if not event_obj:
        return ""
    handle = event_obj.get_place_handle()
    if not handle:
        return ""
    place = editor.db.get_place_from_handle(handle)
    return place.get_title() if place else ""


def _install_place_text_entry(editor, mode: str):
    if getattr(editor, "_place_text_installed", False):
        return

    if mode == "eventref":
        hbox = editor.top.get_object("hbox132")
        place_event_box = editor.top.get_object("eer_place_event_box")
    else:
        hbox = editor.top.get_object("hbox130")
        place_event_box = editor.top.get_object("place_event_box")
    if not hbox or not place_event_box:
        return

    # Create entry shown under the current place label.
    entry = Gtk.Entry()
    entry.set_placeholder_text(_("Type place title"))
    entry.set_hexpand(True)
    entry.set_text(_get_current_place_title(editor))

    # Wrap the existing event box + our entry in a vertical box.
    try:
        hbox.remove(place_event_box)
    except Exception:
        # Already wrapped or changed by other addons.
        pass

    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    vbox.pack_start(place_event_box, True, True, 0)
    vbox.pack_start(entry, False, False, 0)
    vbox.show_all()

    # Insert at start, before the selector button.
    hbox.pack_start(vbox, True, True, 0)
    try:
        hbox.reorder_child(vbox, 0)
    except Exception:
        pass
    hbox.show_all()

    def sync_entry_from_obj():
        try:
            entry.set_text(_get_current_place_title(editor))
        except Exception:
            pass

    # Keep the text entry in sync with place selector actions.
    place_field = getattr(editor, "place_field", None)
    if place_field:
        try:
            orig_obj_added = place_field.obj_added
            orig_share_clicked = place_field.share_clicked

            def obj_added(place_obj, _orig=orig_obj_added):
                _orig(place_obj)
                sync_entry_from_obj()

            def share_clicked(button, _orig=orig_share_clicked):
                _orig(button)
                sync_entry_from_obj()

            place_field.obj_added = obj_added
            place_field.share_clicked = share_clicked
        except Exception:
            pass

    def apply_existing_match():
        text = entry.get_text().strip()
        if not text:
            return
        place = _find_place_by_title(editor.db, text)
        if place and place_field:
            place_field.obj_added(place)
            entry.set_text(place.get_title() or text)

    entry.connect("activate", lambda _w: apply_existing_match())
    entry.connect("focus-out-event", lambda _w, _e: apply_existing_match() or False)

    editor._place_text_installed = True
    editor._place_text_entry = entry




def _apply_place_text_on_save(editor: EditEvent):
    entry = getattr(editor, "_place_text_entry", None)
    if not entry:
        return

    text = entry.get_text().strip()
    if not text:
        return

    place = _find_place_by_title(editor.db, text)
    if place:
        event_obj = _get_event_obj(editor)
        if event_obj:
            event_obj.set_place_handle(place.handle)
        return

    if editor.db.readonly:
        return

    # Create new Place with this title (and same name) and set it.
    new_place = Place()
    new_place.set_title(text)
    try:
        new_place.get_name().set_value(text)
    except Exception:
        pass

    with DbTxn(_("Add Place (%s)") % text, editor.db) as trans:
        editor.db.add_place(new_place, trans)

    event_obj = _get_event_obj(editor)
    if event_obj:
        event_obj.set_place_handle(new_place.handle)


def _patch_setup_fields(editor_class, mode: str):
    original_setup_fields = editor_class._setup_fields

    def _patched_setup_fields(self, _orig=original_setup_fields, _mode=mode):
        _orig(self)
        try:
            _install_place_text_entry(self, _mode)
        except Exception:
            LOG.exception("Failed to install place text entry")

    editor_class._setup_fields = _patched_setup_fields


def _patch_save(editor_class):
    original_save = editor_class.save

    def _patched_save(self, *args, _orig=original_save):
        # Avoid creating new Places if the event save will error out.
        try:
            uses_dupe_id, _dupe_id = self._uses_duplicate_id()
            if not uses_dupe_id:
                t = self.obj.get_type()
                if not (t.is_custom() and str(t) == ""):
                    _apply_place_text_on_save(self)
        except Exception:
            LOG.exception("Failed to apply place text on save")
        return _orig(self, *args)

    editor_class.save = _patched_save


def _patch_ok_clicked(editor_class):
    original_ok = editor_class.ok_clicked

    def _patched_ok_clicked(self, *args, _orig=original_ok):
        try:
            # Only try to apply the place text if we are not going to bail out
            # due to duplicate IDs.
            if not self.source.handle:
                if self.check_for_duplicate_id("Event"):
                    return _orig(self, *args)
            _apply_place_text_on_save(self)
        except Exception:
            LOG.exception("Failed to apply place text on ok")
        return _orig(self, *args)

    editor_class.ok_clicked = _patched_ok_clicked
