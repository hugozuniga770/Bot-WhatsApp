"""Contrato del almacen (bot/almacen.py). Requisitos BOT-RF-11 y 12.

Cada test corre dos veces: con AlmacenMemoria y con AlmacenPostgres.
El de Postgres se salta si no hay TEST_DATABASE_URL (en el CI siempre hay)."""
from datetime import date, datetime, timedelta, timezone

import pytest

from bot.almacen import AlmacenPostgres
from conftest import CLIENTE, DUENO


@pytest.fixture
def dos(almacen_contrato, ahora):
    a = almacen_contrato.crear_empresa("Tienda A", "tienda-a", ahora, {"verify_token": "va", "info": {}})
    b = almacen_contrato.crear_empresa("Tienda B", "tienda-b", ahora, {"verify_token": "vb"})
    return a, b


def test_RF12_una_empresa_se_crea_en_borrador_y_se_actualiza_por_partes(almacen_contrato, dos, ahora):
    a, _ = dos
    # Dada una empresa nueva
    assert (a["estado"], a["slug"], a["verify_token"]) == ("borrador", "tienda-a", "va")
    # Cuando se cambian su estado y algunos datos
    almacen_contrato.actualizar_empresa(a["id"], {"estado": "activa", "dueno_numero": DUENO}, ahora)
    almacen_contrato.actualizar_empresa(a["id"], {"info": {"horario": "9 a 19"}}, ahora)
    # Entonces conserva lo anterior y suma lo nuevo
    e = almacen_contrato.empresa_por_slug("tienda-a")
    assert (e["estado"], e["dueno_numero"], e["verify_token"], e["info"]) == ("activa", DUENO, "va", {"horario": "9 a 19"})
    assert [x["slug"] for x in almacen_contrato.empresas()] == ["tienda-a", "tienda-b"]


def test_RF12_no_puede_haber_dos_empresas_con_el_mismo_slug(almacen_contrato, dos, ahora):
    with pytest.raises(ValueError):
        almacen_contrato.crear_empresa("Otra A", "tienda-a", ahora)


def test_RF12_las_conversaciones_y_pausas_de_cada_empresa_estan_separadas(almacen_contrato, dos, ahora):
    a, b = dos
    # Dado el mismo cliente escribiendo a dos empresas
    almacen_contrato.agregar(a["id"], CLIENTE, "user", "para A", ahora)
    almacen_contrato.agregar(b["id"], CLIENTE, "user", "para B", ahora)
    almacen_contrato.pausar(a["id"], CLIENTE, ahora + timedelta(hours=1))
    # Entonces cada empresa ve solo lo suyo
    assert [m["content"] for m in almacen_contrato.historial(b["id"], CLIENTE)] == ["para B"]
    assert almacen_contrato.pausado_hasta(b["id"], CLIENTE) is None
    # Y el mismo id de mensaje es nuevo para cada empresa
    assert almacen_contrato.es_nuevo(a["id"], "wamid.1", ahora) and almacen_contrato.es_nuevo(b["id"], "wamid.1", ahora)
    assert almacen_contrato.es_nuevo(a["id"], "wamid.1", ahora) is False


def test_RF11_el_historial_devuelve_los_ultimos_en_orden(almacen_contrato, dos, ahora):
    a, _ = dos
    # Dado un cliente con 5 mensajes y un almacén que lee como máximo 3
    for i in range(5):
        almacen_contrato.agregar(a["id"], CLIENTE, "user" if i % 2 == 0 else "assistant", f"m{i}", ahora)
    # Entonces vienen los 3 últimos, del más viejo al más nuevo
    assert [m["content"] for m in almacen_contrato.historial(a["id"], CLIENTE)] == ["m2", "m3", "m4"]


