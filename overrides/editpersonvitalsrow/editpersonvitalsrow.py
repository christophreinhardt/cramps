"""Runtime part for EditPerson Vitals Row (loaded via load_on_reg).

This variant only adds two text fields: birth date and death date.
It follows the DataEntryGramplet style (free text parsed via datehandler).
"""

from __future__ import annotations

import logging
import sys

from gi.repository import Gtk

from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.datehandler import get_date, parser
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.db import DbTxn
from gramps.gen.lib import Date, Event, EventRef, EventType
from gramps.gui.editors.editperson import EditPerson

LOG = logging.getLogger("editpersonvitalsrow")
_ = glocale.translation.sgettext


def load_on_reg(_dbstate, _uistate, _plugin):
    # Guard against multiple loads (e.g. reload-plugins tool).
    if getattr(sys, "_editpersonvitalsrow_loaded", False):
        return
    sys._editpersonvitalsrow_loaded = True

    _patch_setup_fields(EditPerson)
    _patch_save(EditPerson)
    LOG.info("editpersonvitalsrow loaded and patched EditPerson")

def _grid_shift_down_from_row(grid: Gtk.Grid, from_row: int, delta: int):
    # Capture attach properties first (removing alters get_children()).
    children = list(grid.get_children())
    reattach = []
    for child in children:
        try:
            top = grid.child_get_property(child, "top-attach")
            left = grid.child_get_property(child, "left-attach")
            width = grid.child_get_property(child, "width")
            height = grid.child_get_property(child, "height")
        except Exception:
            continue
        if isinstance(top, int) and top >= from_row:
            reattach.append((child, int(left), int(top), int(width), int(height)))

    # Remove before reattaching.
    for child, _left, _top, _width, _height in reattach:
        try:
            grid.remove(child)
        except Exception:
            pass

    for child, left, top, width, height in reattach:
        grid.attach(child, left, top + delta, width, height)


def _install_vitals_row(editor: EditPerson):
    if getattr(editor, "_quick_vitals_installed", False):
        return

    grid = editor.top.get_object("table3")
    if not grid or not isinstance(grid, Gtk.Grid):
        return

    # Insert at row 6 (right before the "General"/"Tags" rows) by shifting
    # the existing rows 6 and 7 down.
    _grid_shift_down_from_row(grid, from_row=6, delta=1)

    birth_ref = editor.obj.get_birth_ref()
    death_ref = editor.obj.get_death_ref()
    birth_event_orig = editor.db.get_event_from_handle(birth_ref.ref) if birth_ref else None
    death_event_orig = editor.db.get_event_from_handle(death_ref.ref) if death_ref else None
    birth_event = Event(birth_event_orig) if birth_event_orig else Event()
    death_event = Event(death_event_orig) if death_event_orig else Event()

    # Ensure new events have the intended type.
    if not birth_event.handle:
        birth_event.set_type(EventType.BIRTH)
    if not death_event.handle:
        death_event.set_type(EventType.DEATH)

    row = 6

    hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    hbox.set_margin_start(6)
    hbox.set_margin_end(6)
    hbox.set_margin_top(3)
    hbox.set_margin_bottom(3)

    birth_entry = Gtk.Entry()
    birth_entry.set_width_chars(18)
    birth_entry.set_hexpand(False)
    if birth_event_orig:
        birth_entry.set_text(get_date(birth_event_orig) or "")

    death_entry = Gtk.Entry()
    death_entry.set_width_chars(18)
    death_entry.set_hexpand(False)
    if death_event_orig:
        death_entry.set_text(get_date(death_event_orig) or "")

    hbox.pack_start(Gtk.Label(label=_("Birth") + ":"), False, False, 0)
    hbox.pack_start(birth_entry, False, False, 0)
    hbox.pack_start(Gtk.Label(label=_("Death") + ":"), False, False, 0)
    hbox.pack_start(death_entry, False, False, 0)
    hbox.show_all()

    grid.attach(hbox, 0, row, 9, 1)
    grid.show_all()

    editor._quick_vitals_installed = True
    editor._quick_vitals_ctx = {
        "birth_event": birth_event,
        "death_event": death_event,
        "birth_event_orig": birth_event_orig,
        "death_event_orig": death_event_orig,
        "birth_entry": birth_entry,
        "death_entry": death_entry,
    }


