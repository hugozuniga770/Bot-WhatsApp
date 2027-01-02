"""Donde se guarda todo: empresas, enlaces de alta, conversaciones, uso y eventos.

Hay dos almacenes con los mismos metodos (mismo contrato, mismos tests):
- AlmacenMemoria: para los tests y para probar en tu PC. Se borra al reiniciar.
- AlmacenPostgres: para produccion (PostgreSQL en Neon). Sobrevive a reinicios.

Cada dato de conversacion lleva `empresa_id`: lo de una empresa nunca se
mezcla con lo de otra (BOT-RF-12).
"""
import copy
import logging
import re
import threading
from datetime import date, datetime, timedelta

log = logging.getLogger(__name__)

COLUMNAS_EMPRESA = ("slug", "nombre", "estado")
DIAS_ATENDIDOS = 7
DIAS_EVENTOS = 60

ESQUEMA = """
CREATE TABLE IF NOT EXISTS empresas (
    id          SERIAL PRIMARY KEY,
    slug        TEXT UNIQUE NOT NULL,
    nombre      TEXT NOT NULL,
    estado      TEXT NOT NULL DEFAULT 'borrador',
    creada      TIMESTAMPTZ NOT NULL,
    actualizada TIMESTAMPTZ NOT NULL,
    datos       JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS invitaciones (
    token_hash  TEXT PRIMARY KEY,
    empresa_id  INT NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    creada      TIMESTAMPTZ NOT NULL,
    vence       TIMESTAMPTZ NOT NULL,
    usada       TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS mensajes (
    id          BIGSERIAL PRIMARY KEY,
    empresa_id  INT NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    numero      TEXT NOT NULL,
    rol         TEXT NOT NULL CHECK (rol IN ('user', 'assistant')),
    texto       TEXT NOT NULL,
    fecha       TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS mensajes_por_chat ON mensajes (empresa_id, numero, id);

CREATE TABLE IF NOT EXISTS pausas (
    empresa_id  INT NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    numero      TEXT NOT NULL,
    hasta       TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (empresa_id, numero)
);

CREATE TABLE IF NOT EXISTS mensajes_atendidos (
    empresa_id  INT NOT NULL,
    id          TEXT NOT NULL,
    creado      TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (empresa_id, id)
);

CREATE TABLE IF NOT EXISTS uso (
    empresa_id  INT NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    dia         DATE NOT NULL,
    llamadas    INT NOT NULL DEFAULT 0,
    entrada     BIGINT NOT NULL DEFAULT 0,
    salida      BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (empresa_id, dia)
);

CREATE TABLE IF NOT EXISTS actividad (
    empresa_id  INT NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    tipo        TEXT NOT NULL,
    fecha       TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (empresa_id, tipo)
);

CREATE TABLE IF NOT EXISTS eventos (
    id          BIGSERIAL PRIMARY KEY,
    empresa_id  INT NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    tipo        TEXT NOT NULL,
    detalle     TEXT NOT NULL DEFAULT '',
    fecha       TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS eventos_por_empresa ON eventos (empresa_id, id DESC);

-- Agenda del negocio (v3.0)
CREATE TABLE IF NOT EXISTS usuarios (
    id             SERIAL PRIMARY KEY,
    empresa_id     INT NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    usuario        TEXT UNIQUE NOT NULL,
    nombre         TEXT NOT NULL,
    rol            TEXT NOT NULL CHECK (rol IN ('dueno', 'asistente')),
    clave_hash     TEXT NOT NULL,
    debe_cambiar   BOOLEAN NOT NULL DEFAULT TRUE,
    activo         BOOLEAN NOT NULL DEFAULT TRUE,
    creado         TIMESTAMPTZ NOT NULL,
    ultimo_ingreso TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS pacientes (
    id          SERIAL PRIMARY KEY,
    empresa_id  INT NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    nombre      TEXT NOT NULL,
    telefono    TEXT NOT NULL DEFAULT '',
    creado      TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS pacientes_por_empresa ON pacientes (empresa_id, nombre);

CREATE TABLE IF NOT EXISTS citas (
    id          SERIAL PRIMARY KEY,
    empresa_id  INT NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    paciente_id INT NOT NULL REFERENCES pacientes(id) ON DELETE CASCADE,
    inicio      TIMESTAMPTZ NOT NULL,
    fin         TIMESTAMPTZ NOT NULL,
    sede        TEXT NOT NULL DEFAULT '',
    servicio    TEXT NOT NULL DEFAULT '',
    estado      TEXT NOT NULL,
    adelanto    NUMERIC(10, 2) NOT NULL DEFAULT 0,
    cobrado     NUMERIC(10, 2),
    metodo_pago TEXT NOT NULL DEFAULT '',
    origen      TEXT NOT NULL DEFAULT 'panel',
    creada      TIMESTAMPTZ NOT NULL,
    actualizada TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS citas_por_fecha ON citas (empresa_id, inicio);
-- v3.1 (etapa 2): reservas por WhatsApp con adelanto y comprobante
ALTER TABLE citas ADD COLUMN IF NOT EXISTS adelanto_pedido NUMERIC(10, 2) NOT NULL DEFAULT 0;
ALTER TABLE citas ADD COLUMN IF NOT EXISTS reserva_vence TIMESTAMPTZ;
ALTER TABLE citas ADD COLUMN IF NOT EXISTS comprobante_id INT;
-- v3.16: avisos de cita (confirmación, recordatorios, seguimiento) y baja de recordatorios
ALTER TABLE citas ADD COLUMN IF NOT EXISTS avisos JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE pacientes ADD COLUMN IF NOT EXISTS sin_recordatorios BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE IF NOT EXISTS archivos (
    id          SERIAL PRIMARY KEY,
    empresa_id  INT NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    tipo        TEXT NOT NULL,
    mime        TEXT NOT NULL,
    datos       BYTEA NOT NULL,
    creado      TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS bloqueos (
    id          SERIAL PRIMARY KEY,
    empresa_id  INT NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    desde       DATE NOT NULL,
    hasta       DATE NOT NULL,
    motivo      TEXT NOT NULL DEFAULT ''
);
-- v3.5: una tarjeta por persona que escribe (clientes)
CREATE TABLE IF NOT EXISTS contactos (
    id               SERIAL PRIMARY KEY,
    empresa_id       INT NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    numero           TEXT NOT NULL,
    nombre           TEXT NOT NULL DEFAULT '',
    nombre_agenda    TEXT NOT NULL DEFAULT '',
    nombre_perfil    TEXT NOT NULL DEFAULT '',
    en_agenda        BOOLEAN NOT NULL DEFAULT FALSE,
    etapa            TEXT NOT NULL DEFAULT 'potencial',
    etapa_manual     BOOLEAN NOT NULL DEFAULT FALSE,
    interes          TEXT NOT NULL DEFAULT '',
    notas            TEXT NOT NULL DEFAULT '',
    resumen          TEXT NOT NULL DEFAULT '',
    sugerencia       TEXT NOT NULL DEFAULT '',
    extracto         JSONB NOT NULL DEFAULT '[]'::jsonb,
    primer_contacto  TIMESTAMPTZ,
    ultimo_contacto  TIMESTAMPTZ,
    ultimo_de        TEXT NOT NULL DEFAULT '',
    mensajes         INT NOT NULL DEFAULT 0,
    por_clasificar   BOOLEAN NOT NULL DEFAULT FALSE,
    clasificado      TIMESTAMPTZ,
    creado           TIMESTAMPTZ NOT NULL,
    UNIQUE (empresa_id, numero)
);
CREATE INDEX IF NOT EXISTS contactos_por_fecha ON contactos (empresa_id, ultimo_contacto DESC NULLS LAST);
-- v3.6: el pedido de cita que anotó el bot (lo confirma la dueña)
ALTER TABLE contactos ADD COLUMN IF NOT EXISTS pedido TEXT NOT NULL DEFAULT '';
ALTER TABLE contactos ADD COLUMN IF NOT EXISTS pedido_fecha TIMESTAMPTZ;
-- v3.41: cuándo la dueña cerró ese pendiente en «Hoy»
ALTER TABLE contactos ADD COLUMN IF NOT EXISTS cerrado TIMESTAMPTZ;
-- v3.43: desde cuándo espera que la dueña le llame o le escriba, y por qué (se borra cuando ella lo resuelve)
ALTER TABLE contactos ADD COLUMN IF NOT EXISTS llamar TIMESTAMPTZ;
ALTER TABLE contactos ADD COLUMN IF NOT EXISTS llamar_por TEXT NOT NULL DEFAULT '';
-- v3.53: cuándo escribió la persona por última vez, y cuándo la dueña dejó dicho que ya habló con ella (un comentario o «Ya le llamé»)
ALTER TABLE contactos ADD COLUMN IF NOT EXISTS escribio TIMESTAMPTZ;
ALTER TABLE contactos ADD COLUMN IF NOT EXISTS hablado TIMESTAMPTZ;
UPDATE contactos c SET escribio = COALESCE((SELECT max(m.fecha) FROM mensajes m WHERE m.empresa_id = c.empresa_id AND m.numero = c.numero AND m.rol = 'user'),
                                           CASE WHEN c.ultimo_de = 'cliente' THEN c.ultimo_contacto END)
    WHERE c.escribio IS NULL AND c.ultimo_contacto IS NOT NULL;
-- v3.8.5: lo que costó cada día en USD, calculado con el precio del modelo de cada llamada
ALTER TABLE uso ADD COLUMN IF NOT EXISTS costo NUMERIC(14, 6) NOT NULL DEFAULT 0;
-- v3.26: lo que cada negocio le pide a quien administra el bot
CREATE TABLE IF NOT EXISTS solicitudes (
    id          SERIAL PRIMARY KEY,
    empresa_id  INT NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    autor       TEXT NOT NULL DEFAULT '',
    texto       TEXT NOT NULL,
    urgente     BOOLEAN NOT NULL DEFAULT FALSE,
    origen      TEXT NOT NULL DEFAULT 'panel',
    estado      TEXT NOT NULL DEFAULT 'nueva',
    respuesta   TEXT NOT NULL DEFAULT '',
    creada      TIMESTAMPTZ NOT NULL,
    actualizada TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS solicitudes_por_empresa ON solicitudes (empresa_id, id DESC);
-- v3.26: celulares que reciben notificaciones del panel (sin usuario ni empresa: los del administrador)
CREATE TABLE IF NOT EXISTS suscripciones (
    id          SERIAL PRIMARY KEY,
    empresa_id  INT REFERENCES empresas(id) ON DELETE CASCADE,
    usuario_id  INT REFERENCES usuarios(id) ON DELETE CASCADE,
    endpoint    TEXT UNIQUE NOT NULL,
    datos       JSONB NOT NULL,
    creada      TIMESTAMPTZ NOT NULL
);
-- v3.45: la llave pública de cada celular donde alguien activó «entrar con la huella»
CREATE TABLE IF NOT EXISTS huellas (
    credencial    TEXT PRIMARY KEY,
    usuario_id    INT REFERENCES usuarios(id) ON DELETE CASCADE,
    clave_publica TEXT NOT NULL,
    usos          BIGINT NOT NULL DEFAULT 0,
    creada        TIMESTAMPTZ NOT NULL
);
ALTER TABLE huellas ALTER COLUMN usuario_id DROP NOT NULL;  -- v3.48: sin usuario, es del administrador
-- v3.27: lo que cuenta el paciente después de cada cita (encuesta), su historial
CREATE TABLE IF NOT EXISTS seguimientos (
    id          SERIAL PRIMARY KEY,
    empresa_id  INT NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
    paciente_id INT NOT NULL REFERENCES pacientes(id) ON DELETE CASCADE,
    cita_id     INT NOT NULL UNIQUE REFERENCES citas(id) ON DELETE CASCADE,
    paso        TEXT NOT NULL,
    asistio     BOOLEAN,
    nota        SMALLINT CHECK (nota BETWEEN 1 AND 5),
    comentario  TEXT NOT NULL DEFAULT '',
    motivo      TEXT NOT NULL DEFAULT '',
    alerta      BOOLEAN NOT NULL DEFAULT FALSE,
    creada      TIMESTAMPTZ NOT NULL,
    actualizada TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS seguimientos_por_paciente ON seguimientos (empresa_id, paciente_id);
-- v3.29: lo que contó la doctora de esa cita (sesiones que faltan, cada cuánto, lo que quedó debiendo)
ALTER TABLE seguimientos ADD COLUMN IF NOT EXISTS faltan SMALLINT;
ALTER TABLE seguimientos ADD COLUMN IF NOT EXISTS cada_dias SMALLINT;
ALTER TABLE seguimientos ADD COLUMN IF NOT EXISTS saldo NUMERIC(10, 2);
ALTER TABLE seguimientos ADD COLUMN IF NOT EXISTS indicacion TEXT NOT NULL DEFAULT '';
ALTER TABLE seguimientos ADD COLUMN IF NOT EXISTS preguntado TIMESTAMPTZ;
ALTER TABLE seguimientos ADD COLUMN IF NOT EXISTS avisado TIMESTAMPTZ;
"""

