import logging
import threading
import time
import math

from pymavlink import mavutil



def EstablecerLimites (self,limites , callback = None):
    '''
    Los límites se especifican de la siguiente manera:
    limites = {
            'minAlt': 2,
            'maxAlt':10,
            'inclusion': [(3,5), (7,9), (-2,4)],
            'obstaculos': [
                [(2,9), (4,7), (8,8)],
                [(-1,3), (3,3), (10,10)]
            ]
    }
    Las coordenadas son del espacio NED
    '''
    # El callback es la función que hay que llamar en caso de acercarse peligrosamente a los límites

    if 'minAlt' in limites:
        # hay límite de altura mínima
        self.minAltLocal = limites['minAlt']
    else:
        self.minAltLocal = None
    if 'maxAlt' in limites:
        # hay límite de altura máxima
        self.maxAltLocal = limites['maxAlt']
    else:
        self.maxAltLocal = None

    if 'inclusion' in limites:
        # hay un poligono de inclusión. Convierto las coordenadas gráficas en coordenadas NED
        self.inclusion = limites['inclusion']

    else:
        self.inclusion = None

    if 'obstaculos' in limites:
        # hay obstáculos. Convierto también las coordenadas
        self.obstaculos = []
        for obstaculo in limites['obstaculos']:
            self.obstaculos.append(obstaculo)
    else:
        self.obstaculos = None

    self.callback  = callback
    if self.verbose:
        logging.info("Escenario InDoor establecido")


