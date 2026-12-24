import logging
import threading
from pymavlink import mavutil


def _buildScenario (self, fencePoints):
    scenario = []
    # el primer item de la lista debe ser el primer punto del fence de inclusión
    item = fencePoints[0]
    if item.command == mavutil.mavlink.MAV_CMD_NAV_FENCE_POLYGON_VERTEX_INCLUSION:
        # es un poligono de inclusión
        fence = {
            'type': 'polygon',
            'waypoints' : []
        }
        num = int (item.param1) # este es el número de puntos del polígono
        lat = float(item.x / 10 ** 7)
        lon = float(item.y / 10 ** 7)
        fence['waypoints'].append ({'lat': lat, 'lon': lon})
        for i in range (1,num):
            # vamos a por el resto de puntos del poligono de inclusión
            item = fencePoints[i]
            lat = float(item.x / 10 ** 7)
            lon = float(item.y / 10 ** 7)
            fence['waypoints'].append({'lat': lat, 'lon': lon})
        idx = num
    else:
        # es un circulo
        fence = {
            'type': 'circle',
            'radius': item.param1,
            'lat':  float(item.x / 10 ** 7),
            'lon': float(item.y / 10 ** 7)
        }
        idx = 1
    scenario.append (fence)
    if len (fencePoints) == idx:
        # ya no hay fences de exclusión en el escenario
        return scenario
    else:
        # hay fences de exclusión (obstaculos)
        done = False
        while not done:
            item = fencePoints[idx]
            if item.command == mavutil.mavlink.MAV_CMD_NAV_FENCE_POLYGON_VERTEX_EXCLUSION:
                # es un poligono de exclusión
                fence = {
                    'type': 'polygon',
                    'waypoints': []
                }

                num = int(item.param1)  # este es el número de puntos del polígono
                lat = float(item.x / 10 ** 7)
                lon = float(item.y / 10 ** 7)
                fence['waypoints'].append({'lat': lat, 'lon': lon})
                for i in range(idx+1, idx+num):
                    # vamos a por el resto de puntos del poligono de inclusión
                    item = fencePoints[i]
                    lat = float(item.x / 10 ** 7)
                    lon = float(item.y / 10 ** 7)
                    fence['waypoints'].append({'lat': lat, 'lon': lon})
                idx = idx + num
            else:
                # es un circulo
                fence = {
                    'type': 'circle',
                    'radius': item.param1,
                    'lat': float(item.x / 10 ** 7),
                    'lon': float(item.y / 10 ** 7)
                }
                idx = idx + 1
            scenario.append(fence)

            if idx == len(fencePoints):
                done = True

        return scenario


def _getScenario(self, callback=None):
    if self.verbose:
        logging.info("Inicio la letura del escenario existente")
    fencePoints = self._bajaItems(mavutil.mavlink.MAV_MISSION_TYPE_FENCE)
    if not fencePoints:
        # no hay fence (o el autopiloto no contesta)
        scenario = None
        if self.verbose:
            logging.info("No hay ningún escenario")
    else:
        scenario = self._buildScenario (fencePoints)
        if self.verbose:
            logging.info("Escenario preparado, con %s waypoints", str(len(fencePoints)))

    if callback != None:
        if self.id == None:
            callback(scenario)
        else:
            callback(self.id, scenario)
    else:
        return scenario


def getScenario(self, blocking=True, callback=None):
    if blocking:
        return self._getScenario()
    else:
        getScenarioThread= threading.Thread(target=self._getScenario, args=[callback])
        getScenarioThread.start()

def _vigilaBrench(self, brench):
    # Pide que se ejecute la función brench cuando se viole alguno de los fences.
    # El autopiloto envía FENCE_STATUS continuamente, haya violación o no. Por eso hay que mirar el contenido
    if self._brenchHandler:
        # dejo de avisar a la función que se indicó para el escenario anterior
        self.message_handler.unregister_handler('FENCE_STATUS', self._brenchHandler)
        self._brenchHandler = None
    if not brench:
        return

    violado = False

    def handler(msg):
        nonlocal violado
        if msg.breach_status and not violado:
            # aviso una vez por violación y en otro thread, para que la función
            # pueda dar órdenes al dron (por ejemplo, un RTL) sin bloquear la recepción de mensajes
            threading.Thread(target=brench, args=[msg]).start()
        violado = bool(msg.breach_status)

    self._brenchHandler = handler
    self.message_handler.register_handler('FENCE_STATUS', handler)


