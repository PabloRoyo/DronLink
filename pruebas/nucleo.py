'''
Núcleo del juego de pruebas de DronLink. Lo comparten la versión de consola y la versión gráfica.
'''
import contextlib
import io
import logging
import os
import platform
import sys
import threading
import time

import codigo as codigo_fuente

SIMULADO, SITL, REAL = 'simulado', 'sitl', 'real'
MODOS = (SIMULADO, SITL, REAL)
OK, FALLO, ERROR, OMITIDA = 'OK', 'FALLO', 'ERROR', 'OMITIDA'

CASOS = []


class Caso:
    def __init__(self, funcion, codigo, grupo, titulo, modos, vuela, limite, internas):
        self.funcion, self.codigo, self.grupo, self.titulo = funcion, codigo, grupo, titulo
        self.modos, self.vuela, self.limite = modos, vuela, limite
        self.descripcion = ' '.join((funcion.__doc__ or '').split())
        self.internas = internas
        self._funciones = None

    @property
    def funciones(self):
        '''Nombres de las funciones de la librería que se prueban'''
        if self._funciones is None:
            self._funciones = codigo_fuente.funciones_de(self.funcion, self.internas)
        return self._funciones


def caso(codigo, grupo, titulo, modos=(SIMULADO, SITL), vuela=False, limite=60, internas=()):
    '''Decorador que añade una función al catálogo de pruebas. limite es el tiempo máximo en segundos
    con el autopiloto simulado (con SITL y con el dron real, que son más lentos, se multiplica por 4).
    internas son las funciones de la librería que se prueban sin llamarlas directamente'''
    def registra(funcion):
        CASOS.append(Caso(funcion, codigo, grupo, titulo, modos, vuela, limite, internas))
        return funcion
    return registra


class Resultado:
    def __init__(self, caso, estado, detalle='', segundos=0.0):
        self.caso, self.estado, self.detalle, self.segundos = caso, estado, detalle, segundos


class NoCumple(Exception):
    '''Una comprobación no ha dado el resultado esperado'''


class Omitir(Exception):
    '''La prueba no se puede hacer en estas condiciones'''


