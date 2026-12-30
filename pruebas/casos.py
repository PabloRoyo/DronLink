'''
Catálogo de pruebas de DronLink.

Cada prueba es una función con el decorador @caso. Recibe un contexto (ctx) con el dron ya conectado (ctx.dron) y
funciones para comprobar resultados. Para añadir una prueba basta con escribir otra función en este fichero: aparece
automáticamente en la versión de consola y en la gráfica.
'''
import math
import threading
import time

from nucleo import REAL, SIMULADO, SITL, Omitir, caso

TODOS = (SIMULADO, SITL, REAL)
SOLO_SIMULADO = (SIMULADO,)


# ====================================================================================== CONEXIÓN
@caso('C01', 'Conexión', 'Conectar con el dron', TODOS, limite=90,
      internas=('connect',))
def conectar(ctx):
    '''Tras conectar, el estado es connected, se han leído los parámetros y llega la telemetría.'''
    ctx.comprueba(ctx.dron.state in ('connected', 'armed', 'flying'), 'el estado es ' + ctx.dron.state)
    ctx.comprueba(len(ctx.dron.parametros) > 20, 'se han leído %d parámetros' % len(ctx.dron.parametros))
    ctx.espera(lambda: ctx.dron.heading is not None and ctx.dron.lat != 0, 5, 'llega la posición del dron')
    ctx.espera(lambda: ctx.dron.flightMode, 5, 'llega el modo de vuelo')


@caso('C02', 'Conexión', 'Conexión no bloqueante con callback', SOLO_SIMULADO,
      internas=('connect',))
def conectar_callback(ctx):
    '''El callback de connect recibe los parámetros que indica el usuario (antes recibía los del autopiloto).'''
    for id, params, esperado in ((None, None, ()), (None, 'hola', ('hola',)), (7, 'hola', (7, 'hola')), (7, None, (7,))):
        dron, auto = ctx.nueva_pareja(conectar=False, id=id)
        recibido = []
        dron.connect(auto.conexion, 115200, blocking=False, callback=lambda *a: recibido.append(a), params=params)
        ctx.espera(lambda: recibido, 15, 'se ejecuta el callback')
        ctx.comprueba(recibido[0] == esperado, 'con id=%s y params=%s recibe %s' % (id, params, str(recibido[0])[:60]))


@caso('C03', 'Conexión', 'Identificador del dron en connect', SOLO_SIMULADO)
def conectar_id(ctx):
    '''connect admite el parámetro id, como dice la documentación.'''
    dron, auto = ctx.nueva_pareja(conectar=False)
    dron.connect(auto.conexion, 115200, id=3)
    ctx.comprueba(dron.id == 3, 'el dron tiene el identificador 3')


@caso('C04', 'Conexión', 'Conectar cuando el dron no responde', SOLO_SIMULADO)
def conectar_sin_dron(ctx):
    '''Con el parámetro timeout, connect retorna False en vez de quedarse esperando para siempre.'''
    import socket
    mudo = socket.socket()
    mudo.bind(('127.0.0.1', 0))
    mudo.listen(1)
    dron = ctx.nuevo_dron()
    t = time.time()
    resultado = dron.connect('tcp:127.0.0.1:%d' % mudo.getsockname()[1], 115200, timeout=2)
    mudo.close()
    ctx.comprueba(resultado is False, 'connect retorna False')
    ctx.comprueba(time.time() - t < 10, 'ha tardado %.1f s' % (time.time() - t))
    ctx.comprueba(dron.state == 'disconnected', 'el estado es disconnected')


@caso('C05', 'Conexión', 'Parámetros que se pierden al conectar', SOLO_SIMULADO,
      internas=('_descargarTodosLosParametros',))
def conectar_con_perdidas(ctx):
    '''Si por radio se pierde algún parámetro durante la descarga, se vuelve a pedir.'''
    dron, auto = ctx.nueva_pareja(prepara=lambda a: a.perderParametros.update({2, 5, 11}))
    faltan = [p for p in auto.params if p not in dron.parametros]
    ctx.comprueba(not faltan, 'no falta ningún parámetro %s' % (faltan or ''))


@caso('C06', 'Conexión', 'Desconectar y volver a conectar', SOLO_SIMULADO)
def reconectar(ctx):
    '''Se puede desconectar y volver a conectar con el mismo objeto.'''
    dron, auto = ctx.nueva_pareja()
    ctx.comprueba(dron.disconnect() is True, 'se desconecta')
    ctx.comprueba(dron.state == 'disconnected', 'el estado es disconnected')
    dron.connect(auto.conexion, 115200)
    ctx.comprueba(dron.state == 'connected', 'vuelve a estar conectado')


@caso('C07', 'Conexión', 'Conectar con un dron que ya está volando', SOLO_SIMULADO,
      internas=('_handle_heartbeat',))
def conectar_volando(ctx):
    '''Si el dron ya está en el aire al conectar, el estado pasa a flying y se le puede ordenar aterrizar.'''
    def volando(auto):
        auto.armado, auto.modo, auto.alt = True, 4, 8
    dron, auto = ctx.nueva_pareja(prepara=volando)
    ctx.espera(lambda: dron.state == 'flying', 3, 'el estado es flying')
    ctx.comprueba(dron.land() is True, 'aterriza')
    ctx.comprueba(not auto.armado, 'el dron está en tierra y desarmado')


@caso('C08', 'Conexión', 'Se corta la conexión', SOLO_SIMULADO, vuela=True,
      internas=('_conexionPerdida', 'MessageHandler._message_loop'))
def conexion_cortada(ctx):
    '''Si se corta la conexión, el estado pasa a disconnected y las operaciones pendientes acaban.'''
    import logging
    dron, auto = ctx.nueva_pareja()
    dron.arm()
    dron.takeOff(5)
    avisos = []
    dron.send_telemetry_info(avisos.append)
    threading.Timer(1, auto.cerrar).start()
    logging.disable(logging.CRITICAL)
    try:
        ctx.comprueba(dron.goto(41.3, 1.99, 5) is False, 'el goto pendiente retorna False')
    finally:
        logging.disable(logging.NOTSET)
    ctx.comprueba(dron.state == 'disconnected', 'el estado es disconnected')
    n = len(avisos)
    time.sleep(1)
    ctx.comprueba(len(avisos) <= n + 1, 'se detiene el envío de telemetría')


# ====================================================================================== MENSAJES
@caso('G01', 'Recepción de mensajes', 'Un error en un callback no corta la recepción', SOLO_SIMULADO,
      internas=('MessageHandler._message_loop',))
def error_en_handler(ctx):
    '''Si falla una función que procesa mensajes, la librería sigue recibiendo telemetría.'''
    dron, auto = ctx.nueva_pareja()

    def falla(msg):
        raise ValueError('error provocado por la prueba')
    import logging
    logging.disable(logging.CRITICAL)
    try:
        dron.message_handler.register_handler('SYS_STATUS', falla)
        time.sleep(0.6)
    finally:
        dron.message_handler.unregister_handler('SYS_STATUS', falla)
        logging.disable(logging.NOTSET)
    auto.coloca(alt=33)
    ctx.espera(lambda: abs(dron.alt - 33) < 0.1, 2, 'sigue llegando la telemetría')


@caso('G02', 'Recepción de mensajes', 'Heartbeats de otra estación de tierra', SOLO_SIMULADO,
      internas=('_handle_heartbeat',))
def heartbeat_ajeno(ctx):
    '''Los heartbeats de Mission Planner u otra estación de tierra no alteran el estado ni el modo del dron.'''
    from pymavlink.dialects.v20 import ardupilotmega as mav
    dron, auto = ctx.nueva_pareja()
    dron.arm()
    ctx.comprueba(dron.state == 'armed', 'el dron está armado')
    for i in range(10):
        auto.envia(mav.MAVLink_heartbeat_message(mav.MAV_TYPE_GCS, mav.MAV_AUTOPILOT_INVALID, 89, 0, 4, 3), sistema=255)
        time.sleep(0.05)
        ctx.comprueba(dron.state == 'armed', 'sigue armado') if i == 9 else None
        if dron.state != 'armed':
            ctx.comprueba(False, 'un heartbeat ajeno ha cambiado el estado a ' + dron.state)
    ctx.comprueba(dron.flightMode == 'GUIDED', 'el modo sigue siendo GUIDED')


