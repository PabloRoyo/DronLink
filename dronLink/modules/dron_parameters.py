import logging
import math
import threading
import pymavlink.dialects.v20.all as dialect

import time

# ArduPilot 4.7 cambió el nombre de muchos parámetros y, en la mayoría, también las unidades
# (de centímetros a metros). En esta tabla está, para cada nombre clásico, el nombre nuevo y el número
# por el que hay que dividir el valor clásico para obtener el nuevo.
# Quien usa la librería puede usar cualquiera de los dos nombres con cualquier versión de ArduPilot. El valor
# va siempre en las unidades del nombre que se usa: RTL_ALT en centímetros y RTL_ALT_M en metros.
# Fuente: https://ardupilot.org/copter/docs/common-param-name-changes.html

PARAM_ALIASES = {

    "RTL_ALT": ("RTL_ALT_M", 100),
    "RTL_ALT_FINAL": ("RTL_ALT_FINAL_M", 100),
    "RTL_SPEED": ("RTL_SPEED_MS", 100),
    "RTL_CLIMB_MIN": ("RTL_CLIMB_MIN_M", 100),

    "WPNAV_SPEED": ("WP_SPD", 100),
    "WPNAV_SPEED_UP": ("WP_SPD_UP", 100),
    "WPNAV_SPEED_DN": ("WP_SPD_DN", 100),
    "WPNAV_RADIUS": ("WP_RADIUS_M", 100),
    "WPNAV_ACCEL": ("WP_ACC", 100),
    "WPNAV_ACCEL_Z": ("WP_ACC_Z", 100),
    "WPNAV_ACCEL_C": ("WP_ACC_CNR", 100),
    "WPNAV_JERK": ("WP_JERK", 1),
    "WPNAV_RFND_USE": ("WP_RFND_USE", 1),
    "WPNAV_TER_MARGIN": ("WP_TER_MARGIN", 1),

    "LAND_SPEED": ("LAND_SPD_MS", 100),
    "LAND_SPEED_HIGH": ("LAND_SPD_HIGH_MS", 100),
    "LAND_ALT_LOW": ("LAND_ALT_LOW_M", 100),

    "LOIT_SPEED": ("LOIT_SPEED_MS", 100),
    "LOIT_ACC_MAX": ("LOIT_ACC_MAX_M", 100),
    "LOIT_BRK_ACCEL": ("LOIT_BRK_ACC_M", 100),
    "LOIT_BRK_JERK": ("LOIT_BRK_JRK_M", 100),

    "PILOT_SPEED_UP": ("PILOT_SPD_UP", 100),
    "PILOT_SPEED_DN": ("PILOT_SPD_DN", 100),
    "PILOT_TKOFF_ALT": ("PILOT_TKO_ALT_M", 100),
    "PILOT_ACCEL_Z": ("PILOT_ACC_Z", 100),

    "CIRCLE_RADIUS": ("CIRCLE_RADIUS_M", 100),
    "ANGLE_MAX": ("ATC_ANGLE_MAX", 100),

    "SYSID_THISMAV": ("MAV_SYSID", 1),
    "SYSID_MYGCS": ("MAV_GCS_SYSID", 1)
}
for _n in range(1, 10):
    PARAM_ALIASES["RNGFND%d_MIN_CM" % _n] = ("RNGFND%d_MIN" % _n, 100)
    PARAM_ALIASES["RNGFND%d_MAX_CM" % _n] = ("RNGFND%d_MAX" % _n, 100)
    PARAM_ALIASES["RNGFND%d_GNDCLEAR" % _n] = ("RNGFND%d_GNDCLR" % _n, 100)

# ARMING_CHECK es un caso especial: indicaba las comprobaciones que hay que hacer y su sustituto,
# ARMING_SKIPCHK, indica las que hay que saltarse. El bit 0 de ARMING_CHECK significa "todas"
_TODAS_LAS_COMPROBACIONES = 0xFFFFE