def _ActivaLimitesIndoor(self, callback = None):
    if self.verbose:
        logging.info("Activo control de límites InDoor")
    # Esta función se ejecuta en un thread y está pendiente de que el dron no se salte los límites
    SAFE_MODES = ['GUIDED', 'LOITER', 'ALT_HOLD', 'POSHOLD']

    def avisa(cod, nivel):
        # el callback es opcional
        if callback:
            callback(self.id, cod, nivel)

    def corrigeAltura(cod, direccion):
        avisa(cod, 1)  # Aviso de que he superado la altura mínima o la máxima
        # guardo el modo que tengo en este momento
        mode = self.flightMode
        # pongo modo guiado
        self.setFlightMode('GUIDED')
        # subo o bajo 1 metro
        self.move_distance(direccion, 1)
        if self._sigueGuiado():
            # restauro el modo que tenía
            if mode != 'GUIDED':
                self.setFlightMode(mode)
            if self.verbose:
                logging.info("Vuelve a estar dentro de los límites")
            avisa(cod, 0)  # Aviso de que se ha recuperado la posición

    # El código 0 es el fence de inclusión y los siguientes son los obstáculos
    fences = []
    if self.inclusion:
        fences.append((0, self.inclusion))
    for i, obstaculo in enumerate(self.obstaculos or []):
        fences.append((i + 1, obstaculo))
    # Para cada fence, el nivel en el que estoy: 0 (seguro), 1 (peligro) o 2 (violado)
    niveles = {cod: 0 for cod, poligono in fences}
    # y la distancia a la que estaba justo al entrar en zona de peligro
    distanciaFuera = {}

    # Velocidad de loiter normal, para recuperarla al salir de la zona de peligro.
    # Vale None mientras no la he reducido
    loiterSpeed = None

    while self.checkingInDoorLimits:
        if self.state == 'flying' and self.flightMode in SAFE_MODES:
            # las comprobaciones de altura no las hago si no estoy volando o si estoy en land o RTL
            if self.minAltLocal is not None and self.alt < self.minAltLocal:
                if self.verbose:
                    logging.info("Superada la altura minima")
                corrigeAltura(-2, 'Up')
            elif self.maxAltLocal is not None and self.alt > self.maxAltLocal:
                if self.verbose:
                    logging.info("Superada la altura máxima")
                corrigeAltura(-1, 'Down')

        if self._armado:
            # veamos en qué posición estamos (coordenadas NED)
            punto = (self.position[0], self.position[1])
            for cod, poligono in fences:
                # la distancia que me separa del límite
                d = self._distancia_minima_punto_a_poligono(poligono, punto)
                # No basta con mirar la distancia: si el dron va rápido puede haber cruzado ya el límite
                dentro = self._punto_en_poligono(poligono, punto)
                violado = dentro != (cod == 0)
                # considero que estoy en peligro si me he acercado a una distancia
                # que el dron puede recorrer en 1 segundo a la velocidad que lleva en ese momento
                # pero con un mínimo de 2 metros
                if niveles[cod] < 2 and (violado or (niveles[cod] == 1 and d < 0.2)):
                    # estoy ya encima del límite o lo he cruzado
                    if self.verbose:
                        logging.info("Violación del límite %s. Retorno a casa", str(cod))
                    niveles[cod] = 2
                    distanciaFuera.setdefault(cod, 2)
                    avisa(cod, 2)
                    if self.state == 'flying' and self.flightMode in SAFE_MODES:
                        # ordeno RTL sin esperar a que acabe
                        self.RTL(blocking=False)
                elif niveles[cod] == 0 and d < max(self.groundSpeed, 2):
                    if self.verbose:
                        logging.info("En zona de peligro del límite %s", str(cod))
                    niveles[cod] = 1
                    distanciaFuera[cod] = d
                    avisa(cod, 1)
                elif niveles[cod] > 0 and not violado and d > distanciaFuera[cod]:
                    # me he alejado lo suficiente
                    if self.verbose:
                        logging.info("Fuera de peligro del límite %s", str(cod))
                    niveles[cod] = 0
                    del distanciaFuera[cod]
                    avisa(cod, 0)

        # mientras esté cerca de algún límite reduzco mucho la velocidad de loiter. En cuanto no lo esté de
        # ninguno (o esté retornando) recupero la que tenía
        peligro = 1 in niveles.values() and 2 not in niveles.values()
        if peligro and loiterSpeed is None:
            result = self.getParams(["LOIT_SPEED"])
            if result:
                loiterSpeed = result[0]['LOIT_SPEED']
                self.setParams([{'ID': "LOIT_SPEED", 'Value': 20}])
        elif not peligro and loiterSpeed is not None:
            self.setParams([{'ID': "LOIT_SPEED", 'Value': loiterSpeed}])
            loiterSpeed = None

        time.sleep(0.1)

    if loiterSpeed is not None and self.message_handler.running:
        # se ha desactivado el control mientras estaba en zona de peligro
        self.setParams([{'ID': "LOIT_SPEED", 'Value': loiterSpeed}])


def ActivaLimitesIndoor (self, callback = None):
    # El callback puede indicarse aquí o en EstablecerLimites
    if callback:
        self.callback = callback
    # inicio en un thread el bucle de control
    self.checkingInDoorLimits = True
    threading.Thread(target=self._ActivaLimitesIndoor, args=[self.callback]).start()

def DesactivaLimitesIndoor (self):
    self.checkingInDoorLimits = False
    if self.verbose:
        logging.info("Desactivo control de límites InDoor")

def _punto_en_poligono(self, poligono, punto):
    # Función que dice si un punto está dentro de un polígono, contando cuántos lados
    # cruza una semirrecta que sale del punto (si son impares, está dentro)
    x, y = punto
    dentro = False
    for i in range(len(poligono)):
        x1, y1 = poligono[i]
        x2, y2 = poligono[(i + 1) % len(poligono)]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            dentro = not dentro
    return dentro

# Las dos funciones siguientes se necesitan para calcular la distancia de un punto a un polígono