@caso('G03', 'Recepción de mensajes', 'Detectar que el dron se ha desarmado solo', SOLO_SIMULADO,
      internas=('_handle_heartbeat',))
def desarme_solo(ctx):
    '''Si el autopiloto desarma los motores por inactividad, el estado vuelve a connected.'''
    dron, auto = ctx.nueva_pareja()
    dron.arm()
    ctx.comprueba(dron.state == 'armed', 'el dron está armado')
    auto.armado = False
    ctx.espera(lambda: dron.state == 'connected', 2, 'el estado vuelve a connected')
    ctx.comprueba(dron.arm() is True, 'se puede volver a armar')


# ====================================================================================== TELEMETRÍA
@caso('T01', 'Telemetría', 'Telemetría global', TODOS)
def telemetria_global(ctx):
    '''Se reciben todos los datos con la frecuencia indicada al conectar y se puede detener.'''
    datos = []
    ctx.dron.send_telemetry_info(lambda *a: datos.append(a[-1]))
    time.sleep(2)
    ctx.dron.stop_sending_telemetry_info()
    esperados = 2 * ctx.dron.frequency
    ctx.casi(len(datos), esperados, esperados * 0.4, 'paquetes recibidos en 2 segundos')
    claves = {'lat', 'lon', 'alt', 'groundSpeed', 'heading', 'state', 'flightMode', 'voltage_battery',
              'current_battery', 'battery_remaining'}
    ctx.comprueba(claves <= set(datos[-1]), 'contienen todos los datos')
    ctx.comprueba(abs(datos[-1]['lat']) <= 90 and datos[-1]['lat'] != 0, 'la latitud es %s' % datos[-1]['lat'])
    ctx.comprueba(datos[-1]['voltage_battery'] > 0, 'la batería está a %.2f V' % datos[-1]['voltage_battery'])
    time.sleep(0.5)
    n = len(datos)
    time.sleep(1)
    ctx.comprueba(len(datos) == n, 'no llegan más datos después de detener el envío')


@caso('T02', 'Telemetría', 'Telemetría local', TODOS)
def telemetria_local(ctx):
    '''Se recibe la posición y la velocidad en coordenadas NED.'''
    datos = []
    ctx.dron.send_local_telemetry_info(lambda *a: datos.append(a[-1]))
    time.sleep(1.5)
    ctx.dron.stop_sending_local_telemetry_info()
    ctx.comprueba(len(datos) >= 3, 'se han recibido %d paquetes' % len(datos))
    ctx.comprueba({'posX', 'posY', 'posZ', 'velX', 'velY', 'velZ'} <= set(datos[-1]), 'contienen todos los datos')


@caso('T03', 'Telemetría', 'Reiniciar el envío no duplica los datos',
      internas=('_iniciaEnvio', '_detieneEnvio'))
def telemetria_reinicio(ctx):
    '''Detener el envío y volver a pedirlo enseguida no deja dos envíos en marcha.'''
    datos = []

    def recibe(*a):
        datos.append(a[-1])
    for i in range(3):
        ctx.dron.send_telemetry_info(recibe)
        ctx.dron.stop_sending_telemetry_info()
    ctx.dron.send_telemetry_info(recibe)
    time.sleep(0.5)
    datos.clear()
    time.sleep(2)
    ctx.dron.stop_sending_telemetry_info()
    ctx.casi(len(datos), 2 * ctx.dron.frequency, 2 * ctx.dron.frequency * 0.4, 'paquetes recibidos en 2 segundos')


@caso('T04', 'Telemetría', 'La altura no se pone a cero al pedir telemetría', SOLO_SIMULADO)
def telemetria_altura(ctx):
    '''Antes, pedir telemetría durante el vuelo ponía la altura a 0 por un instante y podía disparar los controles.'''
    dron, auto = ctx.nueva_pareja()
    auto.coloca(alt=12)
    ctx.espera(lambda: abs(dron.alt - 12) < 0.1, 2, 'el dron está a 12 metros')
    alturas = []
    for i in range(10):
        dron.send_telemetry_info(lambda t: alturas.append(t['alt']))
        time.sleep(0.1)
        dron.stop_sending_telemetry_info()
    ctx.comprueba(alturas and min(alturas) > 11, 'la altura mínima comunicada es %s' % (min(alturas) if alturas else '-'))


@caso('T05', 'Telemetría', 'Canales de radio', SOLO_SIMULADO)
def telemetria_rc(ctx):
    '''Se reciben los valores de la emisora y se puede detener el envío.'''
    datos = []
    ctx.dron.send_rc_info(datos.append, freq=10)
    ctx.espera(lambda: datos and datos[-1]['throttle'] == 1503, 2, 'llegan los valores de la emisora')
    ctx.comprueba(datos[-1] == {'roll': 1501, 'pitch': 1502, 'throttle': 1503, 'yaw': 1504}, 'los canales son correctos')
    ctx.dron.stop_sending_rc_info()
    time.sleep(0.3)
    n = len(datos)
    time.sleep(0.5)
    ctx.comprueba(len(datos) == n, 'no llegan más datos después de detener el envío')


@caso('T06', 'Telemetría', 'Sensor de distancia', SOLO_SIMULADO)
def telemetria_distancia(ctx):
    '''Se reciben la distancia y la orientación del sensor.'''
    datos = []
    ctx.dron.send_distance_sensor_info(datos.append, freq=10)
    ctx.espera(lambda: datos and datos[-1]['distance'] == 321, 2, 'llega la distancia')
    ctx.dron.stop_sending_distance_sensor_info()
    ctx.comprueba(datos[-1]['orientation'] == 25, 'llega la orientación')


# ====================================================================================== PARÁMETROS
@caso('P01', 'Parámetros', 'Leer parámetros', TODOS)
def leer_parametros(ctx):
    '''Se leen parámetros con el nombre clásico y los valores están en centímetros, sea cual sea el firmware.'''
    nombres = ['RTL_ALT', 'PILOT_SPEED_UP', 'FENCE_ACTION', 'FENCE_ENABLE', 'FENCE_ALT_MAX']
    resultado = ctx.dron.getParams(nombres)
    ctx.log(str(resultado))
    ctx.comprueba([list(r)[0] for r in resultado] == nombres, 'llegan todos y en el mismo orden')
    ctx.comprueba(resultado[0]['RTL_ALT'] == 0 or resultado[0]['RTL_ALT'] >= 100,
                  'RTL_ALT está en centímetros: %s' % resultado[0]['RTL_ALT'])


@caso('P02', 'Parámetros', 'Escribir parámetros y conversión de unidades')
def escribir_parametros(ctx):
    '''Escribir RTL_ALT = 2000 (cm) pone 20 metros, también en ArduPilot 4.7 o posterior, donde el parámetro va en metros.'''
    original = ctx.dron.getParams(['RTL_ALT'])[0]['RTL_ALT']
    ctx.comprueba(ctx.dron.setParams([{'ID': 'RTL_ALT', 'Value': 2000}]) is True, 'el autopiloto confirma el cambio')
    ctx.casi(ctx.dron.getParams(['RTL_ALT'])[0]['RTL_ALT'], 2000, 0.5, 'RTL_ALT leído')
    ctx.casi(ctx.dron.getParams(['RTL_ALT_M'])[0]['RTL_ALT_M'], 20, 0.01, 'RTL_ALT_M leído')
    ctx.dron.setParams([{'ID': 'RTL_ALT', 'Value': original}])


@caso('P03', 'Parámetros', 'Velocidad de navegación')
def velocidad_navegacion(ctx):
    '''changeNavSpeed(3) pone 3 m/s. Antes escribía 300 en WP_SPD, que en el firmware nuevo son 300 m/s.'''
    ctx.dron.changeNavSpeed(3)
    ctx.casi(ctx.dron.getParams(['WP_SPD'])[0]['WP_SPD'], 3, 0.01, 'velocidad en m/s')
    if ctx.auto:
        ctx.casi(ctx.auto.params['WP_SPD'], 3, 0.01, 'valor que tiene el autopiloto')
    ctx.dron.changeNavSpeed(1)