CAMPOS_USUARIO = ("id", "empresa_id", "usuario", "nombre", "rol", "clave_hash", "debe_cambiar", "activo",
                  "creado", "ultimo_ingreso")
CAMPOS_PACIENTE = ("id", "empresa_id", "nombre", "telefono", "creado", "sin_recordatorios")
CAMPOS_CITA = ("id", "empresa_id", "paciente_id", "inicio", "fin", "sede", "servicio", "estado", "adelanto",
               "cobrado", "metodo_pago", "origen", "creada", "actualizada",
               "adelanto_pedido", "reserva_vence", "comprobante_id", "avisos")
CAMPOS_HUELLA = ("credencial", "usuario_id", "clave_publica", "usos", "creada")
EDITABLES_USUARIO = ("nombre", "rol", "clave_hash", "debe_cambiar", "activo", "ultimo_ingreso")
EDITABLES_PACIENTE = ("nombre", "telefono", "sin_recordatorios")
CAMPOS_CONTACTO = ("id", "empresa_id", "numero", "nombre", "nombre_agenda", "nombre_perfil", "en_agenda", "etapa",
                   "etapa_manual", "interes", "notas", "resumen", "sugerencia", "extracto", "primer_contacto",
                   "ultimo_contacto", "ultimo_de", "mensajes", "por_clasificar", "clasificado", "creado",
                   "pedido", "pedido_fecha", "cerrado", "llamar", "llamar_por", "escribio", "hablado")
EDITABLES_CONTACTO = ("nombre", "etapa", "etapa_manual", "interes", "notas", "resumen", "sugerencia", "extracto",
                      "por_clasificar", "clasificado", "pedido", "pedido_fecha", "cerrado", "llamar", "llamar_por", "hablado")
CAMPOS_SOLICITUD = ("id", "empresa_id", "autor", "texto", "urgente", "origen", "estado", "respuesta", "creada", "actualizada")
CAMPOS_SUSCRIPCION = ("id", "empresa_id", "usuario_id", "endpoint", "datos", "creada")
CAMPOS_SEGUIMIENTO = ("id", "empresa_id", "paciente_id", "cita_id", "paso", "asistio", "nota", "comentario", "motivo", "alerta",
                      "creada", "actualizada", "faltan", "cada_dias", "saldo", "indicacion", "preguntado", "avisado")
EDITABLES_SEGUIMIENTO = ("paso", "asistio", "nota", "comentario", "motivo", "alerta", "faltan", "cada_dias", "saldo", "indicacion", "preguntado",
                         "avisado")
LINEAS_EXTRACTO = 12
ESTADOS_PROXIMOS = ("pendiente_pago", "por_revisar", "confirmada")
EDITABLES_CITA = ("paciente_id", "inicio", "fin", "sede", "servicio", "estado", "adelanto", "cobrado", "metodo_pago",
                  "adelanto_pedido", "reserva_vence", "comprobante_id", "avisos")



class BaseDeDatosNoDisponible(Exception):
    """La base no respondió (por ejemplo, Neon caído o sin red)."""


# Opciones de cada conexión (D-22):
# - connect_timeout: un intento nunca espera más de 15 s (Neon dormido despierta en pocos segundos).
# - keepalives: detectan rápido una conexión que Neon cortó.
OPCIONES_CONEXION = {
    "autocommit": True,
    "prepare_threshold": None,  # compatible con el pooler de Neon
    "connect_timeout": 15,
    "keepalives": 1,
    "keepalives_idle": 30,
    "keepalives_interval": 10,
    "keepalives_count": 3,
}


class PoolSimple:
    """Guarda unas pocas conexiones libres para reutilizarlas.

    Reemplaza al pool de la libreria psycopg-pool (v2.3, D-22): aquel abria las
    conexiones en hilos de fondo y, cuando Neon dormia la base, se quedaba sin
    reintentar y la base nunca despertaba. Aqui, si no hay una conexion libre y sana,
    se abre una en el momento, en el mismo pedido: ese intento llega a Neon y lo despierta.
    """

    def __init__(self, url: str, opciones: dict | None = None, max_libres: int = 4,
                 vida_libre: float = 240.0, conectar=None, reloj=None):
        import time

        import psycopg

        self._url = url
        self._opciones = dict(OPCIONES_CONEXION if opciones is None else opciones)
        self._max_libres = max_libres
        # Neon duerme la base a los 5 min sin consultas y corta las conexiones:
        # una conexion que estuvo libre mas de 4 min ya no se reutiliza.
        self._vida_libre = vida_libre
        self._conectar = conectar or psycopg.connect
        self._reloj = reloj or time.monotonic
        self._libres: list[tuple] = []
        self._lock = threading.Lock()

    def _tomar(self):
        ahora = self._reloj()
        while True:
            with self._lock:
                if not self._libres:
                    break
                con, desde = self._libres.pop()
            if ahora - desde < self._vida_libre and not con.closed:
                return con
            self._cerrar(con)
        return self._conectar(self._url, **self._opciones)

    def _devolver(self, con) -> None:
        if con.closed or getattr(con, "broken", False):
            return
        with self._lock:
            if len(self._libres) < self._max_libres:
                self._libres.append((con, self._reloj()))
                return
        self._cerrar(con)

    @staticmethod
    def _cerrar(con) -> None:
        try:
            con.close()
        except Exception:
            pass

    def connection(self):
        from contextlib import contextmanager

        @contextmanager
        def usar():
            con = self._tomar()
            try:
                yield con
            except BaseException:
                self._cerrar(con)  # estado desconocido: no se reutiliza
                raise
            self._devolver(con)

        return usar()

    def close(self) -> None:
        with self._lock:
            libres, self._libres = self._libres, []
        for con, _ in libres:
            self._cerrar(con)


def _empresa_de_fila(fila) -> dict:
    id_, slug, nombre, estado, creada, actualizada, datos = fila
    empresa = dict(datos or {})
    empresa.update(id=id_, slug=slug, nombre=nombre, estado=estado, creada=creada, actualizada=actualizada)
    return empresa


