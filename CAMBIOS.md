# Correcciones en DronLink (Python)

Cada fila indica qué fallaba y qué se ha cambiado. La columna *Prueba* es la prueba de `pruebas/` que lo comprueba
(ver [pruebas/MANUAL.md](pruebas/MANUAL.md)).

## 1. Qué cambia para los programas que ya usan la librería

Los nombres y los parámetros de las funciones son los mismos, pero conviene saber esto:

| Cambio | Consecuencia |
|---|---|
| Las operaciones bloqueantes retornan `True` o `False` | Antes no retornaban nada. Si se ignora el resultado, todo sigue igual |
| Las órdenes de movimiento con el dron en tierra se rechazan | Retornan `False` con un aviso, en lugar de quedarse bloqueadas |
| `land` y `RTL` acaban cuando se desarman los motores | Antes avisaban a menos de 1 metro del suelo. El callback llega unos segundos más tarde |
| Si una operación no se completa, no se ejecuta su callback | Antes se podía avisar de una llegada que no se había producido |
| Una orden de movimiento anula la espera de la anterior | Solo se avisa de la última |
| Con `blocking=False`, las órdenes de movimiento, giro, `land` y `RTL` se envían antes de que la función retorne | Si se dan dos seguidas, manda siempre la última |
| `connect` admite `id` y `timeout` | Son opcionales. Con `timeout`, retorna `False` si el dron no responde |
| Si se corta la conexión, `state` pasa a `disconnected` | Antes el programa no se enteraba |

## 2. Cambios en cada fichero

### `modules/message_handler.py`
| Problema | Cambio | Prueba |
|---|---|---|
| Una excepción en un callback mataba el thread que recibe los mensajes: no llegaba nada más | Se captura, se anota en el log y se siguen recibiendo mensajes | G01 |
| Un parámetro igual a 0 se trataba como si no se hubiera indicado (por ejemplo, orientarse al norte) | Se compara con `is not None` | V03 |
| Al cortarse la conexión, pymavlink repetía "EOF on TCP socket" sin fin | Se detecta el corte y se avisa a la librería | C08 |
| Las esperas pendientes no acababan al desconectar | `stop` las libera. Se elimina `wait_for_message2`, que no se usaba | C06, C08 |

### `modules/dron_comandos.py` (nuevo)
Funciones internas que comparten los demás ficheros: enviar un comando y esperar **su** confirmación (antes servía la de
cualquier otro), esperar a que acabe una operación sin bloquearse para siempre, cargar y descargar listas de elementos
(misiones y escenarios) repitiendo lo que se pierda, y controlar los envíos periódicos de datos.

### `modules/dron_connect.py`
| Problema | Cambio | Prueba |
|---|---|---|
| El desarme se detectaba con `base_mode == 89`, que solo vale en algunos modos | Se mira el bit `SAFETY_ARMED` | G03 |
| Los heartbeats de Mission Planner cambiaban el modo de vuelo | Se ignoran los que no son del autopiloto | G02 |
| El parámetro `params` del callback se sobrescribía con la lista de parámetros del dron | Se usan variables distintas | C02 |
| Si el dron no respondía, `connect` se bloqueaba para siempre | Nuevo parámetro `timeout` | C04 |
| Al conectar con un dron en vuelo, el estado era incorrecto | El estado se deduce del heartbeat y de la altura | C07 |
| `disconnect` dejaba threads en marcha | Los detiene todos | C06 |

### `modules/dron_arm.py` y `modules/dron_takeOff.py`
| Problema | Cambio | Prueba |
|---|---|---|
| Código que no se usaba (`_arm2` y un `import`) | Eliminado | — |
| El cambio de modo usaba el mensaje `SET_MODE`, que ArduCopter 4.8 (la versión de desarrollo que usa el simulador) no confirma | Se usa el comando `MAV_CMD_DO_SET_MODE`, y `SET_MODE` si el firmware no lo conoce | S09 |
| Si el autopiloto rechazaba armar o despegar, el programa se bloqueaba | Retorna `False` y muestra el motivo | S03, S04 |
| `takeOff` no admitía alturas con decimales | Las admite | V01 |

### `modules/dron_RTL_Land.py`
| Problema | Cambio | Prueba |
|---|---|---|
| Se daba por acabado a menos de 1 m del suelo, con los motores en marcha | Acaba al desarmarse los motores | V13, V14 |
| No se podía aterrizar durante el despegue | Se puede | S05 |

### `modules/dron_nav.py`, `dron_move.py`, `dron_goto.py`, `dron_heading.py`, `dron_altitude.py`
| Problema | Cambio | Prueba |
|---|---|---|
| En diagonal se navegaba un 41 % más rápido | Se reparte la velocidad entre los dos ejes | V06 |
| Al cambiar de dirección deprisa podían quedar varios threads mandando órdenes distintas | Cada thread tiene su propia señal de parada | V07 |
| El thread de navegación podía mandar la dirección antigua justo después de un `goto` y anularlo | La parada y el envío comparten un lock | V15 (1) |
| Con `blocking=False` la orden salía de otro thread, que podía arrancar tarde: un `goto` seguido de `go` podía acabar en el `goto`. Lo mismo con giros, `land` y `RTL` | La función no retorna hasta que la orden ha salido | V17 (2) |
| `move_distance` con una dirección mal escrita repetía el último movimiento | Se rechaza y retorna `False` | S02 |
| `move_distance` esperaba siempre 5 segundos | Espera a que el dron se mueva (como mucho 3 s) y a que esté parado un segundo seguido | V08, V16 |
| Cerca del norte la orientación no se alcanzaba nunca: 359° y 1° parecían estar a 358° | La diferencia se calcula en círculo | V03, V04 |
| **`changeNavSpeed(3)` pedía 300 m/s**: escribía centímetros por segundo en `WP_SPD`, que va en m/s. En firmware anterior a 4.7 no hacía nada, porque ese parámetro no existe | Se usa el nombre que tenga el firmware, con sus unidades | P03, P04 |
| Al empezar a navegar, la primera orden podía quedar sustituida por velocidad cero | El thread repite siempre la última orden | V06 |

