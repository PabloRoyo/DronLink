'''
Localiza el código de la librería que se está probando, para mostrarlo durante las pruebas.

- fragmentos(nombre) busca el código de una función de la librería.
- Observador se entera, mientras se ejecuta una prueba, de cada llamada que la prueba hace a la librería.
- posicion_actual(ident) dice por qué línea de la librería va un thread en este instante.
'''
import inspect
import os
import re
import sys
import types

# Estos ficheros contienen las funciones de espera que usan todas las demás. Al buscar por dónde va la ejecución
# interesa más la función que está esperando que la propia espera
AUXILIARES = ('dron_comandos.py', 'message_handler.py')


class Fragmento:
    '''El código de una función: fichero, línea en la que empieza y texto'''

    def __init__(self, nombre, funcion_o_codigo):
        lineas, self.linea = inspect.getsourcelines(funcion_o_codigo)
        self.nombre = nombre
        self.ruta = os.path.abspath(inspect.getsourcefile(funcion_o_codigo))
        self.fichero = os.path.relpath(self.ruta, os.path.dirname(_carpeta())).replace(os.sep, '/')
        self.texto = ''.join(lineas).rstrip()

    @property
    def lugar(self):
        return '%s:%d' % (self.fichero, self.linea)


def _carpeta():
    import dronLink.Dron
    return os.path.dirname(os.path.abspath(dronLink.Dron.__file__))


def _busca(nombre):
    from dronLink.Dron import Dron
    from dronLink.modules.message_handler import MessageHandler
    clase = Dron
    if '.' in nombre:
        clase, nombre = MessageHandler, nombre.split('.')[1]
    funcion = inspect.getattr_static(clase, nombre, None)
    return funcion if isinstance(funcion, types.FunctionType) else None


def fragmentos(nombre):
    '''Código de la función y, si solo prepara el trabajo que hace otra (goto y _goto), también el de esa otra'''
    resultado = []
    for n in (nombre, '_' + nombre):
        funcion = _busca(n)
        if funcion:
            resultado.append(Fragmento(n, funcion))
    return resultado


def funciones_de(funcion_de_prueba, internas=()):
    '''Nombres de las funciones de la librería que se prueban: las que llama la prueba y las internas que indique'''
    nombres = []
    for n in list(internas) + re.findall(r'\.(\w+)\(', inspect.getsource(funcion_de_prueba)):
        if n not in nombres and _busca(n):
            nombres.append(n)
    return nombres


class Llamada:
    def __init__(self, nombre, argumentos, codigo, preparacion):
        self.nombre, self.argumentos, self.preparacion = nombre, argumentos, preparacion
        self.fragmento = Fragmento(nombre, codigo)

    def __str__(self):
        return '%s(%s)' % (self.nombre, self.argumentos)


class Observador:
    '''Se activa con sys.setprofile en el thread de la prueba y avisa cada vez que la prueba llama a la librería'''

    def __init__(self, funciones, avisa):
        self.funciones, self.avisa = funciones, avisa
        self.libreria = os.path.normcase(_carpeta())
        self.pruebas = os.path.normcase(os.path.dirname(os.path.abspath(__file__)))

    def __call__(self, frame, evento, arg):
        if evento != 'call' or frame.f_back is None:
            return
        # solo interesan las llamadas que hacen las pruebas, no las que se hacen unas funciones de la librería a otras
        if not os.path.normcase(frame.f_code.co_filename).startswith(self.libreria):
            return
        if os.path.normcase(os.path.dirname(os.path.abspath(frame.f_back.f_code.co_filename))) != self.pruebas:
            return
        nombre = frame.f_code.co_name
        if nombre.startswith('__') or nombre == '<module>':
            return
        n = frame.f_code.co_argcount
        argumentos = []
        funcion = _busca(nombre)
        defectos = dict(zip(reversed(frame.f_code.co_varnames[:n]), reversed((funcion and funcion.__defaults__) or ())))
        for v in frame.f_code.co_varnames[1:n]:     # el primero es self
            valor = frame.f_locals.get(v)
            if v in defectos and defectos[v] is valor:
                continue
            texto = 'función' if callable(valor) else repr(valor)
            argumentos.append('%s%s' % (v + '=' if v in defectos else '', texto if len(texto) < 60 else texto[:57] + '...'))
        self.avisa(Llamada(nombre, ', '.join(argumentos), frame.f_code, nombre not in self.funciones))


def posicion_actual(ident):
    '''Función y línea de la librería por la que va el thread: (Fragmento, número de línea) o None'''
    frame = sys._current_frames().get(ident)
    carpeta = os.path.normcase(_carpeta())
    alternativa = None
    while frame:
        fichero = os.path.normcase(frame.f_code.co_filename)
        if fichero.startswith(carpeta):
            encontrado = (frame.f_code, frame.f_lineno)
            if os.path.basename(fichero) not in AUXILIARES:
                break
            alternativa = alternativa or encontrado
        frame = frame.f_back
    else:
        encontrado = alternativa
    if not encontrado:
        return None
    return Fragmento(encontrado[0].co_name, encontrado[0]), encontrado[1]
