# Gramps Setup Export

Dieses Repository enthaelt die lokal angepassten Teile einer Gramps-6.0-Installation:

- eigene Override-Plugins aus `_codex_gramps_overrides`
- relevante Konfigurationsdateien aus `AppData\Roaming\gramps\gramps60`
- eine Inventarliste der installierten Addons

Nicht enthalten ist der komplette Inhalt von `gramps60\plugins`, weil dort sehr viele Fremd-Addons liegen. Stattdessen dokumentiert `manifests/installed-plugins.txt`, was lokal installiert war.

## Struktur

- `overrides/`: eigene oder lokal angepasste Plugins
- `config/gramps60/`: exportierte Benutzerkonfiguration
- `manifests/installed-plugins.txt`: Liste aller lokal installierten Plugin-Ordner
- `manifests/custom-overrides.txt`: Liste der eigenen Override-Plugins

## Hinweise

- `config/gramps60/gramps.ini.example` ist gegenueber der lokalen Datei sanitisiert und enthaelt Platzhalter statt lokaler Pfade.
- Die uebrigen `.ini`-Dateien bilden die lokale Ansichts- und Gramplet-Konfiguration ab.
- Fuer eine Wiederherstellung muessen die Dateien in die entsprechende Gramps-Benutzerkonfiguration kopiert werden.

## Wiederherstellung

1. Die Ordner aus `overrides/` nach `AppData\Roaming\gramps\gramps60\plugins\` kopieren.
2. Die Dateien aus `config/gramps60/` nach `AppData\Roaming\gramps\gramps60\` kopieren.
3. Falls noetig `gramps.ini.example` in `gramps.ini` umbenennen und lokale Pfade anpassen.

## GitHub

Dieses Verzeichnis ist fuer einen Push nach GitHub vorbereitet. Wenn ein echtes Remote-Repository verwendet werden soll, muss noch ein GitHub-Repository angelegt und als `origin` gesetzt werden.
