'''
Funciones de uso interno que comparten el resto de módulos para enviar órdenes al autopiloto
y para esperar a que se completen, sin perder respuestas y sin quedarse esperando para siempre.
'''
import logging
import threading
import time

from pymavlink import mavutil


def _checkAck(self, msg, command):
    return msg.command == command


def _enviaComando(self, command, p1=0, p2=0, p3=0, p4=0, p5=0, p6=0, p7=0, timeout=3, enviada=None):
    # Envía un COMMAND_LONG y espera la confirmación de ESE comando (no la de cualquier otro).
    # Primero registro la espera y luego envío, para no perder la respuesta si llega muy rápido.
    # Retorna el resultado (0 = aceptado) o None si no ha llegado la confirmación
    # enviada es la función que hay que ejecutar cuando ya ha salido el mensaje (ver _enSegundoPlano)
    waiting = self.message_handler.wait_for_message(
        'COMMAND_ACK', condition=self._checkAck, params=command, wait=False)
    self.vehicle.mav.command_long_send(
        self.vehicle.target_system, self.vehicle.target_component,
        command, 0, p1, p2, p3, p4, p5, p6, p7)
    if enviada:
        enviada()
    msg = self.message_handler.wait_now(waiting, timeout=timeout)
    if msg is None:
        return None
    return msg.result


def _rechazado(self, result, accion):
    # Si no ha llegado confirmación (None) no lo considero un rechazo: puede haberse perdido el mensaje
    if result is None or result == mavutil.mavlink.MAV_RESULT_ACCEPTED \
            or result == mavutil.mavlink.MAV_RESULT_IN_PROGRESS:
        return False
    logging.warning("El autopiloto ha rechazado la orden: %s (resultado %s)", accion, result)
    return True


def _puedeMoverse(self, accion):
    if self.state == 'flying':
        return True
    logging.warning("No se puede ejecutar '%s' porque el dron no está volando (estado: %s)", accion, self.state)
    return False


def _sigueGuiado(self):
    # El dron sigue pendiente de las órdenes de movimiento mientras esté volando en modo guiado.
    return self.state == 'flying' and (self.flightMode is None or self.flightMode.startswith('GUIDED'))


def _nuevaOrden(self, tipo):
    # Numera las órdenes de movimiento y las de giro. Así, una operación que está esperando
    # a completarse puede saber que ha quedado anulada por otra posterior
    self._ordenes[tipo] = self._ordenes.get(tipo, 0) + 1
    return tipo, self._ordenes[tipo]


def _enSegundoPlano(self, operacion, *args):
    # Ejecuta una operación no bloqueante en un thread, pero no retorna hasta que la orden ha salido hacia el autopiloto.
    # La operación lo indica ejecutando la función enviada. Si no se hace así, el thread puede arrancar tarde y enviar su
    # orden después de otra que el cliente haya dado a continuación, que quedaría anulada
    enviada = threading.Event()

    def trabajo():
        try:
            operacion(*args, enviada=enviada.set)
        finally:
            enviada.set()   # si falla antes de enviar la orden no hay nada que esperar

    threading.Thread(target=trabajo).start()
    enviada.wait(2)


def _esperaEnVuelo(self, msg_type, condition, params=None, seguir=None, orden=None):
    # Espera un mensaje que cumpla la condición, pero abandona (y retorna None) si el dron se
    # desarma, se cierra la conexión, deja de cumplirse la función seguir o se da otra orden. Antes, en esos casos
    # el programa se quedaba bloqueado para siempre.
    if seguir is None:
        seguir = self._sigueGuiado
    while self._armado and self.message_handler.running and seguir() \
            and (orden is None or self._ordenes[orden[0]] == orden[1]):
        msg = self.message_handler.wait_for_message(msg_type, condition=condition, params=params, timeout=1)
        if msg:
            return msg
    logging.warning("Operación interrumpida antes de completarse (estado: %s, modo: %s)",
                    self.state, self.flightMode)
    return None


