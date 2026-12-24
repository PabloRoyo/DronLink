import math
import threading
import time

from dronLink.modules.message_handler import MessageHandler
from pymavlink import mavutil
import logging

''' Cada heartbeat dice si los motores están armados y en qué modo de vuelo está el dron.
Lo usamos para que el estado refleje siempre la realidad: el dron se desarma solo si pasa mucho tiempo
en tierra, y puede estar ya armado o volando en el momento en que nos conectamos. '''


def _handle_heartbeat(self, msg):
    if msg.autopilot == mavutil.mavlink.MAV_AUTOPILOT_INVALID:
        # este heartbeat no es del autopiloto (puede ser de otra estación de tierra)
        return
    self._armado = bool(msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)

    if not self._armado and self.state in ('armed', 'flying', 'takingOff', 'returning', 'landing'):
        self.state = 'connected'
        if self.verbose:
            logging.info("El dron se acaba de desarmar")
    elif self._armado and self.state == 'connected':
        self.state = 'flying' if self.alt > 0.5 else 'armed'

    mode = mavutil.mode_string_v10(msg)
    if not 'Mode(0x000000' in str(mode):
        self.flightMode = mode

def _record_telemetry_info(self, msg):
    if msg:
        msg = msg.to_dict()

        self.lat = float(msg['lat'] / 10 ** 7)
        self.lon = float(msg['lon'] / 10 ** 7)
        self.alt = float(msg['relative_alt'] / 1000)
        self.heading = float(msg['hdg'] / 100)
        if self.state == 'armed' and self.alt > 0.5:
            self.state = 'flying'
        vx = float(msg['vx'])
        vy = float(msg['vy'])
        self.groundSpeed = math.sqrt(vx * vx + vy * vy) / 100



def _record_local_telemetry_info(self, msg):
    if msg:
        self.position = [msg.x, msg.y, msg.z]
        self.speeds = [msg.vx, msg.vy, msg.vz]

def _record_battery_info(self, msg):
    if msg:
        self.voltage_battery =  msg.voltage_battery / 1000.0
        self.current_battery = msg.current_battery / 100.0
        self.battery_remaining = msg.battery_remaining

def _corta(*args):
    # Cuando el otro extremo cierra una conexión TCP, pymavlink se queda en un bucle que no avisa a nadie
    # y que llena la consola de mensajes. Con esto conseguimos que la lectura falle y podamos enterarnos
    raise ConnectionError("Conexión cerrada por el otro extremo")

def _detieneTodo(self):
    # paramos el envío de datos de telemetría y los controles que estén en marcha
    self.stop_sending_telemetry_info()
    self.stop_sending_local_telemetry_info()
    self.stop_sending_rc_info()
    self.stop_sending_distance_sensor_info()
    self.stopBottomGeofence()
    self.StopCheckingMinAlt()
    self.DesactivaLimitesIndoor()
    self._stopGo()

def _conexionPerdida(self):
    self._armado = False
    self.state = "disconnected"
    self._detieneTodo()