def test_RF11_la_pausa_se_guarda_y_se_puede_extender(almacen_contrato, dos, ahora):
    a, _ = dos
    almacen_contrato.pausar(a["id"], CLIENTE, ahora + timedelta(hours=1))
    almacen_contrato.pausar(a["id"], CLIENTE, ahora + timedelta(hours=12))
    assert almacen_contrato.pausado_hasta(a["id"], CLIENTE) == ahora + timedelta(hours=12)


def test_RF15_el_enlace_de_alta_se_guarda_y_se_marca_usado(almacen_contrato, dos, ahora):
    a, _ = dos
    almacen_contrato.crear_invitacion("hash1", a["id"], ahora + timedelta(days=7), ahora)
    assert almacen_contrato.invitacion("hash1")["usada"] is None
    almacen_contrato.usar_invitacion("hash1", ahora)
    assert almacen_contrato.invitacion("hash1")["usada"] == ahora
    assert almacen_contrato.invitacion("no-existe") is None


def test_RF17_el_uso_se_suma_por_dia(almacen_contrato, dos, ahora):
    a, b = dos
    hoy = date(2026, 11, 7)
    almacen_contrato.sumar_uso(a["id"], hoy, 1000, 50)
    almacen_contrato.sumar_uso(a["id"], hoy, 500, 10)
    almacen_contrato.sumar_uso(a["id"], hoy - timedelta(days=1), 7, 3)
    almacen_contrato.sumar_uso(b["id"], hoy, 99, 9)
    assert [{k: v for k, v in u.items() if k != "costo"} for u in almacen_contrato.uso(a["id"], hoy - timedelta(days=1))] == [
        {"dia": hoy - timedelta(days=1), "llamadas": 1, "entrada": 7, "salida": 3},
        {"dia": hoy, "llamadas": 2, "entrada": 1500, "salida": 60},
    ]


def test_RF16_actividad_y_eventos_quedan_registrados(almacen_contrato, dos, ahora):
    a, _ = dos
    almacen_contrato.marcar_actividad(a["id"], "webhook", ahora - timedelta(minutes=5))
    almacen_contrato.marcar_actividad(a["id"], "webhook", ahora)
    almacen_contrato.registrar_evento(a["id"], "error", "uno", ahora - timedelta(days=2))
    almacen_contrato.registrar_evento(a["id"], "error", "dos", ahora)
    almacen_contrato.registrar_evento(a["id"], "prueba", "tres", ahora)
    assert almacen_contrato.actividad(a["id"]) == {"webhook": ahora}
    assert [e["detalle"] for e in almacen_contrato.eventos(a["id"], 2)] == ["tres", "dos"]
    assert almacen_contrato.contar_eventos(a["id"], "error", ahora - timedelta(hours=24)) == 1


def test_RF11_el_estado_sobrevive_a_un_reinicio(url_postgres, ahora):
    # Dado un almacén Postgres con una empresa, un mensaje y una pausa
    antes = AlmacenPostgres(url_postgres)
    e = antes.crear_empresa("Tienda", "tienda", ahora, {"verify_token": "v"})
    antes.agregar(e["id"], CLIENTE, "user", "Hola", ahora)
    antes.pausar(e["id"], CLIENTE, ahora + timedelta(hours=12))
    # el id se anota con la hora real: al arrancar se borran los de hace más de DIAS_ATENDIDOS (C-25)
    recien = datetime.now(timezone.utc)
    antes.es_nuevo(e["id"], "wamid.viejo", recien)
    antes.cerrar()
    # Cuando el bot "se reinicia" (un almacén nuevo sobre la misma base)
    despues = AlmacenPostgres(url_postgres)
    # Entonces encuentra todo lo de antes
    assert despues.empresa_por_slug("tienda")["verify_token"] == "v"
    assert despues.historial(e["id"], CLIENTE) == [{"role": "user", "content": "Hola"}]
    assert despues.pausado_hasta(e["id"], CLIENTE) == ahora + timedelta(hours=12)
    assert despues.es_nuevo(e["id"], "wamid.viejo", recien) is False
    despues.cerrar()


