# Manual del juego de pruebas de DronLink (Python)

El juego de pruebas comprueba automáticamente que la librería funciona: conecta, pide telemetría, despega, navega, ejecuta
misiones... y en cada paso compara lo que ha ocurrido con lo que tenía que ocurrir. Mientras tanto muestra **qué función de la
librería se está probando y su código**.

Hay dos versiones, con las mismas pruebas:

* **Gráfica**: `prueba_grafica.py`
* **Consola**: `prueba_consola.py`

## 1. Preparación

Hace falta Python 3 y un paquete, `pymavlink`. Se instala una sola vez:

```powershell
python -m pip install pymavlink==2.4.49
```

Todos los comandos de este manual se ejecutan desde la carpeta `DronLink`.

## 2. Primeros pasos

```powershell
python pruebas/prueba_grafica.py
```

1. Deja **Simulado** en *Probar contra*.
2. Pulsa **Ejecutar las marcadas**.

La batería completa tarda unos 4 minutos. No hace falta ningún simulador ni ningún dron.

## 3. Contra qué se prueba

| Modo | Qué es | Qué necesita | Cuándo usarlo |
|---|---|---|---|
| **Simulado** | Un autopiloto sencillo incluido en las pruebas. Permite provocar situaciones difíciles: mensajes perdidos, órdenes rechazadas, conexión cortada... | Nada | Siempre que se cambie la librería |
| **SITL** | ArduCopter de verdad, volando en el ordenador | Mission Planner (ver abajo) | Antes de dar por buena una versión |
| **Dron real** | El dron, por la radio de telemetría | El dron y mucho cuidado (apartado 7) | Al final |

Cada prueba indica en qué modos se puede hacer. En los demás sale como `OMITIDA`, que no es un error.

**Para usar SITL**, abre Mission Planner, ve a *SIMULATION* y pulsa *Multirotor* una vez, para que descargue ArduCopter. Después
**ciérralo**: las pruebas arrancan y detienen el simulador por su cuenta. La batería completa tarda unos 20 minutos.

## 4. Versión gráfica

![Ventana de pruebas](capturas/prueba_grafica.png)

* **Lista de la izquierda**: las pruebas. Con un clic en la casilla se marca una prueba o un grupo entero. El resultado
  aparece en color.
* **Código que se está probando**: la función de la librería que se está ejecutando, con su fichero. **La línea en curso se
  resalta en amarillo**. Si no hay pruebas en marcha, al seleccionar una se muestra el código de las funciones que comprueba.
* **Dron**: recorrido visto desde arriba, con el norte en la parte superior, y telemetría.
* **Registro**: cada llamada a la librería (`>`), con sus argumentos y su fichero y línea, y cada comprobación (`bien:`).
  `[preparación]` indica un paso previo, como despegar, que no es lo que se está probando.

| Botón | Función |
|---|---|
| Ejecutar las marcadas | Empieza las pruebas |
| Detener | Para al acabar la prueba en curso |
| Marcar las que fallan | Marca solo las que han fallado, para repetirlas |
| Guardar informe... | Guarda los resultados en un fichero de texto |

## 5. Versión de consola

```powershell
python pruebas/prueba_consola.py
```

Antes de cada prueba se muestran las funciones que comprueba y su código, y después cada llamada en el momento en que se hace:

```
V09  Ir a un punto geográfico
     Se prueba: goto
     | goto   (dronLink/modules/dron_goto.py:86)
     |   86  def goto(self, lat, lon, alt, blocking=True, callback=None, params = None):
     |   87      if not self._puedeMoverse("goto"):
     ...
     > takeOff(5)   (dronLink/modules/dron_takeOff.py:55)  [preparación]
     > goto(41.27651166521679, 1.9881867816112853, 6.5)   (dronLink/modules/dron_goto.py:86)
     => OK         2.6 s
```

De cada función se muestran como mucho 25 líneas, y solo la primera vez que aparece.

