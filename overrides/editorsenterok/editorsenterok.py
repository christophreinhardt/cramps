"""Runtime part for Editors Enter = OK (loaded via load_on_reg)."""

from __future__ import annotations

import logging
import sys

from gi.repository import Gtk, Gdk

from gramps.gen.const import GRAMPS_LOCALE as glocale
from gramps.gui.editors.editprimary import EditPrimary
from gramps.gui.editors.editsecondary import EditSecondary
from gramps.gui.editors.editreference import EditReference

LOG = logging.getLogger("editorsenterok")
_ = glocale.translation.sgettext


def load_on_reg(_dbstate, _uistate, _plugin):
    if getattr(sys, "_editorsenterok_loaded", False):
        return
    sys._editorsenterok_loaded = True

    _patch_init(EditPrimary)
    _patch_init(EditSecondary)
    _patch_init(EditReference)
    LOG.info("editorsenterok loaded and patched editor base classes")


def _patch_init(editor_class):
    original_init = editor_class.__init__

    def _patched_init(self, *args, _orig=original_init, **kwargs):
        _orig(self, *args, **kwargs)
        try:
            _install_enter_ok(self)
        except Exception:
            LOG.exception("Failed to install Enter=OK on %s", editor_class.__name__)

    editor_class.__init__ = _patched_init


def _trigger_ok(editor):
    ok_button = getattr(editor, "ok_button", None)
    try:
        if ok_button and ok_button.get_sensitive():
            ok_button.emit("clicked")
            return
    except Exception:
        pass

    if hasattr(editor, "ok_clicked"):
        try:
            editor.ok_clicked(None)
            return
        except Exception:
            pass
        try:
            editor.ok_clicked()
            return
        except Exception:
            pass

    if hasattr(editor, "save"):
        try:
            editor.save()
        except Exception:
            pass


def _iter_entries(widget):
    if isinstance(widget, Gtk.Entry):
        yield widget
    if isinstance(widget, Gtk.ComboBox):
        try:
            child = widget.get_child()
        except Exception:
            child = None
        if isinstance(child, Gtk.Entry):
            yield child
    if isinstance(widget, Gtk.Container):
        try:
            children = widget.get_children()
        except Exception:
            children = []
        for child in children:
            yield from _iter_entries(child)


def _install_enter_ok(editor):
    if getattr(editor, "_enter_ok_installed", False):
        return

    def on_activate(_entry, _editor=editor):
        _trigger_ok(_editor)

    def hook_entry(entry):
        if getattr(entry, "_enter_ok_hooked", False):
            return
        entry.connect("activate", on_activate)
        entry._enter_ok_hooked = True

    builder = getattr(editor, "top", None)
    if builder and hasattr(builder, "get_objects"):
        try:
            objects = builder.get_objects()
        except Exception:
            objects = []
        for obj in objects:
            if isinstance(obj, Gtk.Entry):
                hook_entry(obj)
            elif isinstance(obj, Gtk.ComboBox):
                try:
                    child = obj.get_child()
                except Exception:
                    child = None
                if isinstance(child, Gtk.Entry):
                    hook_entry(child)

    window = getattr(editor, "window", None)
    if window:
        for entry in _iter_entries(window):
            hook_entry(entry)

        def on_key_press(_win, event, _editor=editor):
            try:
                keyval = event.keyval
            except Exception:
                return False
            if keyval not in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                return False
            try:
                focused = _win.get_focus()
            except Exception:
                focused = None
            if isinstance(focused, Gtk.Entry):
                _trigger_ok(_editor)
                return True
            return False

        def on_focus_in(_win, _event, _editor=editor):
            try:
                focused = _win.get_focus()
            except Exception:
                focused = None
            if isinstance(focused, Gtk.Entry):
                hook_entry(focused)
            return False

        window.connect("key-press-event", on_key_press)
        window.connect("focus-in-event", on_focus_in)

    editor._enter_ok_installed = True
