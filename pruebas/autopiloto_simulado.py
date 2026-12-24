'''
Autopiloto simulado para probar DronLink sin dron y sin instalar ningún simulador.

Habla MAVLink de verdad por TCP, como ArduCopter, así que la librería no nota la diferencia. El modelo de vuelo es
muy simple y muy rápido (el dron se mueve a 10 m/s sin inercia) para que las pruebas duren poco. A cambio, permite
provocar situaciones que con un simulador real son difíciles de conseguir: mensajes que se pierden, órdenes
rechazadas, heartbeats de otra estación de tierra, firmware antiguo o nuevo, etc.
'''
import math
import socket
import threading
import time

from pymavlink.dialects.v20 import ardupilotmega as mav

STABILIZE, ALT_HOLD, AUTO, GUIDED, LOITER, RTL, LAND = 0, 2, 3, 4, 5, 6, 9
METROS_POR_GRADO = 111319.5

COMUNES = {'FENCE_ENABLE': 0, 'FENCE_ACTION': 1, 'FENCE_ALT_MAX': 100, 'FENCE_MARGIN': 2, 'FENCE_TOTAL': 0,
           'WP_YAW_BEHAVIOR': 2, 'PILOT_THR_BHV': 0, 'FLTMODE6': 0, 'SERIAL2_PROTOCOL': 2, 'SERIAL2_BAUD': 57,
           'RNGFND2_TYPE': 0, 'AHRS_EKF_TYPE': 3, 'EK3_ENABLE': 1, 'EK3_SRC1_POSXY': 3, 'EK3_SRC1_VELXY': 3,
           'EK3_SRC1_POSZ': 1, 'EK3_SRC1_YAW': 1, 'EK3_SRC_OPTIONS': 1}
PARAMETROS = {
    # ArduPilot 4.6 y anteriores: centímetros
    'clasico': {'RTL_ALT': 1500, 'WPNAV_SPEED': 1000, 'WPNAV_SPEED_UP': 250, 'LOIT_SPEED': 1250,
                'PILOT_SPEED_UP': 250, 'LAND_SPEED': 50, 'ARMING_CHECK': 1},
    # ArduPilot 4.7 y posteriores: metros
    'nuevo': {'RTL_ALT_M': 15, 'WP_SPD': 10, 'WP_SPD_UP': 2.5, 'LOIT_SPEED_MS': 12.5,
              'PILOT_SPD_UP': 2.5, 'LAND_SPD_MS': 0.5, 'ARMING_SKIPCHK': 0}
}
# Parámetros que existen pero que ArduPilot no incluye en la lista hasta que se activa el dispositivo
OCULTOS = {'clasico': {'RNGFND2_MIN_CM': 20, 'RNGFND2_MAX_CM': 700, 'RNGFND2_ORIENT': 25, 'RNGFND2_ADDR': 0},
           'nuevo': {'RNGFND2_MIN': 0.2, 'RNGFND2_MAX': 7, 'RNGFND2_ORIENT': 25, 'RNGFND2_ADDR': 0}}


