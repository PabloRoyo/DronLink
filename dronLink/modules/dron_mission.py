import logging
import threading
from pymavlink import mavutil


def _getMission (self, callback=None, params = None):
    if self.verbose:
        logging.info("Inicio recogida de datos de la misión")
    mission_items = self._bajaItems(mavutil.mavlink.MAV_MISSION_TYPE_MISSION)

    if mission_items is None or len(mission_items) < 2:
        # no hay misión
        if self.verbose:
            logging.info("No hay misión")
        if callback != None:
            if self.id == None:
                callback(None)
            else:
                callback(self.id, None)
        return None
    if self.verbose:
        logging.info("El numero de datos de la misión es %s ", str(len(mission_items)))
    mission = {
        'takeOffAlt': None,
        'waypoints': []
    }
    for msg in mission_items:
        if msg.command == 22:
            mission['takeOffAlt'] = msg.z
        elif msg.command == 16:
            # el wp 0 lo ignoramos porque no pertenece a la estructura de la misión
            if msg.seq !=0:
                mission['waypoints'].append({'lat': msg.x / 1e7, 'lon': msg.y / 1e7, 'alt': msg.z})
        elif msg.command == 115:
            if msg.param4 == 0:
                mission['waypoints'].append({'rotAbs': msg.param1})
            else:
                mission['waypoints'].append({'rotRel': msg.param1, 'dir': msg.param3})

    if self.verbose:
        logging.info("Preparada la estructura de datos con la misión")
    if callback != None:
        if self.id == None:
            callback(mission)
        else:
            callback(self.id, mission)
    else:
        return mission


def _executeFlightPlan (self, flightPlan, inWaypoint= None, callback=None, params = None):
    '''El flightPlan debe especificarse con el formato de este ejemplo:
        {
            "speed": 7,
            "takeOffAlt": 5,
            "waypoints":
                [
                    {
                        'lat': 41.2763410,
                        'lon': 1.9888285,
                        'alt': 12
                    },
                    {'rotAbs': 90},
                    {
                        'lat': 41.27623,
                        'lon': 1.987,
                        'alt': 14
                    }
                    {'rotRel': 90, 'dir': -1},
                ]

        }
        El dron armará, despegara hasta la altura indicada, navegará por los waypoints y acabará
        con un RTL
        En el caso de que se haya especificado una funcion inWaypoint, al llegar a cada waypoint
        se ejecutará esa función pasándole como parámetros el indice del waypoint en la lista y el
        propio waypoint.
        '''
    if self.verbose:
        logging.info("Inicio la ejecución del plan de vuelo ")
    if 'speed' in list(flightPlan.keys()):
        speed = flightPlan['speed'] * 100  # la velocidad viene en m y hay que indicarla en cm
        speedParameter = [{'ID': "WPNAV_SPEED", 'Value': speed}]
        self.setParams(speedParameter)
        if self.verbose:
            logging.info("Asigno la velocidad: %s",str(speed))

    takeOffAlt = flightPlan['takeOffAlt']

    # si algo falla no tiene sentido continuar con el plan de vuelo
    if not self.arm() or not self.takeOff(takeOffAlt):
        logging.warning("No se ha podido iniciar el plan de vuelo")
        return False

    waypoints = flightPlan['waypoints']
    for index,wp in enumerate(waypoints):
        if 'lat' in list(wp.keys()):
            if self.verbose:
                logging.info("Vuelo al siguiente waypoint")
            if not self.goto (float (wp['lat']), float(wp['lon']), float (wp['alt'])):
                return False

            if inWaypoint:
                inWaypoint (index,wp)
        if 'rotAbs' in list(wp.keys()):
            absoluteDegrees = wp['rotAbs']
            if self.verbose:
                logging.info("Nueva orientación: %s ", str(absoluteDegrees))
            # espero a que complete el giro antes de continuar
            if not self.changeHeading(absoluteDegrees):
                return False

        if 'rotRel' in list(wp.keys()):
            angle = wp['rotRel']
            dir = wp['dir']
            if self.verbose:
                logging.info("Giro %s grados", str(angle))
            if not self.rotate(angle, 'cw' if int(dir) == 1 else 'ccw'):
                return False

    if not self.RTL():
        return False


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




