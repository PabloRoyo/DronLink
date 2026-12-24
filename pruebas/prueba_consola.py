'''
Juego de pruebas de DronLink en consola.

    python prueba_consola.py                      todas las pruebas con el autopiloto simulado
    python prueba_consola.py --lista              muestra el catálogo de pruebas
    python prueba_consola.py --modo sitl          contra ArduCopter (lo arranca automáticamente)
    python prueba_consola.py --solo V01 V03 P     solo esas pruebas (o grupos, por su letra)
    python prueba_consola.py --sin-codigo         sin mostrar el código que se está probando

Todas las opciones se explican en MANUAL.md
'''
import argparse
import logging
import os
import sys

import codigo
import nucleo

MAX_LINEAS = 25     # líneas de cada función que se muestran, si no se pide el código completo
COLORES = {nucleo.OK: '\033[92m', nucleo.FALLO: '\033[91m', nucleo.ERROR: '\033[95m', nucleo.OMITIDA: '\033[93m'}


def color(texto, estado):
    if not sys.stdout.isatty() or os.environ.get('NO_COLOR'):
        return texto
    return COLORES[estado] + texto + '\033[0m'


def gris(texto):
    if not sys.stdout.isatty() or os.environ.get('NO_COLOR'):
        return texto
    return '\033[90m' + texto + '\033[0m'


def main():
    p = argparse.ArgumentParser(description='Juego de pruebas de DronLink')
    p.add_argument('--modo', choices=nucleo.MODOS, default=nucleo.SIMULADO, help='contra qué se prueba (por defecto, simulado)')
    p.add_argument('--conexion', help='string de conexión, por ejemplo com3 o tcp:127.0.0.1:5763. En modo sitl, si no se '
                                      'indica se arranca el simulador')
    p.add_argument('--baudios', type=int, default=None, help='velocidad (57600 en modo real, 115200 en los demás)')
    p.add_argument('--solo', nargs='+', metavar='COD', help='códigos de las pruebas, o letra del grupo')
    p.add_argument('--lista', action='store_true', help='muestra las pruebas y acaba')
    p.add_argument('--permitir-vuelo', action='store_true', help='en modo real, permite las pruebas en las que el dron vuela')
    p.add_argument('--sin-codigo', action='store_true', help='no muestra qué funciones se están probando ni su código')
    p.add_argument('--codigo-completo', action='store_true', help='muestra las funciones enteras y todas las veces')
    p.add_argument('--detalle', action='store_true', help='muestra cada comprobación y los avisos de la librería')
    p.add_argument('--informe', metavar='FICHERO', help='guarda el informe en un fichero de texto')
    p.add_argument('--libreria', metavar='CARPETA', help='prueba otra copia de la librería (la carpeta que contiene dronLink)')
    args = p.parse_args()

    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    if os.name == 'nt':
        os.system('')   # activa los colores en la consola de Windows
    casos = nucleo.carga_casos(args.libreria)
    if args.solo:
        pedidos = [s.upper() for s in args.solo]
        desconocidos = [s for s in pedidos if not any(c.codigo == s or c.codigo[0] == s for c in casos)]
        if desconocidos:
            p.error('no existe la prueba %s. Usa --lista para ver el catálogo' % ', '.join(desconocidos))
        casos = [c for c in casos if c.codigo in pedidos or c.codigo[0] in pedidos]

    if args.lista:
        grupo = None
        for c in casos:
            if c.grupo != grupo:
                grupo = c.grupo
                print('\n' + grupo.upper())
            print('  %-4s %-52s %s%s' % (c.codigo, c.titulo, '/'.join(c.modos), '  (vuela)' if c.vuela else ''))
        return 0

    if args.modo == nucleo.REAL:
        if not args.conexion:
            p.error('en modo real hay que indicar --conexion')
        if args.permitir_vuelo:
            print('ATENCIÓN: el dron REAL va a armar los motores, despegar y moverse unos 10 metros.')
            print('Comprueba que la zona está despejada y ten la emisora a mano para tomar el control.')
            if input('Escribe VOLAR para continuar: ').strip() != 'VOLAR':
                print('Cancelado')
                return 1
    # logging.disable no afecta a las excepciones, que se comprueban en cada prueba
    logging.basicConfig(level=logging.INFO if args.detalle else logging.CRITICAL, format='    [%(levelname)s] %(message)s')
    logging.getLogger().setLevel(logging.INFO if args.detalle else logging.CRITICAL)

    varias_lineas = args.detalle or not args.sin_codigo
    mostrados = set()
    ultima = [None]

    def muestra_codigo(nombre):
        # La primera vez que aparece una función muestro su código. Después, solo dónde está
        for f in codigo.fragmentos(nombre):
            print(gris('     | %s   (%s)' % (f.nombre, f.lugar)))
            if f.lugar in mostrados and not args.codigo_completo:
                continue
            mostrados.add(f.lugar)
            lineas = f.texto.split('\n')
            maximo = len(lineas) if args.codigo_completo else MAX_LINEAS
            for i, linea in enumerate(lineas[:maximo]):
                print(gris('     | %4d  %s' % (f.linea + i, linea)))
            if len(lineas) > maximo:
                print(gris('     |       ... (%d líneas más)' % (len(lineas) - maximo)))

    def al_empezar(c):
        print('%-4s %-52s ' % (c.codigo, c.titulo), end='\n' if varias_lineas else '', flush=True)
        ultima[0] = None
        if not args.sin_codigo and ejecutor.motivo_omision(c) is None:
            print('     Se prueba: ' + ', '.join(c.funciones))
            for nombre in c.funciones:
                muestra_codigo(nombre)

    def al_llamar(ll):
        # aviso de cada llamada en el momento en que se hace. Si se repite igual muchas veces, solo de la primera
        if not args.sin_codigo and str(ll) != ultima[0]:
            ultima[0] = str(ll)
            print('     > %s   (%s)%s' % (ll, ll.fragmento.lugar, '  [preparación]' if ll.preparacion else ''), flush=True)

    def al_acabar(r):
        print(('     => ' if varias_lineas else '') + color('%-8s' % r.estado, r.estado) + '%6.1f s' % r.segundos)
        if r.detalle:
            print('       ' + r.detalle)

    ejecutor = nucleo.Ejecutor(args.modo, args.conexion,
                               args.baudios or (57600 if args.modo == nucleo.REAL else 115200), args.permitir_vuelo,
                               registro=print if args.detalle else (lambda texto: None),
                               al_empezar=al_empezar, al_acabar=al_acabar, al_llamar=al_llamar)
    print('Juego de pruebas de DronLink. Modo %s, %d pruebas\n' % (args.modo, len(casos)))
    try:
        ejecutor.ejecuta(casos)
    except KeyboardInterrupt:
        print('\nInterrumpido')
    except (RuntimeError, FileNotFoundError) as e:
        print('\nERROR: %s' % e)
        return 2
    s = ejecutor.resumen()
    print('\n%d OK, %d fallos, %d errores, %d omitidas' % (s[nucleo.OK], s[nucleo.FALLO], s[nucleo.ERROR], s[nucleo.OMITIDA]))
    if args.informe:
        with open(args.informe, 'w', encoding='utf-8') as f:
            f.write(ejecutor.informe())
        print('Informe guardado en ' + os.path.abspath(args.informe))
    return 1 if s[nucleo.FALLO] or s[nucleo.ERROR] else 0


if __name__ == '__main__':
    codigo = main()
    sys.stdout.flush()
    # si alguna prueba se ha quedado bloqueada puede haber threads que impedirían acabar
    os._exit(codigo or 0)