class AutopilotoSimulado:
    def __init__(self, puerto=0, firmware='nuevo', lat=41.2764398, lon=1.9882585):
        self.firmware = firmware
        self.home = (lat, lon)
        self.params = {**COMUNES, **PARAMETROS[firmware]}
        self.params = {k: float(v) for k, v in self.params.items()}
        self.ocultos = {k: float(v) for k, v in OCULTOS[firmware].items()}

        self.x = self.y = self.alt = 0.0        # posición respecto a home: norte, este y altura
        self.vx = self.vy = self.vz = 0.0       # vz positivo hacia arriba
        self.yaw = 0.0
        self._casa = (0.0, 0.0)
        self.armado = False
        self.modo = STABILIZE
        self._objetivo = None                   # (x, y, alt)
        self._velocidad = None                  # (vx, vy, vz)
        self._yawObjetivo = None
        self._finVelocidad = 0

        self.misiones = {0: [], 1: []}          # items de la misión y del geofence
        self._subiendo = None
        self._itemActual = 0
        self._finEspera = 0

        # ---- para provocar situaciones y comprobar resultados desde las pruebas
        self.recibidos = []                     # todos los mensajes recibidos: (instante, mensaje)
        self.rechazar = {}                      # {comando: resultado} órdenes que se rechazan
        self.perder = {}                        # {tipo de mensaje: número de veces que se ignora}
        self.perderParametros = set()           # índices que se pierden la primera vez que se pide la lista
        self.fence_status = None                # None (no se envía), 0 (sin violación) o 1 (violación)
        self.subida_bloqueada = False           # si es True el dron no sube al despegar

        self._servidor = socket.socket()
        self._servidor.bind(('127.0.0.1', puerto))
        self._servidor.listen(1)
        self._servidor.settimeout(0.2)
        self.puerto = self._servidor.getsockname()[1]
        self.conexion = 'tcp:127.0.0.1:%d' % self.puerto
        self._cliente = None
        self._bloqueo = threading.RLock()
        self._activo = True
        for funcion in (self._bucleRecepcion, self._bucleVuelo):
            threading.Thread(target=funcion, daemon=True).start()

    # ------------------------------------------------------------------ utilidades para las pruebas
    def cerrar(self):
        self._activo = False
        self._servidor.close()
        if self._cliente:
            self._cliente.close()

    def mensajes(self, tipo, desde=0):
        return [m for t, m in list(self.recibidos) if m.get_type() == tipo and t >= desde]

    def coloca(self, x=None, y=None, alt=None, yaw=None):
        # lleva el dron a una posición de golpe
        with self._bloqueo:
            self.x = self.x if x is None else x
            self.y = self.y if y is None else y
            self.alt = self.alt if alt is None else alt
            self.yaw = self.yaw if yaw is None else yaw % 360
            self._objetivo = None
            self._velocidad = None

    def envia(self, mensaje, sistema=1, componente=1):
        with self._bloqueo:
            if self._cliente:
                self._mav.srcSystem, self._mav.srcComponent = sistema, componente
                try:
                    self._cliente.sendall(mensaje.pack(self._mav))
                except OSError:
                    pass
                self._mav.seq = (self._mav.seq + 1) % 256

    # ------------------------------------------------------------------ recepción de mensajes
    def _bucleRecepcion(self):
        self._mav = mav.MAVLink(None, srcSystem=1, srcComponent=1)
        while self._activo:
            try:
                cliente, _ = self._servidor.accept()
            except (socket.timeout, OSError):
                continue
            cliente.settimeout(0.2)
            cliente.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            lector = mav.MAVLink(None)
            lector.robust_parsing = True
            self._cliente = cliente
            while self._activo:
                try:
                    datos = cliente.recv(4096)
                    if not datos:
                        break
                except socket.timeout:
                    continue
                except OSError:
                    break
                for mensaje in lector.parse_buffer(datos) or []:
                    self._procesa(mensaje)
            self._cliente = None

    def _procesa(self, m):
        tipo = m.get_type()
        self.recibidos.append((time.time(), m))
        if self.perder.get(tipo, 0) > 0:
            self.perder[tipo] -= 1
            return
        metodo = getattr(self, '_rx_' + tipo.lower(), None)
        if metodo:
            with self._bloqueo:
                metodo(m)

    def _enviaParametro(self, nombre, indice=65535):
        valor = self.params.get(nombre, self.ocultos.get(nombre))
        self.envia(mav.MAVLink_param_value_message(nombre.encode(), valor, mav.MAV_PARAM_TYPE_REAL32,
                                                   len(self.params), indice))

    def _rx_param_request_list(self, m):
        for i, nombre in enumerate(sorted(self.params)):
            if i in self.perderParametros:
                self.perderParametros.discard(i)
            else:
                self._enviaParametro(nombre, i)

    def _rx_param_request_read(self, m):
        nombres = sorted(self.params)
        if 0 <= m.param_index < len(nombres):
            self._enviaParametro(nombres[m.param_index], m.param_index)
        elif m.param_id in self.params or m.param_id in self.ocultos:
            self._enviaParametro(m.param_id)

    def _rx_param_set(self, m):
        for grupo in (self.params, self.ocultos):
            if m.param_id in grupo:
                grupo[m.param_id] = m.param_value
                self._enviaParametro(m.param_id)

    def _ack(self, comando, resultado=0):
        self.envia(mav.MAVLink_command_ack_message(comando, resultado))

    def _ponModo(self, modo):
        if modo != self.modo:
            self.modo = modo
            self._objetivo = self._velocidad = None

    def _rx_set_mode(self, m):
        # como las versiones recientes de ArduPilot, no envía confirmación de este mensaje
        self._ponModo(m.custom_mode)

    def _rx_command_long(self, m):
        c = m.command
        if c in self.rechazar:
            return self._ack(c, self.rechazar[c])
        resultado = 0
        if c == mav.MAV_CMD_COMPONENT_ARM_DISARM:
            self.armado = m.param1 == 1
            if self.armado:
                self._casa = (self.x, self.y)       # como ArduPilot, vuelve al punto en el que se armó
        elif c == mav.MAV_CMD_DO_SET_MODE:
            self._ponModo(int(m.param2))
        elif c == mav.MAV_CMD_NAV_TAKEOFF:
            if self.armado and self.modo == GUIDED and self.alt < 0.5:
                self._objetivo = (self.x, self.y, m.param7)
            else:
                resultado = 4
        elif c == mav.MAV_CMD_NAV_LAND:
            self._ponModo(LAND)
        elif c == mav.MAV_CMD_CONDITION_YAW:
            if self.modo == GUIDED and self.alt > 0.1:
                self._yawObjetivo = (self.yaw + m.param3 * m.param1 if m.param4 else m.param1) % 360
            else:
                resultado = 4
        elif c == mav.MAV_CMD_MISSION_START:
            if self.armado and len(self.misiones[0]) > 1:
                self._ponModo(AUTO)
                self._itemActual = 1
                self._finEspera = 0
            else:
                resultado = 4
        elif c == mav.MAV_CMD_REQUEST_MESSAGE and m.param1 == mav.MAVLINK_MSG_ID_HOME_POSITION:
            self.envia(mav.MAVLink_home_position_message(round(self.home[0] * 1e7), round(self.home[1] * 1e7), 3000,
                                                         0, 0, 0, [1, 0, 0, 0], 0, 0, 0))
        self._ack(c, resultado)

    def _rx_set_position_target_global_int(self, m):
        x = (m.lat_int / 1e7 - self.home[0]) * METROS_POR_GRADO
        y = (m.lon_int / 1e7 - self.home[1]) * METROS_POR_GRADO * math.cos(math.radians(self.home[0]))
        self._ordenMovimiento(m, x, y, m.alt, False)

    def _rx_set_position_target_local_ned(self, m):
        cuerpo = m.coordinate_frame in (mav.MAV_FRAME_BODY_NED, mav.MAV_FRAME_BODY_OFFSET_NED)
        x, y, alt = m.x, m.y, -m.z
        if m.coordinate_frame != mav.MAV_FRAME_LOCAL_NED:
            if cuerpo:
                x, y = self._giraCuerpo(x, y)
            x, y, alt = x + self.x, y + self.y, alt + self.alt
        self._ordenMovimiento(m, x, y, alt, cuerpo)

    def _giraCuerpo(self, x, y):
        a = math.radians(self.yaw)
        return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)

    def _ordenMovimiento(self, m, x, y, alt, cuerpo):
        if self.modo != GUIDED or not self.armado or self.alt < 0.1:
            return
        if m.type_mask & 0b111 == 0:
            self._objetivo, self._velocidad = (x, y, alt), None
        else:
            vx, vy = self._giraCuerpo(m.vx, m.vy) if cuerpo else (m.vx, m.vy)
            self._velocidad, self._objetivo = (vx, vy, -m.vz), None
            self._finVelocidad = time.time() + 3    # como ArduPilot, si no se repite la orden el dron se para

    # ------------------------------------------------------------------ misiones y geofence
    def _rx_mission_clear_all(self, m):
        self.misiones[m.mission_type] = []
        self.envia(mav.MAVLink_mission_ack_message(255, 0, 0, m.mission_type))

    def _rx_mission_count(self, m):
        self._subiendo = (m.mission_type, m.count, [])
        self._pideItem()

    def _pideItem(self):
        tipo, total, items = self._subiendo
        self.envia(mav.MAVLink_mission_request_message(255, 0, len(items), tipo))

    def _rx_mission_item_int(self, m):
        if not self._subiendo:
            return
        tipo, total, items = self._subiendo
        if m.seq == len(items):
            items.append(m)
        if len(items) < total:
            self._pideItem()
        else:
            self.misiones[tipo] = items
            self._subiendo = None
            self.envia(mav.MAVLink_mission_ack_message(255, 0, 0, tipo))

    def _rx_mission_request_list(self, m):
        self.envia(mav.MAVLink_mission_count_message(255, 0, len(self.misiones[m.mission_type]), m.mission_type))

    def _rx_mission_request_int(self, m):
        items = self.misiones[m.mission_type]
        if m.seq < len(items):
            i = items[m.seq]
            self.envia(mav.MAVLink_mission_item_int_message(255, 0, i.seq, i.frame, i.command, i.current, i.autocontinue,
                                                            i.param1, i.param2, i.param3, i.param4, i.x, i.y, i.z,
                                                            m.mission_type))

    def _pasoMision(self):
        # ejecuta el item actual de la misión
        items = self.misiones[0]
        if self._itemActual >= len(items):
            return
        i = items[self._itemActual]
        if i.command == mav.MAV_CMD_NAV_RETURN_TO_LAUNCH:
            self._aCasa()
            return
        if i.command == mav.MAV_CMD_NAV_TAKEOFF:
            destino = (self.x, self.y, i.z)
        elif i.command == mav.MAV_CMD_NAV_WAYPOINT:
            destino = ((i.x / 1e7 - self.home[0]) * METROS_POR_GRADO,
                       (i.y / 1e7 - self.home[1]) * METROS_POR_GRADO * math.cos(math.radians(self.home[0])), i.z)
        else:
            if i.command == mav.MAV_CMD_CONDITION_YAW:
                self._yawObjetivo = (self.yaw + i.param3 * i.param1 if i.param4 else i.param1) % 360
            self._itemActual += 1
            return
        self._objetivo = destino
        if math.dist((self.x, self.y, self.alt), destino) < 0.1:
            self.envia(mav.MAVLink_mission_item_reached_message(self._itemActual))
            self._itemActual += 1

    # ------------------------------------------------------------------ modelo de vuelo
    def _aCasa(self):
        if math.hypot(self.x - self._casa[0], self.y - self._casa[1]) > 0.2 and self.alt > 0.1:
            self._objetivo = (*self._casa, self.alt)
        else:
            self._objetivo = (self.x, self.y, 0)

    def _bucleVuelo(self):
        dt = 0.02
        paso = 0
        while self._activo:
            with self._bloqueo:
                self._vuela(dt)
                if self._cliente:
                    self._telemetria(paso)
            paso += 1
            time.sleep(dt)

    def _vuela(self, dt):
        self.vx = self.vy = self.vz = 0.0
        if not self.armado:
            return
        if self.modo == AUTO:
            self._pasoMision()
        elif self.modo == RTL:
            self._aCasa()
        elif self.modo == LAND:
            self._objetivo = (self.x, self.y, 0)

        if self._velocidad and time.time() < self._finVelocidad:
            self.vx, self.vy, self.vz = self._velocidad
        elif self._objetivo:
            d = [o - p for o, p in zip(self._objetivo, (self.x, self.y, self.alt))]
            distancia = math.sqrt(sum(c * c for c in d))
            if distancia > 0.001:
                rapidez = min(10, distancia / dt)
                self.vx, self.vy, self.vz = (c / distancia * rapidez for c in d)
        if self.subida_bloqueada:
            self.vz = min(self.vz, 0)
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.alt = max(0.0, self.alt + self.vz * dt)

        if self._yawObjetivo is not None:
            falta = (self._yawObjetivo - self.yaw + 180) % 360 - 180
            giro = max(-180 * dt, min(180 * dt, falta))
            self.yaw = (self.yaw + giro) % 360
            if abs(falta) < 0.01:
                self._yawObjetivo = None

        # en tierra y en un modo de aterrizaje: el autopiloto desarma los motores
        aterrizando = self.modo in (RTL, LAND) or (self.modo == AUTO and self._itemActual > 1)
        if aterrizando and self.alt < 0.01 and self._objetivo and self._objetivo[2] == 0:
            self.armado = False
            self._objetivo = None

    def _telemetria(self, paso):
        ms = int(time.time() * 1000) & 0xFFFFFFFF
        if paso % 10 == 0:
            base = mav.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED | (mav.MAV_MODE_FLAG_SAFETY_ARMED if self.armado else 0)
            self.envia(mav.MAVLink_heartbeat_message(mav.MAV_TYPE_QUADROTOR, mav.MAV_AUTOPILOT_ARDUPILOTMEGA,
                                                     base, self.modo, 4, 3))
        if paso % 3 == 0:
            lat = self.home[0] + self.x / METROS_POR_GRADO
            lon = self.home[1] + self.y / METROS_POR_GRADO / math.cos(math.radians(self.home[0]))
            self.envia(mav.MAVLink_global_position_int_message(
                ms, round(lat * 1e7), round(lon * 1e7), round(self.alt * 1000) + 3000, round(self.alt * 1000),
                round(self.vx * 100), round(self.vy * 100), round(-self.vz * 100), round(self.yaw * 100) % 36000))
            self.envia(mav.MAVLink_local_position_ned_message(ms, self.x, self.y, -self.alt, self.vx, self.vy, -self.vz))
        if paso % 10 == 5:
            self.envia(mav.MAVLink_sys_status_message(0, 0, 0, 0, 12587, 1250, 87, 0, 0, 0, 0, 0, 0))
            self.envia(mav.MAVLink_rc_channels_message(ms, 8, 1501, 1502, 1503, 1504, *([1500] * 14), 255))
            self.envia(mav.MAVLink_distance_sensor_message(ms, 20, 700, 321, 0, 0, 25, 255))
            if self.fence_status is not None:
                self.envia(mav.MAVLink_fence_status_message(self.fence_status, self.fence_status, 0, ms))
