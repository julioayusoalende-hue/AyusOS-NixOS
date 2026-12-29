import json
import os
from pathlib import Path
import subprocess
import threading
import gi

gi.require_version('Gtk', '3.0')
from gi.repository import Gtk, GLib

catalog = json.loads(Path(__file__).with_name('catalog.json').read_text())
state = Path('/etc/nixos/ayusos-apps.json')


class Store(Gtk.Window):
    def __init__(self):
        super().__init__(title='Tienda de AyusOS · Vista previa')
        self.set_default_size(710, 530)
        self.busy = False
        self.connect('delete-event', lambda *_: self.busy)
        self.connect('destroy', Gtk.main_quit)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=20)
        self.add(box)
        self.search = Gtk.SearchEntry(placeholder_text='Buscar por nombre o función')
        box.pack_start(self.search, False, False, 0)
        box.pack_start(Gtk.Label(label='Nixpkgs aplica los cambios al reiniciar. Flathub instala Flatpaks para todo el equipo.', xalign=0), False, False, 0)
        scroll = Gtk.ScrolledWindow()
        self.rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        scroll.add(self.rows)
        box.pack_start(scroll, True, True, 0)
        self.status = Gtk.Label(xalign=0, wrap=True, selectable=True)
        box.pack_start(self.status, False, False, 0)
        self.search.connect('search-changed', self.filter)
        self.refresh()

    def filter(self, *_):
        query = self.search.get_text().casefold()
        for row in self.rows:
            row.set_visible(query in row.keywords)

    def refresh(self):
        for row in self.rows.get_children():
            self.rows.remove(row)
        try:
            native = json.loads(state.read_text())
        except (OSError, ValueError):
            native = None
        try:
            flat = subprocess.check_output(['flatpak', 'list', '--system', '--app',
                                            '--columns=application'], text=True).splitlines()
        except (OSError, subprocess.CalledProcessError):
            flat = None
        for key, (name, detail, app) in sorted(catalog.items()):
            row = Gtk.ListBoxRow()
            row.keywords = (name + ' ' + detail).casefold()
            line = Gtk.Box(spacing=10, margin=10)
            row.add(line)
            label = Gtk.Label(xalign=0)
            label.set_markup(f'<b>{name}</b>\n<small>{detail}</small>')
            line.pack_start(label, True, True, 0)
            for source, items, identifier in [('Nixpkgs', native, key), ('Flathub', flat, app)]:
                remove = items is not None and identifier in items
                button = Gtk.Button(label=('Quitar · ' if remove else 'Instalar · ') + source)
                button.set_sensitive(items is not None)
                button.connect('clicked', self.confirm, key, source, remove)
                line.pack_start(button, False, False, 0)
            self.rows.add(row)
        self.show_all()
        self.filter()
        if native is None:
            self.status.set_text('Nixpkgs requiere una instalación de AyusOS con la tienda habilitada.')

    def confirm(self, button, key, source, remove):
        name, _, app = catalog[key]
        native = source == 'Nixpkgs'
        verb = 'Quitar' if remove else 'Instalar'
        dialog = Gtk.MessageDialog(transient_for=self, modal=True,
                                   text=f'¿{verb} {name} para todo el equipo?')
        dialog.format_secondary_text(
            f'Nixpkgs · {key}\nSe preparará una nueva generación para el próximo arranque.'
            if native else f'Flatpak · {app}\nEl cambio se aplicará de inmediato.')
        dialog.add_button('Cancelar', Gtk.ResponseType.CANCEL)
        dialog.add_button(verb, Gtk.ResponseType.OK)
        result = dialog.run()
        dialog.destroy()
        if result != Gtk.ResponseType.OK:
            return
        command = (['/run/current-system/sw/bin/run0', '--pipe', '--', os.environ['AYUSOS_NATIVE'],
                    'remove' if remove else 'add', key] if native else
                   ['flatpak', 'uninstall' if remove else 'install', '--system',
                    '--noninteractive', '--assumeyes', *([] if remove else ['flathub']), app])
        self.busy = True
        self.rows.set_sensitive(False)
        self.status.set_text(f'Procesando {name}… Puede tardar varios minutos.')
        threading.Thread(target=self.execute, args=(command, native)).start()

    def execute(self, command, native):
        try:
            result = subprocess.run(command, capture_output=True, text=True, errors='replace')
            message = 'Cambio preparado. Reinicia para aplicarlo.' if native else 'Cambio aplicado.'
            if result.returncode:
                message = 'Operación cancelada o fallida. ' + result.stderr.strip()[-240:]
        except OSError as error:
            message = str(error)
        GLib.idle_add(self.finish, message)

    def finish(self, message):
        self.busy = False
        self.rows.set_sensitive(True)
        self.refresh()
        self.status.set_text(message)


if __name__ == '__main__':
    window = Store()
    Gtk.main()
