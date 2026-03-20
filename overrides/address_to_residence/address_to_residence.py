"""Convert addresses into residence events with manual review."""

from __future__ import annotations

import logging

from gi.repository import Gtk

from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gen.datehandler import get_date, parser
from gramps.gen.db import DbTxn
from gramps.gen.display.name import displayer as name_displayer
from gramps.gen.lib import Event, EventRef, EventRoleType, EventType, Family, Person, Place
from gramps.gui.dialog import ErrorDialog, OkDialog
from gramps.gui.managedwindow import ManagedWindow
from gramps.gui.plug import tool

LOG = logging.getLogger("address_to_residence")

try:
    _trans = glocale.get_addon_translator(__file__)
except ValueError:
    _trans = glocale.translation
_ = _trans.gettext


class Options(tool.ToolOptions):
    def __init__(self, name, person_id=None):
        tool.ToolOptions.__init__(self, name, person_id)


class Tool(tool.Tool, ManagedWindow):
    def __init__(self, dbstate, user, options_class, name, callback=None):
        self.uistate = user.uistate
        self.dbstate = dbstate
        self.db = dbstate.db
        self.callback = callback
        self._queue = []
        self._total = 0
        self._processed = 0
        self._created = 0
        self._skipped = 0
        self._failed = 0
        self._created_ids = []
        self._stopped = False
        self._remove_address = False
        self._include_families = False
        self._current_dialog = None

        tool.Tool.__init__(self, dbstate, options_class, name)
        ManagedWindow.__init__(self, self.uistate, [], self.__class__)

        self._build_window()
        self._show_options_dialog()

    def build_menu_names(self, obj):
        return (_("Address to Residence Events"), None)

    def _build_window(self):
        window = Gtk.Window(title=_("Address to Residence Events"))
        window.set_default_size(480, 140)
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        vbox.set_margin_top(10)
        vbox.set_margin_bottom(10)
        vbox.set_margin_start(10)
        vbox.set_margin_end(10)

        self.status_label = Gtk.Label(label=_("Ready"))
        self.status_label.set_xalign(0.0)
        vbox.pack_start(self.status_label, False, False, 0)

        button_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.stop_button = Gtk.Button(label=_("Stop"))
        self.stop_button.connect("clicked", self._stop)
        button_box.pack_end(self.stop_button, False, False, 0)
        vbox.pack_end(button_box, False, False, 0)

        window.add(vbox)
        window.show_all()
        self.set_window(window, None, _("Address to Residence Events"))
        self.show()

    def _show_options_dialog(self):
        dialog = Gtk.Dialog(
            title=_("Convert addresses"),
            transient_for=self.window,
            modal=True,
        )
        dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(_("Start"), Gtk.ResponseType.OK)

        box = dialog.get_content_area()
        box.set_spacing(8)

        info = Gtk.Label(
            label=_(
                "Each address will be reviewed and approved manually.\n"
                "You can edit date, place and description per item."
            )
        )
        info.set_xalign(0.0)
        box.pack_start(info, False, False, 0)

        include_families = Gtk.CheckButton(label=_("Include family addresses"))
        include_families.set_active(False)
        box.pack_start(include_families, False, False, 0)

        remove_address = Gtk.CheckButton(label=_("Remove address after conversion"))
        remove_address.set_active(False)
        box.pack_start(remove_address, False, False, 0)

        dialog.show_all()
        response = dialog.run()
        self._include_families = include_families.get_active()
        self._remove_address = remove_address.get_active()
        dialog.destroy()

        if response != Gtk.ResponseType.OK:
            self._finish()
            return

        if self.db.readonly:
            ErrorDialog(
                _("Database is read-only"),
                _("Conversion is not possible in read-only mode."),
                parent=self.window,
            )
            self._finish()
            return

        self._queue = self._build_queue()
        self._total = len(self._queue)
        if not self._queue:
            OkDialog(
                _("Nothing to convert"),
                _("No addresses were found."),
                parent=self.window,
            )
            self._finish()
            return

        self._process_next()

    def _stop(self, _button):
        self._stopped = True
        if self._current_dialog:
            try:
                self._current_dialog.destroy()
            except Exception:
                pass
        self._finish()

    def _finish(self):
        if not self._stopped:
            if self._created:
                OkDialog(
                    _("Conversion complete"),
                    _(
                        "Created %(created)d events, skipped %(skipped)d, failed %(failed)d."
                    )
                    % {
                        "created": self._created,
                        "skipped": self._skipped,
                        "failed": self._failed,
                    },
                    parent=self.window,
                )
            elif self._processed:
                OkDialog(
                    _("No events created"),
                    _(
                        "No events were created. This usually means all items "
                        "were skipped or empty."
                    ),
                    parent=self.window,
                )
        try:
            self.close()
        except Exception:
            pass

    def _build_queue(self):
        items = []
        for handle in self.db.get_person_handles():
            person = self.db.get_person_from_handle(handle)
            for addr in person.get_address_list():
                if _address_has_data(addr):
                    items.append(("person", handle, addr))

        if self._include_families:
            for handle in self.db.get_family_handles():
                family = self.db.get_family_from_handle(handle)
                if not family or not hasattr(family, "get_address_list"):
                    continue
                for addr in family.get_address_list():
                    if _address_has_data(addr):
                        items.append(("family", handle, addr))

        return items

    def _process_next(self):
        if self._stopped:
            self._finish()
            return
        if not self._queue:
            OkDialog(
                _("Done"),
                _("All addresses were processed."),
                parent=self.window,
            )
            self._finish()
            return

        remaining = len(self._queue)
        self.status_label.set_text(
            _("Processed: %(done)d / %(total)d (remaining %(left)d)")
            % {"done": self._processed, "total": self._total, "left": remaining}
        )

        owner_type, owner_handle, address = self._queue.pop(0)
        self._review_address(owner_type, owner_handle, address)

    def _review_address(self, owner_type, owner_handle, address):
        owner = (
            self.db.get_person_from_handle(owner_handle)
            if owner_type == "person"
            else self.db.get_family_from_handle(owner_handle)
        )
        if owner is None:
            self._process_next()
            return

        owner_label = _format_owner(owner, self.db)
        address_label = _format_address(address)
        place_title = _address_to_place_title(address)
        default_descr = address_label if address_label != _("(empty)") else ""

        dialog = Gtk.Dialog(
            title=_("Review address"),
            transient_for=self.window,
            modal=True,
        )
        dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(_("Skip"), Gtk.ResponseType.NO)
        dialog.add_button(_("Save"), Gtk.ResponseType.OK)

        grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        grid.set_margin_top(10)
        grid.set_margin_bottom(10)
        grid.set_margin_start(10)
        grid.set_margin_end(10)

        row = 0
        grid.attach(Gtk.Label(label=_("Owner:")), 0, row, 1, 1)
        owner_value = Gtk.Label(label=owner_label)
        owner_value.set_xalign(0.0)
        grid.attach(owner_value, 1, row, 1, 1)
        row += 1

        grid.attach(Gtk.Label(label=_("Address:")), 0, row, 1, 1)
        address_value = Gtk.Label(label=address_label)
        address_value.set_xalign(0.0)
        address_value.set_line_wrap(True)
        grid.attach(address_value, 1, row, 1, 1)
        row += 1

        grid.attach(Gtk.Label(label=_("Event date:")), 0, row, 1, 1)
        date_entry = Gtk.Entry()
        date_entry.set_text(get_date(address) or "")
        grid.attach(date_entry, 1, row, 1, 1)
        row += 1

        grid.attach(Gtk.Label(label=_("Place title:")), 0, row, 1, 1)
        place_entry = Gtk.Entry()
        place_entry.set_text(place_title)
        grid.attach(place_entry, 1, row, 1, 1)
        row += 1

        grid.attach(Gtk.Label(label=_("Description:")), 0, row, 1, 1)
        descr_entry = Gtk.Entry()
        descr_entry.set_text(default_descr)
        grid.attach(descr_entry, 1, row, 1, 1)

        dialog.get_content_area().add(grid)
        dialog.show_all()

        self._current_dialog = dialog
        while True:
            response = dialog.run()
            if response == Gtk.ResponseType.OK:
                ok = self._save_event(
                    owner,
                    address,
                    date_entry.get_text(),
                    place_entry.get_text(),
                    descr_entry.get_text(),
                )
                if ok:
                    self._processed += 1
                    dialog.destroy()
                    self._current_dialog = None
                    self._process_next()
                    return
                continue

            if response == Gtk.ResponseType.NO:
                self._skipped += 1
                self._processed += 1
                dialog.destroy()
                self._current_dialog = None
                self._process_next()
                return

            dialog.destroy()
            self._current_dialog = None
            self._finish()
            return

    def _save_event(self, owner, address, date_text, place_text, descr_text):
        place_text = (place_text or "").strip()
        date_text = (date_text or "").strip()
        descr_text = (descr_text or "").strip()

        if not place_text and not date_text and not descr_text:
            ErrorDialog(
                _("Nothing to save"),
                _("Please enter at least a place, date, or description."),
                parent=self.window,
            )
            return False

        try:
            date_obj = None
            if date_text:
                date_obj = parser.parse(date_text)
        except Exception:
            ErrorDialog(
                _("Invalid date"),
                _("The date could not be parsed: %s") % date_text,
                parent=self.window,
            )
            return False

        event = Event()
        event.set_type(EventType.RESIDENCE)
        if date_obj:
            event.get_date_object().copy(date_obj)
        if descr_text:
            event.set_description(descr_text)

        place = _find_place_by_title(self.db, place_text) if place_text else None
        if not place and place_text:
            place = Place()
            place.set_title(place_text)
            try:
                place.get_name().set_value(place_text)
            except Exception:
                pass
            place.set_gramps_id(self.db.find_next_place_gramps_id())

        event.set_gramps_id(self.db.find_next_event_gramps_id())

        try:
            with DbTxn(_("Convert Address to Residence"), self.db) as trans:
                if place_text:
                    if not place.handle:
                        self.db.add_place(place, trans)
                    event.set_place_handle(place.handle)

                self.db.add_event(event, trans)
                self._created += 1
                if event.get_gramps_id():
                    self._created_ids.append(event.get_gramps_id())

                ev_ref = EventRef()
                ev_ref.set_reference_handle(event.handle)
                ev_ref.set_role(EventRoleType.PRIMARY)
                owner.add_event_ref(ev_ref)

                if isinstance(owner, Person):
                    self.db.commit_person(owner, trans)
                elif isinstance(owner, Family):
                    self.db.commit_family(owner, trans)

                if self._remove_address:
                    _remove_address(owner, address)
                    if isinstance(owner, Person):
                        self.db.commit_person(owner, trans)
                    elif isinstance(owner, Family):
                        self.db.commit_family(owner, trans)
        except Exception:
            self._failed += 1
            LOG.exception("Failed to create residence event")
            ErrorDialog(
                _("Conversion failed"),
                _("The residence event could not be created. See log for details."),
                parent=self.window,
            )
            return False
        return True