@caso('P04', 'Parámetros', 'Firmware anterior a 4.7', SOLO_SIMULADO,
      internas=('_normalizaParametros',))
def firmware_clasico(ctx):
    '''Con un firmware antiguo, los nombres clásicos y los nuevos también funcionan y se convierten bien.'''
    dron, auto = ctx.nueva_pareja(firmware='clasico')
    dron.changeNavSpeed(3)
    ctx.casi(auto.params['WPNAV_SPEED'], 300, 0.1, 'WPNAV_SPEED en cm/s')
    dron.setParams([{'ID': 'RTL_ALT_M', 'Value': 12}])
    ctx.casi(auto.params['RTL_ALT'], 1200, 0.1, 'RTL_ALT en cm')
    ctx.casi(dron.getParams(['LOIT_SPEED_MS'])[0]['LOIT_SPEED_MS'], 12.5, 0.01, 'LOIT_SPEED_MS en m/s')


@caso('P05', 'Parámetros', 'Parámetro que no existe',
      internas=('_buscaParametro',))
def parametro_desconocido(ctx):
    '''Un parámetro desconocido no impide leer los demás, y al escribirlo setParams retorna False.'''
    resultado = ctx.dron.getParams(['NO_EXISTE', 'FENCE_ACTION'])
    ctx.comprueba(len(resultado) == 1 and 'FENCE_ACTION' in resultado[0], 'se lee el que existe')
    ctx.comprueba(ctx.dron.setParams([{'ID': 'NO_EXISTE', 'Value': 1}]) is False, 'escribirlo retorna False')


@caso('P06', 'Parámetros', 'Cambios hechos desde otra estación de tierra', SOLO_SIMULADO,
      internas=('_registraParametro',))
def parametro_cambiado_fuera(ctx):
    '''Si se cambia un parámetro desde Mission Planner, getParams da el valor nuevo.'''
    dron, auto = ctx.nueva_pareja()
    auto.params['FENCE_ACTION'] = 4.0
    auto._enviaParametro('FENCE_ACTION')    # ArduPilot avisa a todas las estaciones de tierra
    time.sleep(0.3)
    ctx.comprueba(dron.getParams(['FENCE_ACTION'])[0]['FENCE_ACTION'] == 4, 'se obtiene el valor actualizado')


@caso('P07', 'Parámetros', 'Repetir la escritura si se pierde el mensaje', SOLO_SIMULADO)
def parametro_perdido(ctx):
    '''Si se pierde la orden por radio, la librería la repite.'''
    dron, auto = ctx.nueva_pareja()
    auto.perder['PARAM_SET'] = 1
    ctx.comprueba(dron.setParams([{'ID': 'FENCE_ACTION', 'Value': 2}]) is True, 'el cambio se confirma')
    ctx.comprueba(auto.params['FENCE_ACTION'] == 2, 'el autopiloto tiene el valor nuevo')


@caso('P08', 'Parámetros', 'Configurar vuelo interior y exterior', SOLO_SIMULADO)
def configurar_interior(ctx):
    '''ConfiguraVueloIndoor existe y desactiva solo la comprobación del GPS, también en el firmware nuevo.'''
    for firmware, nombre, interior, exterior in (('clasico', 'ARMING_CHECK', 1048054, 1), ('nuevo', 'ARMING_SKIPCHK', 520, 0)):
        dron, auto = ctx.nueva_pareja(firmware=firmware)
        dron.ConfiguraVueloIndoor()
        ctx.comprueba(auto.params['EK3_SRC1_POSXY'] == 0, 'sin posición GPS')
        ctx.comprueba(auto.params[nombre] == interior, '%s = %d en interior' % (nombre, auto.params[nombre]))
        dron.ConfiguraVueloExterior()
        ctx.comprueba(auto.params[nombre] == exterior, '%s = %d en exterior' % (nombre, auto.params[nombre]))


@caso('P09', 'Parámetros', 'Configurar el sensor de distancia', SOLO_SIMULADO)
def configurar_sensor(ctx):
    '''Se configura el TFmini aunque sus parámetros no aparezcan en la lista, y un sensor desconocido se rechaza.'''
    dron, auto = ctx.nueva_pareja()
    dron.ConfigureDistanceSensor('TFmini')
    ctx.comprueba(auto.params['RNGFND2_TYPE'] == 20, 'tipo de sensor')
    ctx.casi(auto.ocultos['RNGFND2_MAX'], 6, 0.01, 'alcance máximo en metros')
    ctx.casi(auto.ocultos['RNGFND2_MIN'], 0.3, 0.01, 'alcance mínimo en metros')
    # 246 es la orden de reiniciar el autopiloto
    reinicios = lambda: len([m for m in auto.mensajes('COMMAND_LONG') if m.command == 246])
    ctx.espera(lambda: reinicios() == 1, 3, 'se reinicia el autopiloto')
    ctx.comprueba(dron.ConfigureDistanceSensor('otro') is False, 'un sensor desconocido se rechaza')
    time.sleep(0.5)
    ctx.comprueba(reinicios() == 1, 'y no se vuelve a reiniciar el autopiloto')


# ====================================================================================== VUELO BÁSICO
@caso('V01', 'Vuelo', 'Armar y despegar a una altura con decimales', TODOS, vuela=True)
def despegar(ctx):
    '''Despega a 2,5 metros. Antes, una altura con decimales dejaba a la librería sin recibir datos.'''
    ctx.en_tierra()
    ctx.arma()
    ctx.comprueba(ctx.dron.state == 'armed', 'el dron está armado')
    ctx.comprueba(ctx.dron.takeOff(2.5) is True, 'takeOff se completa')
    ctx.casi(ctx.dron.alt, 2.5, 0.6, 'altura')
    ctx.comprueba(ctx.dron.state == 'flying', 'el estado es flying')


@caso('V02', 'Vuelo', 'Despegue no bloqueante con callback', vuela=True)
def despegar_callback(ctx):
    '''takeOff retorna enseguida y ejecuta el callback, con su parámetro, al alcanzar la altura.'''
    ctx.en_tierra()
    ctx.arma()
    avisos = []
    t = time.time()
    ctx.dron.takeOff(5, blocking=False, callback=lambda p: avisos.append((p, ctx.dron.alt)), params='en el aire')
    ctx.comprueba(time.time() - t < 0.5, 'la llamada no bloquea')
    ctx.espera(lambda: avisos, 40, 'se ejecuta el callback')
    ctx.comprueba(avisos[0][0] == 'en el aire', 'recibe su parámetro')
    ctx.casi(avisos[0][1], 5, 0.8, 'altura en ese momento')


@caso('V03', 'Vuelo', 'Orientar el dron al norte (0 grados)', TODOS, vuela=True,
      internas=('_checkHeadingReached',))
def heading_norte(ctx):
    '''changeHeading(0) termina. Antes cortaba la recepción de datos y no terminaba nunca.'''
    ctx.en_el_aire()
    ctx.comprueba(ctx.dron.changeHeading(90) is True, 'changeHeading(90) se completa')
    ctx.casi_rumbo(ctx.dron.heading, 90, 8, 'orientación')
    ctx.comprueba(ctx.dron.changeHeading(0) is True, 'changeHeading(0) se completa')
    ctx.casi_rumbo(ctx.dron.heading, 0, 8, 'orientación')


@caso('V04', 'Vuelo', 'Orientaciones a los dos lados del norte', vuela=True,
      internas=('_checkHeadingReached',))
def heading_norte_lados(ctx):
    '''Con el dron a 358 grados, pedir 1 grado se da por alcanzado (la diferencia real es de 3 grados).'''
    ctx.en_el_aire()
    ctx.comprueba(ctx.dron.changeHeading(358) is True, 'changeHeading(358) se completa')
    ctx.comprueba(ctx.dron.changeHeading(1) is True, 'changeHeading(1) se completa')
    ctx.casi_rumbo(ctx.dron.heading, 1, 8, 'orientación')
    ctx.comprueba(ctx.dron.changeHeading(360) is True, 'changeHeading(360) se completa')


