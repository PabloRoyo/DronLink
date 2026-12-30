import logging
import threading
import time

from pymavlink import mavutil

def setFlightMode (self,mode, enviada=None):
    # Retorna True si el dron ha cambiado al modo indicado
    modes = self.vehicle.mode_mapping()
    if not modes or mode not in modes:
        logging.warning("Modo de vuelo desconocido: %s", str(mode))
        return False
    result = self._enviaComando(
        mavutil.mavlink.MAV_CMD_DO_SET_MODE, mavutil.mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, modes[mode],
        enviada=enviada)
    if result is None or result == mavutil.mavlink.MAV_RESULT_UNSUPPORTED:
        # Puede ser un firmware antiguo. Lo intento con el mensaje SET_MODE, que en las versiones
        # recientes no tiene confirmación. Por eso espero a que un heartbeat indique el nuevo modo
        self.vehicle.mav.set_mode_send(
            self.vehicle.target_system,
            mavutil.mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED,
            modes[mode])
        limite = time.time() + 3
        while self.flightMode != mode:
            if time.time() > limite:
                logging.warning("El autopiloto no ha confirmado el cambio a modo %s", str(mode))
                return False
            time.sleep(0.1)
    elif self._rechazado(result, "modo " + str(mode)):
        return False
    self.flightMode = mode
    if self.verbose:
        logging.info("Pongo el dron en modo %s", str(mode))
    return True

def _arm(self, callback=None, params = None):
    self.state = "arming"

    armed = False
    if self.setFlightMode ('GUIDED'):
        result = self._enviaComando(mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM, 1)
        if not self._rechazado(result, "armar"):
            timeout = 10
            start_time = time.time()
            while time.time() - start_time < timeout:
                if self._armado:
                    armed = True
                    if self.verbose:
                        logging.info("Dron armado")
                    break
                time.sleep(0.1)
    if not armed:
        self.state = "connected"
        logging.warning("El dron no se ha armado")
        return False

    self.state = "armed"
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


def arm(self, blocking=True, callback=None, params = None):
    if self.state == 'connected':
        if blocking:
            return self._arm()
        else:
            armThread = threading.Thread(target=self._arm, args=[callback, params])
            armThread.start()
        return True
    else:
        return False

