'''
Pone en marcha el simulador ArduCopter (SITL) que instala Mission Planner.
Los datos del simulador se guardan en una carpeta temporal, así que no afecta a las simulaciones de Mission Planner.
'''
import os
import shutil
import socket
import subprocess
import tempfile
import time

CARPETA = os.path.join(os.path.expanduser('~'), 'Documents', 'Mission Planner', 'sitl')
EJECUTABLE = os.path.join(CARPETA, 'ArduCopter.exe')
HOME = (41.2764398, 1.9882585)
PUERTO = 5763
_abiertos = []


def cierra_todos():
    '''Detiene los simuladores que haya puesto en marcha este programa'''
    for s in list(_abiertos):
        s.cerrar()


def puerto_abierto(puerto=PUERTO):
    # miro si alguien escucha en el puerto sin conectarme, porque SITL solo admite una conexión en cada puerto
    s = socket.socket()
    try:
        s.setsockopt(socket.SOL_SOCKET, getattr(socket, 'SO_EXCLUSIVEADDRUSE', socket.SO_REUSEADDR), 1)
        s.bind(('', puerto))      # en todas las direcciones, como hace el simulador
        return False
    except OSError:
        return True
    finally:
        s.close()


class Sitl:
    def __init__(self, ejecutable=None, home=HOME):
        ejecutable = ejecutable or EJECUTABLE
        if not os.path.exists(ejecutable):
            raise FileNotFoundError(
                'No encuentro el simulador en %s.\nAbre Mission Planner, ve a SIMULATION y pulsa Multirotor una vez para '
                'que lo descargue, o indica dónde está ArduCopter.exe' % ejecutable)
        if puerto_abierto():
            raise RuntimeError('El puerto %d ya está en uso. Cierra el otro simulador o usa el modo de conexión' % PUERTO)
        self.carpeta = tempfile.mkdtemp(prefix='sitl_dronlink_')
        parametros = os.path.join(os.path.dirname(ejecutable), 'default_params', 'copter.parm')
        orden = [ejecutable, '-M+', '-O%f,%f,3,0' % home, '-s1', '-w', '--serial0', 'tcp:0']
        if os.path.exists(parametros):
            orden += ['--defaults', parametros]
        self._log = open(os.path.join(self.carpeta, 'sitl.log'), 'w')
        self.proceso = subprocess.Popen(orden, cwd=self.carpeta, stdout=self._log, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL,
                                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        _abiertos.append(self)
        limite = time.time() + 30
        while not puerto_abierto():
            if self.proceso.poll() is not None or time.time() > limite:
                self._log.flush()
                with open(self._log.name, errors='replace') as f:
                    ultimo = f.read()[-500:]
                self.cerrar()
                raise RuntimeError('El simulador no ha arrancado:\n%s' % ultimo)
            time.sleep(0.5)
        time.sleep(2)

    def cerrar(self):
        if self in _abiertos:
            _abiertos.remove(self)
        if self.proceso.poll() is None:
            self.proceso.terminate()
            self.proceso.wait(10)
        self._log.close()
        shutil.rmtree(self.carpeta, ignore_errors=True)
