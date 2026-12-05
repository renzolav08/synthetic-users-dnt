"""
Límites de uso (RNF-SEG-07) y bloqueo por fuerza bruta a nivel de IP (RF-SEG-07).

Ventana deslizante en memoria. El back-end corre en una sola instancia de
Render, por lo que un contador local es suficiente y no agrega un servicio
más (Redis) al costo del proyecto. Si se escala a varias instancias, este
módulo es el único punto que habría que mover a un almacén compartido.
"""
import time
from collections import defaultdict, deque
from threading import Lock


class VentanaDeslizante:
    def __init__(self):
        self._eventos: dict[str, deque] = defaultdict(deque)
        self._lock = Lock()

    def permitir(self, clave: str, limite: int, ventana_seg: int) -> tuple[bool, int]:
        """Registra un evento y devuelve (permitido, segundos_para_reintentar)."""
        ahora = time.monotonic()
        with self._lock:
            cola = self._eventos[clave]
            while cola and ahora - cola[0] > ventana_seg:
                cola.popleft()
            if len(cola) >= limite:
                return False, max(1, int(ventana_seg - (ahora - cola[0])) + 1)
            cola.append(ahora)
            return True, 0

    def contar(self, clave: str, ventana_seg: int) -> int:
        ahora = time.monotonic()
        with self._lock:
            cola = self._eventos.get(clave)
            if not cola:
                return 0
            while cola and ahora - cola[0] > ventana_seg:
                cola.popleft()
            return len(cola)

    def registrar(self, clave: str):
        with self._lock:
            self._eventos[clave].append(time.monotonic())

    def limpiar(self, clave: str):
        with self._lock:
            self._eventos.pop(clave, None)

    def reiniciar(self):
        with self._lock:
            self._eventos.clear()


limitador = VentanaDeslizante()


class BloqueoIP:
    """5 fallos de login desde una IP en 15 min la bloquean 15 min."""

    def __init__(self):
        self._fallos = VentanaDeslizante()
        self._bloqueadas: dict[str, float] = {}
        self._lock = Lock()

    def bloqueada(self, ip: str) -> int:
        with self._lock:
            hasta = self._bloqueadas.get(ip)
            if not hasta:
                return 0
            restante = hasta - time.monotonic()
            if restante <= 0:
                self._bloqueadas.pop(ip, None)
                return 0
            return int(restante) + 1

    def fallo(self, ip: str, max_intentos: int, ventana_min: int, bloqueo_min: int) -> bool:
        """Registra un fallo; devuelve True si la IP quedó bloqueada."""
        self._fallos.registrar(ip)
        if self._fallos.contar(ip, ventana_min * 60) >= max_intentos:
            with self._lock:
                self._bloqueadas[ip] = time.monotonic() + bloqueo_min * 60
            self._fallos.limpiar(ip)
            return True
        return False

    def exito(self, ip: str):
        self._fallos.limpiar(ip)

    def reiniciar(self):
        self._fallos.reiniciar()
        with self._lock:
            self._bloqueadas.clear()


bloqueo_ip = BloqueoIP()