def _checkToSkip(value):
    value = int(value)
    if value == 0:
        return -1
    if value & 1:
        return 0
    return ~value & _TODAS_LAS_COMPROBACIONES

def _skipToCheck(value):
    value = int(value)
    if value == 0:
        return 1
    if value == -1:
        return 0
    return ~value & _TODAS_LAS_COMPROBACIONES

def _aliasDe(name):
    # Si el parámetro tiene otro nombre retorna ese nombre y las funciones para convertir
    # un valor de este nombre al otro y al revés
    def multiplica(factor):
        # redondeo para quitar los decimales espurios de los float de 32 bits
        return lambda value: round(value * factor, 3)

    def divide(factor):
        return lambda value: value / factor

    if name == "ARMING_CHECK":
        return "ARMING_SKIPCHK", _checkToSkip, _skipToCheck
    if name == "ARMING_SKIPCHK":
        return "ARMING_CHECK", _skipToCheck, _checkToSkip
    if name in PARAM_ALIASES:
        nuevo, factor = PARAM_ALIASES[name]
        return nuevo, divide(factor), multiplica(factor)
    for clasico, (nuevo, factor) in PARAM_ALIASES.items():
        if nuevo == name:
            return clasico, multiplica(factor), divide(factor)
    return None

def _descargarTodosLosParametros(self):

    params = {}
    recibidos = set()
    total = None

    def recoge():
        # recojo parámetros hasta que pasan 2 segundos sin recibir ninguno
        nonlocal total
        while total is None or len(recibidos) < total:
            msg = self.vehicle.recv_match(
                type='PARAM_VALUE',
                blocking=True,
                timeout=2
            )
            if msg is None:
                return
            name = msg.param_id
            if isinstance(name, bytes):
                name = name.decode()
            params[name.rstrip('\x00')] = msg.param_value
            total = msg.param_count
            if msg.param_index < total:
                recibidos.add(msg.param_index)

    for intento in range(3):
        self.vehicle.mav.param_request_list_send(
            self.vehicle.target_system,
            self.vehicle.target_component
        )
        recoge()
        if total is not None:
            break

    # por radio es fácil que se pierda alguno. Vuelvo a pedir solo los que faltan
    for intento in range(3):
        pendientes = [i for i in range(total or 0) if i not in recibidos]
        if not pendientes:
            break
        for index in pendientes:
            self.vehicle.mav.param_request_read_send(
                self.vehicle.target_system,
                self.vehicle.target_component,
                b'',
                index
            )
        recoge()

    if total is None or len(recibidos) < total:
        logging.warning("No se han podido leer todos los parámetros (%s de %s)", len(recibidos), total)

    return params

def _normalizaParametros(self, raw_params):

    database = {}

    # Primero copiamos todos los parámetros sin cambios
    for name, value in raw_params.items():

        database[name] = {
            "real_name": name,
            "value": value
        }

    # Ahora añadimos los otros nombres, con el valor en las unidades que les corresponden
    for real_name, value in raw_params.items():

        alias = _aliasDe(real_name)
        if alias and alias[0] not in raw_params:

            database[alias[0]] = {
                "real_name": real_name,
                "value": alias[1](value)
            }

    return database

def _registraParametro(self, msg):
    # Se ejecuta cada vez que el autopiloto comunica el valor de un parámetro, sea porque lo hemos
    # pedido o porque lo ha cambiado otra estación de tierra
    self.parametros.update(self._normalizaParametros({msg.param_id: msg.param_value}))

def _pideParametro(self, name, intentos=1):
    # Pide el parámetro al autopiloto. Retorna True si existe
    for intento in range(intentos):
        waiting = self.message_handler.wait_for_message(
            'PARAM_VALUE',
            condition=self._checkParameter,
            params=name,
            wait=False
        )
        self.vehicle.mav.param_request_read_send(
            self.vehicle.target_system, self.vehicle.target_component,
            name.encode(encoding="utf-8"),
            -1
        )
        msg = self.message_handler.wait_now(waiting, timeout=2)
        if msg:
            self._registraParametro(msg)
            return True
    return False

