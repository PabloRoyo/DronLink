import logging


def send_local_telemetry_info(self, process_local_telemetry_info):
    if self.verbose:
        logging.info("Inicio envio de telemetría local")

    def envia():
        local_telemetry_info = {
            'posX': self.position[0],
            'posY': self.position[1],
            'posZ': self.position[2],
            'velX': self.speeds[0],
            'velY': self.speeds[1],
            'velZ': self.speeds[2],
        }
        if self.id == None:
            process_local_telemetry_info (local_telemetry_info)
        else:
            process_local_telemetry_info (self.id, local_telemetry_info)

    self.sendLocalTelemetryInfo = True
    self._iniciaEnvio('telemetriaLocal', envia, self.frequency)

def stop_sending_local_telemetry_info(self):
    self.sendLocalTelemetryInfo = False
    self._detieneEnvio('telemetriaLocal')
    if self.verbose:
        logging.info("Detengo envio de telemetría local")
