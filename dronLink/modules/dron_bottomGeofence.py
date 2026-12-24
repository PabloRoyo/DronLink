import threading
import time
from pymavlink import mavutil

def _minAltChecking (self, processBreach = None):

    while self.checkMinAlt:
        if self.state == 'flying' and self.flightMode != 'LAND' and self.flightMode != 'RTL':
            # si estoy retornando o aterrizando no quiero que actue el geofence
            if self.alt < self.minAltGeofence:
                # se ha producido el breach
                if processBreach != None:
                    processBreach ('breach')
                # me guardo el modo de vuelo en el que estoy para recuperarlo luego
                mode = self.flightMode

                # me pongo en modo GUIDED
                self.setFlightMode('GUIDED')
                # preparo el comando para elevar la altura del dron 1 metro
                cmd = mavutil.mavlink.MAVLink_set_position_target_local_ned_message(
                        10,  # time_boot_ms (not used)
                        self.vehicle.target_system,
                        self.vehicle.target_component,
                        mavutil.mavlink.MAV_FRAME_LOCAL_OFFSET_NED,  # frame
                        0b110111111000,  # type_mask (only speeds enabled)
                        0,
                        0,
                        -1,  # x, y, z positions (not used)
                        0,
                        0,
                        0,  # x, y, z velocity in m/s
                        0,
                        0,
                        0,  # x, y, z acceleration (not supported yet, ignored in GCS_Mavlink)
                        0,
                        0,
                    )  # yaw, yaw_rate (not supported yet, ignored in GCS_Mavlink)

                # le indico al dron que se eleve metro a metro hasta que esté por encima del límite
                # (o hasta que alguien le ordene aterrizar o detenga el control)
                while self.alt < self.minAltGeofence and self._sigueGuiado() and self.checkMinAlt:
                    self.vehicle.mav.send(cmd)
                    time.sleep(0.25)
                if self._sigueGuiado():
                    # reestablezco el modo de vuelo que teníamos
                    if mode and mode != 'GUIDED':
                        self.setFlightMode(mode)
                    if processBreach != None:
                        processBreach('in')
        # esto lo hago con mucha frecuencia para disparar el breach justo cuando se produce
        time.sleep (0.25)


def startBottomGeofence (self, minAlt, processBreach = None):
    self.minAltGeofence = minAlt
    self.checkMinAlt = True
    minAltCheckingThreat= threading.Thread(target=self._minAltChecking, args = [processBreach,])
    minAltCheckingThreat.start()


def stopBottomGeofence (self):
    self.checkMinAlt = False