def test_RF11_si_la_base_corta_las_conexiones_el_almacen_sigue_funcionando(url_postgres, ahora):
    # Dado un almacén con conexiones abiertas
    almacen = AlmacenPostgres(url_postgres)
    almacen.crear_empresa("Tienda", "tienda", ahora)
    # Cuando la base corta todas sus conexiones (como Neon al dormirse)
    import psycopg
    with psycopg.connect(url_postgres, autocommit=True) as admin:
        admin.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                      "WHERE datname = current_database() AND pid <> pg_backend_pid()")
    # Entonces la siguiente operación funciona igual, con una conexión nueva
    assert [e["slug"] for e in almacen.empresas()] == ["tienda"]
    almacen.cerrar()


class ConexionFalsa:
    """Imita una conexión de psycopg: anota consultas y puede fallar."""

    def __init__(self, n, fallas=0):
        self.n, self.closed, self.broken, self.fallas = n, False, False, fallas

    def execute(self, sql, params=()):
        from psycopg import OperationalError
        if self.fallas:
            self.fallas -= 1
            self.closed = True
            raise OperationalError("server closed the connection unexpectedly")
        return self

    def fetchone(self):
        return (1,)

    def close(self):
        self.closed = True


def _pool_falso(fallas_por_conexion=(), conectar_falla=0):
    """PoolSimple con conexiones falsas y un reloj que maneja el test."""
    from psycopg import OperationalError

    from bot.almacen import PoolSimple

    estado = {"abiertas": [], "t": 0.0, "conectar_falla": conectar_falla}
    fallas = list(fallas_por_conexion)

    def conectar(url, **opciones):
        if estado["conectar_falla"]:
            estado["conectar_falla"] -= 1
            raise OperationalError("connection timeout expired")
        con = ConexionFalsa(len(estado["abiertas"]) + 1, fallas.pop(0) if fallas else 0)
        estado["abiertas"].append(con)
        return con

    pool = PoolSimple("postgresql://falsa", conectar=conectar, reloj=lambda: estado["t"], vida_libre=240)
    return pool, estado


def _almacen_con(pool):
    a = object.__new__(AlmacenPostgres)  # sin conectarse a nada
    a._pool, a._max = pool, 100
    return a


def test_RF11_una_conexion_libre_se_reutiliza_y_una_vieja_se_reemplaza():
    pool, estado = _pool_falso()
    almacen = _almacen_con(pool)
    # Dos consultas seguidas usan la misma conexión
    almacen.ping(); almacen.ping()
    assert len(estado["abiertas"]) == 1
    # Después de 5 minutos sin uso (Neon ya la habría cortado) se abre una nueva en el momento
    estado["t"] += 300
    almacen.ping()
    assert len(estado["abiertas"]) == 2 and estado["abiertas"][0].closed


def test_RF11_si_se_corta_una_conexion_se_reintenta_con_otra():
    # Dada una conexión que Neon cortó (falla al usarla)
    pool, estado = _pool_falso(fallas_por_conexion=[1])
    # Entonces la consulta se repite con una conexión nueva y funciona
    assert _almacen_con(pool).ping() is True
    assert len(estado["abiertas"]) == 2 and estado["abiertas"][0].closed


def test_RF11_si_la_base_no_responde_dos_veces_se_avisa_claro():
    from bot.almacen import BaseDeDatosNoDisponible

    # Dada una base que no acepta conexiones (dos intentos fallidos)
    pool, _ = _pool_falso(conectar_falla=2)
    # Entonces se avisa con un error propio, no con un error interno
    with pytest.raises(BaseDeDatosNoDisponible, match="no respondió"):
        _almacen_con(pool).ping()
    # Y si solo falla el primer intento (Neon despertando), el segundo funciona
    pool, _ = _pool_falso(conectar_falla=1)
    assert _almacen_con(pool).ping() is True