@caso('V05', 'Vuelo', 'Rotar en los dos sentidos', TODOS, vuela=True)
def rotar(ctx):
    '''rotate gira los grados indicados en cada sentido, también al pasar por el norte.'''
    ctx.en_el_aire()
    ctx.dron.changeHeading(30)
    time.sleep(1 if ctx.modo == SIMULADO else 3)
    ctx.comprueba(ctx.dron.rotate(60, 'ccw') is True, 'rotate(60, ccw) se completa')
    ctx.casi_rumbo(ctx.dron.heading, 330, 12, 'orientación')
    time.sleep(1 if ctx.modo == SIMULADO else 3)
    ctx.comprueba(ctx.dron.rotate(90) is True, 'rotate(90) se completa')
    ctx.casi_rumbo(ctx.dron.heading, 60, 12, 'orientación')


@caso('V06', 'Vuelo', 'Navegar en todas las direcciones', vuela=True, limite=90)
def navegar(ctx):
    '''go mueve el dron hacia donde se le indica y a la velocidad fijada, también en diagonal.'''
    ctx.en_el_aire()
    ctx.dron.changeHeading(90)
    ctx.dron.changeNavSpeed(2)
    segundos = 1.5 if ctx.modo == SIMULADO else 5
    r = math.sqrt(0.5)
    # con el dron mirando al este, delante es el este y la derecha es el sur
    direcciones = {'North': (1, 0), 'South': (-1, 0), 'East': (0, 1), 'West': (0, -1), 'NorthEast': (r, r),
                   'SouthWest': (-r, -r), 'NorthWest': (r, -r), 'SouthEast': (-r, r)}
    for direccion, (x, y) in direcciones.items():
        ctx.comprueba(ctx.dron.go(direccion) is not False, 'go ' + direccion)
        time.sleep(segundos)
        vx, vy, vz = ctx.dron.speeds
        ctx.comprueba(math.dist((vx, vy), (2 * x, 2 * y)) < 0.7,
                      '%s: velocidad (%.1f, %.1f), esperada (%.1f, %.1f)' % (direccion, vx, vy, 2 * x, 2 * y))
    ctx.dron.go('Stop')
    time.sleep(segundos)
    ctx.comprueba(math.hypot(*ctx.dron.speeds[:2]) < 0.4, 'Stop: el dron se detiene')
    # las direcciones relativas al dron dependen de su orientación
    a = math.radians(ctx.dron.heading)
    for direccion, (x, y) in {'Forward': (math.cos(a), math.sin(a)), 'Right': (-math.sin(a), math.cos(a))}.items():
        ctx.dron.go(direccion)
        time.sleep(segundos)
        vx, vy, vz = ctx.dron.speeds
        ctx.comprueba(math.dist((vx, vy), (2 * x, 2 * y)) < 0.7,
                      '%s: velocidad (%.1f, %.1f), esperada (%.1f, %.1f)' % (direccion, vx, vy, 2 * x, 2 * y))
    ctx.dron.go('Up')
    time.sleep(segundos)
    ctx.comprueba(ctx.dron.speeds[2] < -0.5, 'Up: el dron sube')
    ctx.dron.go('Stop')
    time.sleep(1)
    ctx.dron.changeNavSpeed(1)


@caso('V07', 'Vuelo', 'Cambios rápidos de dirección', SOLO_SIMULADO, vuela=True,
      internas=('_goingThread',))
def navegar_rapido(ctx):
    '''Tras muchos cambios seguidos solo queda un envío periódico de órdenes, y manda la última dirección.'''
    dron, auto = ctx.nueva_pareja()
    dron.arm()
    dron.takeOff(5)
    for direccion in ('North', 'South', 'East', 'West') * 3:
        dron.go(direccion)
        dron.move_distance('Stop', 0, blocking=False)
        time.sleep(0.05)
    dron.go('North')
    time.sleep(1.5)
    desde = time.time()
    time.sleep(3)
    ordenes = [m for tipo in ('SET_POSITION_TARGET_GLOBAL_INT', 'SET_POSITION_TARGET_LOCAL_NED')
               for m in auto.mensajes(tipo, desde)]
    ctx.comprueba(2 <= len(ordenes) <= 4, 'órdenes enviadas en 3 segundos: %d (esperadas 3)' % len(ordenes))
    ctx.comprueba(all(m.vx > 0 for m in ordenes), 'todas son hacia el norte')


@caso('V08', 'Vuelo', 'Mover una distancia', TODOS, vuela=True, limite=90,
      internas=('_checkMoving', '_checkSpeedZero'))
def mover(ctx):
    '''move_distance recorre los metros indicados en cada dirección.'''
    ctx.en_el_aire()
    ctx.dron.changeHeading(90)
    time.sleep(1 if ctx.modo == SIMULADO else 3)
    for direccion, metros in (('North', 6), ('Forward', 5), ('Up', 3)):
        # calculo la orientación en cada movimiento, porque al ir hacia un punto cardinal el dron gira hacia él
        a = math.radians(ctx.dron.heading)
        dx, dy, dz = {'North': (1, 0, 0), 'Forward': (math.cos(a), math.sin(a), 0), 'Up': (0, 0, -1)}[direccion]
        x, y, z = ctx.dron.position
        ctx.comprueba(ctx.dron.move_distance(direccion, metros) is True, 'move_distance(%s, %d) se completa' % (direccion, metros))
        recorrido = [p - q for p, q in zip(ctx.dron.position, (x, y, z))]
        error = math.dist(recorrido, (dx * metros, dy * metros, dz * metros))
        ctx.casi(error, 0, 1.2, 'error en metros')


@caso('V09', 'Vuelo', 'Ir a un punto geográfico', TODOS, vuela=True)
def ir_a_punto(ctx):
    '''goto lleva al dron a la latitud, longitud y altura indicadas.'''
    ctx.en_el_aire()
    lat, lon = ctx.punto(8, -6)
    ctx.comprueba(ctx.dron.goto(lat, lon, 6.5) is True, 'goto se completa')
    ctx.casi((ctx.dron.lat - lat) * 111319.5, 0, 1, 'error norte-sur en metros')
    ctx.casi((ctx.dron.lon - lon) * 111319.5 * math.cos(math.radians(lat)), 0, 1, 'error este-oeste en metros')
    ctx.casi(ctx.dron.alt, 6.5, 0.8, 'altura')


@caso('V10', 'Vuelo', 'Ir a una posición local', TODOS, vuela=True)
def ir_a_local(ctx):
    '''gotoLocal lleva al dron a la posición indicada en metros respecto al origen.'''
    ctx.en_el_aire()
    x, y = ctx.dron.position[0] + 5, ctx.dron.position[1] + 5
    ctx.comprueba(ctx.dron.gotoLocal(x, y, 6) is True, 'gotoLocal se completa')
    ctx.casi(ctx.distancia(x, y), 0, 1, 'error en metros')


@caso('V11', 'Vuelo', 'Cambiar la altura', TODOS, vuela=True)
def cambiar_altura(ctx):
    '''change_altitude admite decimales y detiene la navegación que estuviera en marcha.'''
    ctx.en_el_aire()
    if ctx.modo != REAL:
        ctx.dron.go('North')
        time.sleep(1)
    ctx.comprueba(ctx.dron.change_altitude(7.5) is True, 'change_altitude(7.5) se completa')
    ctx.casi(ctx.dron.alt, 7.5, 0.7, 'altura')
    time.sleep(1.5 if ctx.modo == SIMULADO else 4)
    ctx.comprueba(ctx.dron.groundSpeed < 0.5, 'el dron ya no navega')


