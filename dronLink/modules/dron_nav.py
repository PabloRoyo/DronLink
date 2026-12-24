
'''
Coleccion de métodos para la navegación según los puntos cardinales.
El dron debe estar en estado 'volando'
Para iniciar la navegación debe ejecutarse el método startGo,
que pone en marcha el thread que mantiene el rumbo.
El rumbo puede cambiar mediante el método go que recibe como parámetro
el nuevo rumbo (north, south, etc).
Para acabar la navegación hay que ejecutar el método stopGo

'''
import logging
import math
import threading
import time
from pymavlink import mavutil
import pymavlink.dialects.v20.all as dialect

def _prepare_command(self, velocity_x, velocity_y, velocity_z, bodyRef = False):
    """
    Move vehicle in direction based on specified velocity vectors.
    """
    if bodyRef:
        # si navego en relación aal cuerpo del dron (adelante, atrás, etc) no quiero que cambie el heading

        self.fixHeading()
        msg = mavutil.mavlink.MAVLink_set_position_target_local_ned_message(
            10,  # time_boot_ms (not used)
            self.vehicle.target_system,
            self.vehicle.target_component,
            mavutil.mavlink.MAV_FRAME_BODY_OFFSET_NED,  # frame
            0b0000111111000111,  # type_mask (only speeds enabled)
            0,
            0,
            0,  # x, y, z positions (not used)
            velocity_x,
            velocity_y,
            velocity_z,  # x, y, z velocity in m/s
            0,
            0,
            0,  # x, y, z acceleration (not supported yet, ignored in GCS_Mavlink)
            0,
            0,
        )  # yaw, yaw_rate (not supported yet, ignored in GCS_Mavlink)

    else:
        # si navego en relación a los puntos cardinales si que quiero que cambie el heading
        self.unfixHeading()
        msg =  mavutil.mavlink.MAVLink_set_position_target_global_int_message(
            10,  # time_boot_ms (not used)
            self.vehicle.target_system,
            self.vehicle.target_component,
            mavutil.mavlink.MAV_FRAME_LOCAL_NED,  # frame
            0b0000111111000111,  # type_mask (only speeds enabled)
            0,
            0,
            0,  # x, y, z positions (not used)
            velocity_x,
            velocity_y,
            velocity_z,  # x, y, z velocity in m/s
            0,
            0,
            0,  # x, y, z acceleration (not supported yet, ignored in GCS_Mavlink)
            0,
            0,
        )  # yaw, yaw_rate (not supported yet, ignored in GCS_Mavlink)

    return msg


def _goingThread(self, parar):
    # cada thread tiene su propio evento de parada. Así, si se detiene la navegación y se inicia otra
    # enseguida no pueden quedar dos threads enviando órdenes a la vez
    while not parar.wait(1):
        # vuelvo a comprobar la parada con el lock que usa _stopGo. Si no, este thread podría despertar justo antes
        # de la parada y enviar la orden antigua después de la siguiente (por ejemplo, un goto), que quedaría anulada
        with self._goLock:
            if parar.is_set():
                break
            self.vehicle.mav.send(self.cmd)

def _startGo(self):
    if self.state == 'flying':
        # ponemos en marcha el thread que va recordando al dron hacia dónde debe navegar
        self.going = True
        self._goThreadStop = threading.Event()
        startGoThread = threading.Thread(target=self._goingThread, args=[self._goThreadStop])
        startGoThread.start()

def _stopGo(self):
    # detengo el thread de navegación
    with self._goLock:
        self.going = False
        if self._goThreadStop:
            self._goThreadStop.set()
            self._goThreadStop = None




def changeNavSpeed (self, speed):
    self.navSpeed = speed
    # uso el nombre clásico del parámetro, que va en cm/s. Si el firmware usa el nombre
    # nuevo (WP_SPD, en m/s) setParams hace la conversión
    newParameters = [{'ID': "WPNAV_SPEED", 'Value': speed*100}]
    self.setParams(newParameters)
    if self.verbose:
        logging.info("Nueva velocidad de navegación: %s", str(speed))
    # si estaba navegando vuelvo a ordenar que navegue en la misma dirección, ya con la nueva velocidad
    if self.going:
        self.go (self.direction)

# para cada dirección: velocidad en cada eje e indicación de si es relativa al cuerpo del dron
_D = 1 / math.sqrt(2) # en las diagonales reparto la velocidad entre los dos ejes
DIRECTIONS = {
    "North": (1, 0, 0, False),
    "South": (-1, 0, 0, False),
    "East": (0, 1, 0, False),
    "West": (0, -1, 0, False),
    "NorthWest": (_D, -_D, 0, False),
    "NorthEast": (_D, _D, 0, False),
    "SouthWest": (-_D, -_D, 0, False),
    "SouthEast": (-_D, _D, 0, False),
    "Stop": (0, 0, 0, False),
    "Forward": (1, 0, 0, True),
    "Back": (-1, 0, 0, True),
    "Left": (0, -1, 0, True),
    "Right": (0, 1, 0, True),
    "Up": (0, 0, -1, True),
    "Down": (0, 0, 1, True)
}

def go(self, direction):
    if direction not in DIRECTIONS:
        logging.warning("Dirección de navegación desconocida: %s", str(direction))
        return False
    if not self._puedeMoverse("go " + direction):
        self._stopGo()
        return False
    self._nuevaOrden('movimiento')
    speed = self.navSpeed
    x, y, z, bodyRef = DIRECTIONS[direction]
    self.direction = direction
    # primero preparo la orden y la envío. Después pongo en marcha el thread que la repite, si no lo estaba ya
    cmd = self._prepare_command(speed * x, speed * y, speed * z, bodyRef=bodyRef)
    with self._goLock:
        self.cmd = cmd
        self.vehicle.mav.send(self.cmd)
        if not self.going:
            self._startGo()
    if self.verbose:
        logging.info("Navego en dirección %s", str(direction))
    return True