def test_RF20_borrar_un_cliente_borra_solo_su_conversacion_en_esa_empresa(almacen_contrato, dos, ahora):
    a, b = dos
    # Dado el mismo cliente en dos empresas, y otro cliente en la primera
    almacen_contrato.agregar(a["id"], CLIENTE, "user", "hola A", ahora)
    almacen_contrato.agregar(a["id"], CLIENTE, "assistant", "respuesta A", ahora)
    almacen_contrato.pausar(a["id"], CLIENTE, ahora + timedelta(hours=1))
    almacen_contrato.agregar(a["id"], DUENO, "user", "otro cliente", ahora)
    almacen_contrato.agregar(b["id"], CLIENTE, "user", "hola B", ahora)
    # Cuando se borran sus datos en la primera
    borrados = almacen_contrato.borrar_cliente(a["id"], CLIENTE)
    # Entonces se borran sus 2 mensajes y su pausa, y nada más
    assert borrados == 2
    assert almacen_contrato.historial(a["id"], CLIENTE) == [] and almacen_contrato.pausado_hasta(a["id"], CLIENTE) is None
    assert len(almacen_contrato.historial(a["id"], DUENO)) == 1 and len(almacen_contrato.historial(b["id"], CLIENTE)) == 1


# ------------------------------------------------------------------ agenda del negocio (v3.0)
def test_RF21_los_usuarios_tienen_login_unico_y_se_actualizan(almacen_contrato, dos, ahora):
    a, b = dos
    # Dado un usuario de la empresa A
    u = almacen_contrato.crear_usuario(a["id"], "giovanna", "Giovanna", "dueno", "hash1", ahora)
    assert (u["debe_cambiar"], u["activo"], u["ultimo_ingreso"]) == (True, True, None)
    # Entonces otro usuario no puede usar el mismo login, ni en otra empresa
    with pytest.raises(ValueError):
        almacen_contrato.crear_usuario(b["id"], "giovanna", "Otra", "asistente", "hash2", ahora)
    # Y sus datos se actualizan por partes
    almacen_contrato.actualizar_usuario(u["id"], {"debe_cambiar": False, "ultimo_ingreso": ahora, "empresa_id": b["id"]})
    leido = almacen_contrato.usuario_por_login("giovanna")
    assert (leido["debe_cambiar"], leido["ultimo_ingreso"], leido["empresa_id"]) == (False, ahora, a["id"])
    assert [x["usuario"] for x in almacen_contrato.usuarios_de(a["id"])] == ["giovanna"]
    assert almacen_contrato.usuarios_de(b["id"]) == []


def test_RF21_pacientes_y_citas_de_una_empresa_no_se_ven_desde_otra(almacen_contrato, dos, ahora):
    a, b = dos
    # Dado un paciente con una cita en la empresa A
    p = almacen_contrato.crear_paciente(a["id"], "Ana Pérez", "59170000001", ahora)
    c = almacen_contrato.crear_cita(a["id"], {"paciente_id": p["id"], "inicio": ahora, "fin": ahora + timedelta(minutes=30),
                                               "estado": "confirmada", "adelanto": 125}, ahora)
    # Entonces desde la empresa B no se puede leer, cambiar ni borrar nada de eso
    assert almacen_contrato.paciente(b["id"], p["id"]) is None
    assert almacen_contrato.paciente_por_telefono(b["id"], "59170000001") is None
    assert almacen_contrato.pacientes(b["id"]) == []
    assert almacen_contrato.cita(b["id"], c["id"]) is None
    assert almacen_contrato.citas(b["id"], ahora - timedelta(days=1), ahora + timedelta(days=1)) == []
    assert almacen_contrato.actualizar_cita(b["id"], c["id"], {"estado": "cancelada"}, ahora) is None
    assert almacen_contrato.actualizar_paciente(b["id"], p["id"], {"nombre": "X"}) is None
    assert almacen_contrato.borrar_paciente(b["id"], p["id"]) is False
    # Y en A todo sigue intacto
    assert almacen_contrato.cita(a["id"], c["id"])["estado"] == "confirmada"


