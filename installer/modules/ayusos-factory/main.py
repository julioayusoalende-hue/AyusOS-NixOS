from pathlib import Path
import importlib.util
import libcalamares


def pretty_name():
    return 'Guardando el estado de fábrica de AyusOS'


def run():
    spec = importlib.util.spec_from_file_location('factory', '@AYUSOS_PAYLOAD@/scripts/factory_reset.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.capture(libcalamares.globalstorage.value('rootMountPoint'))
    except Exception as error:
        return ('No se pudo guardar el punto de fábrica', str(error))
    return None