def _connect(self, connection_string, baud, callback=None, params=None, timeout=None):
    try:
        self.vehicle = mavutil.mavlink_connection(connection_string, baud)
        for nombre in ('handle_eof', 'handle_disconnect'):
            if hasattr(self.vehicle, nombre):
                setattr(self.vehicle, nombre, _corta)
        self.vehicle.mav.heartbeat_send(
            mavutil.mavlink.MAV_TYPE_GCS,
            mavutil.mavlink.MAV_AUTOPILOT_INVALID,
            0,
            0,
            0
        )
        # espero el heartbeat del autopiloto, ignorando los de otras estaciones de tierra
        limite = None if timeout is None else time.time() + timeout
        heartbeat = None
        while heartbeat is None:
            msg = self.vehicle.wait_heartbeat(timeout=1)
            if msg and msg.autopilot != mavutil.mavlink.MAV_AUTOPILOT_INVALID:
                heartbeat = msg
            elif limite and time.time() > limite:
                raise TimeoutError("El dron no responde")

        self.vehicle.target_system = heartbeat.get_srcSystem()

        time.sleep(2)
        # leo todos los parámetros
        rawParams = self._descargarTodosLosParametros()
        if self.verbose:
            logging.info("Parámetros descargados")
    except Exception as e:
        logging.error("No se ha podido conectar con %s: %s", connection_string, e)
        self.state = "disconnected"
        return False

    self.parametros = self._normalizaParametros(rawParams)
    if self.verbose:
        logging.info("Parámetros normalizados. Parámetros leidos: %s", len(rawParams))

    self.state = "connected"
    self._handle_heartbeat(heartbeat)

    # pongo en marcha el gestor de mensaje
    self.message_handler = MessageHandler(self.vehicle, self._conexionPerdida)

    # le indico los tres tipos de mensajes que quiero recibir de forma asíncrona, con los handlers correspondientes
    # a cada uno de esos tipos de mensajes
    self.message_handler.register_handler('HEARTBEAT', self._handle_heartbeat)
    self.message_handler.register_handler('GLOBAL_POSITION_INT', self._record_telemetry_info)
    self.message_handler.register_handler('LOCAL_POSITION_NED', self._record_local_telemetry_info)
    # si alguien cambia un parámetro me entero y actualizo el valor que tengo guardado
    self.message_handler.register_handler('PARAM_VALUE', self._registraParametro)
    # activo el envío de todos los streams porque necesito los datos de bateria
    self.vehicle.mav.request_data_stream_send(
        self.vehicle.target_system,
        self.vehicle.target_component,
        mavutil.mavlink.MAV_DATA_STREAM_ALL,
        10,
        1
    )
    self.message_handler.register_handler('SYS_STATUS', self._record_battery_info)

    # y ahora solicito los tipos de mensajes que quiero
    # Pido datos globales
    self.vehicle.mav.command_long_send(
        self.vehicle.target_system, self.vehicle.target_component,
        mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL, 0,
        mavutil.mavlink.MAVLINK_MSG_ID_GLOBAL_POSITION_INT,
        1e6 / self.frequency,  # frecuencia con la que queremos paquetes de telemetría
        0, 0, 0, 0,  # Unused parameters
        0
    )
    # Pido también datos locales
    self.vehicle.mav.command_long_send(
        self.vehicle.target_system, self.vehicle.target_component,
        mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL, 0,
        mavutil.mavlink.MAVLINK_MSG_ID_LOCAL_POSITION_NED,  # The MAVLink message ID
        1e6 / self.frequency,
        0, 0, 0, 0,  # Unused parameters
        0
    )



    if self.verbose:
        logging.info("Conectado con el dron")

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


def connect(self,
            connection_string,
            baud,
            freq=4,
            blocking=True,
            callback=None,
            params=None,
            id=None,
            timeout=None):
    # id es el identificador del dron. También puede indicarse al crear el objeto: Dron (id = 1)
    # timeout es el tiempo máximo (en segundos) que se espera a que el dron responda. Por defecto no hay límite
    if self.state == 'disconnected':
        if id is not None:
            self.id = id
        self.frequency = freq
        if blocking:
            return self._connect(connection_string, baud, timeout=timeout)
        else:
            self.state = 'connecting'
            connectThread = threading.Thread(target=self._connect, args=[connection_string, baud, callback, params, timeout])
            connectThread.start()
        return True
    else:
        return False


def disconnect(self):
    if self.state == 'connected':
        self.state = "disconnected"
        self._detieneTodo()
        self.message_handler.stop()
        time.sleep(1)
        self.vehicle.close()

        if self.verbose:
            logging.info("Desconectado")

        return True
    else:
        return False

def reboot (self):
    self.vehicle.mav.command_long_send(
        self.vehicle.target_system,  # ID del sistema
        self.vehicle.target_component,  # ID del componente
        mavutil.mavlink.MAV_CMD_PREFLIGHT_REBOOT_SHUTDOWN,  # Comando de reinicio
        0,  # Confirmación
        1,  # Parám 1: 1 para reiniciar el autopiloto
        0,  # Parám 2: no utilizado
        0,  # Parám 3: no utilizado
        0,  # Parám 4: no utilizado
        0,  # Parám 5: no utilizado
        0,  # Parám 6: no utilizado
        0   # Parám 7: no utilizado
    )

    if self.verbose:
        logging.info("Reinicio el dron")