def test_RF23_las_citas_se_leen_por_rango_con_el_paciente_y_se_actualizan(almacen_contrato, dos, ahora):
    a, _ = dos
    p = almacen_contrato.crear_paciente(a["id"], "Ana Pérez", "59170000001", ahora)
    hora = timedelta(hours=1)
    # Dadas dos citas, una hoy y otra mañana
    hoy = almacen_contrato.crear_cita(a["id"], {"paciente_id": p["id"], "inicio": ahora, "fin": ahora + hora,
                                                 "estado": "confirmada", "sede": "INCOR", "adelanto": 125}, ahora)
    almacen_contrato.crear_cita(a["id"], {"paciente_id": p["id"], "inicio": ahora + timedelta(days=1),
                                          "fin": ahora + timedelta(days=1) + hora, "estado": "confirmada"}, ahora)
    # Cuando se pide el rango de hoy
    del_dia = almacen_contrato.citas(a["id"], ahora - hora, ahora + 2 * hora)
    # Entonces sale solo la de hoy, con el nombre y el teléfono del paciente
    assert [(c["id"], c["paciente_nombre"], c["paciente_telefono"], c["sede"], c["adelanto"]) for c in del_dia] == [
        (hoy["id"], "Ana Pérez", "59170000001", "INCOR", 125.0)]
    # Y al marcarla atendida queda lo cobrado
    atendida = almacen_contrato.actualizar_cita(a["id"], hoy["id"], {"estado": "atendida", "cobrado": 125, "metodo_pago": "qr"}, ahora)
    assert (atendida["estado"], atendida["cobrado"], atendida["metodo_pago"]) == ("atendida", 125.0, "qr")
    assert [c["inicio"] for c in almacen_contrato.citas_de_paciente(a["id"], p["id"])] == [ahora + timedelta(days=1), ahora]


def test_RF24_buscar_pacientes_y_borrar_uno_con_sus_citas(almacen_contrato, dos, ahora):
    a, _ = dos
    ana = almacen_contrato.crear_paciente(a["id"], "Ana Rojas", "59170000001", ahora)
    almacen_contrato.crear_paciente(a["id"], "Beatriz Soliz", "59170000002", ahora)
    almacen_contrato.crear_cita(a["id"], {"paciente_id": ana["id"], "inicio": ahora, "fin": ahora + timedelta(minutes=30),
                                          "estado": "confirmada"}, ahora)
    # Se busca por nombre (sin importar mayúsculas) o por número
    assert [p["nombre"] for p in almacen_contrato.pacientes(a["id"], "ROJAS")] == ["Ana Rojas"]
    assert [p["nombre"] for p in almacen_contrato.pacientes(a["id"], "0002")] == ["Beatriz Soliz"]
    assert [p["nombre"] for p in almacen_contrato.pacientes(a["id"])] == ["Ana Rojas", "Beatriz Soliz"]
    # Al borrar a un paciente se borran también sus citas
    assert almacen_contrato.borrar_paciente(a["id"], ana["id"]) is True
    assert almacen_contrato.citas(a["id"], ahora - timedelta(days=1), ahora + timedelta(days=1)) == []


def test_RF25_bloqueos_por_rango_de_fechas(almacen_contrato, dos, ahora):
    a, b = dos
    hoy = date(2026, 11, 9)
    feriado = almacen_contrato.crear_bloqueo(a["id"], hoy, hoy + timedelta(days=2), "Viaje")
    # Se encuentran los bloqueos que tocan el rango pedido, solo de esa empresa
    assert [x["motivo"] for x in almacen_contrato.bloqueos(a["id"], hoy + timedelta(days=2), hoy + timedelta(days=9))] == ["Viaje"]
    assert almacen_contrato.bloqueos(a["id"], hoy + timedelta(days=3), hoy + timedelta(days=9)) == []
    assert almacen_contrato.borrar_bloqueo(b["id"], feriado["id"]) is False
    assert almacen_contrato.borrar_bloqueo(a["id"], feriado["id"]) is True


