import logging
import threading
import time
from pymavlink import mavutil

def _goDown(self, mode, callback=None, params = None):
    # detemenos el modo navegación
    self._stopGo()

    estado = self.state
    if not self.setFlightMode(mode):
        # el dron no ha aceptado la orden, así que sigue volando
        if self.state == estado:
            self.state = 'flying'
        return False
    # esperamos a que el dron esté en tierra, con los motores desarmados
    if not self._esperaDesarme(('RTL', 'LAND'), estado):
        return False
    if self.verbose:
        logging.info("Dron en tierra")

    self.state = "connected"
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


def RTL (self, blocking=True, callback=None, params = None):
    # también se puede interrumpir un despegue
    if self.state in ('flying', 'takingOff'):
        if self.verbose:
            logging.info("Inicio retorno")
        self.state = 'returning'
        if blocking:
            return self._goDown('RTL')
        else:
            goingDownThread = threading.Thread(target=self._goDown, args=['RTL', callback, params])
            goingDownThread.start()
        return True
    else:
        return False

def land (self, blocking=True, callback=None, params = None):
    # también se puede interrumpir un despegue
    if self.state in ('flying', 'takingOff', 'returning'):
        self.state = 'landing'
        if self.verbose:
            logging.info("Inicio aterrizaje")
        if blocking:
            return self._goDown('LAND')
        else:
            goingDownThread = threading.Thread(target=self._goDown, args=['LAND', callback, params])
            goingDownThread.start()
        return True
    else:
        return False