(1) Este error se reprodujo en la librería de C#, que tenía el mismo diseño. En Python no se ha llegado a reproducir: la
corrección es preventiva.

(2) Es muy poco frecuente. La prueba lo provoca retrasando el arranque del thread.

### `modules/dron_parameters.py`
| Problema | Cambio | Prueba |
|---|---|---|
| ArduPilot 4.7 cambió nombres y unidades de parámetros (`RTL_ALT` en cm pasó a `RTL_ALT_M` en m) | Se admiten los dos nombres. **El nombre que se usa decide las unidades**, y la librería convierte | P02, P04 |
| `ARMING_CHECK` pasó a ser `ARMING_SKIPCHK`, con el significado contrario | Se convierte de uno a otro | P04 |
| Si se perdía un parámetro al conectar, faltaba siempre | Se vuelven a pedir los que faltan | C05 |
| `getParams` fallaba con un nombre desconocido | Avisa y sigue con los demás | P05 |
| No se enteraba de los cambios hechos desde otra estación de tierra | Se actualiza con cada `PARAM_VALUE` | P06 |
| Si se perdía una escritura, no se repetía | Se repite y se comprueba | P07 |

### `modules/dron_mission.py`
| Problema | Cambio | Prueba |
|---|---|---|
| En el elemento de despegue se enviaba la altura en el lugar de la longitud | Corregido | M01 |
| Las alturas perdían los decimales, y la de home estaba en milímetros | Se envían en metros con decimales | M01 |
| `executeMission` esperaba 10 segundos fijos y daba la misión por acabada al estar a menos de 1 m, aunque no hubiera empezado | Se espera la confirmación y el final | M02 |
| `executeFlightPlan` seguía con el siguiente paso aunque fallara el anterior | Se comprueba cada paso | M03, S03 |
| Un mensaje perdido estropeaba la carga | Se repite | M04 |

### `modules/dron_geofence.py`
| Problema | Cambio | Prueba |
|---|---|---|
| Leer un escenario que empezaba por un círculo daba `NameError` (`num`) | Corregido. Se reconocen los círculos de inclusión | E02 |
| `setScenario` bloqueante ignoraba la función `brench` | Se tiene en cuenta | E03 |
| Se avisaba de violación con cada mensaje `FENCE_STATUS`, aunque no la hubiera | Solo cuando la hay, y una vez | E03, E04 |
| Las coordenadas se truncaban | Se redondean | E01 |
| Un polígono de menos de 3 puntos se enviaba igualmente | `ValueError` con una explicación | E05 |

### `modules/dron_bottomGeofence.py`, `dron_minAltitude.py`, `dron_inDoor.py`
| Problema | Cambio | Prueba |
|---|---|---|
| La altura mínima leía mensajes directamente, en competencia con el receptor | Usa la telemetría de la librería | L01 |
| Al recuperar la altura siempre se ponía LOITER | Se recupera el modo que tenía | L01 |
| La altura mínima actuaba también en tierra | Solo en vuelo | L02 |
| `ActivaLimitesIndoor` fallaba si no se indicaba callback | Es opcional | L03 |
| Se ordenaba RTL muchas veces por el mismo incidente | Una vez | L04 |
| La velocidad de LOITER podía quedarse reducida | Se guarda una vez y se restaura siempre | L05 |

### Otros ficheros
| Fichero | Cambio | Prueba |
|---|---|---|
| `dron_telemetry.py`, `dron_local_telemetry.py`, `dron_RC.py`, `dron_distanceSensor.py` | Pedir los datos dos veces ya no los duplica. La altura no pasa por 0 al empezar | T03, T04 |
| `dron_distanceSensor.py` | Un sensor desconocido se rechaza, en lugar de reiniciar el autopiloto | P09 |
| `dron_drop.py` | La segunda orden al servo iba al dron 0. Ahora va a este dron | O01 |
| `Dron.py` | Se añaden `Land` y `ConfiguraVueloIndoor`, que aparecían en la documentación pero no existían | O02 |

## 3. Comparación con la versión anterior

El mismo juego de pruebas, con el autopiloto simulado:

| | Versión anterior | Versión corregida |
|---|---|---|
| Pruebas correctas | 12 de 66 | 68 de 68 |
| Pruebas que se quedan bloqueadas sin acabar nunca | Al menos 11 | 0 |

No todos los fallos de la versión anterior son errores de vuelo: algunos se deben a que las funciones no retornaban un resultado
o a que no existía el parámetro que se prueba.

## 4. Sin cambios

* `dron_parameters_viejo.py` y `dron_prueba_altitud.py` no se usan, y no se han tocado.
* `ConfiguraVueloExterior` usa por defecto `posz=2` (telémetro láser). En exterior parece más lógico el barómetro (1), pero
  puede ser intencionado: **conviene revisarlo**.
* A `requirements.txt` le faltan paquetes que usan los demostradores: `paho-mqtt` (1.x), `tkintermapview`, `geographiclib`,
  `geopy`, `pyautogui` y `pyscreenshot`. La librería y las pruebas no los necesitan.