def test_RF28_archivos_y_campos_de_reserva_se_guardan(almacen_contrato, dos, ahora):
    a, b = dos
    # Un comprobante guardado solo lo ve su empresa
    aid = almacen_contrato.guardar_archivo(a["id"], "comprobante", "image/png", b"\x89PNG", ahora)
    assert almacen_contrato.archivo(a["id"], aid)["datos"] == b"\x89PNG" and almacen_contrato.archivo(b["id"], aid) is None
    # Una reserva por WhatsApp guarda el adelanto pedido, el plazo y el comprobante
    p = almacen_contrato.crear_paciente(a["id"], "Ana", CLIENTE, ahora)
    c = almacen_contrato.crear_cita(a["id"], {"paciente_id": p["id"], "inicio": ahora + timedelta(days=2), "fin": ahora + timedelta(days=2, minutes=30),
                                              "estado": "pendiente_pago", "origen": "bot", "adelanto_pedido": 125,
                                              "reserva_vence": ahora + timedelta(hours=2)}, ahora)
    assert (c["adelanto_pedido"], c["reserva_vence"], c["comprobante_id"]) == (125.0, ahora + timedelta(hours=2), None)
    c = almacen_contrato.actualizar_cita(a["id"], c["id"], {"estado": "por_revisar", "comprobante_id": aid, "reserva_vence": None}, ahora)
    assert (c["estado"], c["comprobante_id"], c["reserva_vence"]) == ("por_revisar", aid, None)


# ------------------------------------------------------------------ v3.5: tarjetas de clientes (BOT-RF-40)
def test_RF40_tarjetas_se_crean_una_vez_y_solo_estiran_sus_fechas(almacen_contrato, dos, ahora):
    a, b = dos
    viejo, nuevo = ahora - timedelta(days=30), ahora
    t = almacen_contrato.anotar_contacto(a["id"], CLIENTE, ahora, fecha=nuevo, de="cliente", nombre_perfil="Ana", sumar=1,
                                         lineas_despues=[("cliente", "Hola")], por_clasificar=True)
    assert (t["etapa"], t["mensajes"], t["extracto"], t["por_clasificar"]) == ("potencial", 1, [["cliente", "Hola"]], True)
    # El historial (más viejo) llega después: la primera fecha baja y sus textos van antes
    t = almacen_contrato.anotar_contacto(a["id"], CLIENTE, ahora, fecha=viejo, de="negocio", sumar=5,
                                         lineas_antes=[("cliente", "Hace un mes"), ("negocio", "Respuesta vieja")])
    assert (t["primer_contacto"], t["ultimo_contacto"], t["ultimo_de"], t["mensajes"]) == (viejo, nuevo, "cliente", 6)
    assert t["extracto"] == [["cliente", "Hace un mes"], ["negocio", "Respuesta vieja"], ["cliente", "Hola"]]
    assert t["nombre_perfil"] == "Ana"  # sin nombre nuevo, no se borra
    # Solo quedan los últimos 12 textos
    t = almacen_contrato.anotar_contacto(a["id"], CLIENTE, ahora, lineas_despues=[("bot", f"r{i}") for i in range(15)])
    assert len(t["extracto"]) == 12 and t["extracto"][-1] == ["bot", "r14"] and t["extracto"][0] == ["bot", "r3"]
    # La otra empresa no la ve
    assert almacen_contrato.contacto_por_numero(b["id"], CLIENTE) is None
    assert almacen_contrato.contacto(b["id"], t["id"]) is None