class Contexto:
    '''Lo que recibe cada prueba: el dron ya conectado y utilidades para comprobar resultados'''

    def __init__(self, modo, conexion=None, baudios=115200, registro=print):
        self.modo, self.conexion, self.baudios = modo, conexion, baudios
        self.registro = registro
        self.dron = None
        self.auto = None    # el autopiloto simulado, solo en modo simulado
        self._extra = []

    # ------------------------------------------------------------- conexión
    def conecta(self):
        if self.dron and self.dron.state != 'disconnected':
            return
        if self.modo == SIMULADO:
            self.dron, self.auto = self.nueva_pareja(extra=False)
        else:
            self.dron = self.nuevo_dron()
            self.registro('Conectando con %s ...' % self.conexion)
            if self.dron.connect(self.conexion, self.baudios) is False:
                raise NoCumple('No se ha podido conectar con %s' % self.conexion)
            self._espera_posicion(self.dron, 60)

    @staticmethod
    def _espera_posicion(dron, segundos):
        # connect acaba antes de que llegue la primera posición. Sin GPS no llega, pero hay pruebas que no la necesitan
        limite = time.time() + segundos
        while dron.lat == 0 and time.time() < limite:
            time.sleep(0.05)

    @staticmethod
    def nuevo_dron(**kw):
        from dronLink.Dron import Dron
        return Dron(**kw)

    def nueva_pareja(self, extra=True, id=None, conectar=True, prepara=None, **kw):
        '''Crea otro autopiloto simulado y un dron conectado a él, para las pruebas que necesitan algo especial'''
        from autopiloto_simulado import AutopilotoSimulado
        auto = AutopilotoSimulado(**kw)
        if prepara:
            prepara(auto)
        dron = self.nuevo_dron(id=id)
        if extra:
            self._extra.append((dron, auto))
        if conectar:
            if dron.connect(auto.conexion, 115200, freq=20) is not False:
                self._espera_posicion(dron, 2)
        return dron, auto

    def limpia(self):
        for dron, auto in self._extra:
            with contextlib.suppress(Exception):
                dron.message_handler.stop()
            auto.cerrar()
        self._extra = []

    def cierra(self):
        self.limpia()
        if self.dron:
            with contextlib.suppress(Exception):
                if self.dron.state != 'connected' and self.modo == SIMULADO:
                    self.dron.message_handler.running = False
                else:
                    self.dron.disconnect()
        if self.auto:
            self.auto.cerrar()
        self.dron = self.auto = None

    # ------------------------------------------------------------- comprobaciones
    def log(self, texto):
        self.registro('    ' + texto)

    def comprueba(self, condicion, texto):
        if not condicion:
            raise NoCumple(texto)
        self.log('bien: ' + texto)

    def casi(self, valor, esperado, margen, texto):
        self.comprueba(valor is not None and abs(valor - esperado) <= margen,
                       '%s: %s (esperado %s ± %s)' % (texto, round(valor, 3) if valor is not None else None,
                                                     esperado, margen))

    def casi_rumbo(self, valor, esperado, margen, texto):
        diferencia = abs((valor - esperado + 180) % 360 - 180)
        self.comprueba(diferencia <= margen, '%s: %.1f° (esperado %s° ± %s°)' % (texto, valor, esperado, margen))

    def espera(self, condicion, segundos, texto):
        limite = time.time() + segundos
        while time.time() < limite:
            if condicion():
                self.log('bien: ' + texto)
                return
            time.sleep(0.05)
        raise NoCumple('%s (no ha ocurrido en %s s)' % (texto, segundos))

    def mantiene(self, condicion, segundos, texto):
        limite = time.time() + segundos
        while time.time() < limite:
            if not condicion():
                raise NoCumple(texto)
            time.sleep(0.05)
        self.log('bien: ' + texto)

    # ------------------------------------------------------------- estado del dron
    def en_tierra(self):
        '''Garantiza que el dron está en tierra y desarmado'''
        d = self.dron
        if d.state == 'connected':
            return
        self.log('(aterrizo para empezar la prueba en tierra)')
        if d.state == 'flying':
            d.land()
        limite = time.time() + 90
        while d.state != 'connected':
            if time.time() > limite:
                raise NoCumple('El dron no ha quedado en tierra (estado: %s)' % d.state)
            time.sleep(0.2)
        time.sleep(1)

    def en_el_aire(self, altura=5):
        '''Garantiza que el dron está volando en modo guiado, más o menos a la altura indicada'''
        d = self.dron
        if d.state != 'flying':
            self.en_tierra()
            self.log('(armo y despego a %s m)' % altura)
            self.arma()
            if d.takeOff(altura) is False:
                raise NoCumple('No se ha completado el despegue')
        else:
            if d.flightMode != 'GUIDED':
                d.setFlightMode('GUIDED')
            if abs(d.alt - altura) > 0.6:
                d.change_altitude(altura)
        time.sleep(1 if self.modo == SIMULADO else 3)

    def arma(self):
        # SITL necesita más o menos medio minuto desde que arranca hasta que permite armar
        limite = time.time() + (5 if self.modo == SIMULADO else 90)
        while True:
            self.dron.arm()
            if self.dron.state == 'armed':
                return
            if time.time() > limite:
                raise NoCumple('El dron no se ha armado')
            self.log('(el autopiloto todavía no permite armar. Lo intento de nuevo)')
            time.sleep(3)

    def pausa(self, simulado, real):
        '''Espera el tiempo que necesita el dron para estabilizarse: poco si es el simulado'''
        time.sleep(simulado if self.modo == SIMULADO else real)

    def distancia(self, x, y):
        return ((self.dron.position[0] - x) ** 2 + (self.dron.position[1] - y) ** 2) ** 0.5

    def punto(self, norte, este):
        '''Latitud y longitud del punto que está a esos metros de la posición actual del dron'''
        import math
        if self.dron.lat == 0:
            raise NoCumple('No se conoce la posición del dron (¿tiene señal GPS?)')
        lat = self.dron.lat + norte / 111319.5
        lon = self.dron.lon + este / (111319.5 * math.cos(math.radians(self.dron.lat)))
        return lat, lon