def _event_changed(orig_event, new_event):
    if orig_event is None:
        empty = Event()
        return empty.serialize(True)[1:] != new_event.serialize(True)[1:]
    return orig_event.serialize(True)[1:] != new_event.serialize(True)[1:]


def _ensure_event_gid(editor, event_obj):
    if event_obj and not event_obj.get_gramps_id():
        event_obj.set_gramps_id(editor.db.find_next_event_gramps_id())


def _commit_quick_vitals(editor: EditPerson):
    ctx = getattr(editor, "_quick_vitals_ctx", None)
    if not ctx:
        return

    birth_event = ctx["birth_event"]
    death_event = ctx["death_event"]
    birth_entry = ctx.get("birth_entry")
    death_entry = ctx.get("death_entry")

    def apply_date_text(entry, event_obj):
        text = (entry.get_text() if entry else "").strip()
        date_obj = event_obj.get_date_object()
        if not text:
            date_obj.copy(Date())
            return
        try:
            parsed = parser.parse(text)
        except Exception:
            LOG.exception("Failed to parse date text: %r", text)
            return
        date_obj.copy(parsed)

    apply_date_text(birth_entry, birth_event)
    apply_date_text(death_entry, death_event)

    birth_changed = _event_changed(ctx["birth_event_orig"], birth_event)
    death_changed = _event_changed(ctx["death_event_orig"], death_event)

    birth_has_data = not birth_event.get_date_object().is_empty()
    death_has_data = not death_event.get_date_object().is_empty()

    if not ((birth_changed and (birth_event.handle or birth_has_data)) or (death_changed and (death_event.handle or death_has_data))):
        return

    person_name = name_displayer.display(editor.obj)
    with DbTxn("Edit Person (%s) - quick vitals" % person_name, editor.db) as trans:
        if birth_changed and (birth_event.handle or birth_has_data):
            birth_event.set_type(EventType.BIRTH)
            _ensure_event_gid(editor, birth_event)
            if birth_event.handle:
                editor.db.commit_event(birth_event, trans)
            else:
                editor.db.add_event(birth_event, trans)
                ref = EventRef()
                ref.set_reference_handle(birth_event.handle)
                editor.obj.set_birth_ref(ref)

        if death_changed and (death_event.handle or death_has_data):
            death_event.set_type(EventType.DEATH)
            _ensure_event_gid(editor, death_event)
            if death_event.handle:
                editor.db.commit_event(death_event, trans)
            else:
                editor.db.add_event(death_event, trans)
                ref = EventRef()
                ref.set_reference_handle(death_event.handle)
                editor.obj.set_death_ref(ref)


def _patch_setup_fields(editor_class):
    original_setup_fields = editor_class._setup_fields

    def _patched_setup_fields(self, _orig=original_setup_fields):
        _orig(self)
        try:
            _install_vitals_row(self)
        except Exception:
            LOG.exception("Failed to install vitals row")

    editor_class._setup_fields = _patched_setup_fields


def _patch_save(editor_class):
    original_save = editor_class.save

    def _patched_save(self, *args, _orig=original_save):
        try:
            if getattr(self, "_quick_vitals_installed", False):
                if not self.object_is_empty():
                    uses_dupe_id, _dupe_id = self._uses_duplicate_id()
                    if not uses_dupe_id:
                        _commit_quick_vitals(self)
        except Exception:
            LOG.exception("Failed to commit quick vitals")
        return _orig(self, *args)

    editor_class.save = _patched_save