class AlmacenMemoria:
    def __init__(self, max_leidos: int = 100):
        self._lock = threading.RLock()
        self._max = max_leidos
        self._empresas: dict[int, dict] = {}
        self._invitaciones: dict[str, dict] = {}
        self._mensajes: dict[tuple, list[dict]] = {}
        self._pausas: dict[tuple, datetime] = {}
        self._atendidos: dict[tuple, datetime] = {}
        self._uso: dict[tuple, dict] = {}
        self._actividad: dict[tuple, datetime] = {}
        self._eventos: list[dict] = []
        self._usuarios: dict[int, dict] = {}
        self._pacientes: dict[int, dict] = {}
        self._citas: dict[int, dict] = {}
        self._bloqueos: dict[int, dict] = {}
        self._contactos: dict[int, dict] = {}
        self._solicitudes: dict[int, dict] = {}
        self._suscripciones: dict[str, dict] = {}
        self._huellas: dict[str, dict] = {}
        self._seguimientos: dict[int, dict] = {}

    # ------------------------------------------------ empresas
    def crear_empresa(self, nombre: str, slug: str, ahora: datetime, datos: dict | None = None) -> dict:
        with self._lock:
            if any(e["slug"] == slug for e in self._empresas.values()):
                raise ValueError(f"Ya existe una empresa con el slug {slug}")
            id_ = max(self._empresas, default=0) + 1
            self._empresas[id_] = {**(datos or {}), "id": id_, "slug": slug, "nombre": nombre,
                                   "estado": "borrador", "creada": ahora, "actualizada": ahora}
            return copy.deepcopy(self._empresas[id_])

    def empresa(self, empresa_id: int) -> dict | None:
        with self._lock:
            e = self._empresas.get(empresa_id)
            return copy.deepcopy(e) if e else None

    def empresa_por_slug(self, slug: str) -> dict | None:
        with self._lock:
            for e in self._empresas.values():
                if e["slug"] == slug:
                    return copy.deepcopy(e)
            return None

    def empresas(self) -> list[dict]:
        with self._lock:
            return [copy.deepcopy(e) for _, e in sorted(self._empresas.items())]

    def actualizar_empresa(self, empresa_id: int, cambios: dict, ahora: datetime) -> dict:
        with self._lock:
            e = self._empresas[empresa_id]
            e.update(copy.deepcopy(cambios))
            e["actualizada"] = ahora
            return copy.deepcopy(e)

    # ------------------------------------------------ enlaces de alta
    def crear_invitacion(self, token_hash: str, empresa_id: int, vence: datetime, ahora: datetime) -> None:
        with self._lock:
            self._invitaciones[token_hash] = {"token_hash": token_hash, "empresa_id": empresa_id,
                                              "creada": ahora, "vence": vence, "usada": None}

    def invitacion(self, token_hash: str) -> dict | None:
        with self._lock:
            i = self._invitaciones.get(token_hash)
            return dict(i) if i else None

    def usar_invitacion(self, token_hash: str, ahora: datetime) -> None:
        with self._lock:
            self._invitaciones[token_hash]["usada"] = ahora

    # ------------------------------------------------ conversacion
    def ping(self) -> bool:
        return True

    def borrar_cliente(self, empresa_id: int, numero: str) -> int:
        """Borra la conversación y la pausa de un cliente. Devuelve cuántos mensajes borró."""
        with self._lock:
            borrados = len(self._mensajes.pop((empresa_id, numero), []))
            self._pausas.pop((empresa_id, numero), None)
            return borrados

    def es_nuevo(self, empresa_id: int, mensaje_id: str, ahora: datetime) -> bool:
        """True la primera vez que se ve un mensaje; False si Meta lo reenvia."""
        with self._lock:
            clave = (empresa_id, mensaje_id)
            if clave in self._atendidos:
                return False
            self._atendidos[clave] = ahora
            return True

    def historial(self, empresa_id: int, numero: str) -> list[dict]:
        with self._lock:
            return [dict(m) for m in self._mensajes.get((empresa_id, numero), [])[-self._max:]]

    def fechas_del_chat(self, empresa_id: int, numero: str) -> list[tuple[str, str, datetime]]:
        """v3.36.2: lo mismo que `historial`, con la fecha de cada mensaje: (rol, texto, fecha)."""
        with self._lock:
            fechas = self.__dict__.get("_fechas", {}).get((empresa_id, numero), [])
            return [(m["role"], m["content"], f) for m, f in zip(self._mensajes.get((empresa_id, numero), []), fechas)][-self._max:]

    def agregar(self, empresa_id: int, numero: str, rol: str, texto: str, ahora: datetime) -> None:
        with self._lock:
            self._mensajes.setdefault((empresa_id, numero), []).append({"role": rol, "content": texto})
            self.__dict__.setdefault("_fechas", {}).setdefault((empresa_id, numero), []).append(ahora)
            if rol == "user":
                self.__dict__.setdefault("_ultimo_cliente", {})[(empresa_id, numero)] = ahora

    def ultimo_del_cliente(self, empresa_id: int, numero: str) -> datetime | None:
        """v3.16: cuándo escribió el cliente por última vez (la ventana de 24 horas de Meta)."""
        with self._lock:
            return self.__dict__.get("_ultimo_cliente", {}).get((empresa_id, numero))

    def pausado_hasta(self, empresa_id: int, numero: str) -> datetime | None:
        with self._lock:
            return self._pausas.get((empresa_id, numero))

    def pausas_activas(self, empresa_id: int, ahora: datetime) -> dict:
        """{número: hasta} de los chats donde el bot está callado ahora (v3.6)."""
        with self._lock:
            return {n: h for (e, n), h in self._pausas.items() if e == empresa_id and h > ahora}

    def pausar(self, empresa_id: int, numero: str, hasta: datetime) -> None:
        with self._lock:
            self._pausas[(empresa_id, numero)] = hasta

    # ------------------------------------------------ uso, actividad y eventos
    def sumar_uso(self, empresa_id: int, dia: date, entrada: int, salida: int, costo: float | None = None) -> None:
        with self._lock:
            u = self._uso.setdefault((empresa_id, dia), {"dia": dia, "llamadas": 0, "entrada": 0, "salida": 0, "costo": 0.0})
            u["llamadas"] += 1
            u["entrada"] += entrada
            u["salida"] += salida
            u["costo"] += float(costo or 0)

    def uso(self, empresa_id: int, desde: date) -> list[dict]:
        with self._lock:
            return [dict(u) for (e, d), u in sorted(self._uso.items(), key=lambda x: x[0][1])
                    if e == empresa_id and d >= desde]

    def marcar_actividad(self, empresa_id: int, tipo: str, ahora: datetime) -> None:
        with self._lock:
            self._actividad[(empresa_id, tipo)] = ahora

    def actividad(self, empresa_id: int) -> dict[str, datetime]:
        with self._lock:
            return {t: f for (e, t), f in self._actividad.items() if e == empresa_id}

    def registrar_evento(self, empresa_id: int, tipo: str, detalle: str, ahora: datetime) -> None:
        with self._lock:
            self._eventos.append({"id": len(self._eventos) + 1, "empresa_id": empresa_id,
                                  "tipo": tipo, "detalle": detalle, "fecha": ahora})

    def chats_con_respuestas_a_mano(self, empresa_id: int) -> tuple[list[tuple], dict]:
        """v3.20: ([(fecha, últimos 4 dígitos)] de los eventos «manual», {número: [mensajes con fecha]} de esos chats)."""
        with self._lock:
            eventos = [(e["fecha"], m.group(1)) for e in self._eventos
                       if e["empresa_id"] == empresa_id and e["tipo"] == "manual" and (m := re.search(r"\.\.\.(\d{4})", e["detalle"]))]
            finales = {u for _, u in eventos}
            chats = {}
            for (eid, numero), mensajes in self._mensajes.items():
                if eid == empresa_id and numero[-4:] in finales:
                    fechas = self.__dict__.get("_fechas", {}).get((eid, numero), [])
                    chats[numero] = [{"rol": m["role"], "texto": m["content"], "fecha": f} for m, f in zip(mensajes, fechas)]
            return eventos, chats

    def eventos(self, empresa_id: int, limite: int = 20) -> list[dict]:
        with self._lock:
            propios = [dict(e) for e in self._eventos if e["empresa_id"] == empresa_id]
            return list(reversed(propios))[:limite]

    def contar_eventos(self, empresa_id: int, tipo: str, desde: datetime) -> int:
        with self._lock:
            return sum(1 for e in self._eventos
                       if e["empresa_id"] == empresa_id and e["tipo"] == tipo and e["fecha"] >= desde)

    # ------------------------------------------------ agenda: usuarios del negocio
    def crear_usuario(self, empresa_id: int, usuario: str, nombre: str, rol: str, clave_hash: str, ahora: datetime) -> dict:
        with self._lock:
            if any(u["usuario"] == usuario for u in self._usuarios.values()):
                raise ValueError(f"Ya existe el usuario {usuario}")
            id_ = max(self._usuarios, default=0) + 1
            self._usuarios[id_] = {"id": id_, "empresa_id": empresa_id, "usuario": usuario, "nombre": nombre,
                                   "rol": rol, "clave_hash": clave_hash, "debe_cambiar": True, "activo": True,
                                   "creado": ahora, "ultimo_ingreso": None}
            return dict(self._usuarios[id_])

    def usuario(self, usuario_id: int) -> dict | None:
        with self._lock:
            u = self._usuarios.get(usuario_id)
            return dict(u) if u else None

    def usuario_por_login(self, usuario: str) -> dict | None:
        with self._lock:
            return next((dict(u) for u in self._usuarios.values() if u["usuario"] == usuario), None)

    def usuarios_de(self, empresa_id: int) -> list[dict]:
        with self._lock:
            return [dict(u) for _, u in sorted(self._usuarios.items()) if u["empresa_id"] == empresa_id]

    def actualizar_usuario(self, usuario_id: int, cambios: dict) -> dict:
        with self._lock:
            u = self._usuarios[usuario_id]
            u.update({k: v for k, v in cambios.items() if k in EDITABLES_USUARIO})
            return dict(u)

    # ------------------------------------------------ agenda: pacientes
    def crear_paciente(self, empresa_id: int, nombre: str, telefono: str, ahora: datetime) -> dict:
        with self._lock:
            id_ = max(self._pacientes, default=0) + 1
            self._pacientes[id_] = {"id": id_, "empresa_id": empresa_id, "nombre": nombre, "telefono": telefono, "creado": ahora,
                                    "sin_recordatorios": False}
            return dict(self._pacientes[id_])

    def paciente(self, empresa_id: int, paciente_id: int) -> dict | None:
        with self._lock:
            p = self._pacientes.get(paciente_id)
            return dict(p) if p and p["empresa_id"] == empresa_id else None

    def paciente_por_telefono(self, empresa_id: int, telefono: str) -> dict | None:
        with self._lock:
            return next((dict(p) for _, p in sorted(self._pacientes.items())
                         if p["empresa_id"] == empresa_id and telefono and p["telefono"] == telefono), None)

    def pacientes(self, empresa_id: int, buscar: str = "", limite: int = 200) -> list[dict]:
        with self._lock:
            texto = (buscar or "").strip().casefold()
            propios = [dict(p) for p in self._pacientes.values() if p["empresa_id"] == empresa_id
                       and (not texto or texto in p["nombre"].casefold() or texto in p["telefono"])]
            return sorted(propios, key=lambda p: (p["nombre"].casefold(), p["id"]))[:limite]

    def actualizar_paciente(self, empresa_id: int, paciente_id: int, cambios: dict) -> dict | None:
        with self._lock:
            p = self._pacientes.get(paciente_id)
            if not p or p["empresa_id"] != empresa_id:
                return None
            p.update({k: v for k, v in cambios.items() if k in EDITABLES_PACIENTE})
            return dict(p)

    def borrar_paciente(self, empresa_id: int, paciente_id: int) -> bool:
        with self._lock:
            p = self._pacientes.get(paciente_id)
            if not p or p["empresa_id"] != empresa_id:
                return False
            del self._pacientes[paciente_id]
            for cid in [cid for cid, c in self._citas.items() if c["paciente_id"] == paciente_id]:
                del self._citas[cid]
            self._seguimientos = {i: s for i, s in self._seguimientos.items() if s["paciente_id"] != paciente_id}
            return True

    # ------------------------------------------------ agenda: citas
    def _con_paciente(self, c: dict) -> dict:
        p = self._pacientes.get(c["paciente_id"], {})
        return {**copy.deepcopy(c), "paciente_nombre": p.get("nombre", ""), "paciente_telefono": p.get("telefono", "")}

    def crear_cita(self, empresa_id: int, datos: dict, ahora: datetime) -> dict:
        with self._lock:
            id_ = max(self._citas, default=0) + 1
            cita = {"sede": "", "servicio": "", "adelanto": 0.0, "cobrado": None, "metodo_pago": "", "origen": "panel",
                    "adelanto_pedido": 0.0, "reserva_vence": None, "comprobante_id": None, "avisos": {}}
            cita.update({k: copy.deepcopy(v) for k, v in datos.items() if k in CAMPOS_CITA})
            cita.update(id=id_, empresa_id=empresa_id, creada=ahora, actualizada=ahora)
            cita["adelanto"] = float(cita["adelanto"] or 0)
            cita["adelanto_pedido"] = float(cita["adelanto_pedido"] or 0)
            self._citas[id_] = cita
            return self._con_paciente(cita)

    def cita(self, empresa_id: int, cita_id: int) -> dict | None:
        with self._lock:
            c = self._citas.get(cita_id)
            return self._con_paciente(c) if c and c["empresa_id"] == empresa_id else None

    def citas(self, empresa_id: int, desde: datetime, hasta: datetime) -> list[dict]:
        with self._lock:
            propias = [self._con_paciente(c) for c in self._citas.values()
                       if c["empresa_id"] == empresa_id and c["inicio"] < hasta and c["fin"] > desde]
            return sorted(propias, key=lambda c: (c["inicio"], c["id"]))

    def citas_de_paciente(self, empresa_id: int, paciente_id: int) -> list[dict]:
        with self._lock:
            propias = [self._con_paciente(c) for c in self._citas.values()
                       if c["empresa_id"] == empresa_id and c["paciente_id"] == paciente_id]
            return sorted(propias, key=lambda c: (c["inicio"], c["id"]), reverse=True)

    def actualizar_cita(self, empresa_id: int, cita_id: int, cambios: dict, ahora: datetime) -> dict | None:
        with self._lock:
            c = self._citas.get(cita_id)
            if not c or c["empresa_id"] != empresa_id:
                return None
            c.update({k: copy.deepcopy(v) for k, v in cambios.items() if k in EDITABLES_CITA})
            for campo in ("adelanto", "cobrado", "adelanto_pedido"):
                if c.get(campo) is not None:
                    c[campo] = float(c[campo])
            c["actualizada"] = ahora
            return self._con_paciente(c)

    # ------------------------------------------------ archivos (comprobantes, QR de cobro)
    def guardar_archivo(self, empresa_id: int, tipo: str, mime: str, datos: bytes, ahora: datetime) -> int:
        with self._lock:
            self._archivos = getattr(self, "_archivos", {})
            id_ = max(self._archivos, default=0) + 1
            self._archivos[id_] = {"id": id_, "empresa_id": empresa_id, "tipo": tipo, "mime": mime, "datos": bytes(datos), "creado": ahora}
            return id_

    def archivo(self, empresa_id: int, archivo_id: int) -> dict | None:
        with self._lock:
            a = getattr(self, "_archivos", {}).get(archivo_id)
            return dict(a) if a and a["empresa_id"] == empresa_id else None

    # ------------------------------------------------ agenda: días bloqueados
    def crear_bloqueo(self, empresa_id: int, desde: date, hasta: date, motivo: str) -> dict:
        with self._lock:
            id_ = max(self._bloqueos, default=0) + 1
            self._bloqueos[id_] = {"id": id_, "empresa_id": empresa_id, "desde": desde, "hasta": hasta, "motivo": motivo}
            return dict(self._bloqueos[id_])

    def bloqueos(self, empresa_id: int, desde: date, hasta: date) -> list[dict]:
        with self._lock:
            return sorted((dict(b) for b in self._bloqueos.values() if b["empresa_id"] == empresa_id
                           and b["desde"] <= hasta and b["hasta"] >= desde), key=lambda b: (b["desde"], b["id"]))

    def borrar_bloqueo(self, empresa_id: int, bloqueo_id: int) -> bool:
        with self._lock:
            b = self._bloqueos.get(bloqueo_id)
            if not b or b["empresa_id"] != empresa_id:
                return False
            del self._bloqueos[bloqueo_id]
            return True

    # ------------------------------------------------ tarjetas de clientes (v3.5)
    def _contacto_mem(self, empresa_id: int, numero: str, ahora: datetime) -> dict:
        c = next((c for c in self._contactos.values() if c["empresa_id"] == empresa_id and c["numero"] == numero), None)
        if c is None:
            id_ = max(self._contactos, default=0) + 1
            c = {k: None for k in CAMPOS_CONTACTO}
            c.update(id=id_, empresa_id=empresa_id, numero=numero, nombre="", nombre_agenda="", nombre_perfil="",
                     en_agenda=False, etapa="potencial", etapa_manual=False, interes="", notas="", resumen="",
                     sugerencia="", extracto=[], ultimo_de="", mensajes=0, por_clasificar=False, creado=ahora,
                     pedido="", pedido_fecha=None, llamar_por="")
            self._contactos[id_] = c
        return c

    def anotar_contacto(self, empresa_id: int, numero: str, ahora: datetime, *, fecha: datetime | None = None, de: str = "",
                        nombre_perfil: str = "", sumar: int = 0, lineas_antes=None, lineas_despues=None,
                        por_clasificar: bool = False) -> dict:
        """Crea o pone al día la tarjeta de una persona. Las fechas solo se estiran (nunca se pierde la más vieja)."""
        with self._lock:
            c = self._contacto_mem(empresa_id, numero, ahora)
            if nombre_perfil:
                c["nombre_perfil"] = nombre_perfil
            if fecha:
                c["primer_contacto"] = min(filter(None, (c["primer_contacto"], fecha)))
                if not c["ultimo_contacto"] or fecha >= c["ultimo_contacto"]:
                    c["ultimo_contacto"], c["ultimo_de"] = fecha, de or c["ultimo_de"]
                if de == "cliente":
                    c["escribio"] = max(filter(None, (c["escribio"], fecha)))
            c["mensajes"] += int(sumar or 0)
            if lineas_antes or lineas_despues:
                c["extracto"] = ([list(x) for x in lineas_antes or []] + c["extracto"]
                                 + [list(x) for x in lineas_despues or []])[-LINEAS_EXTRACTO:]
            if por_clasificar:
                c["por_clasificar"] = True
            return copy.deepcopy(c)

    def agenda_contacto(self, empresa_id: int, numero: str, nombre: str, en_agenda: bool, ahora: datetime) -> dict:
        with self._lock:
            c = self._contacto_mem(empresa_id, numero, ahora)
            c["nombre_agenda"], c["en_agenda"] = (nombre if en_agenda else ""), bool(en_agenda)
            return copy.deepcopy(c)

    def contacto(self, empresa_id: int, contacto_id: int) -> dict | None:
        with self._lock:
            c = self._contactos.get(contacto_id)
            return copy.deepcopy(c) if c and c["empresa_id"] == empresa_id else None

    def contacto_por_numero(self, empresa_id: int, numero: str) -> dict | None:
        with self._lock:
            return next((copy.deepcopy(c) for c in self._contactos.values()
                         if c["empresa_id"] == empresa_id and c["numero"] == numero), None)

    def contactos(self, empresa_id: int, etapa: str = "", buscar: str = "", con_chat: bool = True, limite: int = 300) -> list[dict]:
        with self._lock:
            texto = (buscar or "").strip().casefold()
            propios = [copy.deepcopy(c) for c in self._contactos.values() if c["empresa_id"] == empresa_id
                       and (not etapa or c["etapa"] == etapa) and (not con_chat or c["ultimo_contacto"])
                       and (not texto or texto in c["numero"] or any(texto in (c[k] or "").casefold()
                                                                    for k in ("nombre", "nombre_agenda", "nombre_perfil", "interes", "notas")))]
            propios.sort(key=lambda c: (c["ultimo_contacto"] is not None, c["ultimo_contacto"] or c["creado"], c["id"]), reverse=True)
            return propios[:limite]

    def contar_contactos(self, empresa_id: int) -> dict:
        with self._lock:
            cuenta: dict = {}
            for c in self._contactos.values():
                if c["empresa_id"] == empresa_id and c["ultimo_contacto"]:
                    cuenta[c["etapa"]] = cuenta.get(c["etapa"], 0) + 1
            return cuenta

    def actualizar_contacto(self, empresa_id: int, contacto_id: int, cambios: dict) -> dict | None:
        with self._lock:
            c = self._contactos.get(contacto_id)
            if not c or c["empresa_id"] != empresa_id:
                return None
            c.update({k: copy.deepcopy(v) for k, v in cambios.items() if k in EDITABLES_CONTACTO})
            return copy.deepcopy(c)

    def contactos_por_clasificar(self, empresa_id: int, limite: int = 10) -> list[dict]:
        with self._lock:
            propios = [copy.deepcopy(c) for c in self._contactos.values()
                       if c["empresa_id"] == empresa_id and c["por_clasificar"] and c["extracto"]]
            propios.sort(key=lambda c: (c["ultimo_contacto"] or c["creado"]), reverse=True)
            return propios[:limite]

    def borrar_contacto(self, empresa_id: int, contacto_id: int) -> bool:
        with self._lock:
            c = self._contactos.get(contacto_id)
            if not c or c["empresa_id"] != empresa_id:
                return False
            del self._contactos[contacto_id]
            return True

    def citas_por_telefono(self, empresa_id: int, ahora: datetime) -> dict:
        """{teléfono: {"atendidas": n, "proximas": n}} para saber quién ya es cliente."""
        with self._lock:
            cuenta: dict = {}
            for cita in self._citas.values():
                p = self._pacientes.get(cita["paciente_id"]) or {}
                if cita["empresa_id"] != empresa_id or not p.get("telefono"):
                    continue
                fila = cuenta.setdefault(p["telefono"], {"atendidas": 0, "proximas": 0})
                if cita["estado"] == "atendida":
                    fila["atendidas"] += 1
                elif cita["estado"] in ESTADOS_PROXIMOS and cita["inicio"] > ahora:
                    fila["proximas"] += 1
            return cuenta

    # ------------------------------------------------ solicitudes y notificaciones (v3.26)
    def crear_solicitud(self, empresa_id: int, autor: str, texto: str, urgente: bool, origen: str, ahora: datetime) -> dict:
        with self._lock:
            id_ = max(self._solicitudes, default=0) + 1
            self._solicitudes[id_] = {"id": id_, "empresa_id": empresa_id, "autor": autor, "texto": texto, "urgente": bool(urgente),
                                      "origen": origen, "estado": "nueva", "respuesta": "", "creada": ahora, "actualizada": ahora}
            return dict(self._solicitudes[id_])

    def solicitud(self, solicitud_id: int) -> dict | None:
        with self._lock:
            s = self._solicitudes.get(solicitud_id)
            return dict(s) if s else None

    def solicitudes(self, empresa_id: int | None = None, limite: int | None = 100, estados: tuple | None = None) -> list[dict]:
        """Las de un negocio, o las de todos (`None`, para el administrador), de la más nueva a la más vieja.
        Con `estados`, solo esas; con `limite=None`, sin tope."""
        with self._lock:
            propias = [dict(s) for s in self._solicitudes.values()
                       if (empresa_id is None or s["empresa_id"] == empresa_id) and (estados is None or s["estado"] in estados)]
            return sorted(propias, key=lambda s: s["id"], reverse=True)[:limite]

    def actualizar_solicitud(self, solicitud_id: int, estado: str, respuesta: str, ahora: datetime) -> dict | None:
        with self._lock:
            s = self._solicitudes.get(solicitud_id)
            if not s:
                return None
            s.update(estado=estado, respuesta=respuesta, actualizada=ahora)
            return dict(s)

    def guardar_suscripcion(self, empresa_id: int | None, usuario_id: int | None, endpoint: str, datos: dict, ahora: datetime) -> None:
        with self._lock:
            id_ = self._suscripciones.get(endpoint, {}).get("id") or max((s["id"] for s in self._suscripciones.values()), default=0) + 1
            self._suscripciones[endpoint] = {"id": id_, "empresa_id": empresa_id, "usuario_id": usuario_id, "endpoint": endpoint,
                                             "datos": copy.deepcopy(datos), "creada": ahora}

    def suscripciones(self, empresa_id: int | None) -> list[dict]:
        """Los celulares de los usuarios activos de un negocio, o los del administrador (`None`)."""
        with self._lock:
            return [copy.deepcopy(s) for s in self._suscripciones.values() if s["empresa_id"] == empresa_id
                    and (empresa_id is None or (self._usuarios.get(s["usuario_id"]) or {}).get("activo"))]

    def suscripcion(self, endpoint: str) -> dict | None:
        with self._lock:
            return copy.deepcopy(self._suscripciones.get(endpoint))

    def borrar_suscripcion(self, endpoint: str) -> None:
        with self._lock:
            self._suscripciones.pop(endpoint, None)

    # ------------------------------------------------ huellas (v3.45)
    def guardar_huella(self, usuario_id: int | None, credencial: str, clave_publica: str, usos: int, ahora: datetime) -> None:
        with self._lock:
            self._huellas[credencial] = {"credencial": credencial, "usuario_id": usuario_id, "clave_publica": clave_publica, "usos": usos, "creada": ahora}

    def huella(self, credencial: str) -> dict | None:
        with self._lock:
            return copy.deepcopy(self._huellas.get(credencial))

    def huellas_de(self, usuario_id: int | None) -> list[dict]:
        """De la más nueva a la más vieja."""
        with self._lock:
            return sorted((dict(h) for h in self._huellas.values() if h["usuario_id"] == usuario_id), key=lambda h: h["creada"], reverse=True)

    def anotar_uso_de_huella(self, credencial: str, usos: int) -> None:
        with self._lock:
            self._huellas[credencial]["usos"] = usos

    def borrar_huella(self, credencial: str) -> None:
        with self._lock:
            self._huellas.pop(credencial, None)

    # ------------------------------------------------ seguimientos: lo que cuenta el paciente después de la cita (v3.27)
    def _con_cita(self, s: dict) -> dict:
        p, c = self._pacientes.get(s["paciente_id"], {}), self._citas.get(s["cita_id"], {})
        return {**s, "paciente_nombre": p.get("nombre", ""), "inicio": c.get("inicio"), "sede": c.get("sede", ""), "servicio": c.get("servicio", "")}

    def crear_seguimiento(self, empresa_id: int, paciente_id: int, cita_id: int, paso: str, ahora: datetime) -> dict:
        """Uno por cita: si ya existe, devuelve el que hay."""
        with self._lock:
            s = next((s for s in self._seguimientos.values() if s["cita_id"] == cita_id), None)
            if s is None:
                id_ = max(self._seguimientos, default=0) + 1
                s = self._seguimientos[id_] = {"id": id_, "empresa_id": empresa_id, "paciente_id": paciente_id, "cita_id": cita_id,
                                               "paso": paso, "asistio": None, "nota": None, "comentario": "", "motivo": "",
                                               "alerta": False, "creada": ahora, "actualizada": ahora, "faltan": None, "cada_dias": None,
                                               "saldo": None, "indicacion": "", "preguntado": None, "avisado": None}
            return self._con_cita(s)

    def seguimiento_abierto(self, empresa_id: int, telefono: str, pasos: tuple, desde: datetime) -> dict | None:
        """La última encuesta sin terminar de quien tiene ese teléfono, si se movió después de `desde`."""
        with self._lock:
            suyos = [s for s in self._seguimientos.values() if s["empresa_id"] == empresa_id and s["paso"] in pasos
                     and s["actualizada"] >= desde and telefono and self._pacientes.get(s["paciente_id"], {}).get("telefono") == telefono]
            return self._con_cita(max(suyos, key=lambda s: (s["actualizada"], s["id"]))) if suyos else None

    def actualizar_seguimiento(self, empresa_id: int, seguimiento_id: int, cambios: dict, ahora: datetime) -> dict | None:
        with self._lock:
            s = self._seguimientos.get(seguimiento_id)
            if not s or s["empresa_id"] != empresa_id:
                return None
            s.update({k: v for k, v in cambios.items() if k in EDITABLES_SEGUIMIENTO}, actualizada=ahora)
            return self._con_cita(s)

    def seguimientos(self, empresa_id: int, paciente_id: int | None = None, limite: int | None = None) -> list[dict]:
        """De la cita más nueva a la más vieja, con el nombre del paciente y la fecha de la cita."""
        with self._lock:
            suyos = [self._con_cita(s) for s in self._seguimientos.values()
                     if s["empresa_id"] == empresa_id and (paciente_id is None or s["paciente_id"] == paciente_id)]
            return sorted(suyos, key=lambda s: (s["inicio"], s["id"]), reverse=True)[:limite]

    def planes(self, empresa_id: int) -> list[dict]:
        """La última visita de cada paciente, si le quedan sesiones con una frecuencia dicha y todavía no se le avisó."""
        ultimas: dict = {}
        for s in self.seguimientos(empresa_id):
            if s["asistio"]:
                ultimas.setdefault(s["paciente_id"], s)
        return [s for s in ultimas.values() if s["faltan"] and s["cada_dias"] and not s["avisado"]]