@caso('V12', 'Vuelo', 'Guiar el dron por radio control (LOITER)', vuela=True)
def radio_control(ctx):
    '''Se cambia a LOITER y se envían las órdenes de una emisora.'''
    ctx.en_el_aire()
    ctx.comprueba(ctx.dron.setFlightMode('LOITER') is True, 'pasa a modo LOITER')
    for i in range(20):
        ctx.dron.send_rc(1500, 1500, 1500, 1500)
        time.sleep(0.05)
    if ctx.auto:
        ctx.comprueba(ctx.auto.mensajes('RC_CHANNELS_OVERRIDE')[-1].chan3_raw == 1500, 'el autopiloto recibe las órdenes')
    else:
        for i in range(50):
            ctx.dron.send_rc(1500, 1300, 1500, 1500)
            time.sleep(0.05)
        ctx.comprueba(ctx.dron.groundSpeed > 0.5, 'el dron se mueve a %.1f m/s' % ctx.dron.groundSpeed)
        for i in range(60):
            ctx.dron.send_rc(1500, 1500, 1500, 1500)
            time.sleep(0.05)
    ctx.comprueba(ctx.dron.setFlightMode('NO_EXISTE') is False, 'un modo desconocido retorna False')
    ctx.dron.setFlightMode('GUIDED')


@caso('V13', 'Vuelo', 'Aterrizar', TODOS, vuela=True, limite=60)
def aterrizar(ctx):
    '''land termina cuando los motores están desarmados. Antes avisaba a 1 metro del suelo.'''
    ctx.en_el_aire(3)
    ctx.comprueba(ctx.dron.land() is True, 'land se completa')
    ctx.casi(ctx.dron.alt, 0, 0.5, 'altura')
    ctx.comprueba(ctx.dron.state == 'connected', 'el estado es connected')
    ctx.comprueba(not ctx.dron.vehicle.motors_armed(), 'los motores están desarmados')


@caso('V14', 'Vuelo', 'Volver a casa (RTL)', TODOS, vuela=True, limite=60)
def volver(ctx):
    '''RTL vuelve al punto de despegue y aterriza.'''
    ctx.en_tierra()
    ctx.en_el_aire()
    x, y = ctx.dron.position[:2]
    ctx.dron.move_distance('North', 6)
    ctx.comprueba(ctx.dron.RTL() is True, 'RTL se completa')
    ctx.casi(ctx.distancia(x, y), 0, 1.5, 'distancia al punto de despegue')
    ctx.comprueba(ctx.dron.state == 'connected', 'el estado es connected')


@caso('V15', 'Vuelo', 'Dar un destino justo cuando se repite la navegación', SOLO_SIMULADO, vuela=True,
      internas=('_goingThread', '_stopGo'))
def destino_durante_navegacion(ctx):
    '''La orden de navegación, que se repite cada segundo, no puede llegar después del nuevo destino y anularlo.'''
    # Varios drones a la vez, para que haya muchas ocasiones de coincidencia en poco tiempo
    parejas = [ctx.nueva_pareja() for _ in range(6)]
    anulados = []

    def vuela(dron, auto):
        for _ in range(12):
            dron.go('North')
            time.sleep(1)       # el thread de navegación despierta en este mismo instante
            dron.goto(41.28, 1.99, 5, blocking=False)
            time.sleep(0.15)
            ordenes = [m for _, m in list(auto.recibidos) if m.get_type().startswith('SET_POSITION_TARGET')]
            if ordenes[-1].get_type() != 'SET_POSITION_TARGET_GLOBAL_INT' or ordenes[-1].alt != 5:
                anulados.append(auto)

    for dron, auto in parejas:
        dron.arm()
        dron.takeOff(3)
    hilos = [threading.Thread(target=vuela, args=p) for p in parejas]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    ctx.comprueba(not anulados, 'destinos anulados por la navegación: %d de %d' % (len(anulados), 12 * len(parejas)))


@caso('V16', 'Vuelo', 'Mover el dron mientras va en sentido contrario', vuela=True,
      internas=('_checkSpeedZero',))
def mover_en_contra(ctx):
    '''Al invertir la marcha el dron pasa por velocidad cero, y eso no se puede confundir con haber llegado.'''
    ctx.en_el_aire()
    ctx.dron.changeNavSpeed(3)
    for direccion, contraria in (('South', 'North'), ('East', 'West')):
        ctx.dron.go(direccion)
        ctx.pausa(1, 4)
        ctx.comprueba(ctx.dron.move_distance(contraria, 8) is True, 'move_distance(%s, 8) se completa' % contraria)
        x, y = ctx.dron.position[:2]
        ctx.pausa(1, 3)
        ctx.casi(ctx.distancia(x, y), 0, 0.6, 'metros recorridos después de acabar')


@caso('V17', 'Vuelo', 'Dos órdenes seguidas sin esperar', SOLO_SIMULADO, vuela=True,
      internas=('_enSegundoPlano', 'goto', 'gotoLocal', 'move_distance', 'change_altitude',
                'changeHeading', 'rotate', 'go', 'RTL', 'land'))
def ordenes_seguidas(ctx):
    '''Manda siempre la última orden, aunque la primera no sea bloqueante y el ordenador vaya lento.'''
    dron, auto = ctx.nueva_pareja()
    dron.arm()
    dron.takeOff(5)

    def con_retraso(nombre):
        # imita un ordenador muy ocupado, en el que el thread de la primera orden tarda en arrancar
        original = getattr(dron, nombre)

        def lenta(*args, **kwargs):
            time.sleep(0.3)
            return original(*args, **kwargs)
        setattr(dron, nombre, lenta)

    for nombre in ('_goto', '_gotoLocal', '_move_distance', '_change_altitude', '_changeHeading', '_rotate', '_goDown'):
        con_retraso(nombre)
    for nombre, args in (('goto', (41.28, 1.99, 5)), ('gotoLocal', (30, 30, 5)),
                         ('move_distance', ('South', 30)), ('change_altitude', (8,))):
        getattr(dron, nombre)(*args, blocking=False)
        dron.go('North')
        time.sleep(0.6)
        ultima = [m for _, m in list(auto.recibidos) if m.get_type().startswith('SET_POSITION_TARGET')][-1]
        ctx.comprueba(ultima.vx > 0, '%s y go: manda go' % nombre)
    for nombre in ('changeHeading', 'rotate'):
        getattr(dron, nombre)(90, blocking=False)
        dron.go('North')
        time.sleep(0.6)
        ctx.comprueba(dron.going, '%s y go: el dron sigue navegando' % nombre)
    dron.RTL(blocking=False)
    dron.land(blocking=False)
    time.sleep(0.8)
    modos = [m.param2 for _, m in list(auto.recibidos) if m.get_type() == 'COMMAND_LONG' and m.command == 176]
    ctx.comprueba(modos[-1] == 9, 'RTL y land: manda land (modo %d)' % modos[-1])


# ====================================================================================== SEGURIDAD
@caso('S01', 'Seguridad', 'Órdenes de movimiento con el dron en tierra',
      internas=('_puedeMoverse',))
def ordenes_en_tierra(ctx):
    '''Con el dron en tierra se rechazan enseguida. Antes, goto y move_distance se quedaban bloqueados.'''
    ctx.en_tierra()
    d = ctx.dron
    for nombre, llamada in (('goto', lambda: d.goto(41.2, 1.9, 5)), ('gotoLocal', lambda: d.gotoLocal(1, 1, 5)),
                            ('move_distance', lambda: d.move_distance('North', 5)), ('go', lambda: d.go('North')),
                            ('takeOff', lambda: d.takeOff(5)), ('land', lambda: d.land()),
                            ('change_altitude', lambda: d.change_altitude(5))):
        t = time.time()
        ctx.comprueba(llamada() is False and time.time() - t < 1, nombre + ' retorna False')


@caso('S02', 'Seguridad', 'Direcciones desconocidas', vuela=True)
def direccion_desconocida(ctx):
    '''Una dirección mal escrita no mueve el dron. Antes se repetía la última orden enviada.'''
    ctx.en_el_aire()
    ctx.dron.move_distance('North', 3)
    x, y = ctx.dron.position[:2]
    ctx.comprueba(ctx.dron.move_distance('Nort', 5) is False, 'move_distance("Nort") retorna False')
    ctx.comprueba(ctx.dron.go('Arriba') is False, 'go("Arriba") retorna False')
    time.sleep(1.5)
    ctx.casi(ctx.distancia(x, y), 0, 0.8, 'el dron no se ha movido. Metros')


