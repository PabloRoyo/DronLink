import threading
import logging


class Dron(object):
    def __init__(self, id = None, verbose = False):
        logging.basicConfig(level=logging.INFO)
        self.id = id

        self.state = "disconnected"
        ''' los otros estados son:
                  connected
                  arming
                  armed
                  takingOff
                  flying
                  returning
                  landing
              '''
        self.verbose = verbose
        self.lat = 0
        self.lon = 0
        self.alt = 0
        self.groundSpeed = 0
        self.voltage_battery = 0
        self.current_battery =0  # amperios
        self.battery_remaining = 0 # %

        self.frequency = None  #numero de muestras de telemetría por segundo

        self.going = False # se usa en dron_nav
        self.navSpeed = 1 # se usa en dron_nav
        self.direction = 'Stop' # se usa en dron_nav

        self.sendTelemetryInfo = False #usado en dron_telemetry

        self.sendLocalTelemetryInfo = False  # usado en dron_local_telemetry

        self.step = 1 # se usa en dron_mov. Son los metros que mueve en cada paso

        self.position = [0,0,0] # se usa en dron_mov para identificar la posición del dron dentro del espacio
        self.speeds = [0, 0, 0]
        self.heading = None
        self.lastDirection = None
        self.flightMode = None
        self.minAltGeofence = 0

        self.message_handler = None
        # se usa para parar la captura de datos de telemetria para que no molesten cuando quiero
        # leer parámetros

        self.distance = None
        self.orientation = None

        self.rc_throttle = 1500
        self.rc_yaw = 1500
        self.rc_pitch = 1500
        self.rc_roll = 1500

        self.parametros = {}

        self._armado = False # lo que dice el autopiloto en cada heartbeat
        self._ordenes = {}
        self._envios = {} # threads de envío periódico de datos (telemetría, RC, sensor de distancia)
        self._goThreadStop = None # se usa en dron_nav para detener el thread de navegación
        self._goLock = threading.RLock()  # para que no se mezclen la navegación y su parada
        self._brenchHandler = None # se usa en dron_geofence

        # se usan en dron_inDoor
        self.minAltLocal = None
        self.maxAltLocal = None
        self.inclusion = None
        self.obstaculos = None
        self.callback = None
        self.checkingInDoorLimits = False

        self.checkMinAlt = False # se usa en dron_bottomGeofence
        self.checkingMinAltitude = False # se usa en dron_minAltitude



    # aqui se importan los métodos de la clase Dron, que están organizados en ficheros.
    # Así podría orgenizarse la aportación de futuros alumnos que necesitasen incorporar nuevos servicios
    # para sus aplicaciones. Crearían un fichero con sus nuevos métodos y lo importarían aquí
    # Lo que no me gusta mucho es que si esa contribución nueva requiere de algún nuevo atributo de clase
    # ese atributo hay que declararlo aqui y no en el fichero con los métodos nuevos.
    # Ese es el caso del atributo going, que lo tengo que declarar aqui y preferiría poder declararlo en el fichero dron_goto

    from dronLink.modules.dron_comandos import _nuevaOrden, _checkAck, _enviaComando, _rechazado, _puedeMoverse, _sigueGuiado
    from dronLink.modules.dron_comandos import _enSegundoPlano, _esperaEnVuelo, _esperaDesarme, _iniciaEnvio, _detieneEnvio
    from dronLink.modules.dron_comandos import _checkItems, _checkItem, _subeItems, _bajaItems
    from dronLink.modules.dron_connect import connect, _connect, disconnect, _handle_heartbeat, _record_telemetry_info, _record_local_telemetry_info, reboot, _record_battery_info, _detieneTodo, _conexionPerdida
    from dronLink.modules.dron_arm import arm, _arm, setFlightMode
    from dronLink.modules.dron_takeOff import takeOff, _takeOff, _checkAltitudeReached
    from dronLink.modules.dron_RTL_Land import  RTL, land, _goDown
    Land = land # este es el nombre que aparece en la documentación y en los demostradores
    from dronLink.modules.dron_nav import _prepare_command, go, _startGo, _stopGo, _goingThread, changeNavSpeed
    from dronLink.modules.dron_heading import changeHeading, _changeHeading, fixHeading, unfixHeading, _checkHeadingReached, rotate, _rotate
    from dronLink.modules.dron_goto import goto, _goto, _distanceToDestinationInMeters, _gotoLocal, gotoLocal, _checkLocalArrived, _checkGlobalArrived,_distancia_geografica
    from dronLink.modules.dron_parameters import getParams, _getParams, setParams, _setParams, _checkParameter, _normalizaParametros, _descargarTodosLosParametros
    from dronLink.modules.dron_parameters import _registraParametro, _buscaParametro, _pideParametro
    from dronLink.modules.dron_geofence import  setScenario, _setScenario, getScenario, _getScenario, _buildScenario, _vigilaBrench
    from dronLink.modules.dron_telemetry import send_telemetry_info, stop_sending_telemetry_info

    from dronLink.modules.dron_local_telemetry import send_local_telemetry_info, stop_sending_local_telemetry_info
    from dronLink.modules.dron_mission import executeMission, _executeMission, uploadMission, _uploadMission, _getMission, getMission, executeFlightPlan, _executeFlightPlan
    from dronLink.modules.dron_altitude import change_altitude, _change_altitude
    from dronLink.modules.dron_drop import drop
    from dronLink.modules.dron_move import move_distance, _move_distance, _prepare_command_mov,setMoveSpeed, _checkSpeedZero, _checkMoving
    from dronLink.modules.dron_bottomGeofence  import startBottomGeofence, stopBottomGeofence,  _minAltChecking
    from dronLink.modules.dron_RC import send_rc, _record_rc_info, send_rc_info, stop_sending_rc_info
    from dronLink.modules.message_handler import MessageHandler
    from dronLink.modules.dron_minAltitude import CheckMinAlt, _CheckMinAlt, StopCheckingMinAlt
    from dronLink.modules.dron_inDoor import  ActivaLimitesIndoor,_ActivaLimitesIndoor
    from dronLink.modules.dron_inDoor import EstablecerLimites,DesactivaLimitesIndoor, ActivaLimitesIndoor, ConfiguraVueloIndoor, ConfiguraVueloExterior, SetHome
    from dronLink.modules.dron_inDoor import _distancia_punto_a_segmento, _distancia_minima_punto_a_poligono, _punto_en_poligono
    from dronLink.modules.dron_distanceSensor import _record_distance_info, send_distance_sensor_info, stop_sending_distance_sensor_info, ConfigureDistanceSensor

    from dronLink.modules.dron_prueba_altitud import prueba, distancia