class Ejecutor:
    '''Ejecuta una lista de casos y avisa de cada resultado'''

    def __init__(self, modo, conexion=None, baudios=115200, permitir_vuelo=False, registro=print,
                 al_empezar=None, al_acabar=None, al_llamar=None):
        self.modo, self.conexion, self.baudios = modo, conexion, baudios
        self.permitir_vuelo = permitir_vuelo or modo != REAL
        self.registro = registro
        self.al_empezar = al_empezar or (lambda caso: None)
        self.al_acabar = al_acabar or (lambda resultado: None)
        self.al_llamar = al_llamar or (lambda llamada: None)    # la prueba llama a una función de la librería
        self.hilo = None
        self.cancelado = False
        self.contexto = None
        self.resultados = []
        self.inicio = time.time()

    def motivo_omision(self, caso):
        if self.modo not in caso.modos:
            return 'no se puede hacer en modo %s' % self.modo
        if caso.vuela and not self.permitir_vuelo:
            return 'necesita volar y no se ha dado permiso'
        return None

    def ejecuta(self, casos):
        sitl = None
        try:
            if self.modo == SITL and not self.conexion:
                from sitl import Sitl
                self.registro('Arranco el simulador ArduCopter ...')
                sitl = Sitl()
                self.conexion = 'tcp:127.0.0.1:5763'
            for c in casos:
                if self.cancelado:
                    break
                self.al_empezar(c)
                r = self._ejecuta_caso(c)
                self.resultados.append(r)
                self.al_acabar(r)
        finally:
            self._cierra_contexto()
            if sitl:
                sitl.cerrar()
        return self.resultados

    def _cierra_contexto(self):
        if self.contexto:
            if self.modo != SIMULADO and self.contexto.dron and self.contexto.dron.state == 'flying':
                self.registro('Aterrizo el dron antes de acabar')
                self.contexto.dron.land()
            self.contexto.cierra()
            self.contexto = None

    def _ejecuta_caso(self, c):
        motivo = self.motivo_omision(c)
        if motivo:
            return Resultado(c, OMITIDA, motivo)
        if self.contexto is None:
            self.contexto = Contexto(self.modo, self.conexion, self.baudios, self.registro)
        ctx, salida = self.contexto, {}

        # Los errores que la librería captura en sus propios threads también cuentan como fallo
        excepciones = []
        gancho = threading.excepthook
        threading.excepthook = lambda a: excepciones.append('%s: %s' % (a.exc_type.__name__, a.exc_value))

        def trabajo():
            sys.setprofile(codigo_fuente.Observador(c.funciones, self.al_llamar))
            try:
                ctx.conecta()
                c.funcion(ctx)
                salida['estado'] = OK
            except NoCumple as e:
                salida.update(estado=FALLO, detalle=str(e))
            except Omitir as e:
                salida.update(estado=OMITIDA, detalle=str(e))
            except Exception as e:
                salida.update(estado=ERROR, detalle='%s: %s' % (type(e).__name__, e))
            finally:
                sys.setprofile(None)

        t0 = time.time()
        hilo = threading.Thread(target=trabajo, daemon=True)
        hilo.start()
        self.hilo = hilo
        limite = c.limite * (1 if self.modo == SIMULADO else 4)
        hilo.join(limite)
        self.hilo = None
        threading.excepthook = gancho
        segundos = time.time() - t0
        if hilo.is_alive():
            salida = {'estado': FALLO, 'detalle': 'se ha quedado bloqueada (más de %s s)' % limite}
        if excepciones:
            salida = {'estado': FALLO, 'detalle': (salida.get('detalle', '') + ' Error en un thread de la librería: '
                                                   + '; '.join(excepciones)).strip()}
        ctx.limpia()
        if salida['estado'] in (FALLO, ERROR) and self.modo == SIMULADO:
            # empiezo de cero, para que este fallo no afecte a las pruebas siguientes
            ctx.cierra()
            self.contexto = None
        return Resultado(c, salida['estado'], salida.get('detalle', ''), segundos)

    def posicion(self):
        '''Función y línea de la librería por la que va ahora mismo la prueba, o None'''
        hilo = self.hilo
        return codigo_fuente.posicion_actual(hilo.ident) if hilo else None

    # ------------------------------------------------------------- informe
    def resumen(self):
        return {e: sum(r.estado == e for r in self.resultados) for e in (OK, FALLO, ERROR, OMITIDA)}

    def informe(self):
        s = self.resumen()
        lineas = ['INFORME DE PRUEBAS DE DRONLINK (Python)',
                  'Fecha: ' + time.strftime('%d/%m/%Y %H:%M:%S', time.localtime(self.inicio)),
                  'Modo: %s   Conexión: %s' % (self.modo, self.conexion or 'interna'),
                  'Python %s en %s' % (platform.python_version(), platform.platform()),
                  'Resultado: %d OK, %d fallos, %d errores, %d omitidas' % (s[OK], s[FALLO], s[ERROR], s[OMITIDA]), '']
        for r in self.resultados:
            lineas.append('%-8s %-5s %-60s %6.1f s' % (r.estado, r.caso.codigo, r.caso.titulo, r.segundos))
            if r.estado != OMITIDA and r.caso.funciones:
                lineas.append('               Funciones: ' + ', '.join(r.caso.funciones))
            if r.detalle:
                lineas.append('               ' + r.detalle)
        return '\n'.join(lineas) + '\n'


def carga_casos(libreria=None):
    '''Carga el catálogo de pruebas. libreria es la carpeta que contiene dronLink (por defecto, la de este repositorio)'''
    aqui = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, aqui)
    sys.path.insert(0, os.path.abspath(libreria) if libreria else os.path.dirname(aqui))
    try:
        import pymavlink  # noqa: F401
    except ImportError:
        raise SystemExit('Falta la librería pymavlink. Instálala con:  python -m pip install pymavlink')
    import casos  # noqa: F401
    return CASOS