@caso('S03', 'Seguridad', 'El autopiloto no permite armar', SOLO_SIMULADO)
def armar_rechazado(ctx):
    '''arm retorna False si el autopiloto lo rechaza, y un plan de vuelo no continúa.'''
    dron, auto = ctx.nueva_pareja(prepara=lambda a: a.rechazar.update({400: 4}))
    ctx.comprueba(dron.arm() is False, 'arm retorna False')
    ctx.comprueba(dron.state == 'connected', 'el estado sigue siendo connected')
    plan = {'takeOffAlt': 5, 'waypoints': [{'lat': 41.2764, 'lon': 1.9883, 'alt': 5}]}
    ctx.comprueba(dron.executeFlightPlan(plan) is False, 'executeFlightPlan retorna False')


@caso('S04', 'Seguridad', 'Despegue rechazado o abortado', SOLO_SIMULADO)
def despegue_rechazado(ctx):
    '''Si el despegue se rechaza, o el dron se desarma sin despegar, takeOff retorna False en vez de bloquearse.'''
    dron, auto = ctx.nueva_pareja()
    auto.rechazar[22] = 4
    dron.arm()
    ctx.comprueba(dron.takeOff(5) is False, 'el despegue rechazado retorna False')
    ctx.comprueba(dron.state == 'armed', 'el estado vuelve a armed')
    auto.rechazar.clear()
    auto.subida_bloqueada = True
    threading.Timer(1.5, lambda: setattr(auto, 'armado', False)).start()
    ctx.comprueba(dron.takeOff(5) is False, 'el despegue abortado retorna False')
    ctx.comprueba(dron.state == 'connected', 'el estado es connected')


@caso('S05', 'Seguridad', 'Interrumpir un despegue', vuela=True)
def interrumpir_despegue(ctx):
    '''Se puede ordenar aterrizar mientras el dron está despegando. Antes la orden se ignoraba.'''
    ctx.en_tierra()
    ctx.arma()
    avisos = []
    ctx.dron.takeOff(40, blocking=False, callback=lambda: avisos.append(1))
    ctx.espera(lambda: ctx.dron.alt > 2, 30, 'el dron está subiendo')
    ctx.comprueba(ctx.dron.land() is True, 'land se completa')
    ctx.comprueba(ctx.dron.state == 'connected', 'el dron está en tierra')
    ctx.comprueba(not avisos, 'no se avisa de un despegue que no ha terminado')


@caso('S06', 'Seguridad', 'Aterrizar desde muy poca altura', vuela=True)
def vuelo_bajo(ctx):
    '''A 0,4 metros del suelo el dron sigue en estado flying, así que se le puede ordenar aterrizar.'''
    ctx.en_el_aire(2)
    ctx.dron.change_altitude(0.4)
    time.sleep(2)
    ctx.comprueba(ctx.dron.state == 'flying', 'el estado es flying a %.2f m' % ctx.dron.alt)
    ctx.comprueba(ctx.dron.land() is True, 'land se completa')


@caso('S07', 'Seguridad', 'Ordenar RTL durante un goto', vuela=True, limite=60,
      internas=('_esperaEnVuelo',))
def rtl_durante_goto(ctx):
    '''El goto se da por interrumpido: no deja un thread esperando ni ejecuta su callback.'''
    ctx.en_tierra()
    ctx.en_el_aire()
    avisos = []
    lat, lon = ctx.punto(200, 0)
    antes = threading.active_count()
    ctx.dron.goto(lat, lon, 5, blocking=False, callback=lambda: avisos.append(1))
    time.sleep(2)
    ctx.comprueba(ctx.dron.RTL() is True, 'RTL se completa')
    time.sleep(1.5)
    ctx.comprueba(not avisos, 'no se avisa de haber llegado')
    ctx.comprueba(threading.active_count() <= antes, 'no queda ningún thread esperando')


@caso('S08', 'Seguridad', 'Una orden sustituye a la anterior', vuela=True, limite=60,
      internas=('_nuevaOrden', '_esperaEnVuelo'))
def orden_sustituida(ctx):
    '''Si durante un goto se ordena otro, el primero se da por anulado y el segundo se completa.'''
    ctx.en_el_aire()
    lejos, cerca = ctx.punto(150, 0), ctx.punto(5, 5)
    avisos = []
    ctx.dron.goto(*lejos, 5, blocking=False, callback=lambda: avisos.append('lejos'))
    time.sleep(0.5)
    ctx.dron.goto(*cerca, 5, blocking=False, callback=lambda: avisos.append('cerca'))
    ctx.espera(lambda: avisos, 30, 'se alcanza un destino')
    time.sleep(1.5)
    ctx.comprueba(avisos == ['cerca'], 'solo se avisa del segundo: %s' % avisos)


@caso('S09', 'Seguridad', 'Cambio de modo rechazado', SOLO_SIMULADO)
def modo_rechazado(ctx):
    '''setFlightMode retorna False si el autopiloto rechaza el modo, y funciona con firmware que no conoce el comando.'''
    dron, auto = ctx.nueva_pareja()
    auto.rechazar[176] = 4
    ctx.comprueba(dron.setFlightMode('LOITER') is False, 'el rechazo retorna False')
    auto.rechazar[176] = 3      # comando no soportado: la librería prueba con SET_MODE
    ctx.comprueba(dron.setFlightMode('LOITER') is True, 'con un firmware antiguo cambia de modo')
    ctx.comprueba(auto.modo == 5, 'el autopiloto está en LOITER')


# ====================================================================================== MISIONES
def _mision(ctx):
    a, b = ctx.punto(8, 0), ctx.punto(8, 8)
    return {'speed': 6, 'takeOffAlt': 5,
            'waypoints': [{'lat': round(a[0], 7), 'lon': round(a[1], 7), 'alt': 5.5}, {'rotAbs': 90},
                          {'lat': round(b[0], 7), 'lon': round(b[1], 7), 'alt': 7}, {'rotRel': 90, 'dir': -1}]}


@caso('M01', 'Misiones', 'Cargar y leer una misión',
      internas=('_subeItems', '_bajaItems'))
def cargar_mision(ctx):
    '''La misión leída es igual que la cargada, con las alturas con decimales.'''
    ctx.en_tierra()
    mision = _mision(ctx)
    ctx.comprueba(ctx.dron.uploadMission(mision) is True, 'la misión se carga')
    leida = ctx.dron.getMission()
    ctx.log(str(leida))
    ctx.casi(leida['takeOffAlt'], 5, 0.01, 'altura de despegue')
    ctx.comprueba(len(leida['waypoints']) == 4, 'tiene 4 elementos')
    for a, b in zip(mision['waypoints'], leida['waypoints']):
        ctx.comprueba(set(a) == set(b) and all(abs(a[k] - b[k]) < 2e-7 or (k == 'alt' and abs(a[k] - b[k]) < 0.01) for k in a),
                      'coincide %s' % b)
    if ctx.auto:
        despegue = ctx.auto.misiones[0][1]
        ctx.comprueba(abs(despegue.y / 1e7 - ctx.auto.home[1]) < 1e-6, 'la longitud del punto de despegue es correcta')
    ctx.casi(ctx.dron.getParams(['WP_SPD'])[0]['WP_SPD'], 6, 0.01, 'velocidad de la misión en m/s')


@caso('M02', 'Misiones', 'Ejecutar una misión', vuela=True, limite=60)
def ejecutar_mision(ctx):
    '''executeMission arma, despega, recorre los waypoints, vuelve y termina con el dron en tierra.'''
    ctx.en_tierra()
    if ctx.modo == SITL:
        ctx.arma()      # me aseguro de que el simulador ya permite armar
    ctx.comprueba(ctx.dron.uploadMission(_mision(ctx)) is True, 'la misión se carga')
    x, y = ctx.dron.position[:2]
    lejos = [0]
    fin = threading.Event()

    def mide():
        while not fin.wait(0.1):
            lejos[0] = max(lejos[0], ctx.distancia(x, y))
    threading.Thread(target=mide, daemon=True).start()
    try:
        ctx.comprueba(ctx.dron.executeMission() is True, 'la misión se completa')
    finally:
        fin.set()
    ctx.casi(lejos[0], 11.3, 1.5, 'máxima distancia recorrida')
    ctx.comprueba(ctx.dron.state == 'connected', 'el dron está en tierra')