def _uploadMission (self, mission, callback=None, params = None):
    '''La mision debe especificarse con el formato de este ejemplo:
        {
            "speed": 7,
            "takeOffAlt": 5,
            "waypoints":
                [
                    {
                        'lat': 41.2763410,
                        'lon': 1.9888285,
                        'alt': 12
                    },
                    {'rotAbs': 90},
                    {
                        'lat': 41.27623,
                        'lon': 1.987,
                        'alt': 14
                    }
                    {'rotRel': 90, 'dir': -1},
                ]

        }
        El dron armará, despegara hasta la altura indicada, navegará por los waypoints y acabará
        con un RTL
        '''

    if self.verbose:
        logging.info("Inicio la carga de la misión")

    takOffAlt = mission['takeOffAlt']

    waypoints = mission['waypoints']

    # preparamos la misión para cargarla en el dron

    wploader = []
    seq = 0  # Waypoint sequence begins at 0


    # El primer wp debe ser la home position.
    # Averiguamos la home position
    # La pido con el mensaje actual y, si la versión de ArduPilot no lo soporta, con el antiguo
    msg = None
    for command, param in ((mavutil.mavlink.MAV_CMD_REQUEST_MESSAGE, mavutil.mavlink.MAVLINK_MSG_ID_HOME_POSITION),
                           (mavutil.mavlink.MAV_CMD_GET_HOME_POSITION, 0)):
        waiting = self.message_handler.wait_for_message('HOME_POSITION', wait=False)
        self.vehicle.mav.command_long_send(
            self.vehicle.target_system,
            self.vehicle.target_component,
            command,
            0, param, 0, 0, 0, 0, 0, 0)
        msg = self.message_handler.wait_now(waiting, timeout=3)
        if msg:
            break
    if msg is None:
        logging.warning("No se puede cargar la misión: el dron no tiene todavía home position")
        return False
    msg = msg.to_dict()
    lat = msg['latitude']
    lon = msg['longitude']
    alt = msg['altitude'] / 1000  # viene en milímetros y la misión la necesita en metros

    # añadimos este primer waypoint a la mision
    wploader.append(mavutil.mavlink.MAVLink_mission_item_int_message(
        0, 0, seq, 0, 16, 0, 0, 0, 0, 0, 0,
        lat,
        lon,
        alt
    ))
    seq += 1

    # El siguiente elemento de la mision debe ser el comando de takeOff, en el que debemos indicar una posición
    # que será también la home position

    wploader.append(mavutil.mavlink.MAVLink_mission_item_int_message(
        self.vehicle.target_system, self.vehicle.target_component, seq,
        mavutil.mavlink.MAV_FRAME_GLOBAL_RELATIVE_ALT,
        mavutil.mavlink.MAV_CMD_NAV_TAKEOFF, 0, True,
        0, 0, 0, 0,
        lat, lon, takOffAlt
    ))
    seq += 1

    # Ahora añadimos los waypoints de la ruta
    for wp in waypoints:
        if 'lat' in list(wp.keys()):
            wploader.append(mavutil.mavlink.MAVLink_mission_item_int_message(
                self.vehicle.target_system, self.vehicle.target_component, seq,
                mavutil.mavlink.MAV_FRAME_GLOBAL_RELATIVE_ALT,
                mavutil.mavlink.MAV_CMD_NAV_WAYPOINT, 0, True,
                0, 0, 0, 0,
                round(wp["lat"] * 10 ** 7), round(wp["lon"] * 10 ** 7), wp["alt"]
            ))
            seq += 1  # Increase waypoint sequence for the next waypoint
        if 'rotAbs' in list(wp.keys()):
            heading = wp['rotAbs']
            wploader.append(mavutil.mavlink.MAVLink_mission_item_int_message(
                self.vehicle.target_system, self.vehicle.target_component, seq,
                mavutil.mavlink.MAV_FRAME_GLOBAL_RELATIVE_ALT,
                mavutil.mavlink.MAV_CMD_CONDITION_YAW, 0, True,
                int(heading), # heading
                int (45), # velocidad de rotacion
                int (1), # -1 ccw, 1 cw
                int (0), # 0 absoluto, 1 relativo
                0,0,0
            ))
            seq += 1  # Increase waypoint sequence for the next waypoint'''
            wploader.append(mavutil.mavlink.MAVLink_mission_item_int_message(
                self.vehicle.target_system, self.vehicle.target_component, seq,
                mavutil.mavlink.MAV_FRAME_GLOBAL_RELATIVE_ALT,
                mavutil.mavlink.MAV_CMD_NAV_DELAY,0, True,
                int(5),  # segundos
                0,0,0,
                0, 0, 0
            ))
            seq += 1  # Increase waypoint sequence for the next waypoint'''

        if 'rotRel' in list(wp.keys()):
            angle = wp['rotRel']
            dir = wp['dir']
            wploader.append(mavutil.mavlink.MAVLink_mission_item_int_message(
                self.vehicle.target_system, self.vehicle.target_component, seq,
                mavutil.mavlink.MAV_FRAME_GLOBAL_RELATIVE_ALT,
                mavutil.mavlink.MAV_CMD_CONDITION_YAW, 0, True,
                int(angle),
                int(45),  # velocidad de rotacion
                int(dir),  # -1 ccw, 1 cw
                int(1),  # 0 absoluto, 1 relativo
                0, 0, 0
            ))
            seq += 1  # Increase waypoint sequence for the next waypoint'''
            wploader.append(mavutil.mavlink.MAVLink_mission_item_int_message(
                self.vehicle.target_system, self.vehicle.target_component, seq,
                mavutil.mavlink.MAV_FRAME_GLOBAL_RELATIVE_ALT,
                mavutil.mavlink.MAV_CMD_NAV_DELAY,0, True,
                int(5),  # segundos
                0, 0, 0,
                0, 0, 0
            ))
            seq += 1  # Increase waypoint sequence for the next waypoint'''

    # añadimos para acabar un RTL
    wploader.append(mavutil.mavlink.MAVLink_mission_item_int_message(
        self.vehicle.target_system, self.vehicle.target_component, seq,
        mavutil.mavlink.MAV_FRAME_GLOBAL_RELATIVE_ALT,
        mavutil.mavlink.MAV_CMD_NAV_RETURN_TO_LAUNCH, 0, True,
        0, 0, 0, 0,
        0, 0, 0
    ))
    # borramos la misión que tiene ahora el autopiloto
    waiting = self.message_handler.wait_for_message(
        'MISSION_ACK', condition=self._checkItems, params=mavutil.mavlink.MAV_MISSION_TYPE_MISSION, wait=False)
    self.vehicle.mav.mission_clear_all_send( self.vehicle.target_system,  self.vehicle.target_component)
    self.message_handler.wait_now(waiting, timeout=3)
    # miro si tengo que fijar la velocidad de navegación
    if 'speed' in list(mission.keys()):
        speed = mission['speed']*100    # la velocidad viene en m y hay que indicarla en cm
        speedParameter = [{'ID': "WPNAV_SPEED", 'Value': speed}]
        self.setParams(speedParameter)


    # Enviamos los items
    if self.verbose:
        logging.info("Inicio la caraga de %s datos", str(len(wploader)))
    if not self._subeItems(wploader, mavutil.mavlink.MAV_MISSION_TYPE_MISSION):
        return False
    if self.verbose:
            logging.info("Mision cargada")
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