def _setScenario(self, scenario, brench = None, callback=None, params = None):
    '''
    El escenario se recibe en forma de lista. En cada posición hay un fence que representan areas.
    El primer elemento de la lista es un fence de inclusión, que representa el área de la que el dron no va a salir.
    El resto de elementos de la lista son fences de exclusión que representan obstaculos dentro del fence de inclusión,
    que el dron no puede sobrevolar. El escenario debe tener un fence de inclusión (solo uno y es el primer elemento
    de la lista) y un número variable de fences de exclusión, que puede ser 0.
    Un fence (tanto de inclusión como de exclusión) puede ser de tipo 'polygon' o de tipo 'circle'. En el primer caso
    el fence se caracteriza por un número variable de waypoints (lat, lon). Deben ser al menos 3 puesto que representan
    los vértices del poligono. Si el fence es de tipo 'circle' debe especificarse las coordenadas (lat, lon) del centro del
    círculo y el radio en metros.
    Un ejemplo de scenario en el formato correcto es este:
    scenario = [
            {
                'type': 'polygon',
                'waypoints': [
                    {'lat': 41.2764398, 'lon': 1.9882585},
                    {'lat': 41.2761999, 'lon': 1.9883537},
                    {'lat': 41.2763854, 'lon': 1.9890994},
                    {'lat': 41.2766273, 'lon': 1.9889948}
                ]
            },
            {
                'type': 'polygon',
                'waypoints': [
                    {'lat': 41.2764801, 'lon': 1.9886541},
                    {'lat': 41.2764519, 'lon': 1.9889626},
                    {'lat': 41.2763995, 'lon': 1.9887963},
                ]
            },
            {
                'type': 'polygon',
                'waypoints': [
                    {'lat': 41.2764035, 'lon': 1.9883262},
                    {'lat': 41.2762160, 'lon': 1.9883537},
                    {'lat': 41.2762281, 'lon': 1.9884771}
                ]
            },
            {
                'type': 'circle',
                'radius': 2,
                'lat': 41.2763430,
                'lon': 1.9883953
            }
        ]

    El escenario tiene 4 fences. El primero es el de inclusión, de tipo 'polygon'. Luego tiene 3 fences de exclusión que
    representan los obstaculos. Los dos primeros son de tipo 'polygon' y el tercero es de tipo 'circle'.

    El parámetro brench es una función a la que llamaremos en el caso de que se produzca una violación de alguno de
    los fences del escenario

    '''
    # compruebo que el escenario es correcto antes de enviar nada
    if len(scenario) == 0:
        raise ValueError("El escenario debe tener al menos el fence de inclusión")
    for fence in scenario:
        if fence['type'] == 'polygon' and len(fence['waypoints']) < 3:
            raise ValueError("Los fences de tipo 'polygon' deben tener al menos 3 waypoints")

    wploader = [] # aqui prepararemos lo comandos correspondientes a cada item del escenario
    seq = 0
    # el fence de inclusión es el primero de la lista
    inclusionFence = scenario[0]
    if self.verbose:
        logging.info("Inicio envío de escenario")
    if inclusionFence['type'] == 'polygon':
        waypoints = inclusionFence ['waypoints']

        for wp in waypoints:
            # para cada waypoint añadimos el comando corresponiente
            wploader.append(mavutil.mavlink.MAVLink_mission_item_int_message(
                self.vehicle.target_system,
                self.vehicle.target_component,
                seq,  # número de secuencia de los comandos que vamos a enviar para crear el escenario
                mavutil.mavlink.MAV_FRAME_GLOBAL,
                mavutil.mavlink.MAV_CMD_NAV_FENCE_POLYGON_VERTEX_INCLUSION,
                0,
                True,
                len(waypoints),  # aqui se indica el número de waypoints del fence
                0.0,  # param2,
                0.0,  # param3
                0.0,  # param4
                round(wp['lat'] * 1e7),  # x (latitude)
                round(wp['lon'] * 1e7),  # y (longitude)
                0,  # z (altitude)
                mavutil.mavlink.MAV_MISSION_TYPE_FENCE,
            ))

            seq += 1

    else:
        # en este caso solo hay que añadir un comando
        wploader.append(mavutil.mavlink.MAVLink_mission_item_int_message(
            self.vehicle.target_system,
            self.vehicle.target_component,
            0,  # seq
            mavutil.mavlink.MAV_FRAME_GLOBAL,  # frame
            mavutil.mavlink.MAV_CMD_NAV_FENCE_CIRCLE_INCLUSION,  # command
            0,  # current
            0,  # autocontinue
            inclusionFence ['radius'],  # radio del circulo,
            0.0,  # param2,
            0.0,  # param3
            0.0,  # param4
            round( inclusionFence ['lat'] * 1e7),  # centro del círculo (lat)
            round( inclusionFence ['lon'] * 1e7),  # centro del círculo (lon)
            0,  # z (altitude)
            mavutil.mavlink.MAV_MISSION_TYPE_FENCE,
        ))
        seq = 1

    if len(scenario) > 1:
        # hay fences de exclusión
        for obstacle in scenario [1:]:
            if obstacle ['type'] == 'polygon':
                waypoints = obstacle['waypoints']
                for wp in waypoints:
                    wploader.append(mavutil.mavlink.MAVLink_mission_item_int_message(
                        self.vehicle.target_system,
                        self.vehicle.target_component,
                        seq,  # seq
                        mavutil.mavlink.MAV_FRAME_GLOBAL,
                        mavutil.mavlink.MAV_CMD_NAV_FENCE_POLYGON_VERTEX_EXCLUSION,
                        0,
                        True,
                        len(waypoints),  # param1,
                        0.0,  # param2,
                        0.0,  # param3
                        0.0,  # param4
                        round(wp['lat'] * 1e7),  # x (latitude)
                        round(wp['lon'] * 1e7),  # y (longitude)
                        0,  # z (altitude)
                        mavutil.mavlink.MAV_MISSION_TYPE_FENCE,
                    ))

                    seq += 1
            else:
                wploader.append(mavutil.mavlink.MAVLink_mission_item_int_message(
                    self.vehicle.target_system,
                    self.vehicle.target_component,
                    seq,  # seq
                    mavutil.mavlink.MAV_FRAME_GLOBAL,  # frame
                    mavutil.mavlink.MAV_CMD_NAV_FENCE_CIRCLE_EXCLUSION,  # command
                    0,  # current
                    0,  # autocontinue
                    obstacle['radius'],  # radio del circulo,
                    0.0,  # param2,
                    0.0,  # param3
                    0.0,  # param4
                    round(obstacle['lat'] * 1e7),
                    round(obstacle['lon'] * 1e7),
                    0,  # z (altitude)
                    mavutil.mavlink.MAV_MISSION_TYPE_FENCE,
                ))
                seq += 1

    if self.verbose:
        logging.info("Envío el número de waypoints: %s", str( len (wploader)))
    if not self._subeItems(wploader, mavutil.mavlink.MAV_MISSION_TYPE_FENCE):
        return False
    if self.verbose:
        logging.info("Enviados todos los waypoints")
    # si tenemos que avisar en caso de violación de alguno de los fences, pedimos mensajes para averiguar
    # y pedimos que ejecuten el callback del usuario si eso ocurre
    self._vigilaBrench(brench)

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

def setScenario (self,scenario, blocking=True,  brench = None, callback=None, params = None):
    if blocking:
        return self._setScenario(scenario, brench)
    else:
        scenarioThread = threading.Thread(target=self._setScenario, args=[scenario,brench, callback, params])
        scenarioThread.start()