def test_RF40_agenda_lista_filtros_cuenta_y_borrado(almacen_contrato, dos, ahora):
    a, _ = dos
    ana = almacen_contrato.anotar_contacto(a["id"], CLIENTE, ahora, fecha=ahora, nombre_perfil="Ana",
                                           lineas_despues=[("cliente", "Precio")], por_clasificar=True)
    almacen_contrato.agenda_contacto(a["id"], "59170000088", "Tía Marta", True, ahora)
    almacen_contrato.agenda_contacto(a["id"], CLIENTE, "Ana Pérez", True, ahora)
    viejo = almacen_contrato.anotar_contacto(a["id"], "59170000099", ahora, fecha=ahora - timedelta(days=3), nombre_perfil="Juan")
    # Solo aparecen quienes conversaron, la más reciente primero
    assert [c["numero"] for c in almacen_contrato.contactos(a["id"])] == [CLIENTE, "59170000099"]
    assert len(almacen_contrato.contactos(a["id"], con_chat=False)) == 3
    assert [c["numero"] for c in almacen_contrato.contactos(a["id"], buscar="pérez")] == [CLIENTE]
    assert almacen_contrato.contacto_por_numero(a["id"], CLIENTE)["nombre_agenda"] == "Ana Pérez"
    almacen_contrato.agenda_contacto(a["id"], CLIENTE, "", False, ahora)  # la borró de su agenda
    assert not almacen_contrato.contacto_por_numero(a["id"], CLIENTE)["en_agenda"]
    # Cambios de la dueña y de la IA
    almacen_contrato.actualizar_contacto(a["id"], viejo["id"], {"etapa": "familia", "etapa_manual": True, "notas": "Primo"})
    assert almacen_contrato.contactos(a["id"], etapa="familia")[0]["notas"] == "Primo"
    assert almacen_contrato.contar_contactos(a["id"]) == {"potencial": 1, "familia": 1}
    assert [c["id"] for c in almacen_contrato.contactos_por_clasificar(a["id"])] == [ana["id"]]
    almacen_contrato.actualizar_contacto(a["id"], ana["id"], {"por_clasificar": False, "clasificado": ahora, "extracto": []})
    assert almacen_contrato.contactos_por_clasificar(a["id"]) == []
    assert almacen_contrato.contacto(a["id"], ana["id"])["extracto"] == []
    assert almacen_contrato.borrar_contacto(a["id"], viejo["id"]) and almacen_contrato.contacto(a["id"], viejo["id"]) is None


def test_RF41_citas_por_telefono_cuenta_atendidas_y_proximas(almacen_contrato, dos, ahora):
    a, _ = dos
    p = almacen_contrato.crear_paciente(a["id"], "Ana", CLIENTE, ahora)
    for dias, estado in ((-10, "atendida"), (-3, "atendida"), (2, "confirmada"), (-1, "cancelada")):
        inicio = ahora + timedelta(days=dias)
        almacen_contrato.crear_cita(a["id"], {"paciente_id": p["id"], "inicio": inicio, "fin": inicio + timedelta(minutes=30),
                                              "estado": estado}, ahora)
    assert almacen_contrato.citas_por_telefono(a["id"], ahora) == {CLIENTE: {"atendidas": 2, "proximas": 1}}


def test_RF44_pedido_de_cita_y_pausas_activas(almacen_contrato, dos, ahora):
    a, b = dos
    t = almacen_contrato.anotar_contacto(a["id"], CLIENTE, ahora, fecha=ahora)
    assert (t["pedido"], t["pedido_fecha"]) == ("", None)
    t = almacen_contrato.actualizar_contacto(a["id"], t["id"], {"pedido": "Ana: Botox · martes", "pedido_fecha": ahora})
    assert (t["pedido"], t["pedido_fecha"]) == ("Ana: Botox · martes", ahora)
    almacen_contrato.pausar(a["id"], CLIENTE, ahora + timedelta(hours=12))
    almacen_contrato.pausar(a["id"], "59170000050", ahora - timedelta(hours=1))  # ya venció
    almacen_contrato.pausar(b["id"], CLIENTE, ahora + timedelta(hours=1))
    assert almacen_contrato.pausas_activas(a["id"], ahora) == {CLIENTE: ahora + timedelta(hours=12)}