@caso('M03', 'Misiones', 'Ejecutar un plan de vuelo', vuela=True, limite=90)
def plan_de_vuelo(ctx):
    '''executeFlightPlan avisa en cada waypoint y termina con el dron en tierra.'''
    ctx.en_tierra()
    if ctx.modo == SITL:
        ctx.arma()
        ctx.dron.takeOff(2)
        ctx.dron.land()
    indices = []
    ctx.comprueba(ctx.dron.executeFlightPlan(_mision(ctx), inWaypoint=lambda i, wp: indices.append(i)) is True,
                  'el plan de vuelo se completa')
    ctx.comprueba(indices == [0, 2], 'avisa en los waypoints %s' % indices)
    ctx.comprueba(ctx.dron.state == 'connected', 'el dron está en tierra')


@caso('M04', 'Misiones', 'Cargar una misión con mensajes perdidos', SOLO_SIMULADO,
      internas=('_subeItems',))
def mision_con_perdidas(ctx):
    '''Si se pierde el primer mensaje de la carga, la librería lo repite.'''
    dron, auto = ctx.nueva_pareja()
    time.sleep(0.5)
    auto.perder['MISSION_COUNT'] = 1
    mision = {'takeOffAlt': 5, 'waypoints': [{'lat': 41.2764, 'lon': 1.9883, 'alt': 5}]}
    ctx.comprueba(dron.uploadMission(mision) is True, 'la misión se carga')
    ctx.comprueba(len(auto.misiones[0]) == 4, 'el autopiloto la tiene completa')


@caso('M05', 'Misiones', 'Leer una misión cuando no hay ninguna', SOLO_SIMULADO)
def mision_vacia(ctx):
    '''getMission retorna None y, si no es bloqueante, avisa al callback con None.'''
    dron, auto = ctx.nueva_pareja()
    ctx.comprueba(dron.getMission() is None, 'retorna None')
    avisos = []
    dron.getMission(blocking=False, callback=avisos.append)
    ctx.espera(lambda: avisos == [None], 5, 'el callback recibe None')


# ====================================================================================== ESCENARIOS
def _escenario(ctx):
    def poligono(*puntos):
        return {'type': 'polygon', 'waypoints': [dict(zip(('lat', 'lon'), ctx.punto(*p))) for p in puntos]}
    centro = ctx.punto(-12, 12)
    return [poligono((-40, -40), (40, -40), (40, 40), (-40, 40)), poligono((15, 15), (20, 15), (20, 20)),
            {'type': 'circle', 'radius': 2, 'lat': centro[0], 'lon': centro[1]}]


def _compara_escenarios(ctx, a, b):
    ctx.comprueba(b is not None and len(a) == len(b), 'tiene %d fences' % len(b or []))
    for x, y in zip(a, b):
        ctx.comprueba(x['type'] == y['type'], 'fence de tipo ' + y['type'])
        pares = zip(x['waypoints'], y['waypoints']) if x['type'] == 'polygon' else [(x, y)]
        ctx.comprueba(all(abs(p['lat'] - q['lat']) < 2e-7 and abs(p['lon'] - q['lon']) < 2e-7 for p, q in pares),
                      'coinciden las coordenadas')
        if x['type'] == 'circle':
            ctx.casi(y['radius'], x['radius'], 0.01, 'radio')


@caso('E01', 'Escenarios', 'Cargar y leer un escenario',
      internas=('_subeItems', '_bajaItems'))
def cargar_escenario(ctx):
    '''El escenario leído (inclusión, polígono y círculo) es igual que el cargado, y la misión no se altera.'''
    escenario = _escenario(ctx)
    ctx.comprueba(ctx.dron.setScenario(escenario) is True, 'el escenario se carga')
    _compara_escenarios(ctx, escenario, ctx.dron.getScenario())


@caso('E02', 'Escenarios', 'Inclusión en forma de círculo')
def escenario_circular(ctx):
    '''El primer círculo se carga como zona permitida. Antes se cargaba como zona prohibida.'''
    lat, lon = ctx.punto(0, 0)
    escenario = [{'type': 'circle', 'radius': 50, 'lat': lat, 'lon': lon}]
    ctx.comprueba(ctx.dron.setScenario(escenario) is True, 'el escenario se carga')
    if ctx.auto:
        ctx.comprueba(ctx.auto.misiones[1][0].command == 5003, 'es un círculo de inclusión (comando 5003)')
    _compara_escenarios(ctx, escenario, ctx.dron.getScenario())
    ctx.dron.setScenario(escenario + _escenario(ctx)[1:])
    ctx.comprueba(len(ctx.dron.getScenario()) == 3, 'también funciona con obstáculos')


@caso('E03', 'Escenarios', 'Aviso de violación del escenario', SOLO_SIMULADO,
      internas=('_vigilaBrench',))
def aviso_escenario(ctx):
    '''Se avisa solo cuando hay violación, una vez cada vez, y desde el aviso se pueden dar órdenes al dron.'''
    dron, auto = ctx.nueva_pareja()
    dron.arm()
    dron.takeOff(5)
    avisos = []

    def aviso(msg):
        avisos.append(dron.getParams(['NO_EXISTE_%d' % len(avisos)]))    # llamada que necesita recibir mensajes
    dron.setScenario(_escenario(ctx), brench=aviso)     # llamada bloqueante: antes perdía el aviso
    auto.fence_status = 0
    ctx.mantiene(lambda: not avisos, 1, 'no avisa si no hay violación')
    auto.fence_status = 1
    ctx.espera(lambda: len(avisos) == 1, 8, 'avisa de la violación y el aviso puede usar el dron')
    ctx.mantiene(lambda: len(avisos) == 1, 1, 'no repite el aviso de la misma violación')
    dron.land()


@caso('E04', 'Escenarios', 'Violación real del escenario', (SITL,), vuela=True,
      internas=('_vigilaBrench',))
def violar_escenario(ctx):
    '''El dron sale de la zona permitida, ArduPilot actúa y la librería avisa.'''
    ctx.en_tierra()
    ctx.en_el_aire()
    d = ctx.dron
    escenario = [{'type': 'circle', 'radius': 30, 'lat': d.lat, 'lon': d.lon}]
    avisos = []
    ctx.comprueba(d.setScenario(escenario, brench=avisos.append) is True, 'el escenario se carga')
    d.setParams([{'ID': 'FENCE_ACTION', 'Value': 1}, {'ID': 'FENCE_ENABLE', 'Value': 1}])
    try:
        time.sleep(3)
        ctx.comprueba(not avisos, 'no avisa mientras está dentro')
        d.changeNavSpeed(8)
        d.go('North')
        ctx.espera(lambda: avisos, 60, 'avisa al salir')
        ctx.espera(lambda: d.flightMode == 'RTL', 5, 'el autopiloto ordena RTL')
        d._stopGo()
        ctx.espera(lambda: d.state == 'connected', 120, 'el dron vuelve y aterriza')
    finally:
        d.setParams([{'ID': 'FENCE_ENABLE', 'Value': 0}])
        d.changeNavSpeed(1)


@caso('E05', 'Escenarios', 'Escenario incorrecto', SOLO_SIMULADO)
def escenario_incorrecto(ctx):
    '''Un polígono de menos de 3 puntos se rechaza con un error claro antes de enviar nada.'''
    try:
        ctx.dron.setScenario([{'type': 'polygon', 'waypoints': [{'lat': 41, 'lon': 2}, {'lat': 41, 'lon': 2.1}]}])
    except ValueError as e:
        ctx.comprueba(True, 'se rechaza: %s' % e)
    else:
        ctx.comprueba(False, 'debería rechazarse')


# ====================================================================================== LÍMITES
@caso('L01', 'Límites', 'Altura mínima (startBottomGeofence)', vuela=True, limite=60,
      internas=('_minAltChecking',))