def _address_has_data(address):
    return any(
        [
            address.get_street(),
            address.get_locality(),
            address.get_city(),
            address.get_county(),
            address.get_state(),
            address.get_country(),
            address.get_postal_code(),
            address.get_phone(),
            not address.get_date_object().is_empty(),
        ]
    )


def _format_owner(owner, db):
    if isinstance(owner, Person):
        return name_displayer.display(owner)
    if isinstance(owner, Family):
        father_handle = owner.get_father_handle()
        mother_handle = owner.get_mother_handle()
        parts = []
        if father_handle:
            father = db.get_person_from_handle(father_handle)
            if father:
                parts.append(name_displayer.display(father))
        if mother_handle:
            mother = db.get_person_from_handle(mother_handle)
            if mother:
                parts.append(name_displayer.display(mother))
        if parts:
            return " / ".join(parts)
        return owner.get_gramps_id() or _("Family")
    return _("Unknown")


def _format_address(address):
    parts = [
        address.get_street(),
        address.get_locality(),
        address.get_city(),
        address.get_county(),
        address.get_state(),
        address.get_postal_code(),
        address.get_country(),
        address.get_phone(),
    ]
    parts = [p for p in parts if p]
    return ", ".join(parts) if parts else _("(empty)")


def _address_to_place_title(address):
    parts = [
        address.get_street(),
        address.get_locality(),
        address.get_city(),
        address.get_county(),
        address.get_state(),
        address.get_postal_code(),
        address.get_country(),
    ]
    parts = [p for p in parts if p]
    return ", ".join(parts)


def _find_place_by_title(db, title_text):
    needle = (title_text or "").strip().casefold()
    if not needle:
        return None
    try:
        for place in db.iter_places():
            if (place.get_title() or "").strip().casefold() == needle:
                return place
    except Exception:
        try:
            for handle in db.iter_place_handles():
                place = db.get_place_from_handle(handle)
                if place and (place.get_title() or "").strip().casefold() == needle:
                    return place
        except Exception:
            pass
    return None


def _remove_address(owner, address):
    try:
        if owner.remove_address(address):
            return
    except Exception:
        pass
    addr_list = owner.get_address_list()
    for addr in addr_list:
        try:
            if addr.is_equivalent(address):
                owner.remove_address(addr)
                return
        except Exception:
            continue