class AlmacenPostgres:
    def __init__(self, url: str, max_leidos: int = 100, pool=None):
        if pool is None:
            pool = PoolSimple(url)
        self._pool = pool
        self._max = max_leidos
        try:
            self._preparar()
        except Exception:
            self._pool.close()
            raise

    def _preparar(self) -> None:
        with self._pool.connection() as con:
            vieja = con.execute(
                "SELECT 1 FROM information_schema.tables WHERE table_name = 'mensajes' "
                "AND NOT EXISTS (SELECT 1 FROM information_schema.columns "
                "WHERE table_name = 'mensajes' AND column_name = 'empresa_id')"
            ).fetchone()
            if vieja:
                raise RuntimeError(
                    "La base tiene tablas de una version anterior (v1.x, sin empresas). "
                    "Usa una base nueva en Neon o borra esas tablas."
                )
            con.execute(ESQUEMA)
            con.execute("DELETE FROM mensajes_atendidos WHERE creado < now() - make_interval(days => %s)", (DIAS_ATENDIDOS,))
            con.execute("DELETE FROM eventos WHERE fecha < now() - make_interval(days => %s)", (DIAS_EVENTOS,))
            # v3.6: las imágenes que arma el bot ya las bajó Meta al mandarlas; no hace falta guardarlas siempre
            con.execute("DELETE FROM archivos WHERE tipo = 'imagen_bot' AND creado < now() - interval '7 days'")

    def cerrar(self) -> None:
        self._pool.close()

    def _con(self, accion):
        """Corre `accion(conexion)`. Si la conexión falla (cortada o sin poder conectar),
        reintenta una vez con una nueva; si vuelve a fallar, avisa con BaseDeDatosNoDisponible."""
        from psycopg import OperationalError

        for intento in (1, 2):
            try:
                with self._pool.connection() as con:
                    return accion(con)
            except OperationalError as e:
                if intento == 2:
                    log.error("La base no respondió dos veces seguidas: %s", str(e).strip()[:200])
                    raise BaseDeDatosNoDisponible("La base de datos no respondió.") from None
                log.warning("Falló una conexión a la base (%s); se reintenta con otra", str(e).strip()[:200])

    def ping(self) -> bool:
        """Una consulta mínima. Si Neon dormía, esto lo despierta."""
        return self._uno("SELECT 1") == (1,)

    def borrar_cliente(self, empresa_id: int, numero: str) -> int:
        """Borra la conversación y la pausa de un cliente. Devuelve cuántos mensajes borró."""
        def borrar(con):
            n = con.execute("DELETE FROM mensajes WHERE empresa_id = %s AND numero = %s", (empresa_id, numero)).rowcount
            con.execute("DELETE FROM pausas WHERE empresa_id = %s AND numero = %s", (empresa_id, numero))
            return n
        return self._con(borrar)

    def _uno(self, sql, params=()):
        return self._con(lambda con: con.execute(sql, params).fetchone())

    def _todos(self, sql, params=()):
        return self._con(lambda con: con.execute(sql, params).fetchall())

    def _ejecutar(self, sql, params=()):
        self._con(lambda con: con.execute(sql, params))

    # ------------------------------------------------ empresas
    _SELECT_EMPRESA = "SELECT id, slug, nombre, estado, creada, actualizada, datos FROM empresas"

    def crear_empresa(self, nombre: str, slug: str, ahora: datetime, datos: dict | None = None) -> dict:
        from psycopg.errors import UniqueViolation
        from psycopg.types.json import Jsonb

        try:
            fila = self._uno(
                "INSERT INTO empresas (slug, nombre, estado, creada, actualizada, datos) "
                "VALUES (%s, %s, 'borrador', %s, %s, %s) "
                "RETURNING id, slug, nombre, estado, creada, actualizada, datos",
                (slug, nombre, ahora, ahora, Jsonb(datos or {})),
            )
        except UniqueViolation:
            raise ValueError(f"Ya existe una empresa con el slug {slug}") from None
        return _empresa_de_fila(fila)

    def empresa(self, empresa_id: int) -> dict | None:
        fila = self._uno(self._SELECT_EMPRESA + " WHERE id = %s", (empresa_id,))
        return _empresa_de_fila(fila) if fila else None

    def empresa_por_slug(self, slug: str) -> dict | None:
        fila = self._uno(self._SELECT_EMPRESA + " WHERE slug = %s", (slug,))
        return _empresa_de_fila(fila) if fila else None

    def empresas(self) -> list[dict]:
        return [_empresa_de_fila(f) for f in self._todos(self._SELECT_EMPRESA + " ORDER BY id")]

    def actualizar_empresa(self, empresa_id: int, cambios: dict, ahora: datetime) -> dict:
        from psycopg.types.json import Jsonb

        columnas = {k: v for k, v in cambios.items() if k in COLUMNAS_EMPRESA}
        datos = {k: v for k, v in cambios.items() if k not in COLUMNAS_EMPRESA}
        sets = [f"{k} = %s" for k in columnas] + ["datos = datos || %s", "actualizada = %s"]
        fila = self._uno(
            f"UPDATE empresas SET {', '.join(sets)} WHERE id = %s "
            "RETURNING id, slug, nombre, estado, creada, actualizada, datos",
            (*columnas.values(), Jsonb(datos), ahora, empresa_id),
        )
        return _empresa_de_fila(fila)

    # ------------------------------------------------ enlaces de alta
    def crear_invitacion(self, token_hash: str, empresa_id: int, vence: datetime, ahora: datetime) -> None:
        self._ejecutar("INSERT INTO invitaciones (token_hash, empresa_id, creada, vence) VALUES (%s, %s, %s, %s)",
                       (token_hash, empresa_id, ahora, vence))

    def invitacion(self, token_hash: str) -> dict | None:
        fila = self._uno("SELECT token_hash, empresa_id, creada, vence, usada FROM invitaciones WHERE token_hash = %s",
                         (token_hash,))
        if not fila:
            return None
        return dict(zip(("token_hash", "empresa_id", "creada", "vence", "usada"), fila))

    def usar_invitacion(self, token_hash: str, ahora: datetime) -> None:
        self._ejecutar("UPDATE invitaciones SET usada = %s WHERE token_hash = %s", (ahora, token_hash))

    # ------------------------------------------------ conversacion
    def es_nuevo(self, empresa_id: int, mensaje_id: str, ahora: datetime) -> bool:
        fila = self._uno(
            "INSERT INTO mensajes_atendidos (empresa_id, id, creado) VALUES (%s, %s, %s) "
            "ON CONFLICT (empresa_id, id) DO NOTHING RETURNING id",
            (empresa_id, mensaje_id, ahora),
        )
        return fila is not None

    def historial(self, empresa_id: int, numero: str) -> list[dict]:
        filas = self._todos(
            "SELECT rol, texto FROM ("
            "  SELECT id, rol, texto FROM mensajes WHERE empresa_id = %s AND numero = %s ORDER BY id DESC LIMIT %s"
            ") ultimos ORDER BY id",
            (empresa_id, numero, self._max),
        )
        return [{"role": rol, "content": texto} for rol, texto in filas]

    def fechas_del_chat(self, empresa_id: int, numero: str) -> list[tuple[str, str, datetime]]:
        """v3.36.2: lo mismo que `historial`, con la fecha de cada mensaje: (rol, texto, fecha)."""
        filas = self._todos("SELECT rol, texto, fecha FROM mensajes WHERE empresa_id = %s AND numero = %s ORDER BY id DESC LIMIT %s",
                            (empresa_id, numero, self._max))
        return [tuple(f) for f in reversed(filas)]

    def agregar(self, empresa_id: int, numero: str, rol: str, texto: str, ahora: datetime) -> None:
        self._ejecutar("INSERT INTO mensajes (empresa_id, numero, rol, texto, fecha) VALUES (%s, %s, %s, %s, %s)",
                       (empresa_id, numero, rol, texto, ahora))

    def ultimo_del_cliente(self, empresa_id: int, numero: str) -> datetime | None:
        """v3.16: cuándo escribió el cliente por última vez (la ventana de 24 horas de Meta)."""
        fila = self._uno("SELECT max(fecha) FROM mensajes WHERE empresa_id = %s AND numero = %s AND rol = 'user'",
                         (empresa_id, numero))
        return fila[0] if fila else None

    def pausado_hasta(self, empresa_id: int, numero: str) -> datetime | None:
        fila = self._uno("SELECT hasta FROM pausas WHERE empresa_id = %s AND numero = %s", (empresa_id, numero))
        return fila[0] if fila else None

    def pausas_activas(self, empresa_id: int, ahora: datetime) -> dict:
        filas = self._todos("SELECT numero, hasta FROM pausas WHERE empresa_id = %s AND hasta > %s", (empresa_id, ahora))
        return {n: h for n, h in filas}

    def pausar(self, empresa_id: int, numero: str, hasta: datetime) -> None:
        self._ejecutar(
            "INSERT INTO pausas (empresa_id, numero, hasta) VALUES (%s, %s, %s) "
            "ON CONFLICT (empresa_id, numero) DO UPDATE SET hasta = EXCLUDED.hasta",
            (empresa_id, numero, hasta),
        )

    # ------------------------------------------------ uso, actividad y eventos
    def sumar_uso(self, empresa_id: int, dia: date, entrada: int, salida: int, costo: float | None = None) -> None:
        self._ejecutar(
            "INSERT INTO uso (empresa_id, dia, llamadas, entrada, salida, costo) VALUES (%s, %s, 1, %s, %s, %s) "
            "ON CONFLICT (empresa_id, dia) DO UPDATE SET llamadas = uso.llamadas + 1, "
            "entrada = uso.entrada + EXCLUDED.entrada, salida = uso.salida + EXCLUDED.salida, "
            "costo = uso.costo + EXCLUDED.costo",
            (empresa_id, dia, entrada, salida, float(costo or 0)),
        )

    def uso(self, empresa_id: int, desde: date) -> list[dict]:
        filas = self._todos(
            "SELECT dia, llamadas, entrada, salida, costo FROM uso WHERE empresa_id = %s AND dia >= %s ORDER BY dia",
            (empresa_id, desde),
        )
        return [{**dict(zip(("dia", "llamadas", "entrada", "salida"), f[:4])), "costo": float(f[4] or 0)} for f in filas]

    def marcar_actividad(self, empresa_id: int, tipo: str, ahora: datetime) -> None:
        self._ejecutar(
            "INSERT INTO actividad (empresa_id, tipo, fecha) VALUES (%s, %s, %s) "
            "ON CONFLICT (empresa_id, tipo) DO UPDATE SET fecha = EXCLUDED.fecha",
            (empresa_id, tipo, ahora),
        )

    def actividad(self, empresa_id: int) -> dict[str, datetime]:
        return dict(self._todos("SELECT tipo, fecha FROM actividad WHERE empresa_id = %s", (empresa_id,)))

    def registrar_evento(self, empresa_id: int, tipo: str, detalle: str, ahora: datetime) -> None:
        self._ejecutar("INSERT INTO eventos (empresa_id, tipo, detalle, fecha) VALUES (%s, %s, %s, %s)",
                       (empresa_id, tipo, detalle, ahora))

    def chats_con_respuestas_a_mano(self, empresa_id: int) -> tuple[list[tuple], dict]:
        """v3.20: ([(fecha, últimos 4 dígitos)] de los eventos «manual», {número: [mensajes con fecha]} de esos chats)."""
        eventos = [(f, u) for f, u in self._todos(
            "SELECT fecha, substring(detalle from '\\.\\.\\.([0-9]{4})') FROM eventos"
            " WHERE empresa_id = %s AND tipo = 'manual' ORDER BY id", (empresa_id,)) if u]
        finales = sorted({u for _, u in eventos})
        chats: dict[str, list[dict]] = {}
        if finales:
            for numero, rol, texto, fecha in self._todos(
                    "SELECT numero, rol, texto, fecha FROM mensajes WHERE empresa_id = %s AND right(numero, 4) = ANY(%s)"
                    " ORDER BY id", (empresa_id, finales)):
                chats.setdefault(numero, []).append({"rol": rol, "texto": texto, "fecha": fecha})
        return eventos, chats

    def eventos(self, empresa_id: int, limite: int = 20) -> list[dict]:
        filas = self._todos(
            "SELECT id, empresa_id, tipo, detalle, fecha FROM eventos WHERE empresa_id = %s ORDER BY id DESC LIMIT %s",
            (empresa_id, limite),
        )
        return [dict(zip(("id", "empresa_id", "tipo", "detalle", "fecha"), f)) for f in filas]

    def contar_eventos(self, empresa_id: int, tipo: str, desde: datetime) -> int:
        return self._uno("SELECT count(*) FROM eventos WHERE empresa_id = %s AND tipo = %s AND fecha >= %s",
                         (empresa_id, tipo, desde))[0]

    # ------------------------------------------------ agenda: usuarios del negocio
    _SELECT_USUARIO = "SELECT " + ", ".join(CAMPOS_USUARIO) + " FROM usuarios"

    def crear_usuario(self, empresa_id: int, usuario: str, nombre: str, rol: str, clave_hash: str, ahora: datetime) -> dict:
        from psycopg.errors import UniqueViolation
        try:
            fila = self._uno("INSERT INTO usuarios (empresa_id, usuario, nombre, rol, clave_hash, creado) "
                             "VALUES (%s, %s, %s, %s, %s, %s) RETURNING " + ", ".join(CAMPOS_USUARIO),
                             (empresa_id, usuario, nombre, rol, clave_hash, ahora))
        except UniqueViolation:
            raise ValueError(f"Ya existe el usuario {usuario}") from None
        return dict(zip(CAMPOS_USUARIO, fila))

    def usuario(self, usuario_id: int) -> dict | None:
        fila = self._uno(self._SELECT_USUARIO + " WHERE id = %s", (usuario_id,))
        return dict(zip(CAMPOS_USUARIO, fila)) if fila else None

    def usuario_por_login(self, usuario: str) -> dict | None:
        fila = self._uno(self._SELECT_USUARIO + " WHERE usuario = %s", (usuario,))
        return dict(zip(CAMPOS_USUARIO, fila)) if fila else None

    def usuarios_de(self, empresa_id: int) -> list[dict]:
        return [dict(zip(CAMPOS_USUARIO, f)) for f in self._todos(self._SELECT_USUARIO + " WHERE empresa_id = %s ORDER BY id", (empresa_id,))]

    def actualizar_usuario(self, usuario_id: int, cambios: dict) -> dict:
        cambios = {k: v for k, v in cambios.items() if k in EDITABLES_USUARIO}
        if not cambios:
            return self.usuario(usuario_id)
        fila = self._uno(f"UPDATE usuarios SET {', '.join(f'{k} = %s' for k in cambios)} WHERE id = %s RETURNING "
                         + ", ".join(CAMPOS_USUARIO), (*cambios.values(), usuario_id))
        return dict(zip(CAMPOS_USUARIO, fila))

    # ------------------------------------------------ agenda: pacientes
    _SELECT_PACIENTE = "SELECT " + ", ".join(CAMPOS_PACIENTE) + " FROM pacientes"

    def crear_paciente(self, empresa_id: int, nombre: str, telefono: str, ahora: datetime) -> dict:
        fila = self._uno("INSERT INTO pacientes (empresa_id, nombre, telefono, creado) VALUES (%s, %s, %s, %s) RETURNING "
                         + ", ".join(CAMPOS_PACIENTE), (empresa_id, nombre, telefono, ahora))
        return dict(zip(CAMPOS_PACIENTE, fila))

    def paciente(self, empresa_id: int, paciente_id: int) -> dict | None:
        fila = self._uno(self._SELECT_PACIENTE + " WHERE empresa_id = %s AND id = %s", (empresa_id, paciente_id))
        return dict(zip(CAMPOS_PACIENTE, fila)) if fila else None

    def paciente_por_telefono(self, empresa_id: int, telefono: str) -> dict | None:
        if not telefono:
            return None
        fila = self._uno(self._SELECT_PACIENTE + " WHERE empresa_id = %s AND telefono = %s ORDER BY id LIMIT 1",
                         (empresa_id, telefono))
        return dict(zip(CAMPOS_PACIENTE, fila)) if fila else None

    def pacientes(self, empresa_id: int, buscar: str = "", limite: int = 200) -> list[dict]:
        texto = (buscar or "").strip()
        if texto:
            filas = self._todos(self._SELECT_PACIENTE + " WHERE empresa_id = %s AND (nombre ILIKE %s OR telefono LIKE %s) "
                                "ORDER BY lower(nombre), id LIMIT %s", (empresa_id, f"%{texto}%", f"%{texto}%", limite))
        else:
            filas = self._todos(self._SELECT_PACIENTE + " WHERE empresa_id = %s ORDER BY lower(nombre), id LIMIT %s", (empresa_id, limite))
        return [dict(zip(CAMPOS_PACIENTE, f)) for f in filas]

    def actualizar_paciente(self, empresa_id: int, paciente_id: int, cambios: dict) -> dict | None:
        cambios = {k: v for k, v in cambios.items() if k in EDITABLES_PACIENTE}
        if not cambios:
            return self.paciente(empresa_id, paciente_id)
        fila = self._uno(f"UPDATE pacientes SET {', '.join(f'{k} = %s' for k in cambios)} WHERE empresa_id = %s AND id = %s "
                         "RETURNING " + ", ".join(CAMPOS_PACIENTE), (*cambios.values(), empresa_id, paciente_id))
        return dict(zip(CAMPOS_PACIENTE, fila)) if fila else None

    def borrar_paciente(self, empresa_id: int, paciente_id: int) -> bool:
        return self._con(lambda con: con.execute("DELETE FROM pacientes WHERE empresa_id = %s AND id = %s",
                                                 (empresa_id, paciente_id)).rowcount) > 0

    # ------------------------------------------------ agenda: citas
    _SELECT_CITA = ("SELECT " + ", ".join(f"c.{k}" for k in CAMPOS_CITA) + ", p.nombre, p.telefono "
                    "FROM citas c JOIN pacientes p ON p.id = c.paciente_id")

    @staticmethod
    def _cita_de_fila(fila) -> dict:
        cita = dict(zip(CAMPOS_CITA + ("paciente_nombre", "paciente_telefono"), fila))
        cita["adelanto"] = float(cita["adelanto"])
        cita["adelanto_pedido"] = float(cita["adelanto_pedido"] or 0)
        cita["cobrado"] = float(cita["cobrado"]) if cita["cobrado"] is not None else None
        cita["avisos"] = cita.get("avisos") or {}
        return cita

    def crear_cita(self, empresa_id: int, datos: dict, ahora: datetime) -> dict:
        from psycopg.types.json import Jsonb

        valores = {"sede": "", "servicio": "", "adelanto": 0, "cobrado": None, "metodo_pago": "", "origen": "panel",
                   "adelanto_pedido": 0, "reserva_vence": None, "comprobante_id": None, "avisos": {}}
        valores.update({k: v for k, v in datos.items() if k in CAMPOS_CITA and k not in ("id", "empresa_id", "creada", "actualizada")})
        valores["avisos"] = Jsonb(valores["avisos"] or {})
        columnas = list(valores) + ["empresa_id", "creada", "actualizada"]
        fila = self._uno(f"INSERT INTO citas ({', '.join(columnas)}) VALUES ({', '.join(['%s'] * len(columnas))}) RETURNING id",
                         (*valores.values(), empresa_id, ahora, ahora))
        return self.cita(empresa_id, fila[0])

    def cita(self, empresa_id: int, cita_id: int) -> dict | None:
        fila = self._uno(self._SELECT_CITA + " WHERE c.empresa_id = %s AND c.id = %s", (empresa_id, cita_id))
        return self._cita_de_fila(fila) if fila else None

    def citas(self, empresa_id: int, desde: datetime, hasta: datetime) -> list[dict]:
        filas = self._todos(self._SELECT_CITA + " WHERE c.empresa_id = %s AND c.inicio < %s AND c.fin > %s ORDER BY c.inicio, c.id",
                            (empresa_id, hasta, desde))
        return [self._cita_de_fila(f) for f in filas]

    def citas_de_paciente(self, empresa_id: int, paciente_id: int) -> list[dict]:
        filas = self._todos(self._SELECT_CITA + " WHERE c.empresa_id = %s AND c.paciente_id = %s ORDER BY c.inicio DESC, c.id DESC",
                            (empresa_id, paciente_id))
        return [self._cita_de_fila(f) for f in filas]

    def actualizar_cita(self, empresa_id: int, cita_id: int, cambios: dict, ahora: datetime) -> dict | None:
        from psycopg.types.json import Jsonb

        cambios = {k: (Jsonb(v) if k == "avisos" else v) for k, v in cambios.items() if k in EDITABLES_CITA}
        sets = [f"{k} = %s" for k in cambios] + ["actualizada = %s"]
        fila = self._uno(f"UPDATE citas SET {', '.join(sets)} WHERE empresa_id = %s AND id = %s RETURNING id",
                         (*cambios.values(), ahora, empresa_id, cita_id))
        return self.cita(empresa_id, cita_id) if fila else None

    # ------------------------------------------------ archivos (comprobantes, QR de cobro)
    def guardar_archivo(self, empresa_id: int, tipo: str, mime: str, datos: bytes, ahora: datetime) -> int:
        return self._uno("INSERT INTO archivos (empresa_id, tipo, mime, datos, creado) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                         (empresa_id, tipo, mime, bytes(datos), ahora))[0]

    def archivo(self, empresa_id: int, archivo_id: int) -> dict | None:
        fila = self._uno("SELECT id, empresa_id, tipo, mime, datos, creado FROM archivos WHERE empresa_id = %s AND id = %s",
                         (empresa_id, archivo_id))
        if not fila:
            return None
        a = dict(zip(("id", "empresa_id", "tipo", "mime", "datos", "creado"), fila))
        a["datos"] = bytes(a["datos"])
        return a

    # ------------------------------------------------ agenda: días bloqueados
    def crear_bloqueo(self, empresa_id: int, desde: date, hasta: date, motivo: str) -> dict:
        fila = self._uno("INSERT INTO bloqueos (empresa_id, desde, hasta, motivo) VALUES (%s, %s, %s, %s) "
                         "RETURNING id, empresa_id, desde, hasta, motivo", (empresa_id, desde, hasta, motivo))
        return dict(zip(("id", "empresa_id", "desde", "hasta", "motivo"), fila))

    def bloqueos(self, empresa_id: int, desde: date, hasta: date) -> list[dict]:
        filas = self._todos("SELECT id, empresa_id, desde, hasta, motivo FROM bloqueos "
                            "WHERE empresa_id = %s AND desde <= %s AND hasta >= %s ORDER BY desde, id", (empresa_id, hasta, desde))
        return [dict(zip(("id", "empresa_id", "desde", "hasta", "motivo"), f)) for f in filas]

    def borrar_bloqueo(self, empresa_id: int, bloqueo_id: int) -> bool:
        return self._con(lambda con: con.execute("DELETE FROM bloqueos WHERE empresa_id = %s AND id = %s",
                                                 (empresa_id, bloqueo_id)).rowcount) > 0


    # ------------------------------------------------ tarjetas de clientes (v3.5)
    _SELECT_CONTACTO = "SELECT " + ", ".join(CAMPOS_CONTACTO) + " FROM contactos"

    @staticmethod
    def _contacto_de_fila(fila) -> dict:
        c = dict(zip(CAMPOS_CONTACTO, fila))
        c["extracto"] = list(c.get("extracto") or [])
        return c

    def anotar_contacto(self, empresa_id: int, numero: str, ahora: datetime, *, fecha: datetime | None = None, de: str = "",
                        nombre_perfil: str = "", sumar: int = 0, lineas_antes=None, lineas_despues=None,
                        por_clasificar: bool = False) -> dict:
        """Crea o pone al día la tarjeta de una persona. Las fechas solo se estiran (nunca se pierde la más vieja)."""
        from psycopg.types.json import Jsonb

        antes = Jsonb([list(x) for x in lineas_antes or []])
        despues = Jsonb([list(x) for x in lineas_despues or []])
        fila = self._uno(
            "INSERT INTO contactos (empresa_id, numero, nombre_perfil, primer_contacto, ultimo_contacto, ultimo_de, mensajes, "
            "  extracto, por_clasificar, creado, escribio) "
            "VALUES (%(e)s, %(n)s, %(perfil)s, %(f)s, %(f)s, CASE WHEN %(f)s::timestamptz IS NULL THEN '' ELSE %(de)s END, %(sumar)s, "
            "  (SELECT COALESCE(jsonb_agg(x ORDER BY i), '[]'::jsonb) FROM (SELECT x, i FROM jsonb_array_elements(%(antes)s || %(despues)s) "
            "   WITH ORDINALITY AS t(x, i) ORDER BY i DESC LIMIT %(max)s) u), %(pc)s, %(ahora)s, CASE WHEN %(de)s = 'cliente' THEN %(f)s::timestamptz END) "
            "ON CONFLICT (empresa_id, numero) DO UPDATE SET "
            "  nombre_perfil = CASE WHEN %(perfil)s <> '' THEN %(perfil)s ELSE contactos.nombre_perfil END, "
            "  primer_contacto = LEAST(contactos.primer_contacto, %(f)s), "
            "  ultimo_de = CASE WHEN %(f)s::timestamptz IS NOT NULL AND (contactos.ultimo_contacto IS NULL "
            "    OR %(f)s >= contactos.ultimo_contacto) AND %(de)s <> '' THEN %(de)s ELSE contactos.ultimo_de END, "
            "  ultimo_contacto = GREATEST(contactos.ultimo_contacto, %(f)s), "
            "  escribio = GREATEST(contactos.escribio, EXCLUDED.escribio), "
            "  mensajes = contactos.mensajes + %(sumar)s, "
            "  extracto = CASE WHEN jsonb_array_length(%(antes)s || %(despues)s) = 0 THEN contactos.extracto ELSE "
            "    (SELECT COALESCE(jsonb_agg(x ORDER BY i), '[]'::jsonb) FROM (SELECT x, i FROM jsonb_array_elements("
            "      %(antes)s || contactos.extracto || %(despues)s) WITH ORDINALITY AS t(x, i) ORDER BY i DESC LIMIT %(max)s) u) END, "
            "  por_clasificar = contactos.por_clasificar OR %(pc)s "
            "RETURNING " + ", ".join(CAMPOS_CONTACTO),
            {"e": empresa_id, "n": numero, "perfil": nombre_perfil or "", "f": fecha, "de": de or "", "sumar": int(sumar or 0),
             "antes": antes, "despues": despues, "max": LINEAS_EXTRACTO, "pc": bool(por_clasificar), "ahora": ahora})
        return self._contacto_de_fila(fila)

    def agenda_contacto(self, empresa_id: int, numero: str, nombre: str, en_agenda: bool, ahora: datetime) -> dict:
        nombre = nombre if en_agenda else ""
        fila = self._uno(
            "INSERT INTO contactos (empresa_id, numero, nombre_agenda, en_agenda, creado) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (empresa_id, numero) DO UPDATE SET nombre_agenda = EXCLUDED.nombre_agenda, en_agenda = EXCLUDED.en_agenda "
            "RETURNING " + ", ".join(CAMPOS_CONTACTO), (empresa_id, numero, nombre, bool(en_agenda), ahora))
        return self._contacto_de_fila(fila)

    def contacto(self, empresa_id: int, contacto_id: int) -> dict | None:
        fila = self._uno(self._SELECT_CONTACTO + " WHERE empresa_id = %s AND id = %s", (empresa_id, contacto_id))
        return self._contacto_de_fila(fila) if fila else None

    def contacto_por_numero(self, empresa_id: int, numero: str) -> dict | None:
        fila = self._uno(self._SELECT_CONTACTO + " WHERE empresa_id = %s AND numero = %s", (empresa_id, numero))
        return self._contacto_de_fila(fila) if fila else None

    def contactos(self, empresa_id: int, etapa: str = "", buscar: str = "", con_chat: bool = True, limite: int = 300) -> list[dict]:
        filtros, params = ["empresa_id = %s"], [empresa_id]
        if etapa:
            filtros.append("etapa = %s")
            params.append(etapa)
        if con_chat:
            filtros.append("ultimo_contacto IS NOT NULL")
        texto = (buscar or "").strip()
        if texto:
            filtros.append("(numero LIKE %s OR nombre ILIKE %s OR nombre_agenda ILIKE %s OR nombre_perfil ILIKE %s "
                           "OR interes ILIKE %s OR notas ILIKE %s)")
            params += [f"%{texto}%"] * 6
        filas = self._todos(self._SELECT_CONTACTO + " WHERE " + " AND ".join(filtros)
                            + " ORDER BY ultimo_contacto DESC NULLS LAST, id DESC LIMIT %s", (*params, limite))
        return [self._contacto_de_fila(f) for f in filas]

    def contar_contactos(self, empresa_id: int) -> dict:
        filas = self._todos("SELECT etapa, count(*) FROM contactos WHERE empresa_id = %s AND ultimo_contacto IS NOT NULL "
                            "GROUP BY etapa", (empresa_id,))
        return {etapa: n for etapa, n in filas}

    def actualizar_contacto(self, empresa_id: int, contacto_id: int, cambios: dict) -> dict | None:
        from psycopg.types.json import Jsonb

        cambios = {k: (Jsonb(v) if k == "extracto" else v) for k, v in cambios.items() if k in EDITABLES_CONTACTO}
        if not cambios:
            return self.contacto(empresa_id, contacto_id)
        fila = self._uno(f"UPDATE contactos SET {', '.join(f'{k} = %s' for k in cambios)} WHERE empresa_id = %s AND id = %s "
                         "RETURNING " + ", ".join(CAMPOS_CONTACTO), (*cambios.values(), empresa_id, contacto_id))
        return self._contacto_de_fila(fila) if fila else None

    def contactos_por_clasificar(self, empresa_id: int, limite: int = 10) -> list[dict]:
        filas = self._todos(self._SELECT_CONTACTO + " WHERE empresa_id = %s AND por_clasificar AND jsonb_array_length(extracto) > 0 "
                            "ORDER BY ultimo_contacto DESC NULLS LAST, id DESC LIMIT %s", (empresa_id, limite))
        return [self._contacto_de_fila(f) for f in filas]

    def borrar_contacto(self, empresa_id: int, contacto_id: int) -> bool:
        return self._con(lambda con: con.execute("DELETE FROM contactos WHERE empresa_id = %s AND id = %s",
                                                 (empresa_id, contacto_id)).rowcount) > 0

    def citas_por_telefono(self, empresa_id: int, ahora: datetime) -> dict:
        filas = self._todos(
            "SELECT p.telefono, count(*) FILTER (WHERE c.estado = 'atendida'), "
            "count(*) FILTER (WHERE c.estado = ANY(%s) AND c.inicio > %s) "
            "FROM citas c JOIN pacientes p ON p.id = c.paciente_id WHERE c.empresa_id = %s AND p.telefono <> '' GROUP BY p.telefono",
            (list(ESTADOS_PROXIMOS), ahora, empresa_id))
        return {tel: {"atendidas": a, "proximas": pr} for tel, a, pr in filas}

    # ------------------------------------------------ solicitudes y notificaciones (v3.26)
    _SELECT_SOLICITUD = "SELECT " + ", ".join(CAMPOS_SOLICITUD) + " FROM solicitudes"

    def crear_solicitud(self, empresa_id: int, autor: str, texto: str, urgente: bool, origen: str, ahora: datetime) -> dict:
        return dict(zip(CAMPOS_SOLICITUD, self._uno(
            "INSERT INTO solicitudes (empresa_id, autor, texto, urgente, origen, creada, actualizada) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING " + ", ".join(CAMPOS_SOLICITUD),
            (empresa_id, autor, texto, bool(urgente), origen, ahora, ahora))))

    def solicitud(self, solicitud_id: int) -> dict | None:
        fila = self._uno(self._SELECT_SOLICITUD + " WHERE id = %s", (solicitud_id,))
        return dict(zip(CAMPOS_SOLICITUD, fila)) if fila else None

    def solicitudes(self, empresa_id: int | None = None, limite: int | None = 100, estados: tuple | None = None) -> list[dict]:
        filtros = [("empresa_id = %s", empresa_id)] if empresa_id is not None else []
        if estados is not None:
            filtros.append(("estado = ANY(%s)", list(estados)))
        donde = " WHERE " + " AND ".join(f for f, _ in filtros) if filtros else ""
        filas = self._todos(self._SELECT_SOLICITUD + donde + " ORDER BY id DESC LIMIT %s", (*(v for _, v in filtros), limite))
        return [dict(zip(CAMPOS_SOLICITUD, f)) for f in filas]

    def actualizar_solicitud(self, solicitud_id: int, estado: str, respuesta: str, ahora: datetime) -> dict | None:
        fila = self._uno("UPDATE solicitudes SET estado = %s, respuesta = %s, actualizada = %s WHERE id = %s RETURNING "
                         + ", ".join(CAMPOS_SOLICITUD), (estado, respuesta, ahora, solicitud_id))
        return dict(zip(CAMPOS_SOLICITUD, fila)) if fila else None

    def guardar_suscripcion(self, empresa_id: int | None, usuario_id: int | None, endpoint: str, datos: dict, ahora: datetime) -> None:
        from psycopg.types.json import Jsonb

        self._ejecutar("INSERT INTO suscripciones (empresa_id, usuario_id, endpoint, datos, creada) VALUES (%s, %s, %s, %s, %s) "
                       "ON CONFLICT (endpoint) DO UPDATE SET empresa_id = EXCLUDED.empresa_id, usuario_id = EXCLUDED.usuario_id, "
                       "datos = EXCLUDED.datos", (empresa_id, usuario_id, endpoint, Jsonb(datos), ahora))

    def suscripciones(self, empresa_id: int | None) -> list[dict]:
        columnas = ", ".join(f"s.{c}" for c in CAMPOS_SUSCRIPCION)
        if empresa_id is None:
            filas = self._todos(f"SELECT {columnas} FROM suscripciones s WHERE s.empresa_id IS NULL ORDER BY s.id")
        else:
            filas = self._todos(f"SELECT {columnas} FROM suscripciones s JOIN usuarios u ON u.id = s.usuario_id "
                                "WHERE s.empresa_id = %s AND u.activo ORDER BY s.id", (empresa_id,))
        return [dict(zip(CAMPOS_SUSCRIPCION, f)) for f in filas]

    def suscripcion(self, endpoint: str) -> dict | None:
        fila = self._uno(f"SELECT {', '.join(CAMPOS_SUSCRIPCION)} FROM suscripciones WHERE endpoint = %s", (endpoint,))
        return dict(zip(CAMPOS_SUSCRIPCION, fila)) if fila else None

    def borrar_suscripcion(self, endpoint: str) -> None:
        self._ejecutar("DELETE FROM suscripciones WHERE endpoint = %s", (endpoint,))

    # ------------------------------------------------ huellas (v3.45)
    def guardar_huella(self, usuario_id: int | None, credencial: str, clave_publica: str, usos: int, ahora: datetime) -> None:
        self._ejecutar("INSERT INTO huellas (credencial, usuario_id, clave_publica, usos, creada) VALUES (%s, %s, %s, %s, %s) "
                       "ON CONFLICT (credencial) DO UPDATE SET usuario_id = EXCLUDED.usuario_id, clave_publica = EXCLUDED.clave_publica, "
                       "usos = EXCLUDED.usos", (credencial, usuario_id, clave_publica, usos, ahora))

    def huella(self, credencial: str) -> dict | None:
        fila = self._uno(f"SELECT {', '.join(CAMPOS_HUELLA)} FROM huellas WHERE credencial = %s", (credencial,))
        return dict(zip(CAMPOS_HUELLA, fila)) if fila else None

    def huellas_de(self, usuario_id: int | None) -> list[dict]:
        """De la más nueva a la más vieja."""
        return [dict(zip(CAMPOS_HUELLA, f)) for f in
                self._todos(f"SELECT {', '.join(CAMPOS_HUELLA)} FROM huellas WHERE usuario_id IS NOT DISTINCT FROM %s ORDER BY creada DESC", (usuario_id,))]

    def anotar_uso_de_huella(self, credencial: str, usos: int) -> None:
        self._ejecutar("UPDATE huellas SET usos = %s WHERE credencial = %s", (usos, credencial))

    def borrar_huella(self, credencial: str) -> None:
        self._ejecutar("DELETE FROM huellas WHERE credencial = %s", (credencial,))

    # ------------------------------------------------ seguimientos (v3.27)
    _COLUMNAS_SEGUIMIENTO = CAMPOS_SEGUIMIENTO + ("paciente_nombre", "inicio", "sede", "servicio")
    _SELECT_SEGUIMIENTO = ("SELECT " + ", ".join(f"s.{c}" for c in CAMPOS_SEGUIMIENTO) + ", p.nombre, c.inicio, c.sede, c.servicio "
                           "FROM seguimientos s JOIN pacientes p ON p.id = s.paciente_id JOIN citas c ON c.id = s.cita_id")

    def _seguimiento(self, fila) -> dict:
        s = dict(zip(self._COLUMNAS_SEGUIMIENTO, fila))
        s["saldo"] = float(s["saldo"]) if s["saldo"] is not None else None
        return s

    def crear_seguimiento(self, empresa_id: int, paciente_id: int, cita_id: int, paso: str, ahora: datetime) -> dict:
        self._ejecutar("INSERT INTO seguimientos (empresa_id, paciente_id, cita_id, paso, creada, actualizada) "
                       "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (cita_id) DO NOTHING",
                       (empresa_id, paciente_id, cita_id, paso, ahora, ahora))
        return self._seguimiento(self._uno(self._SELECT_SEGUIMIENTO + " WHERE s.cita_id = %s", (cita_id,)))

    def seguimiento_abierto(self, empresa_id: int, telefono: str, pasos: tuple, desde: datetime) -> dict | None:
        if not telefono:
            return None
        fila = self._uno(self._SELECT_SEGUIMIENTO + " WHERE s.empresa_id = %s AND p.telefono = %s AND s.paso = ANY(%s) "
                         "AND s.actualizada >= %s ORDER BY s.actualizada DESC, s.id DESC LIMIT 1", (empresa_id, telefono, list(pasos), desde))
        return self._seguimiento(fila) if fila else None

    def actualizar_seguimiento(self, empresa_id: int, seguimiento_id: int, cambios: dict, ahora: datetime) -> dict | None:
        cambios = {k: v for k, v in cambios.items() if k in EDITABLES_SEGUIMIENTO}
        fila = self._uno(f"UPDATE seguimientos SET {', '.join([f'{k} = %s' for k in cambios] + ['actualizada = %s'])} "
                         "WHERE empresa_id = %s AND id = %s RETURNING id", (*cambios.values(), ahora, empresa_id, seguimiento_id))
        return self._seguimiento(self._uno(self._SELECT_SEGUIMIENTO + " WHERE s.id = %s", fila)) if fila else None

    def seguimientos(self, empresa_id: int, paciente_id: int | None = None, limite: int | None = None) -> list[dict]:
        donde, params = (" AND s.paciente_id = %s", (empresa_id, paciente_id)) if paciente_id is not None else ("", (empresa_id,))
        filas = self._todos(self._SELECT_SEGUIMIENTO + " WHERE s.empresa_id = %s" + donde + " ORDER BY c.inicio DESC, s.id DESC LIMIT %s",
                            (*params, limite))
        return [self._seguimiento(f) for f in filas]

    def planes(self, empresa_id: int) -> list[dict]:
        filas = self._todos(self._SELECT_SEGUIMIENTO + " WHERE s.empresa_id = %s AND s.faltan > 0 AND s.cada_dias > 0 AND s.avisado IS NULL AND s.id IN ("
                            "SELECT DISTINCT ON (u.paciente_id) u.id FROM seguimientos u JOIN citas d ON d.id = u.cita_id "
                            "WHERE u.empresa_id = %s AND u.asistio ORDER BY u.paciente_id, d.inicio DESC, u.id DESC) ORDER BY c.inicio DESC, s.id DESC",
                            (empresa_id, empresa_id))
        return [self._seguimiento(f) for f in filas]


def crear_almacen(config):
    if config.database_url:
        log.info("Almacen: PostgreSQL")
        return AlmacenPostgres(config.database_url)
    log.warning("Sin DATABASE_URL: todo vive en memoria y se pierde al reiniciar (solo para probar en tu PC).")
    return AlmacenMemoria()