def _distancia_punto_a_segmento(self, p, v1, v2):
    # Función auxiliar que calcula la distancia entre un punto p y el segmento [v1, v2]
    # p es el punto (px, py)
    # v1 y v2 son los puntos extremos del segmento (x1, y1) y (x2, y2)

    x0, y0 = p
    x1, y1 = v1
    x2, y2 = v2

    # Calcular las diferencias
    dx = x2 - x1
    dy = y2 - y1
    mag2 = dx**2 + dy**2  # magnitud al cuadrado del segmento

    if mag2 == 0:  # si el segmento es un punto
        return math.sqrt((x0 - x1 )**2 + (y0 - y1 )**2)

    # Proyección del punto p sobre el segmento
    t = ((x0 - x1) * dx + (y0 - y1) * dy) / mag2
    t = max(0, min(1, t))  # Asegurarse de que la proyección esté en el segmento [0, 1]

    # Coordenadas del punto proyectado sobre el segmento
    px = x1 + t * dx
    py = y1 + t * dy

    # Distancia entre el punto p y el punto proyectado (px, py)
    return math.sqrt((x0 - px )**2 + (y0 - py )**2)


def _distancia_minima_punto_a_poligono(self, poligono, punto):
    # Función que calcula la distancia mínima entre un punto y los lados de un polígono
    # poligono es una lista de tuplas [(x1, y1), (x2, y2), ...]
    # punto es un punto (px, py)

    # Inicializar la distancia mínima con un valor grande
    distancia_min = float('inf')

    # Recorrer cada par de puntos consecutivos en el polígono
    for i in range(len(poligono)):
        v1 = poligono[i]
        v2 = poligono[(i + 1) % len(poligono)]  # El siguiente vértice, considerando el cierre del polígono

        # Calcular la distancia del punto al segmento
        dist = self._distancia_punto_a_segmento(punto, v1, v2)

        # Actualizar la distancia mínima
        distancia_min = min(distancia_min, dist)

    return distancia_min


def ConfiguraVueloIndoor (self, posz=2):
    # posz indica si se usa altimetro laser (2) o si se usa barometro (1)
    newParameters = [
        {'ID': "AHRS_EKF_TYPE", 'Value': 3},
        {'ID': "EK3_ENABLE", 'Value': 1},
        {'ID': "EK3_SRC1_POSXY", 'Value': 0},
        {'ID': "EK3_SRC1_VELXY", 'Value': 5},
        {'ID': "EK3_SRC1_POSZ", 'Value': posz},
        {'ID': "EK3_SRC1_YAW", 'Value': 1},
        {'ID': "EK3_SRC_OPTIONS", 'Value': 0},
        {'ID': "ARMING_CHECK", 'Value': 1048054} # para que no espere señal gps para armar
    ]
    self.setParams(newParameters)
    if self.verbose:
        logging.info("Dron configurado para vuelo InDoor")

def ConfiguraVueloExterior (self, posz=2):
    # posz indica si se usa altimetro laser (2) o si se usa barometro (1)
    newParameters = [
        {'ID': "AHRS_EKF_TYPE", 'Value': 3},
        {'ID': "EK3_ENABLE", 'Value': 1},
        {'ID': "EK3_SRC1_POSXY", 'Value': 3},
        {'ID': "EK3_SRC1_VELXY", 'Value': 3},
        {'ID': "EK3_SRC1_POSZ", 'Value': posz},
        {'ID': "EK3_SRC1_YAW", 'Value': 1},
        {'ID': "EK3_SRC_OPTIONS", 'Value': 0},
        {'ID': "ARMING_CHECK", 'Value': 1},
    ]
    self.setParams(newParameters)
    if self.verbose:
        logging.info("Dron configurado para vuelo en exterior")


def SetHome (self):
    # Establecer home en la posición actual
    self.vehicle.mav.command_long_send(
        self.vehicle.target_system,  # target_system
        self.vehicle.target_component,  # target_component
        mavutil.mavlink.MAV_CMD_DO_SET_HOME,  # comando
        0,  # confirmation
        1,  # use_current = 1 → usar posición actual
        0, 0, 0, 0, 0, 0  # los demás parámetros no se usan en este modo
    )
    if self.verbose:
        logging.info("Home establecido en el sitio en el que está el dron ahora")
