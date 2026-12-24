import logging
import threading
import time
from pymavlink import mavutil

def _altitudeTolerance (aTargetAltitude):
    # medio metro, salvo para alturas pequeñas, en las que medio metro sería demasiado
    return min(0.5, max(0.15, 0.1 * abs(aTargetAltitude)))

def _checkAltitudeReached (self, msg, aTargetAltitude):
    # la altura objetivo puede tener decimales
    return abs(msg.relative_alt / 1000 - aTargetAltitude) < _altitudeTolerance(aTargetAltitude)

def _takeOff(self, aTargetAltitude,callback=None, params = None):
    if self.verbose:
        logging.info("Inicio el despegue")
    self.state = "takingOff"
    result = self._enviaComando(mavutil.mavlink.MAV_CMD_NAV_TAKEOFF, p7=aTargetAltitude)
    if self._rechazado(result, "despegar"):
        self.state = "armed"
        return False

    # Espero un mensaje que cumpla la condición que se evalua en _check, a la que le paso
    # como parametro la altura a alcanzar. El check solo mira que la altura actual sea la deseada
    # Dejo de esperar si el dron se desarma, si alguien ordena aterrizar o si sale del modo guiado
    msg = self._esperaEnVuelo(
        'GLOBAL_POSITION_INT',
        self._checkAltitudeReached,
        aTargetAltitude,
        seguir=lambda: self.state == 'takingOff' and (self.flightMode is None or self.flightMode.startswith('GUIDED'))
    )
    if msg is None:
        if self.state == 'takingOff':
            self.state = 'flying' if self._armado else 'connected'
        return False
    if self.verbose:
        logging.info("Dron en el aire")

    self.state = "flying"
    if callback != None:
        if self.id == None:
            if params == None:
                callback()
            else:
                callback(params)
        else:
            if params == None:
                callback(self.id)
            else:
                callback(self.id, params)
    return True



def takeOff(self, aTargetAltitude, blocking=True, callback=None, params = None):
    if self.state == 'armed':
        if blocking:
            return self._takeOff(aTargetAltitude)
        else:
            takeOffThread = threading.Thread(target=self._takeOff, args=[aTargetAltitude, callback, params])
            takeOffThread.start()
        return True
    else:
        return False