def _executeMission (self, callback=None, params = None):

    if self.state == 'connected' and not self._arm():
        return False
    if self.state != 'armed':
        logging.warning("No se puede ejecutar la misión: el dron tiene que estar en tierra (estado: %s)", self.state)
        return False
    if self.verbose:
        logging.info("Inicio la ejecución de la misión")

    result = self._enviaComando(mavutil.mavlink.MAV_CMD_MISSION_START)
    if self._rechazado(result, "iniciar la misión"):
        return False

    self.state = 'flying'
    # esperamos a que acabe la mision, que incluye el aterrizaje y el desarme de los motores
    if not self._esperaDesarme(('AUTO', 'RTL', 'LAND'), 'flying'):
        return False
    if self.verbose:
            logging.info("Misión completada")
    self.state = 'connected'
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


def uploadMission(self,mission, blocking=True, callback=None, params = None):
    if blocking:
        return self._uploadMission(mission)
    else:
        missionThread = threading.Thread(target=self._uploadMission, args=[mission, callback, params])
        missionThread.start()


def executeMission(self, blocking=True, callback=None, params = None):
    if blocking:
        return self._executeMission()
    else:
        missionThread = threading.Thread(target=self._executeMission, args=[callback, params])
        missionThread.start()

def getMission(self, blocking=True, callback=None, params = None):
    if blocking:
        return self._getMission()
    else:
        getMissionThread = threading.Thread(target=self._getMission, args=[callback, params])
        getMissionThread.start()

def executeFlightPlan(self, mission, blocking=True, inWaypoint = None, callback=None, params = None):
    if blocking:
        return self._executeFlightPlan(mission, inWaypoint)

    else:
        executeMissionThread = threading.Thread(target=self._executeFlightPlan, args=[mission,inWaypoint, callback, params])
        executeMissionThread.start()