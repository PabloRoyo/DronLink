import logging
import math
import threading
import time
from pymavlink import mavutil
import pymavlink.dialects.v20.all as dialect

def _checkSpeedZero (self, msg):
    msg = msg.to_dict()
    vx = float(msg['vx'])
    vy = float(msg['vy'])
    vz = float(msg['vz'])
    speed = math.sqrt(vx * vx + vy * vy + vz * vz) / 100
    if speed < 0.1:
        return True
    else:
        return False


def _checkMoving (self, msg):
    return not self._checkSpeedZero(msg)

def _prepare_command_mov(self, step_x, step_y, step_z, bodyRef = False):
    if bodyRef:
         # si navego en relación aal cuerpo del dron (adelante, atrás, etc) no quiero que cambie el heading

         self.fixHeading()
         msg =  mavutil.mavlink.MAVLink_set_position_target_local_ned_message(
            10,  # time_boot_ms (not used)
            self.vehicle.target_system,
            self.vehicle.target_component,
            mavutil.mavlink.MAV_FRAME_BODY_OFFSET_NED,  # frame
            0b110111111000,  # type_mask (only speeds enabled)
            step_x,
            step_y,
            step_z,  # x, y, z positions (not used)
            0,
            0,
            0,  # x, y, z velocity in m/s
            0,
            0,
            0,  # x, y, z acceleration (not supported yet, ignored in GCS_Mavlink)
            0,
            0,
        )  # yaw, yaw_rate (not supported yet, ignored in GCS_Mavlink)


    else:
        # si navego en relación a los puntos cardinales si que quiero que cambie el heading

        self.unfixHeading()
        msg = mavutil.mavlink.MAVLink_set_position_target_local_ned_message(
            10,  # time_boot_ms (not used)
            self.vehicle.target_system,
            self.vehicle.target_component,
            mavutil.mavlink.MAV_FRAME_LOCAL_OFFSET_NED,  # frame
            0b110111111000,  # type_mask (only speeds enabled)
            step_x,
            step_y,
            step_z,  # x, y, z positions (not used)
            0,
            0,
            0,  # x, y, z velocity in m/s
            0,
            0,
            0,  # x, y, z acceleration (not supported yet, ignored in GCS_Mavlink)
            0,
            0,
        )  # yaw, yaw_rate (not supported yet, ignored in GCS_Mavlink)

    return msg

MOVE_DIRECTIONS = ("Forward", "Back", "Left", "Right", "Up", "Down", "Stop", "North", "South", "West", "East")

def _move_distance (self, direction, distance, callback=None, params = None):
    orden = self._nuevaOrden('movimiento')
    self._stopGo()
    step = distance
    if direction == "Forward":
        self.cmd = self._prepare_command_mov(step, 0, 0, bodyRef = True)
    if direction == "Back":
        self.cmd = self._prepare_command_mov(-step, 0, 0, bodyRef = True)
    if direction == "Left":
        self.cmd = self._prepare_command_mov(0, -step, 0, bodyRef = True)
    if direction == "Right":
        self.cmd = self._prepare_command_mov(0, step, 0, bodyRef = True)
    if direction == "Up":
        self.cmd = self._prepare_command_mov(0, 0, -step, bodyRef = True)
    if direction == "Down":
        self.cmd = self._prepare_command_mov(0, 0, step, bodyRef = True)
    if direction == "Stop":
        self.cmd = self._prepare_command_mov(0, 0, 0, bodyRef = True)

    if direction == "North":
        self.cmd = self._prepare_command_mov(step, 0, 0)
    if direction == "South":
        self.cmd = self._prepare_command_mov(-step, 0, 0)
    if direction == "West":
        self.cmd = self._prepare_command_mov(0, -step, 0)
    if direction == "East":
        self.cmd = self._prepare_command_mov(0, step, 0)
    if self.verbose:
        logging.info("Muevo en la dirección: %s", str(direction))

    self.vehicle.mav.send(self.cmd)
    # espero a que el dron empiece a moverse (como mucho 3 segundos, porque el movimiento puede ser muy corto)
    # y después a que se detenga, que es cuando ha alcanzado el destino
    self.message_handler.wait_for_message('GLOBAL_POSITION_INT', condition=self._checkMoving, timeout=3)
    # Tiene que estar parado un segundo seguido. Si al dar la orden el dron iba en sentido contrario, al invertir
    # la marcha pasa por velocidad cero, y eso no quiere decir que haya llegado
    parado = {'desde': None}
    def detenido(msg):
        if not self._checkSpeedZero(msg):
            parado['desde'] = None
            return False
        if parado['desde'] is None:
            parado['desde'] = time.time()
        return time.time() - parado['desde'] >= 1
    if self._esperaEnVuelo('GLOBAL_POSITION_INT', detenido, orden=orden) is None:
        return False
    if self.verbose:
        logging.info("Destino alcanzado")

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




def move_distance(self, direction, distance, blocking=True, callback=None, params = None):
    if direction not in MOVE_DIRECTIONS:
        logging.warning("Dirección de movimiento desconocida: %s", str(direction))
        return False
    if not self._puedeMoverse("move_distance"):
        return False
    if blocking:
        return self._move_distance(direction, distance)
    else:
        moveThread = threading.Thread(target=self._move_distance, args=[direction, distance, callback, params,])
        moveThread.start()
        return True




def setMoveSpeed (self, speed):
    msg = self.vehicle.mav.command_long_encode(
        self.vehicle.target_system, self.vehicle.target_component,
        mavutil.mavlink.MAV_CMD_DO_CHANGE_SPEED,  # Comando para cambiar la velocidad de navegación
        0,  # Confirmando
        0,
        speed,  # Velocidad máxima (-1 para no limitar)
        0, 0, 0,0, 0)  # Parámetros adicionales (no utilizados)
    self.vehicle.mav.send(msg)
    if self.verbose:
        logging.info("Nueva velocidad de movimiento %s", str(speed))