| Opción | Efecto |
|---|---|
| `--lista` | Muestra las pruebas que hay |
| `--solo V01 V03 P` | Solo esas pruebas, o un grupo entero por su letra |
| `--modo sitl` | Con ArduCopter |
| `--modo real --conexion com3` | Con el dron real, sin volar |
| `--permitir-vuelo` | En modo real, permite volar |
| `--conexion tcp:127.0.0.1:5763` | Con `--modo sitl`, usa un simulador que ya está en marcha |
| `--detalle` | Muestra cada comprobación y los avisos de la librería |
| `--codigo-completo` | Muestra las funciones enteras, y todas las veces |
| `--sin-codigo` | No muestra el código: una línea por prueba |
| `--informe resultado.txt` | Guarda los resultados |
| `--libreria CARPETA` | Prueba otra copia de la librería |

Al acabar, el código de salida es 0 si todo ha ido bien y 1 si algo ha fallado.

## 6. Interpretar los resultados

| Resultado | Significado |
|---|---|
| `OK` | Todas las comprobaciones son correctas |
| `FALLO` | Una comprobación no se cumple, o la prueba se ha quedado bloqueada. Debajo se dice cuál |
| `ERROR` | Se ha producido una excepción que no se esperaba |
| `OMITIDA` | No se puede hacer en este modo. No es un error |

Cuando algo falle, repite solo esa prueba con todo el detalle:

```powershell
python pruebas/prueba_consola.py --solo V09 --detalle
```

| Mensaje | Solución |
|---|---|
| `No module named 'pymavlink'` | Falta el paquete (apartado 1) |
| `No encuentro el simulador en ...` | Falta descargar ArduCopter desde Mission Planner (apartado 3) |
| `El puerto 5763 ya está en uso` | Cierra Mission Planner o el otro simulador, o indica `--conexion tcp:127.0.0.1:5763` |

## 7. Pruebas con el dron real

> **Seguridad.** Haz primero todas las pruebas en Simulado y en SITL. Empieza sin permitir el vuelo, **y con las hélices
> quitadas**. Para volar: exterior, zona despejada de al menos 20 metros alrededor, buena señal GPS, batería cargada y un piloto
> con la emisora a punto para tomar el control.

1. Sin volar (conexión, telemetría y lectura de parámetros):
   ```powershell
   python pruebas/prueba_consola.py --modo real --conexion com3
   ```
2. Volando. Hay que escribir `VOLAR` para confirmarlo. Es mejor empezar con una sola prueba:
   ```powershell
   python pruebas/prueba_consola.py --modo real --conexion com3 --permitir-vuelo --solo V01 V13
   ```

El dron despega y se mueve unos 10 metros. Si algo no va bien, **toma el control con la emisora**: no confíes en detener el
programa. Al acabar, si el dron sigue en el aire, se le ordena aterrizar.

## 8. Grupos de pruebas

| Letra | Grupo |
|---|---|
| C | Conexión: conectar, desconectar, dron que no responde, conexión cortada |
| G | Recepción de mensajes |
| T | Telemetría, canales de radio y sensor de distancia |
| P | Parámetros |
| V | Vuelo: despegar, orientarse, navegar, moverse, aterrizar, RTL |
| S | Seguridad: órdenes incorrectas, rechazadas o interrumpidas |
| M | Misiones y planes de vuelo |
| E | Escenarios (geofence) |
| L | Límites: altura mínima e interiores |
| O | Otras funciones |

La lista completa se obtiene con `--lista`, y la explicación de cada prueba, seleccionándola en la versión gráfica.

## 9. Añadir una prueba

Escribe una función en `casos.py`. Aparecerá en las dos versiones, con el código de las funciones que llame:

```python
@caso('V20', 'Vuelo', 'Subir y bajar', vuela=True)
def subir_y_bajar(ctx):
    '''Esta explicación se muestra en la versión gráfica.'''
    ctx.en_el_aire()                    # despega si hace falta
    ctx.comprueba(ctx.dron.change_altitude(8) is True, 'change_altitude se completa')
    ctx.casi(ctx.dron.alt, 8, 0.7, 'altura')
```

Para mostrar también funciones internas, añade `internas=('_goto',)`. Para que solo se haga con el autopiloto simulado, pon
`SOLO_SIMULADO` detrás del título.

| Fichero | Contenido |
|---|---|
| `casos.py` | Las pruebas |
| `nucleo.py` | Ejecuta las pruebas y prepara el informe |
| `codigo.py` | Localiza el código que se muestra |
| `autopiloto_simulado.py` | El autopiloto del modo simulado |
| `sitl.py` | Arranca y detiene ArduCopter |
| `prueba_consola.py`, `prueba_grafica.py` | Los dos programas |