def geofence_inferior(ctx):
    '''Si el dron baja del límite, la librería lo sube, avisa y recupera el modo de vuelo que tenía.'''
    ctx.en_el_aire(5)
    avisos = []
    ctx.dron.startBottomGeofence(3, avisos.append)
    try:
        if ctx.auto:
            ctx.dron.setFlightMode('LOITER')
            ctx.auto.coloca(alt=1.5)
        else:
            ctx.dron.go('Down')
        ctx.espera(lambda: 'in' in avisos, 30, 'avisa y vuelve a estar dentro: %s' % avisos)
        ctx.comprueba(avisos[:2] == ['breach', 'in'], 'los avisos son breach e in')
        ctx.comprueba(ctx.dron.alt > 2.5, 'está a %.1f m' % ctx.dron.alt)
        if ctx.auto:
            ctx.comprueba(ctx.dron.flightMode == 'LOITER', 'recupera el modo LOITER')
    finally:
        ctx.dron.stopBottomGeofence()
        ctx.dron._stopGo()


@caso('L02', 'Límites', 'Altura mínima (CheckMinAlt)', vuela=True, limite=60)
def altura_minima(ctx):
    '''El control no interrumpe el despegue y corrige la altura cuando el dron baja demasiado.'''
    ctx.en_tierra()
    avisos = []
    ctx.dron.CheckMinAlt(2, lambda id: avisos.append(round(ctx.dron.alt, 1)))
    try:
        ctx.arma()
        ctx.comprueba(ctx.dron.takeOff(5) is True, 'el despegue se completa')
        ctx.comprueba(not avisos, 'el control no actúa durante el despegue')
        if ctx.auto:
            ctx.auto.coloca(alt=1)
        else:
            ctx.dron.go('Down')
        ctx.espera(lambda: len(avisos) >= 2, 40, 'actúa cuando baja de 2 metros')
        ctx.comprueba(ctx.dron.alt > 2, 'está a %.1f m' % ctx.dron.alt)
    finally:
        ctx.dron.StopCheckingMinAlt()


LIMITES = {'inclusion': [(-20, -20), (20, -20), (20, 20), (-20, 20)], 'obstaculos': [[(8, 8), (14, 8), (14, 14), (8, 14)]]}


@caso('L03', 'Límites', 'Límites de interior: zona de peligro', SOLO_SIMULADO, vuela=True,
      internas=('_ActivaLimitesIndoor',))
def interior_peligro(ctx):
    '''Cerca de dos límites a la vez se reduce la velocidad y al alejarse se recupera la original.'''
    dron, auto = ctx.nueva_pareja()
    dron.arm()
    dron.takeOff(5)
    dron.setFlightMode('LOITER')
    avisos = []
    limites = {'inclusion': LIMITES['inclusion'], 'obstaculos': [[(16, 0), (18.5, 0), (18.5, 3)]]}
    dron.EstablecerLimites(limites, lambda id, cod, nivel: avisos.append((cod, nivel)))
    dron.ActivaLimitesIndoor()
    try:
        ctx.mantiene(lambda: not avisos, 1, 'no avisa lejos de los límites')
        auto.coloca(x=19, y=1)
        ctx.espera(lambda: (0, 1) in avisos and (1, 1) in avisos, 3, 'avisa de peligro en los dos límites')
        ctx.espera(lambda: auto.params['LOIT_SPEED_MS'] < 0.3, 3, 'reduce la velocidad a 0,2 m/s')
        auto.coloca(x=0, y=0)
        ctx.espera(lambda: (0, 0) in avisos and (1, 0) in avisos, 3, 'avisa de que vuelve a zona segura')
        ctx.espera(lambda: auto.params['LOIT_SPEED_MS'] == 12.5, 3, 'recupera la velocidad original')
        ctx.comprueba(all(nivel < 2 for cod, nivel in avisos), 'no avisa de violación')
    finally:
        dron.DesactivaLimitesIndoor()


@caso('L04', 'Límites', 'Límites de interior: el dron cruza el límite', SOLO_SIMULADO, vuela=True,
      internas=('_ActivaLimitesIndoor', '_punto_en_poligono'))
def interior_cruce(ctx):
    '''Si el dron va rápido y aparece ya al otro lado, se ordena RTL. Antes se daba por seguro.'''
    for nombre, x, y, cod in (('inclusión', 26, 0, 0), ('obstáculo', 11, 11, 1)):
        dron, auto = ctx.nueva_pareja()
        dron.arm()
        dron.takeOff(5)
        dron.setFlightMode('LOITER')
        avisos = []
        dron.EstablecerLimites(LIMITES, lambda id, c, n, avisos=avisos: avisos.append((c, n)))
        dron.ActivaLimitesIndoor()
        try:
            time.sleep(0.5)
            auto.coloca(x=x, y=y)
            ctx.espera(lambda: (cod, 2) in avisos, 3, 'avisa de la violación (%s)' % nombre)
            ctx.espera(lambda: auto.modo == 6 or not auto.armado, 3, 'ordena RTL')
            ctx.espera(lambda: dron.state == 'connected', 15, 'el dron vuelve y aterriza')
            ctx.comprueba(avisos.count((cod, 2)) == 1, 'avisa una sola vez')
        finally:
            dron.DesactivaLimitesIndoor()


@caso('L05', 'Límites', 'Límites de interior sin callback', SOLO_SIMULADO, vuela=True,
      internas=('_ActivaLimitesIndoor',))
def interior_sin_callback(ctx):
    '''El control funciona aunque no se indique callback. Antes el control dejaba de actuar sin avisar.'''
    dron, auto = ctx.nueva_pareja()
    dron.arm()
    dron.takeOff(5)
    dron.setFlightMode('LOITER')
    dron.EstablecerLimites({**LIMITES, 'maxAlt': 8, 'minAlt': 2})
    dron.ActivaLimitesIndoor()
    try:
        auto.coloca(x=19)
        time.sleep(1)
        auto.coloca(x=0)
        time.sleep(1)
        auto.coloca(alt=8.6)
        ctx.espera(lambda: dron.alt < 8, 10, 'baja al superar la altura máxima')
        ctx.espera(lambda: dron.flightMode == 'LOITER', 5, 'recupera el modo LOITER')
        auto.coloca(alt=1.5)
        ctx.espera(lambda: dron.alt > 2, 10, 'sube al superar la altura mínima')
        auto.coloca(x=30)
        ctx.espera(lambda: auto.modo == 6 or not auto.armado, 5, 'sigue vigilando la inclusión')
    finally:
        dron.DesactivaLimitesIndoor()


# ====================================================================================== OTROS
@caso('O01', 'Otros', 'Soltar la carga', SOLO_SIMULADO)
def soltar(ctx):
    '''drop mueve el servo y lo devuelve a su sitio, dirigiéndose siempre a este dron.'''
    n = len(ctx.auto.mensajes('COMMAND_LONG'))
    ctx.dron.drop()
    ordenes = ctx.auto.mensajes('COMMAND_LONG')[n:]
    ctx.comprueba([m.param2 for m in ordenes] == [2006, 1000], 'el servo va a 2006 y vuelve a 1000')
    ctx.comprueba(all(m.target_system == 1 for m in ordenes), 'las dos órdenes van a este dron')


@caso('O02', 'Otros', 'Nombres de la documentación', SOLO_SIMULADO)
def nombres_documentados(ctx):
    '''Existen todos los métodos que aparecen en la documentación y en los demostradores.'''
    nombres = '''connect disconnect arm takeOff changeNavSpeed go getParams setParams RTL Land land send_telemetry_info
        stop_sending_telemetry_info goto gotoLocal change_altitude send_local_telemetry_info stop_sending_local_telemetry_info
        uploadMission getMission executeMission executeFlightPlan setScenario getScenario setFlightMode reboot drop setMoveSpeed
        move_distance changeHeading rotate fixHeading unfixHeading send_rc EstablecerLimites ActivaLimitesIndoor
        DesactivaLimitesIndoor ConfiguraVueloIndoor ConfiguraVueloExterior SetHome startBottomGeofence stopBottomGeofence
        CheckMinAlt StopCheckingMinAlt'''.split()
    faltan = [n for n in nombres if not hasattr(ctx.dron, n)]
    ctx.comprueba(not faltan, 'no falta ninguno %s' % (faltan or ''))