def test_RF73_avisos_de_la_cita_baja_de_recordatorios_y_ultimo_mensaje_del_cliente(almacen_contrato, dos, ahora):
    a, _ = dos
    p = almacen_contrato.crear_paciente(a["id"], "Ana", CLIENTE, ahora)
    assert p["sin_recordatorios"] is False
    assert almacen_contrato.actualizar_paciente(a["id"], p["id"], {"sin_recordatorios": True})["sin_recordatorios"] is True
    inicio = ahora + timedelta(days=1)
    c = almacen_contrato.crear_cita(a["id"], {"paciente_id": p["id"], "inicio": inicio, "fin": inicio + timedelta(minutes=30),
                                              "estado": "confirmada"}, ahora)
    assert c["avisos"] == {}
    avisos = {"para": inicio.isoformat(), "enviados": {"confirmacion": ahora.isoformat()}, "respuesta": "asistira"}
    almacen_contrato.actualizar_cita(a["id"], c["id"], {"avisos": avisos}, ahora)
    assert almacen_contrato.cita(a["id"], c["id"])["avisos"] == avisos
    assert almacen_contrato.citas(a["id"], ahora, ahora + timedelta(days=2))[0]["avisos"]["respuesta"] == "asistira"
    # La ventana de 24 h se mide con el último mensaje del cliente (no con los del bot)
    assert almacen_contrato.ultimo_del_cliente(a["id"], CLIENTE) is None
    almacen_contrato.agregar(a["id"], CLIENTE, "user", "hola", ahora - timedelta(hours=3))
    almacen_contrato.agregar(a["id"], CLIENTE, "assistant", "¡Hola!", ahora)
    assert almacen_contrato.ultimo_del_cliente(a["id"], CLIENTE) == ahora - timedelta(hours=3)
    chat = almacen_contrato.fechas_del_chat(a["id"], CLIENTE)
    assert [{"role": r, "content": t} for r, t, _ in chat] == almacen_contrato.historial(a["id"], CLIENTE)
    assert max(f for r, _, f in chat if r == "user") == ahora - timedelta(hours=3)


def test_RF82_chats_con_respuestas_a_mano(almacen_contrato, dos, ahora):
    a, b = dos
    almacen_contrato.agregar(a["id"], "59170000301", "user", "¿Atienden sábados?", ahora)
    almacen_contrato.agregar(a["id"], "59170000301", "assistant", "Sí, de 9 a 13", ahora + timedelta(minutes=1))
    almacen_contrato.registrar_evento(a["id"], "manual", "La Dra. respondió a mano a ...0301 desde el celular: el bot no le responde por 2 h.",
                                      ahora + timedelta(minutes=1))
    almacen_contrato.agregar(a["id"], "59170000999", "user", "otro chat sin respuestas a mano", ahora)
    almacen_contrato.agregar(b["id"], "59170000301", "user", "mismo número en otra empresa", ahora)
    eventos, chats = almacen_contrato.chats_con_respuestas_a_mano(a["id"])
    assert [u for _, u in eventos] == ["0301"] and eventos[0][0] == ahora + timedelta(minutes=1)
    assert list(chats) == ["59170000301"]
    assert [(m["rol"], m["texto"]) for m in chats["59170000301"]] == [("user", "¿Atienden sábados?"), ("assistant", "Sí, de 9 a 13")]
    assert chats["59170000301"][1]["fecha"] == ahora + timedelta(minutes=1)
    assert almacen_contrato.chats_con_respuestas_a_mano(b["id"]) == ([], {})