def _buscaParametro(self, name):
    # Retorna la información del parámetro o None si no existe. Hay parámetros que no aparecen en la lista
    # hasta que se activa el dispositivo al que corresponden, pero que se pueden leer y escribir.
    # Por eso, si no lo tengo se lo pido al autopiloto
    if name not in self.parametros:
        alias = _aliasDe(name)
        if not self._pideParametro(name) and alias:
            self._pideParametro(alias[0])
    return self.parametros.get(name)


def _checkParameter (self, msg, param):
    if msg.param_id == param:
        return True
    else:
        return False

def _getParams(self, parameters, callback=None):
    result = []

    for name in parameters:

        info = self._buscaParametro(name)
        if info:
            result.append({
                name: info["value"]
            })
        else:
            logging.warning("Parámetro %s desconocido", name)

    if callback != None:
        if self.id == None:
            callback(result)
        else:
            callback(self.id, result)
    return result


def getParams(self, parameters, blocking=True, callback=None):
    if blocking:
        result = self._getParams(parameters)
        return result
    else:
        getParamsThread = threading.Thread(target=self._getParams, args=[parameters, callback,])
        getParamsThread.start()

def _setParams(self, parameters, callback=None, params=None):
    # Retorna True si el autopiloto ha confirmado todos los cambios
    correcto = True

    for PARAM in parameters:

        logical_name = PARAM["ID"]
        value = PARAM["Value"]

        info = self._buscaParametro(logical_name)
        if info is None:
            logging.warning("Parámetro %s desconocido", logical_name)
            correcto = False
            continue

        real_name = info["real_name"]
        real_value = value
        if real_name != logical_name:
            # el firmware usa otro nombre para este parámetro. Convierto el valor a sus unidades
            real_value = _aliasDe(logical_name)[1](value)

        if self.verbose:
            logging.info(
                "Escribiendo %s (%s) = %s",
                logical_name,
                real_name,
                real_value
            )

        reply = None
        for intento in range(3):

            # Primero registramos la espera para evitar perder la respuesta
            waiting = self.message_handler.wait_for_message(
                'PARAM_VALUE',
                condition=self._checkParameter,
                params=real_name,
                wait=False
            )

            # Enviamos el PARAM_SET
            message = dialect.MAVLink_param_set_message(
                target_system=self.vehicle.target_system,
                target_component=self.vehicle.target_component,
                param_id=real_name.encode("utf-8"),
                param_value=real_value,
                param_type=dialect.MAV_PARAM_TYPE_REAL32
            )

            self.vehicle.mav.send(message)

            # Esperamos la confirmación
            reply = self.message_handler.wait_now(waiting, timeout=2)
            if reply:
                break

        if reply is None:
            logging.warning(
                "Timeout esperando confirmación de %s",
                logical_name
            )
            correcto = False
            continue

        self._registraParametro(reply)

        # Comparación robusta para float
        if math.isclose(reply.param_value, real_value,
                        rel_tol=1e-6,
                        abs_tol=1e-6):

            if self.verbose:
                logging.info(
                    "Parámetro %s actualizado correctamente",
                    logical_name
                )

        else:

            correcto = False
            logging.warning(
                "El autopiloto ha devuelto %s=%s en lugar de %s",
                real_name,
                reply.param_value,
                real_value
            )

    if callback is not None:

        if self.id is None:

            if params is None:
                callback()
            else:
                callback(params)

        else:

            if params is None:
                callback(self.id)
            else:
                callback(self.id, params)

    return correcto


def setParams(self, parameters, blocking=True, callback=None, params = None):
    if blocking:
        return self._setParams(parameters)
    else:
        setParamsThread = threading.Thread(target=self._setParams, args=[parameters, callback, params])
        setParamsThread.start()