def _esperaDesarme(self, modos, estado):
    # Espera a que el autopiloto desarme los motores, que es lo que hace al completar un
    # aterrizaje, un RTL o una misión. Retorna False si el dron sale de los modos indicados
    # (por ejemplo, porque el piloto toma el control) o si otra orden ha cambiado el estado.
    modoAlcanzado = False
    while self._armado and self.message_handler.running:
        if self.state not in (estado, 'connected'):
            return False
        if self.flightMode in modos:
            modoAlcanzado = True
        elif modoAlcanzado:
            logging.warning("El dron ha pasado a modo %s antes de aterrizar", self.flightMode)
            self.state = 'flying'
            return False
        time.sleep(0.1)
    return not self._armado


def _iniciaEnvio(self, nombre, procesar, frecuencia):
    # Pone en marcha un thread que llama periódicamente a la función procesar.
    # Si ya había un envío del mismo tipo lo detiene, para que no haya dos threads a la vez
    self._detieneEnvio(nombre)
    parar = threading.Event()
    self._envios[nombre] = parar

    def bucle():
        while not parar.is_set():
            procesar()
            parar.wait(1 / frecuencia)

    threading.Thread(target=bucle).start()


def _detieneEnvio(self, nombre):
    parar = self._envios.pop(nombre, None)
    if parar:
        parar.set()


# ----- Protocolo para cargar y descargar listas de items (lo usan las misiones y los escenarios)

def _checkItems(self, msg, mission_type):
    return msg.mission_type == mission_type


def _checkItem(self, msg, params):
    mission_type, seq = params
    return msg.mission_type == mission_type and msg.seq == seq


def _subeItems(self, wploader, mission_type):
    # Retorna True si el autopiloto confirma que ha recibido todos los items
    tipos = ('MISSION_REQUEST', 'MISSION_REQUEST_INT', 'MISSION_ACK')

    def registra():
        return self.message_handler.wait_for_message(
            tipos, condition=self._checkItems, params=mission_type, wait=False)

    enviados = set()
    intentos = 0
    waiting = registra()
    self.vehicle.mav.mission_count_send(
        self.vehicle.target_system, self.vehicle.target_component, len(wploader), mission_type)
    while True:
        msg = self.message_handler.wait_now(waiting, timeout=3)
        # registro la espera del siguiente mensaje antes de contestar a este
        waiting = registra()
        if msg is None:
            intentos += 1
            if intentos > 3 or not self.message_handler.running:
                self.message_handler.cancel(waiting)
                logging.warning("El autopiloto no responde a la carga de datos")
                return False
            if not enviados:
                self.vehicle.mav.mission_count_send(
                    self.vehicle.target_system, self.vehicle.target_component, len(wploader), mission_type)
        elif msg.get_type() == 'MISSION_ACK':
            self.message_handler.cancel(waiting)
            if msg.type == mavutil.mavlink.MAV_MISSION_ACCEPTED and len(enviados) == len(wploader):
                return True
            logging.warning("El autopiloto ha rechazado los datos (código %s)", msg.type)
            return False
        elif msg.seq < len(wploader):
            if self.verbose:
                logging.info("Envío el dato %s", str(msg.seq))
            self.vehicle.mav.send(wploader[msg.seq])
            enviados.add(msg.seq)
            intentos = 0


def _bajaItems(self, mission_type):
    # Retorna la lista de items (vacía si no hay) o None si el autopiloto no responde
    def pide(tipo, condition, params, envia):
        for intento in range(3):
            waiting = self.message_handler.wait_for_message(tipo, condition=condition, params=params, wait=False)
            envia()
            msg = self.message_handler.wait_now(waiting, timeout=3)
            if msg:
                return msg
        logging.warning("El autopiloto no responde a la petición de datos")
        return None

    sistema, componente = self.vehicle.target_system, self.vehicle.target_component
    msg = pide('MISSION_COUNT', self._checkItems, mission_type,
               lambda: self.vehicle.mav.mission_request_list_send(sistema, componente, mission_type))
    if msg is None:
        return None
    items = []
    for i in range(msg.count):
        item = pide('MISSION_ITEM_INT', self._checkItem, (mission_type, i),
                    lambda: self.vehicle.mav.mission_request_int_send(sistema, componente, i, mission_type))
        if item is None:
            return None
        items.append(item)
    # confirmo la recepción, tal y como indica el protocolo
    self.vehicle.mav.mission_ack_send(sistema, componente, mavutil.mavlink.MAV_MISSION_ACCEPTED, mission_type)
    return items
