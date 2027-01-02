# Pruebas y trazabilidad

- Proyecto: Bots de WhatsApp con Claude · Responsable: Hugo Zúñiga
- Fecha: 28/11/2026 · Versión: v3.6
- Requisitos: [README, sección 1](../README.md#1-qué-hace) · Arquitectura: [arquitectura.md](arquitectura.md)

## 1. Cómo se ejecutan

```powershell
python -m pytest -v
```

No hacen falta llaves ni internet. `tests/conftest.py` reemplaza a Meta, a Claude y al verificador por dobles (`WhatsAppFalso`, `AsistenteFalso`, `VerificadorFalso`) que anotan lo que reciben, y fija la hora en el 07/11/2026 a las 20:00 UTC. Cada test tiene comentarios Dado / Cuando / Entonces y lleva en su nombre el requisito que cubre.

Los tests de `test_verificaciones.py` imitan las respuestas reales de Claude y de Meta: los mismos códigos de error (401, 400 por saldo, 190) y la misma forma del JSON.

Los tests del almacén (`test_almacen.py`) son un **contrato** (D-12): cada uno corre con `AlmacenMemoria` y con `AlmacenPostgres`. Los de Postgres necesitan `TEST_DATABASE_URL`:

- **En tu PC**, sin esa variable, salen **104 passed, 16 skipped**.
- **En el CI**, un PostgreSQL 17 temporal; salen **120 passed**, y el CI falla si alguno se salta.
- **Para correrlos en tu PC**, usa una base **de prueba**: los tests vacían las tablas. **Nunca la de producción.**

## 2. Estado

| Corrida | Fecha | Resultado |
|---|---|---|
| v3.1.1 · entorno de armado, con PostgreSQL 16 real | 08/11/2026 | **144 passed**, 0 saltadas. La prueba de reservas simultáneas falla si se quita el candado (comprobado) |
| v3.1.1 · migración | 08/11/2026 | El esquema de la v3.1 aplicado sobre una base con el de la v3.0, dos veces seguidas, sin errores |
| v3.1.1 · GitHub Actions | — | **Pendiente** |
| v3.0 · entorno de armado, sin base | 08/11/2026 | **104 passed, 16 skipped** |
| v3.0 · entorno de armado, con PostgreSQL 16 real | 08/11/2026 | **120 passed**, 0 saltadas |
| v3.0 · recorrido en navegador de celular (390 px), modo claro y oscuro | 08/11/2026 | Entrar, semana, día, mes, detalle de cita y horario con datos de ejemplo; sin errores en la consola |
| v3.0 · GitHub Actions | — | **Pendiente** |
| v2.5 · entorno de armado, sin base | 08/11/2026 | **78 passed, 11 skipped** |
| v2.5 · entorno de armado, con PostgreSQL 16 real | 08/11/2026 | **89 passed**, 0 saltadas |
| v2.5 · GitHub Actions | — | Se sube junto con la v3.0 si no se subió antes |
| v2.4 · en vivo (Render + Meta + Claude) | 08/11/2026 | Hugo le escribió "Hola" al número de prueba (+1 555-046-3561) desde su celular y el bot respondió como Sentirse Única |
| v2.4 · GitHub Actions | 08/11/2026 | **82 passed** (run #6, commit d369a84); Render Live con ese commit |
| v2.4 · entorno de armado, sin base | 08/11/2026 | **71 passed, 11 skipped** |
| v2.4 · entorno de armado, con PostgreSQL 16 real | 08/11/2026 | **82 passed**, 0 saltadas |
| v2.3 · GitHub Actions | 08/11/2026 | **78 passed** (run #5, commit 31b1233); en Render, Sentirse Única guardada con Claude, número y token verificados |
| v2.3 · entorno de armado, sin base | 08/11/2026 | **68 passed, 10 skipped** |
| v2.3 · entorno de armado, con PostgreSQL 16 real | 08/11/2026 | **78 passed**, 0 saltadas |
| v2.2 · entorno de armado, sin base | 08/11/2026 | **65 passed, 10 skipped** |
| v2.2 · entorno de armado, con PostgreSQL 16 real | 08/11/2026 | **75 passed**, 0 saltadas |
| v2.1 · GitHub Actions | 08/11/2026 | **72 passed** (run #3, commit 4d9219a) |
| v2.1 · entorno de armado, sin base | 08/11/2026 | **63 passed, 9 skipped** |
| v2.0 · GitHub Actions (Python 3.13, PostgreSQL 17) | 08/11/2026 | **69 passed**, 0 saltadas (run #2, commit 6bdc7ec) |
| v2.0 · entorno de armado, sin base | 08/11/2026 | **60 passed, 9 skipped** |
| v2.0 · entorno de armado, con PostgreSQL 16 real | 08/11/2026 | **69 passed**, 0 saltadas |
| v2.0 · recorrido en navegador de celular (390 px) con gunicorn + PostgreSQL | 08/11/2026 | Ver sección 3 |
| v2.0 · tu PC (Windows) | — | **Pendiente:** anota aquí el resultado |
| v1.0 · GitHub Actions | 07/11/2026 | En verde (17 passed), según Hugo |

## 3. Recorrido de punta a punta (08/11/2026)

Se arrancó el servicio con gunicorn, PostgreSQL 16 y solo las variables obligatorias, y se recorrió con un navegador Chromium en tamaño de celular, con llaves falsas pero bien formadas. Cada paso dio lo esperado:

1. En el panel se creó "Ferretería Don Lucho" y se obtuvo el enlace de alta.
2. En el enlace se llenaron los 6 pasos.
   - Al avanzar con datos obligatorios vacíos, cada uno queda marcado ("Este dato hace falta para seguir").
   - "Probar la llave" **llamó de verdad a la API de Claude** y mostró "La llave no es válida…".
3. Una petición igual a la de Meta verificó el webhook: respondió `200` con el challenge. El paso 5 cambió solo a **Conectado**.
4. Al enviar el formulario se llegó a "¡Listo! Recibimos tus datos", y la empresa quedó **En prueba**.
5. **Verificar todo** consultó de verdad a Claude y a Meta: 3 fallas explicadas (llave, token, App Secret) y el webhook en verde.
6. **Activar para todos** se bloqueó: "Antes de activar, verifica la empresa y resuelve lo que falle".
7. Un mensaje firmado del dueño al webhook respondió `200`. El bot intentó responder: Claude devolvió 401 y Meta, 190. El error quedó en **Actividad** y el servicio siguió funcionando.
8. La lista y el detalle se vieron en modo claro y oscuro.

**La consola del navegador no tuvo errores.** Si la base no responde al arrancar, el servicio se detiene en vez de quedar a medias. En la v1.x también se probó cortar a mano las conexiones de la base: el pool reconecta solo.

## 3c. Guardar con la base caída (v2.3, 08/11/2026)

Servicio en gunicorn con PostgreSQL 16 y navegador Chromium de celular:

| Momento | Resultado |
|---|---|
| Formulario abierto, llave pegada, base **apagada**, "Guardar cambios" | Aviso a los 0,1 s: "La base de datos no respondió, así que todavía no se guardó nada…". La página sigue siendo el formulario y la llave sigue pegada |
| Base **prendida**, "Guardar cambios" otra vez | Guardado al primer intento ("Cambios guardados") y la llave aparece enmascarada en el detalle |
| Conexiones cortadas por la base (como Neon al dormirse), luego `/salud/base` | 200: la consulta se repitió con una conexión nueva |

La consola del navegador no tuvo errores.

## 3b. Base que se cae y vuelve (v2.2, 08/11/2026; con psycopg-pool, reemplazado en v2.3)

Servicio en gunicorn con PostgreSQL 16:

| Momento | Resultado |
|---|---|
| Base arriba | Responde al instante |
| Base apagada | **503 en 15 s**, con "La base de datos no respondió" (antes: 500) |
| Primer pedido al volver la base | Responde en 7,4 s (el pool reconecta solo) |
| Segundo pedido | Responde al instante |

Un servidor que acepta la conexión y nunca contesta: con `connect_timeout`, el intento se corta en el tiempo fijado. Sin él, esperaría para siempre.

## 4. Requisito → test

Requisitos cubiertos (más RF-20, agregado en v2.4; RF-08 y RF-09 ampliados en v2.5; RF-21 a 25, agregados en v3.0): RF-01, RF-02, RF-03, RF-04, RF-05, RF-06, RF-07, RF-08, RF-09, RF-10, RF-11, RF-12, RF-13, RF-14, RF-15, RF-16, RF-17, RF-18, RF-19.

| Requisito | Test | Archivo | Estado |
|---|---|---|---|
| BOT-RF-01 | `test_RF01_el_bot_le_pide_a_haiku_sin_razonamiento_y_a_otros_modelos_sin_cambios` | `test_servicios.py` | Pasa |
| BOT-RF-01 | `test_RF01_responde_un_texto_con_el_asistente_y_guarda_ambos_mensajes` | `test_servicios.py` | Pasa |
| BOT-RF-02 | `test_RF02_el_asistente_recibe_la_conversacion_anterior` | `test_servicios.py` | Pasa |
| BOT-RF-02 | `test_RF02_historial_se_recorta_y_empieza_por_el_cliente` | `test_reglas.py` | Pasa |
| BOT-RF-03 | `test_RF03_audio_recibe_aviso_de_solo_texto_sin_llamar_al_asistente` | `test_servicios.py` | Pasa |
| BOT-RF-04 | `test_RF04_chat_en_pausa_no_recibe_respuesta_hasta_que_vence` | `test_servicios.py` | Pasa |
| BOT-RF-04 | `test_RF04_la_marca_deriva_al_dueno_pausa_el_chat_y_no_se_envia_la_marca` | `test_servicios.py` | Pasa |
| BOT-RF-05 | `test_RF05_mensaje_repetido_se_atiende_una_sola_vez` | `test_servicios.py` | Pasa |
| BOT-RF-06 | `test_RF06_si_falla_el_asistente_el_cliente_recibe_una_disculpa_y_queda_registrado` | `test_servicios.py` | Pasa |
| BOT-RF-07 | `test_RF07_firma_correcta_se_acepta_y_alterada_se_rechaza` | `test_reglas.py` | Pasa |
| BOT-RF-07 | `test_RF07_sin_firma_o_con_el_secreto_de_otra_empresa_se_rechaza` | `test_webhook.py` | Pasa |
| BOT-RF-07 | `test_RF07_webhook_firmado_con_el_secreto_de_la_empresa_se_atiende` | `test_webhook.py` | Pasa |
| BOT-RF-08 | `test_RF08_cambiar_el_token_pide_la_contrasena_del_panel` | `test_panel.py` | Pasa |
| BOT-RF-08 | `test_RF08_el_admin_cambia_el_token_y_solo_el_nuevo_verifica` | `test_panel.py` | Pasa |
| BOT-RF-08 | `test_RF08_token_incorrecto_o_empresa_inexistente_se_rechaza` | `test_webhook.py` | Pasa |
| BOT-RF-08 | `test_RF08_verificacion_con_el_token_de_la_empresa_devuelve_el_challenge` | `test_webhook.py` | Pasa |
| BOT-RF-09 | `test_RF09_extrae_mensajes_e_ignora_estados_de_entrega` | `test_reglas.py` | Pasa |
| BOT-RF-09 | `test_RF09_los_avisos_de_falla_se_leen_con_su_motivo_y_los_demas_estados_no` | `test_reglas.py` | Pasa |
| BOT-RF-09 | `test_RF09_una_falla_con_un_codigo_desconocido_muestra_lo_que_dice_meta` | `test_reglas.py` | Pasa |
| BOT-RF-09 | `test_RF09_un_mensaje_no_entregado_queda_en_la_actividad_una_sola_vez` | `test_servicios.py` | Pasa |
| BOT-RF-09 | `test_RF09_meta_avisa_que_no_pudo_entregar_y_el_panel_lo_muestra` | `test_webhook.py` | Pasa |
| BOT-RF-10 | `test_RF10_config_incompleta_avisa_que_variables_faltan` | `test_config.py` | Pasa |
| BOT-RF-10 | `test_RF10_contrasena_corta_no_se_acepta` | `test_config.py` | Pasa |
| BOT-RF-10 | `test_RF10_en_render_usa_su_url_y_cookies_seguras` | `test_config.py` | Pasa |
| BOT-RF-11 | `test_RF11_si_la_base_corta_las_conexiones_el_almacen_sigue_funcionando` (solo postgres) | `test_almacen.py` | Pasa |
| BOT-RF-11 | `test_RF11_una_conexion_libre_se_reutiliza_y_una_vieja_se_reemplaza` | `test_almacen.py` | Pasa |
| BOT-RF-11 | `test_RF11_si_se_corta_una_conexion_se_reintenta_con_otra` | `test_almacen.py` | Pasa |
| BOT-RF-11 | `test_RF11_si_la_base_no_responde_dos_veces_se_avisa_claro` | `test_almacen.py` | Pasa |
| BOT-RF-11 | `test_RF11_salud_base_responde_si_la_base_funciona_y_503_si_no` | `test_panel.py` | Pasa |
| BOT-RF-11 | `test_RF11_si_la_base_no_responde_el_panel_lo_explica_y_meta_reintenta` | `test_panel.py` | Pasa |
| BOT-RF-11 | `test_RF11_el_estado_sobrevive_a_un_reinicio` (solo postgres) | `test_almacen.py` | Pasa |
| BOT-RF-11 | `test_RF11_el_historial_devuelve_los_ultimos_en_orden` [memoria, postgres] | `test_almacen.py` | Pasa |
| BOT-RF-11 | `test_RF11_la_pausa_se_guarda_y_se_puede_extender` [memoria, postgres] | `test_almacen.py` | Pasa |
| BOT-RF-12 | `test_RF12_cada_empresa_tiene_su_manual_con_sus_datos` | `test_manual.py` | Pasa |
| BOT-RF-12 | `test_RF12_las_conversaciones_de_dos_empresas_no_se_mezclan` | `test_servicios.py` | Pasa |
| BOT-RF-12 | `test_RF12_las_conversaciones_y_pausas_de_cada_empresa_estan_separadas` [memoria, postgres] | `test_almacen.py` | Pasa |
| BOT-RF-12 | `test_RF12_no_puede_haber_dos_empresas_con_el_mismo_slug` [memoria, postgres] | `test_almacen.py` | Pasa |
| BOT-RF-12 | `test_RF12_slug_y_numeros_se_normalizan` | `test_reglas.py` | Pasa |
| BOT-RF-12 | `test_RF12_una_empresa_se_crea_en_borrador_y_se_actualiza_por_partes` [memoria, postgres] | `test_almacen.py` | Pasa |
| BOT-RF-13 | `test_RF13_con_otra_clave_maestra_no_se_puede_leer` | `test_cifrado.py` | Pasa |
| BOT-RF-13 | `test_RF13_el_detalle_nunca_muestra_las_llaves_completas` | `test_panel.py` | Pasa |
| BOT-RF-13 | `test_RF13_las_llaves_se_muestran_enmascaradas` | `test_cifrado.py` | Pasa |
| BOT-RF-13 | `test_RF13_una_llave_cifrada_no_se_ve_y_se_recupera_con_la_misma_clave` | `test_cifrado.py` | Pasa |
| BOT-RF-14 | `test_RF14_contrasena_incorrecta_no_entra_y_se_bloquea_tras_5_intentos` | `test_panel.py` | Pasa |
| BOT-RF-14 | `test_RF14_el_panel_pide_contrasena` | `test_panel.py` | Pasa |
| BOT-RF-14 | `test_RF14_un_formulario_sin_csrf_se_rechaza` | `test_panel.py` | Pasa |
| BOT-RF-15 | `test_RF15_crear_una_empresa_da_un_enlace_para_compartir_por_whatsapp` | `test_panel.py` | Pasa |
| BOT-RF-15 | `test_RF15_el_dueno_llena_el_enlace_y_la_empresa_queda_en_prueba_con_llaves_cifradas` | `test_panel.py` | Pasa |
| BOT-RF-15 | `test_RF15_el_enlace_de_alta_se_guarda_y_se_marca_usado` [memoria, postgres] | `test_almacen.py` | Pasa |
| BOT-RF-15 | `test_RF15_los_formatos_incorrectos_se_explican_en_palabras_simples` | `test_reglas.py` | Pasa |
| BOT-RF-15 | `test_RF15_si_faltan_datos_se_explica_cada_uno_y_no_se_guarda` | `test_panel.py` | Pasa |
| BOT-RF-15 | `test_RF15_un_enlace_vencido_no_sirve` | `test_panel.py` | Pasa |
| BOT-RF-16 | `test_RF16_actividad_y_eventos_quedan_registrados` [memoria, postgres] | `test_almacen.py` | Pasa |
| BOT-RF-16 | `test_RF16_el_mensaje_de_prueba_explica_la_regla_de_las_24_horas` | `test_panel.py` | Pasa |
| BOT-RF-16 | `test_RF16_si_meta_acepta_la_prueba_se_aclara_donde_ver_si_no_llego` | `test_panel.py` | Pasa |
| BOT-RF-16 | `test_RF16_el_webhook_y_el_estado_general` | `test_verificaciones.py` | Pasa |
| BOT-RF-16 | `test_RF16_en_el_enlace_se_puede_probar_la_llave_antes_de_enviar` | `test_panel.py` | Pasa |
| BOT-RF-16 | `test_RF16_llave_de_claude_invalida_o_sin_creditos_se_explica` | `test_verificaciones.py` | Pasa |
| BOT-RF-16 | `test_RF16_la_prueba_de_haiku_apaga_el_razonamiento_y_deja_espacio_para_responder` | `test_verificaciones.py` | Pasa |
| BOT-RF-16 | `test_RF16_un_400_muestra_el_motivo_que_da_la_api` | `test_verificaciones.py` | Pasa |
| BOT-RF-16 | `test_RF16_llave_de_claude_que_funciona` | `test_verificaciones.py` | Pasa |
| BOT-RF-16 | `test_RF16_no_se_puede_activar_sin_verificar` | `test_panel.py` | Pasa |
| BOT-RF-16 | `test_RF16_numero_y_token_de_meta_correctos` | `test_verificaciones.py` | Pasa |
| BOT-RF-16 | `test_RF16_si_la_verificacion_falla_se_muestra_y_no_se_activa` | `test_panel.py` | Pasa |
| BOT-RF-16 | `test_RF16_token_temporal_y_calidad_baja_dan_atencion` | `test_verificaciones.py` | Pasa |
| BOT-RF-16 | `test_RF16_token_vencido_o_app_secret_equivocado_se_explican` | `test_verificaciones.py` | Pasa |
| BOT-RF-16 | `test_RF16_verificar_guarda_el_resultado_y_permite_activar` | `test_panel.py` | Pasa |
| BOT-RF-17 | `test_RF17_avisa_cuando_queda_poco_o_se_agoto` | `test_reglas.py` | Pasa |
| BOT-RF-17 | `test_RF17_cada_respuesta_suma_sus_tokens_al_dia_de_bolivia` | `test_servicios.py` | Pasa |
| BOT-RF-17 | `test_RF17_el_detalle_muestra_cuantos_dias_de_credito_quedan` | `test_panel.py` | Pasa |
| BOT-RF-17 | `test_RF17_el_dia_se_cuenta_en_la_hora_de_bolivia` | `test_reglas.py` | Pasa |
| BOT-RF-17 | `test_RF17_el_uso_se_suma_por_dia` [memoria, postgres] | `test_almacen.py` | Pasa |
| BOT-RF-17 | `test_RF17_estima_saldo_y_dias_con_el_promedio_de_la_ultima_semana` | `test_reglas.py` | Pasa |
| BOT-RF-17 | `test_RF17_serie_diaria_rellena_los_dias_sin_uso` | `test_reglas.py` | Pasa |
| BOT-RF-18 | `test_RF18_en_prueba_solo_le_responde_al_dueno` | `test_servicios.py` | Pasa |
| BOT-RF-18 | `test_RF18_pausada_o_en_borrador_no_responde_a_nadie` | `test_servicios.py` | Pasa |
| BOT-RF-19 | `test_RF19_los_numeros_ignorados_no_reciben_respuesta` | `test_servicios.py` | Pasa |
| BOT-RF-20 | `test_RF20_borrar_un_cliente_borra_solo_su_conversacion_en_esa_empresa` [memoria, postgres] | `test_almacen.py` | Pasa |
| BOT-RF-20 | `test_RF20_las_paginas_de_privacidad_y_borrado_son_publicas_y_propias_de_cada_empresa` | `test_panel.py` | Pasa |
| BOT-RF-20 | `test_RF20_el_admin_borra_los_datos_de_un_cliente_desde_el_panel` | `test_panel.py` | Pasa |
| BOT-RF-21 | `test_RF21_con_la_contrasena_temporal_primero_hay_que_elegir_una_propia` | `test_negocio.py` | Pasa |
| BOT-RF-21 | `test_RF21_el_admin_crea_el_acceso_y_ve_la_contrasena_temporal_una_sola_vez` | `test_negocio.py` | Pasa |
| BOT-RF-21 | `test_RF21_el_panel_del_negocio_no_da_acceso_al_de_administracion` | `test_negocio.py` | Pasa |
| BOT-RF-21 | `test_RF21_los_usuarios_tienen_login_unico_y_se_actualizan` [memoria, postgres] | `test_almacen.py` | Pasa |
| BOT-RF-21 | `test_RF21_pacientes_y_citas_de_una_empresa_no_se_ven_desde_otra` [memoria, postgres] | `test_almacen.py` | Pasa |
| BOT-RF-21 | `test_RF21_se_bloquea_tras_5_intentos_fallidos` | `test_negocio.py` | Pasa |
| BOT-RF-21 | `test_RF21_sin_csrf_no_se_guarda_nada` | `test_negocio.py` | Pasa |
| BOT-RF-21 | `test_RF21_sin_sesion_o_con_un_acceso_desactivado_no_se_entra` | `test_negocio.py` | Pasa |
| BOT-RF-21 | `test_RF21_un_usuario_no_ve_ni_toca_lo_de_otra_empresa` | `test_negocio.py` | Pasa |
| BOT-RF-21 | `test_RF21_usuarios_y_contrasenas_con_reglas_simples` | `test_agenda.py` | Pasa |
| BOT-RF-22 | `test_RF22_la_agenda_muestra_los_turnos_libres_del_horario` | `test_negocio.py` | Pasa |
| BOT-RF-22 | `test_RF22_la_semana_empieza_el_lunes_y_el_mes_se_completa_con_dias_vecinos` | `test_agenda.py` | Pasa |
| BOT-RF-22 | `test_RF22_los_turnos_libres_salen_del_horario_y_las_citas_los_ocupan` | `test_agenda.py` | Pasa |
| BOT-RF-22 | `test_RF22_una_cita_larga_ocupa_varios_turnos_y_una_fuera_de_horario_igual_aparece` | `test_agenda.py` | Pasa |
| BOT-RF-23 | `test_RF23_choques_detecta_superposicion_salvo_canceladas_y_la_misma_cita` | `test_agenda.py` | Pasa |
| BOT-RF-23 | `test_RF23_crear_una_cita_con_paciente_nuevo_y_no_dejar_otra_en_el_mismo_horario` | `test_negocio.py` | Pasa |
| BOT-RF-23 | `test_RF23_las_citas_se_leen_por_rango_con_el_paciente_y_se_actualizan` [memoria, postgres] | `test_almacen.py` | Pasa |
| BOT-RF-23 | `test_RF23_montos_en_bolivianos` | `test_agenda.py` | Pasa |
| BOT-RF-23 | `test_RF23_reprogramar_marcar_atendida_y_cancelar` | `test_negocio.py` | Pasa |
| BOT-RF-24 | `test_RF24_buscar_pacientes_y_borrar_uno_con_sus_citas` [memoria, postgres] | `test_almacen.py` | Pasa |
| BOT-RF-24 | `test_RF24_lo_pagado_suma_adelantos_aunque_se_cancele_y_lo_cobrado_solo_si_se_atendio` | `test_agenda.py` | Pasa |
| BOT-RF-24 | `test_RF24_pacientes_se_agregan_buscan_y_no_repiten_numero` | `test_negocio.py` | Pasa |
| BOT-RF-25 | `test_RF25_bloqueos_por_rango_de_fechas` [memoria, postgres] | `test_almacen.py` | Pasa |
| BOT-RF-25 | `test_RF25_el_horario_se_lee_del_formulario_y_explica_cada_fila_mal_escrita` | `test_agenda.py` | Pasa |
| BOT-RF-25 | `test_RF25_el_horario_y_los_bloqueos_se_guardan_desde_el_panel` | `test_negocio.py` | Pasa |
| BOT-RF-25 | `test_RF25_un_dia_bloqueado_no_ofrece_turnos_pero_muestra_sus_citas` | `test_agenda.py` | Pasa |
| BOT-RF-27 | `test_RF27_dos_reservas_a_la_vez_no_toman_el_mismo_turno` | `test_reservas.py` | Pasa |
| BOT-RF-28 | `test_RF28_un_archivo_que_no_es_foto_ni_pdf_no_se_guarda_como_comprobante` | `test_reservas.py` | Pasa |
| BOT-RF-28 | `test_RF28_los_mensajes_automaticos_respetan_el_trato_de_tu` | `test_reservas.py` | Pasa |
| BOT-RF-30 | `test_RF30_los_archivos_se_sirven_aislados_y_solo_si_son_foto_o_pdf` | `test_reservas.py` | Pasa |
| BOT-RF-30 | `test_RF30_un_qr_que_no_es_imagen_se_rechaza_aunque_el_navegador_diga_que_si` | `test_reservas.py` | Pasa |

"Pasa" se refiere a la corrida con PostgreSQL del entorno de armado. Cuando corras en tu PC y en Actions, actualiza la sección 2.

## 5. Lo que no se prueba (declarado)

- **Las llaves reales de Claude y de Meta:** las pruebas automáticas usan dobles. La prueba real son los pasos 4 a 6 del [despliegue](despliegue.md), con los botones **Probar** y **Verificar todo**.
- **Neon en sí:** los tests usan un PostgreSQL normal. Que la base de Neon funcione se comprueba en los pasos 1 y 2 del despliegue.
- **La calidad de las respuestas de Claude:** depende del manual. Se revisa leyendo conversaciones reales en la prueba en vivo (paso 5).
- **El JavaScript del formulario** (pasos, copiar, probar, estado del webhook): solo se probó en el recorrido de la sección 3, sin tests automáticos. Sin JavaScript, el formulario igual funciona.
- **Dos mensajes del mismo cliente en el mismo instante:** hay un candado por chat, pero no hay test de concurrencia.
- **El aviso al dueño fuera de la ventana de 24 h:** falla por regla de Meta (README, sección 9). Desde la v2.5, el motivo llega a la Actividad; se probó con el JSON que documenta Meta, no con un aviso real.

## Etapa 2: reservas por WhatsApp (v3.1, 08/11/2026)

| Corrida | Resultado |
|---|---|
| Entorno de armado, sin base | **122 passed, 17 skipped** |
| Entorno de armado, con PostgreSQL 16 real | **139 passed**, 0 saltadas |
| Base de la v3.0 actualizada a la v3.1 | Las citas existentes se conservan; las columnas nuevas y la tabla `archivos` se crean solas |
| Navegador de celular (390 px) con gunicorn + PostgreSQL | Pagos, cita con comprobante y Cobros sin errores de consola; hora de Bolivia correcta; las 5 pestañas entran en el celular |
| GitHub Actions | **Pendiente** |

| Requisito | Tests (`test_reservas.py`, salvo indicación) |
|---|---|
| BOT-RF-26 | `test_RF26_ofrece_solo_turnos_reales_del_horario_y_libres`, `test_RF26_sin_activar_o_sin_horario_el_bot_no_agenda` |
| BOT-RF-27 | `test_RF27_un_paciente_nuevo_reserva_y_debe_el_50_de_la_valoracion_de_su_sede`, `test_RF27_los_casos_que_no_se_agendan_solos_piden_derivar`, `test_RF27_en_el_chat_claude_usa_las_herramientas_y_el_bot_manda_el_qr`, `test_RF27_el_asistente_ejecuta_las_herramientas_que_pide_claude_y_suma_los_tokens` |
| BOT-RF-28 | `test_RF28_la_foto_del_comprobante_pasa_la_cita_a_por_revisar_y_avisa_a_la_asistente`, `test_RF28_una_foto_sin_reserva_recibe_la_respuesta_de_siempre`, `test_RF28_meta_avisa_el_id_de_la_foto_y_su_texto`, `test_RF28_archivos_y_campos_de_reserva_se_guardan` [memoria, postgres] (`test_almacen.py`) |
| BOT-RF-29 | `test_RF29_reprograma_si_faltan_mas_de_24_horas_y_no_si_faltan_menos`, `test_RF29_sin_comprobante_a_tiempo_el_horario_se_libera_y_se_avisa`, `test_RF29_cancelar_avisa_que_el_adelanto_no_se_devuelve` |
| BOT-RF-30 | `test_RF30_aprobar_confirma_la_cita_anota_el_adelanto_y_le_avisa_al_paciente`, `test_RF30_rechazar_vuelve_a_pedir_el_comprobante_con_un_plazo_nuevo`, `test_RF30_la_pestana_pagos_cuenta_los_comprobantes_y_otra_empresa_no_ve_los_archivos`, `test_RF30_la_duena_configura_los_cobros_y_la_asistente_no`, `test_RF30_el_qr_de_cobro_es_publico_y_solo_si_es_un_qr` |

**Lo que no se prueba automáticamente:** la conversación real con Claude (las pruebas usan un doble que "decide" qué herramientas usar) y la descarga real de una foto desde Meta. Se prueban con el número de prueba, siguiendo `docs/despliegue.md`.

## v3.50.1: escribir después de las 24 horas (02/01/2027)

| Corrida | Resultado |
|---|---|
| Entorno de armado, sin base (memoria) | **1.043 passed**, 31 saltadas (las de PostgreSQL) |

| Requisito | Pruebas |
|---|---|
| BOT-RF-145 (`test_panel.py`) | `test_RF145_despues_de_24_horas_va_la_plantilla_y_no_el_texto`, `test_RF145_se_puede_crear_esa_sola_plantilla` |

## v3.50: fin de semana a pedido y cada consultorio en sus días (02/01/2027)

| Corrida | Resultado |
|---|---|
| Entorno de armado, sin base (memoria) | **1.041 passed**, 31 saltadas (las de PostgreSQL) |
| En vivo (Render) | Pendiente |

Cambiaron dos pruebas de BOT-RF-123, porque Top Center ya no tiene sábado y el texto de los domingos ahora es el del fin de semana.

| Requisito | Pruebas |
|---|---|
| BOT-RF-144 (`test_fin_de_semana.py`) | `test_RF144_al_publicar_el_sabado_deja_de_ser_fijo_y_los_textos_dicen_lo_mismo`, `test_RF144_ni_el_bot_ni_la_pagina_ofrecen_el_fin_de_semana`, `test_RF144_un_sabado_pedido_queda_por_confirmar_y_esperando_el_pago`, `test_RF144_el_bot_no_anota_incor_ni_cies_fuera_de_sus_dias`, `test_RF144_si_no_dijo_el_dia_el_bot_pone_uno_de_ese_consultorio`, `test_RF144_desde_el_panel_tampoco_se_puede`, `test_RF144_una_cita_mal_puesta_se_puede_corregir`, `test_RF144_los_demas_negocios_no_cambian`, `test_RF144_guardar_el_horario_en_el_panel_no_borra_los_dias_a_pedido` |

## v3.49.2: contestar al volver del descanso (02/01/2027)

| Corrida | Resultado |
|---|---|
| Entorno de armado, sin base (memoria) | **1.024 passed**, 31 saltadas (las de PostgreSQL) |
| En vivo (Render) | Publicada el 02/01/2027 a las 05:47, sin errores al encender |
| Chat de prueba del panel, v3.49.1 en vivo | «Cuál es su ubicación y horarios?», «Dónde queda Top Center?» y «Quiero ir a Top Center, cuánto cuesta la consulta?»: en las 3 salió el aviso del 13 C y el enlace de la ficha nueva |

| Requisito | Pruebas |
|---|---|
| BOT-RF-116 (`test_descanso.py`) | `test_RF116_al_volver_contesta_aunque_despues_de_su_mensaje_haya_salido_un_aviso` |

## v3.49: el aviso de una sede (31/12/2026)

| Corrida | Resultado |
|---|---|
| Entorno de armado, sin base (memoria) | **1.022 passed**, 31 saltadas (las de PostgreSQL) |
| En vivo (Render) | Publicada el 31/12/2026 a las 16:22, con `aviso_en_la_sede=True` en el registro |
| v3.49.1 · entorno de armado, sin base (memoria) | **1.023 passed**, 31 saltadas (las de PostgreSQL) |

| Requisito | Pruebas |
|---|---|
| BOT-RF-143 (`test_aviso_sede.py`) | `test_RF143_se_pone_una_vez_solo_en_top_center_y_sin_tocar_lo_demas`, `test_RF143_los_demas_negocios_no_cambian`, `test_RF143_va_con_la_ubicacion_de_top_center_y_no_con_la_de_otra`, `test_RF143_va_en_la_confirmacion_y_los_recordatorios`, `test_RF143_va_en_el_resumen_de_la_reserva`, `test_RF143_no_opina_del_otro_consultorio` |
| BOT-RF-119 (`test_aviso_sede.py`) | `test_RF119_la_ficha_nueva_de_top_center_y_las_otras_igual` |

## v3.48.1: seis detalles corregidos (31/12/2026)

| Corrida | Resultado |
|---|---|
| Entorno de armado, sin base (memoria) | **1.014 passed**, 31 saltadas (las de PostgreSQL) |
| GitHub Actions, con PostgreSQL (PR #29) | **1.045 passed**, 0 saltadas |
| En vivo (Render) | Publicada el 31/12/2026 a las 03:59, sin errores al encender |

| Requisito | Pruebas |
|---|---|
| BOT-RF-132 (`test_ordenes.py`) | `test_RF132_lo_que_la_duena_cuenta_con_montos_no_lo_ve_la_asistente`, `test_RF132_reconoce_cuando_se_habla_de_dinero`, `test_RF132_confirma_a_quien_habia_cancelado_si_su_hora_sigue_libre`, `test_RF132_encuentra_a_la_ultima_de_una_lista_larga`, `test_RF132_despues_de_corregir_un_dato_usa_el_nuevo` |
| BOT-RF-133 (`test_ordenes.py`) | `test_RF133_no_borra_lo_que_si_dijo_aunque_se_parezca_a_la_pista`, `test_RF133_borra_el_eco_de_la_pista` |
| BOT-RF-142 (`test_panel_app.py`) | `test_RF142_quitarla_tambien_cierra_al_que_despues_entro_con_la_contrasena` |

## v3.48: la app del administrador (31/12/2026)

| Corrida | Resultado |
|---|---|
| Entorno de armado, sin base (memoria) | **997 passed**, 31 saltadas (las de PostgreSQL) |
| Entorno de armado, con un PostgreSQL 16 temporal: almacén, huellas y panel | Sin fallas |
| Migración | El esquema nuevo sobre una base con el de la v3.47, dos veces seguidas: la huella que ya estaba sigue igual y entra una del administrador |
| En pantalla de iPhone, con un lector de huella simulado | Activar la huella, salir y volver a entrar sin contraseña; las 12 pantallas sin desbordes ni errores en la consola |
| APK | Firmado con su propia llave (v1, v2 y v3); la firma es la que publica el bot en `assetlinks.json` |
| GitHub Actions, con PostgreSQL (PR #28) | **1.028 passed**, 0 saltadas |
| En vivo (Render) | Publicada el 31/12/2026 a las 03:52, sin errores al encender |
| APK publicado, en un Android simulado (repositorio `app-negocios`) | Pasa: se instala desde `/app/panel.apk`, reconoce la firma y abre a pantalla completa, sin la barra de direcciones. La de Sentirse Única sigue pasando |
| En un iPhone de verdad, con Face ID | **Pendiente:** lo prueba Hugo |

| Requisito | Pruebas |
|---|---|
| BOT-RF-141 (`test_panel_app.py`) | `test_RF141_el_panel_es_negro_y_gris_y_se_lee`, `test_RF141_todo_el_panel_lleva_el_menu_y_el_estilo`, `test_RF141_los_negocios_y_lo_publico_no_cambian`, `test_RF141_agregar_una_empresa_desde_el_menu`, `test_RF141_se_instala_con_su_nombre_y_su_icono`, `test_RF141_el_apk_del_panel`, `test_RF141_ninguna_empresa_se_queda_con_la_direccion_de_la_app`, `test_RF141_si_la_base_no_responde_la_pantalla_igual_sale` |
| BOT-RF-142 (`test_panel_app.py`) | `test_RF142_entra_sin_contrasena`, `test_RF142_la_huella_de_un_negocio_no_abre_el_panel_ni_al_reves`, `test_RF142_sin_sesion_de_administrador_no_se_activa_nada`, `test_RF142_otra_llave_no_entra_y_a_los_cinco_intentos_se_bloquea`, `test_RF142_se_vuelve_a_pedir_tras_12_horas_sin_uso`, `test_RF142_quitarla_cierra_la_sesion_de_los_otros_aparatos`, `test_RF142_entrar_a_un_panel_no_cierra_el_otro`, `test_RF142_los_dos_almacenes_guardan_la_del_administrador` |

## v3.47: agendar por el chat (31/12/2026)

| Corrida | Resultado |
|---|---|
| Entorno de armado, sin base (memoria) | **927 passed**, 30 saltadas (las de PostgreSQL) |
| GitHub Actions, con PostgreSQL (PR #27, commit `58fa80c`) | **957 passed**, 0 saltadas |
| Conversación real con Claude y WhatsApp | **Pendiente:** los tests usan respuestas escritas de antemano, así que no muestran cómo suena Claude al preguntar |
| En vivo (Render) | **Pendiente** |

| Requisito | Tests (`test_reserva_chat.py`) |
|---|---|
| BOT-RF-140 | `test_RF140_agenda_en_el_chat_y_manda_un_solo_resumen`, `test_RF140_en_los_demas_queda_por_confirmar_aunque_lo_nombren_distinto`, `test_RF140_no_anota_sin_el_si_ni_una_hora_que_no_existe`, `test_RF140_el_apellido_y_el_correo_no_se_exigen`, `test_RF140_si_ya_tiene_cita_la_cambia_y_no_la_duplica`, `test_RF140_ofrece_la_pagina_una_sola_vez`, `test_RF140_a_los_5_minutos_pregunta_una_vez`, `test_RF140_no_pregunta_si_ya_reservo_o_lo_atiende_ella`, `test_RF140_no_pregunta_si_el_chat_esta_callado`, `test_RF140_si_sigue_la_charla_no_pregunta_dos_veces`, `test_RF140_la_tarea_de_fondo_pregunta_si_hubo_un_reinicio`, `test_RF140_a_quien_pregunta_tratamientos_le_va_la_pagina_sin_reservar`, `test_RF140_apagado_sigue_como_antes`, `test_RF140_se_enciende_en_sentirse_unica` |

## v3.46: «Mi bot» que hace, voz y avisos (31/12/2026)

| Corrida | Resultado |
|---|---|
| Entorno de armado, sin base (memoria), junto con la v3.47 | **981 passed**, 30 saltadas (las de PostgreSQL) |
| GitHub Actions, con PostgreSQL (PR #26) | En verde: es condición para unir |
| Navegador de celular (Pixel 5), con datos inventados, un micrófono simulado y respuestas fijas de Claude y de Groq | Contarle en una persona que ya quedó y que salga de la lista, grabar, «Leerlo antes», enviar, ver lo que quedó hecho, abrir un aviso, Día, Semana y Mes, y los pedidos resueltos. Sin errores en la consola y sin desbordes a lo ancho |
| Con Claude y Groq de verdad | **Pendiente:** se prueba al publicar |
| La voz de la dueña en su celular | **Pendiente** |

| Requisito | Tests |
|---|---|
| BOT-RF-132 (`test_ordenes.py`) | `test_RF132_encuentra_a_la_persona_aunque_el_dictado_la_escriba_distinto`, `test_RF132_no_confunde_nombres_que_no_se_parecen`, `test_RF132_solo_toca_a_quien_busco_en_ese_mensaje`, `test_RF132_reagenda_la_cita_que_ya_tenia_en_vez_de_crear_otra`, `test_RF132_agenda_a_quien_solo_habia_escrito_y_sale_de_pendientes`, `test_RF132_no_agenda_en_un_dia_u_hora_que_no_va_y_dice_por_que`, `test_RF132_fuera_de_horario_solo_si_ella_insiste`, `test_RF132_el_consultorio_sale_del_horario_o_se_pregunta`, `test_RF132_alguien_nuevo_pide_el_telefono_una_vez`, `test_RF132_vino_no_vino_y_cancelo`, `test_RF132_el_comentario_se_suma_y_no_borra_el_anterior`, `test_RF132_cierra_dias_y_dice_a_quien_ya_tenia_cita`, `test_RF132_sesiones_y_cobro_solo_la_duena`, `test_RF132_tiene_un_tope_de_cambios_por_mensaje`, `test_RF132_en_el_chat_muestra_lo_que_quedo_hecho`, `test_RF132_si_dice_que_lo_hizo_y_no_lo_hizo_se_aclara`, `test_RF132_si_claude_se_corta_despues_de_hacer_algo_lo_dice`, `test_RF132_un_pedido_no_se_confunde_con_la_respuesta_a_lo_que_pregunto_el_bot`, `test_RF132_por_whatsapp_solo_mira`, `test_RF132_apagado_sigue_como_antes_y_se_enciende_solo_en_sentirse_unica`, `test_RF132_solo_ese_chat_usa_sonnet` |
| BOT-RF-133 (`test_ordenes.py`) | `test_RF133_lo_que_dice_vuelve_escrito_y_no_se_guarda`, `test_RF133_en_silencio_no_inventa_y_explica`, `test_RF133_acepta_un_dictado_largo_de_iphone_y_corta_el_abuso`, `test_RF133_el_boton_sale_solo_con_la_clave` |
| BOT-RF-134 (`test_bandeja.py`) | `test_RF134_la_notificacion_abre_a_la_persona_con_lo_que_quiere`, `test_RF134_al_abrirlo_queda_leido_y_los_demas_siguen_por_leer`, `test_RF134_el_que_no_es_de_nadie_queda_leido_y_sigue_a_su_pantalla`, `test_RF134_la_asistente_no_ve_los_de_la_duena_ni_los_da_por_leidos`, `test_RF134_los_leidos_se_van_al_mes_y_los_no_leidos_se_quedan`, `test_RF134_sin_la_app_todo_sigue_igual`, `test_RF134_la_lista_de_la_manana_y_vinieron_llevan_a_cada_paciente` |
| BOT-RF-135 (`test_bandeja.py`) | `test_RF135_una_sola_pantalla_con_lo_urgente_arriba`, `test_RF135_quien_ya_sale_arriba_no_se_repite_en_por_leer` |
| BOT-RF-136 (`test_ordenes.py`) | `test_RF136_se_le_cuenta_en_que_quedaron_y_sale_de_la_lista`, `test_RF136_si_falta_algo_pregunta_y_sigue_en_la_lista`, `test_RF136_ya_le_llame`, `test_RF136_a_quien_ya_llamo_no_se_lo_recuerda_y_si_pide_otra_vez_es_urgente`, `test_RF136_si_ya_tiene_cita_la_llamada_la_resuelve`, `test_RF136_nadie_toca_a_personas_de_otro_negocio` |
| BOT-RF-137 (`test_bandeja.py`) | `test_RF137_lo_resuelto_queda_aparte_y_lo_puede_marcar_ella`, `test_RF137_no_marca_pedidos_de_otro_negocio`, `test_RF137_de_noche_no_suena_y_queda_en_los_avisos` |
| BOT-RF-138 (`test_bandeja.py`) | `test_RF138_dia_semana_y_mes_juntos_con_cuantas_citas_hay`, `test_RF138_sin_marca_el_menu_sigue_igual` |

## v3.45: la app del negocio (31/12/2026)

| Corrida | Resultado |
|---|---|
| Entorno de armado, sin base (memoria) | **905 passed**, 30 saltadas (las de PostgreSQL) |
| GitHub Actions, con PostgreSQL (PR #25) | **935 passed**, 0 saltadas |
| Navegador de celular (Pixel 7) y de escritorio, con datos inventados y un lector de huella simulado | Entrar, activar la huella, volver a entrar con ella después de 13 horas, chat, agenda, pendientes, instalar en Android y en iPhone. Sin errores en la consola |
| Tres empresas inventadas con logo oscuro, con fondo blanco y con fondo oscuro | El logo se ve entero en la entrada, arriba y en el ícono |
| En vivo (Render) | Publicada el 31/12/2026 a las 02:40; la tabla `huellas` se creó y se encendió solo en Sentirse Única |
| APK publicado, en un Android simulado (repositorio `app-negocios`) | Pasa: se instala, reconoce la firma y abre a pantalla completa, sin la barra de direcciones, primero con el logo y después con la entrada |
| Tecno y iPhone de verdad: instalar, huella y un aviso real | **Pendiente:** lo prueba Hugo |

| Requisito | Tests (`test_app.py`) |
|---|---|
| BOT-RF-128 | `test_RF128_android_reconoce_la_app_y_se_baja`, `test_RF128_el_apk_publicado_esta_completo`, `test_RF128_al_abrir_ya_sale_con_los_colores_del_negocio`, `test_RF128_se_enciende_una_vez_y_solo_para_ella` |
| BOT-RF-129 | `test_RF129_le_habla_por_la_app_y_ella_contesta_ahi`, `test_RF129_sin_notificaciones_sigue_por_whatsapp`, `test_RF129_solo_la_asistente_con_notificaciones_no_cuenta`, `test_RF129_la_asistente_no_ve_lo_que_es_de_la_duena`, `test_RF129_en_el_chat_tambien_pide_cambios_y_pregunta`, `test_RF129_los_avisos_de_pacientes_van_a_la_app_y_a_las_copias` |
| BOT-RF-130 | `test_RF130_activa_la_huella_y_entra_sin_contrasena`, `test_RF130_no_entra_con_otra_llave_otro_sitio_un_reto_viejo_ni_sin_dedo`, `test_RF130_una_clave_nueva_del_administrador_borra_las_huellas`, `test_RF130_con_huella_se_vuelve_a_pedir_tras_12_horas`, `test_RF130_los_dos_almacenes_guardan_igual` |
| BOT-RF-131 | `test_RF131_con_cualquier_color_queda_oscuro_y_se_lee`, `test_RF131_el_boton_conserva_el_color_de_la_empresa`, `test_RF131_se_elige_por_negocio_y_los_demas_no_cambian`, `test_RF131_un_color_o_un_logo_raro_no_entra_al_css`, `test_RF131_el_logo_siempre_se_ve_entero`, `test_RF131_el_icono_lleva_el_logo_completo`, `test_RF131_los_colores_salen_del_logo`, `test_RF131_el_logo_se_sube_en_el_panel_y_no_se_pierde`, `test_RF131_por_la_direccion_del_logo_no_sale_otro_archivo`, `test_RF131_el_menu_respeta_las_pestanas_escondidas` |

## v3.6: ventas y velocidad (28/11/2026)

| Entorno | Resultado |
|---|---|
| v3.5.1 · GitHub Actions (commit `9cd51d1`) | En verde (Render la desplegó) |
| v3.6 · entorno de armado, con PostgreSQL 16 real | **229 passed**, 0 saltadas (nuevas: `tests/test_ventas.py` y `test_RF44_pedido_de_cita_y_pausas_activas`) |
| v3.6 · GitHub Actions | **Pendiente:** confirmar al subir |

| Requisito | Pruebas |
|---|---|
| BOT-RF-44 | `test_RF44_el_bot_anota_el_pedido_de_cita_avisa_al_dueno_y_sigue_atendiendo`, `test_RF44_sin_nombre_o_sin_horario_no_se_anota`, `test_RF44_el_manual_ya_no_manda_a_pasar_la_conversacion_para_agendar`, `test_RF44_pedido_de_cita_y_pausas_activas` [memoria, postgres] |
| BOT-RF-45 | `test_RF45_botones_y_lo_que_toca_el_cliente_vuelve_como_texto` |
| BOT-RF-46 | `test_RF46_arma_la_imagen_de_precios_la_guarda_y_la_manda_firmada`, `test_RF46_la_imagen_se_ve_solo_con_la_firma_correcta`, `test_RF46_la_imagen_no_lleva_emojis_ni_textos_largos` |
| BOT-RF-47 | `test_RF47_el_manual_se_marca_para_la_cache_de_anthropic`, `test_RF47_la_duena_reactiva_el_bot_y_marca_el_pedido_como_atendido`, `test_RF27_el_asistente_ejecuta_las_herramientas_que_pide_claude_y_suma_los_tokens` |

**Prueba real (28/11/2026, 00:41):** el bot respondió en 3 s, pero derivó el pedido de cita y se calló 12 h (de ahí los «pausado» en el log de Render). Se borró ese chat de prueba para reactivarlo.

## v3.5: tarjetas de clientes y conexión por mismo portafolio (28/11/2026)

| Entorno | Resultado |
|---|---|
| v3.4.4 · GitHub Actions (commit `f6391c9`) | En verde (Render la desplegó) |
| v3.5 · entorno de armado, con PostgreSQL 16 real | **218 passed**, 0 saltadas (nuevas: `tests/test_clientes.py`, 3 de contrato en `test_almacen.py`, 2 de mismo portafolio en `test_coexistencia.py`) |
| v3.5 · GitHub Actions | **Pendiente:** confirmar al subir |

| Requisito | Pruebas |
|---|---|
| BOT-RF-40 | `test_RF40_lee_el_nombre_de_perfil_de_quien_escribe`, `test_RF40_lee_los_contactos_del_celular_y_el_historial_sin_fotos`, `test_RF40_cada_persona_que_escribe_tiene_su_tarjeta_aunque_el_bot_este_en_prueba`, `test_RF40_la_respuesta_del_bot_y_la_de_la_duena_quedan_en_la_tarjeta`, `test_RF40_historial_y_agenda_arman_tarjetas_una_sola_vez`, `test_RF40_webhook_firmado_con_historial_y_contactos_arma_las_tarjetas`, `test_RF40_tarjetas_se_crean_una_vez_y_solo_estiran_sus_fechas` y `test_RF40_agenda_lista_filtros_cuenta_y_borrado` [memoria, postgres] |
| BOT-RF-41 | `test_RF41_la_ia_propone_etapa_interes_y_resumen_sin_pisar_lo_elegido_a_mano`, `test_RF41_la_ia_nunca_marca_familia_sola_y_un_json_raro_no_rompe_nada`, `test_RF41_si_la_ia_falla_la_tarjeta_queda_para_la_proxima_vuelta`, `test_RF41_quien_ya_vino_es_cliente_y_con_tres_citas_frecuente`, `test_RF41_citas_por_telefono_cuenta_atendidas_y_proximas` [memoria, postgres] |
| BOT-RF-42 | `test_RF42_a_familia_y_proveedores_el_bot_no_les_responde` |
| BOT-RF-43 | `test_RF43_la_duena_ve_las_tarjetas_filtra_y_cambia_la_etapa`, `test_RF43_cada_negocio_ve_solo_sus_tarjetas_y_sin_sesion_nada` |
| BOT-RF-36 | `test_RF36_mismo_portafolio_conecta_con_el_token_del_sistema_sin_canjear_codigo`, `test_RF36_mismo_portafolio_sin_coexistencia_no_cambia_nada` |

## v3.4.4: registro de Meta v5 (27/11/2026)

| Entorno | Resultado |
|---|---|
| v3.4.3 en `main` · entorno de armado, con PostgreSQL 16 real | 1 falla: `test_RF11_el_estado_sobrevive_a_un_reinicio` (fecha fija contra el borrado de 7 días del arranque; también fallaría en el CI) |
| v3.4.4 · entorno de armado, con PostgreSQL 16 real | **197 passed**, 0 saltadas (2 nuevas: `test_RF36_el_registro_usa_la_version_5_de_meta_y_lee_messaging_account_ids`, `test_RF36_la_pantalla_explica_que_desconectar_antes_en_el_celular`) |
| v3.4.4 · entorno de armado, sin base (memoria) | 180 passed, 17 saltadas (las de Postgres) |
| v3.4.4 · GitHub Actions | **Pendiente:** confirmar al subir |

**Prueba real (27/11/2026):** con la v4, Meta solo ofrecía verificar un número nuevo por SMS o llamada; con la v5 y el 75013150 mostró el error #3441073 (bandeja de Meta Business Suite). No se verificó ni se registró el número.

## v3.4.3: el número tiene que estar en la API (09/11/2026)

| Entorno | Resultado |
|---|---|
| v3.4.2 · GitHub Actions (commit `649bad1`) | En verde (Render la desplegó) |
| v3.4.3 · entorno de armado, con PostgreSQL 16 real | **195 passed**, 0 saltadas (nueva: `test_RF36_sin_el_paso_del_qr_el_numero_no_esta_en_la_api_y_no_se_toca_nada`) |
| v3.4.3 · GitHub Actions | **Pendiente:** confirmar al subir |

## v3.4.2: ventana de Meta y canje del código (09/11/2026)

| Entorno | Resultado |
|---|---|
| v3.4.1 · GitHub Actions #15 (commit `638f82f`) | **192 passed**, 0 saltadas |
| v3.4.2 · entorno de armado, con PostgreSQL 16 real | **194 passed**, 0 saltadas (2 nuevas: `test_RF36_si_meta_pide_redirect_uri_se_reintenta_con_redirect_uri_vacio`, `test_RF36_si_la_ventana_se_cierra_sin_registro_el_panel_lo_explica`) |
| v3.4.2 · GitHub Actions (commit `649bad1`) | En verde (09/11/2026) |

## v3.4.1: la conexión no depende del aviso de Meta (09/11/2026)

| Entorno | Resultado |
|---|---|
| v3.4 · GitHub Actions #14 (commit `f7fa0fe`) | **189 passed**, 0 saltadas |
| v3.4.1 · entorno de armado, con PostgreSQL 16 real | **192 passed**, 0 saltadas (3 nuevas) |
| v3.4.1 · GitHub Actions #15 (commit `638f82f`) | **192 passed**, 0 saltadas (09/11/2026) |

| Requisito | Tests nuevos (`test_coexistencia.py`) |
|---|---|
| BOT-RF-36 | `test_RF36_si_meta_no_manda_el_id_de_la_cuenta_el_bot_la_busca_con_el_token`, `test_RF36_sin_cuenta_en_el_token_no_cambia_nada_y_la_actividad_dice_lo_que_aviso_meta`, `test_RF36_registro_lee_las_cuentas_del_token` |

## v3.4: coexistencia del número del negocio (09/11/2026)

| Entorno | Resultado |
|---|---|
| v3.3.1 · GitHub Actions #13 (commit `5c40504`) | **175 passed**, 0 saltadas |
| v3.4 · entorno de armado, con PostgreSQL 16 real | **189 passed**, 0 saltadas (14 nuevas en `tests/test_coexistencia.py`) |
| v3.4 · pantalla WhatsApp Business del negocio a 390 px (Playwright) | Sin desplazamiento horizontal, sin errores en la consola |
| v3.4 · GitHub Actions #14 (commit `f7fa0fe`) | **189 passed**, 0 saltadas (09/11/2026) |

| Requisito | Tests (`test_coexistencia.py`) |
|---|---|
| BOT-RF-36 | `test_RF36_registro_canjea_el_codigo_sincroniza_y_nunca_registra_el_numero`, `test_RF36_conectar_cambia_al_numero_del_negocio_y_sincroniza_en_orden`, `test_RF36_si_el_numero_no_esta_en_la_app_o_falla_el_codigo_no_cambia_nada`, `test_RF36_volver_al_numero_de_prueba`, `test_RF36_la_pantalla_pide_sesion_y_carga_meta_solo_ahi`, `test_RF36_sin_sesion_no_se_ve_ni_se_conecta`, `test_RF36_el_id_de_la_configuracion_son_solo_numeros` |
| BOT-RF-37 | `test_RF37_extrae_lo_que_el_negocio_escribe_desde_el_celular`, `test_RF37_si_la_duena_responde_a_mano_el_bot_se_calla_en_ese_chat`, `test_RF37_webhook_con_un_eco_firmado_pausa_el_chat` |
| BOT-RF-38 | `test_RF38_avisos_de_historial_contactos_y_cuenta`, `test_RF38_la_actividad_cuenta_el_historial_y_avisa_la_desconexion` |
| BOT-RF-39 | `test_RF39_cada_sincronizacion_una_vez_en_orden_y_dentro_de_24_horas`, `test_RF39_pasadas_24_horas_no_se_pide_la_sincronizacion` |

**Lo que no se prueba automáticamente:** la ventana de Meta (el SDK, el QR y el mensaje que avisa el fin del registro) y las respuestas reales de la Graph API: las pruebas usan dobles con la forma que da la documentación de Meta del 09/11/2026. La primera conexión real se hace desde el panel, con la empresa en prueba.

## v3.3.1: revisión de seguridad de la v3.3 (09/11/2026)

| Entorno | Resultado |
|---|---|
| v3.3 tal como está en GitHub (commit `2293994`) · GitHub Actions #12 | **165 passed**, 0 saltadas |
| v3.3 · entorno de armado, con PostgreSQL 16 real | **165 passed** (punto de partida) |
| v3.3.1 · entorno de armado, con PostgreSQL 16 real | **175 passed**, 0 saltadas (10 pruebas nuevas y 1 corregida) |
| Las pruebas nuevas contra el código de la v3.3 | **11 fallan**: cada una muestra un problema real que la v3.3.1 corrige |
| v3.3.1 · GitHub Actions #13 (commit `5c40504`) | **175 passed**, 0 saltadas (09/11/2026) |

| Requisito | Tests nuevos o cambiados |
|---|---|
| BOT-RF-12 | `test_RF12_el_webhook_ignora_los_mensajes_de_otra_pagina_u_otro_instagram`, `test_RF12_reglas_separan_los_avisos_de_cada_cuenta` (`test_canales.py`) |
| BOT-RF-14 | `test_RF14_el_bloqueo_no_se_salta_cambiando_x_forwarded_for`, `test_RF14_en_render_cuenta_la_ip_que_pone_cloudflare` (`test_panel.py`) |
| BOT-RF-146 (`test_encargos.py`) | `test_RF146_le_escribe_y_cuando_contesta_sigue_el_bot_y_ella_se_entera`, `test_RF146_solo_a_quien_busco_y_una_vez_por_pedido`, `test_RF146_pasadas_24_horas_se_lo_deja_listo_para_mandarlo_ella`, `test_RF146_con_la_plantilla_aprobada_ella_elige_si_se_paga`, `test_RF146_no_le_escribe_a_la_familia_ni_inventa_precios`, `test_RF146_a_un_contacto_guardado_en_el_celular_tambien_lo_atiende`, `test_RF146_si_whatsapp_no_lo_entrega_se_le_dice`, `test_RF146_ver_conversacion_y_callar_de_verdad`, `test_RF146_una_plantilla_sin_pago_no_se_promete`, `test_RF146_seguir_tambien_vale_para_quien_dice_que_ya_es_paciente`, `test_RF146_varios_mensajes_seguidos_avisan_una_vez`, `test_RF146_la_plantilla_guarda_el_id_para_saber_si_llego`, `test_RF146_si_ella_manda_el_mensaje_listo_desde_su_celular_sigue_el_bot`, `test_RF146_si_le_escribe_otra_cosa_la_atiende_ella`, `test_RF146_sin_elegir_no_se_paga` |
| BOT-RF-147 (`test_encargos.py`) | `test_RF147_si_no_responde_le_recuerda_una_sola_vez`, `test_RF147_no_le_recuerda_si_ya_no_hace_falta`, `test_RF147_tambien_si_le_escribio_ella_a_mano`, `test_RF147_de_dia_y_antes_de_que_whatsapp_cierre`, `test_RF147_un_recordatorio_a_tres_dias_sale_y_se_le_sigue_contestando` |
| BOT-RF-148 (`test_encargos.py`, `test_ordenes.py`) | `test_RF148_desde_la_persona_en_avisos_sigue_en_la_lista_y_se_ve_que_va`, `test_RF148_el_cuadro_esta_en_todas_las_pantallas_de_la_persona`, `test_RF148_pasadas_24_horas_sale_el_boton_con_el_mensaje`, `test_RF148_un_pedido_corto_no_se_confunde_con_una_respuesta`, `test_RF148_dos_sesiones_y_cobre_200_sigue_siendo_una_respuesta`, `test_RF148_desde_su_propio_chat_de_whatsapp_tambien_hace` |
| BOT-RF-149 (`test_tandas.py`) | `test_RF149_lee_la_charla_de_cada_pendiente`, `test_RF149_deja_afuera_a_quien_no_corresponde`, `test_RF149_preparar_no_manda_nada_y_no_se_manda_en_el_mismo_mensaje`, `test_RF149_de_a_varios_se_suman_y_uno_se_puede_cambiar`, `test_RF149_un_precio_inventado_no_entra`, `test_RF149_se_entiende_que_es_un_pedido`, `test_RF149_sin_saludo_no_se_come_el_mensaje` |
| BOT-RF-150 (`test_tandas.py`) | `test_RF150_con_su_si_salen_y_cuando_contestan_sigue_el_bot`, `test_RF150_por_voz_puede_dejar_a_alguien_afuera`, `test_RF150_a_quien_escribio_mientras_tanto_no_se_le_manda`, `test_RF150_de_noche_no_salen`, `test_RF150_si_el_servidor_se_reinicia_sigue_sin_repetir`, `test_RF150_pasadas_24_horas_y_si_elige_pagar_va_la_plantilla_sin_saludar_dos_veces`, `test_RF150_si_meta_rechaza_varios_hay_un_solo_aviso`, `test_RF150_la_pantalla_los_muestra_y_salen_solo_los_marcados`, `test_RF150_el_saludo_es_el_de_la_hora_en_que_sale`, `test_RF150_lo_que_whatsapp_rechaza_queda_listo_para_ella`, `test_RF150_los_que_manda_ella_salen_de_la_lista_al_mandarlos`, `test_RF150_en_la_pantalla_elige_mandarlo_ella_o_que_lo_mande_el_bot`, `test_RF150_si_se_hace_de_noche_los_que_faltan_salen_a_la_manana`, `test_RF150_la_tarea_de_fondo_sigue_la_tanda_cortada`, `test_RF150_sumar_a_otro_no_borra_lo_que_paso_con_el_primero`, `test_RF150_la_que_habla_de_dinero_es_solo_de_la_duena` |
| BOT-RF-151 (`test_seguimiento_pendientes.py`) | `test_RF151_el_que_manda_ella_queda_enviado_y_sigue_el_bot`, `test_RF151_si_le_escribe_otra_cosa_ese_mensaje_ya_no_hace_falta`, `test_RF151_lo_ya_enviado_no_se_ofrece_de_nuevo`, `test_RF151_nunca_paga_por_uno_que_se_ofrecio_gratis`, `test_RF151_la_pantalla_tiene_mandar_y_enviado`, `test_RF151_el_mensaje_va_a_nombre_de_ella_y_busca_la_reserva` |
| BOT-RF-152 (`test_seguimiento_pendientes.py`) | `test_RF152_sale_de_pendientes_y_si_vuelve_a_escribir_el_bot_contesta`, `test_RF152_se_cancela_el_recordatorio_y_lo_que_el_bot_iba_a_contestar`, `test_RF152_libera_la_cita_sin_confirmar_sin_escribirle`, `test_RF152_con_una_cita_confirmada_no_se_puede`, `test_RF152_el_boton_esta_en_pendientes_y_en_los_mensajes` |
| BOT-RF-153 (`test_seguimiento_pendientes.py`) | `test_RF153_un_comentario_lo_pasa_a_en_comunicacion_y_si_contesta_vuelve`, `test_RF153_guardar_el_mismo_comentario_o_borrarlo_no_cuenta`, `test_RF153_una_cita_por_confirmar_con_comentario_tambien_pasa`, `test_RF153_lo_que_manda_el_bot_por_ella_tambien_y_si_no_llega_vuelve`, `test_RF153_primero_el_ultimo_que_escribio`, `test_RF153_contactar_a_todos_no_toca_a_quien_ya_esta_en_comunicacion`, `test_RF153_se_guarda_cuando_escribio_la_persona` |
| BOT-RF-20 | `test_RF20_las_paginas_legales_nombran_messenger_e_instagram_si_estan_conectados`, `test_RF20_el_admin_borra_un_chat_de_messenger_con_la_cuenta_del_aviso` (`test_canales.py`) |
| BOT-RF-33 | `test_RF33_si_falla_la_conexion_el_token_de_la_pagina_no_queda_en_los_registros`, `test_RF33_la_ventana_de_24_horas_se_explica_bien_y_no_como_falta_de_permiso`, `test_RF33_si_meta_no_acepta_la_respuesta_la_actividad_dice_por_que`, `test_RF33_solo_se_bajan_archivos_de_los_servidores_de_meta`; cambiada: `test_RF33_mensajeria_manda_cada_destino_por_su_canal_y_parte_los_textos_largos` (el token va en la cabecera) |

**Revisado y sin cambios:** firma del webhook (`X-Hub-Signature-256` con el App Secret de cada empresa, comparación de tiempo constante, sin secreto se rechaza); llaves cifradas con Fernet y la `CLAVE_MAESTRA`, enmascaradas en pantalla; CSRF en todos los formularios del panel, del negocio y del alta; sesiones `HttpOnly`, `SameSite=Lax` y `Secure` en Render; cabeceras de seguridad (CSP, `X-Frame-Options`); aislamiento del panel del negocio (cada consulta usa la empresa del usuario); archivos servidos por su tipo real y aislados; SQL siempre con parámetros.

**Queda anotado, sin cambiar:** las llamadas de la pantalla Canales a Meta (`debug_token`, páginas, suscripciones) siguen mandando los tokens como parámetro, como pide la API para `debug_token`; no se registran si fallan. El candidato de prueba de Messenger e Instagram se guarda leyendo la empresa al llegar el mensaje: si justo en ese momento se cambia algo en Canales, puede perderse ese cambio (es raro y se vuelve a hacer).

## v3.3: Messenger e Instagram (09/11/2026)

| Entorno | Resultado |
|---|---|
| v3.3 · entorno de armado, con PostgreSQL 16 real | **165 passed**, 0 saltadas (18 nuevas en `tests/test_canales.py`) |
| v3.3 · pantalla Canales a 390 px de ancho (Playwright) | Sin desplazamiento horizontal |
| v3.3 · GitHub Actions #12 (commit `2293994`) | **165 passed**, 0 saltadas (09/11/2026) |

| Requisito | Tests |
|---|---|
| BOT-RF-32 | `test_RF32_extrae_mensajes_de_messenger_e_ignora_ecos`, `test_RF32_extrae_mensajes_de_instagram_y_no_los_propios`, `test_RF32_webhook_de_messenger_firmado_se_atiende` |
| BOT-RF-33 | `test_RF33_messenger_conectado_responde_por_su_canal_sin_agenda`, `test_RF33_derivar_desde_instagram_avisa_al_dueno_por_whatsapp`, `test_RF33_mensajeria_manda_cada_destino_por_su_canal_y_parte_los_textos_largos` |
| BOT-RF-34 | `test_RF34_en_prueba_solo_responde_a_las_cuentas_de_prueba`, `test_RF34_panel_enciende_apaga_y_marca_cuentas_de_prueba` |
| BOT-RF-35 | `test_RF35_panel_busca_las_paginas_y_conecta_messenger_e_instagram`, `test_RF35_conector_revisa_permisos_y_trae_paginas_con_instagram`, `test_RF35_verificar_todo_revisa_la_pagina_conectada_sin_bloquear_whatsapp` |

No se prueba contra Meta de verdad: las llamadas a la Graph API se reemplazan por dobles. La primera conexión real se hace desde la pantalla Canales.

## v3.2: listo para sumar empresas (08/11/2026)

| Corrida | Resultado |
|---|---|
| v3.1.1 tal como está en GitHub (punto de partida) | **144 passed** con PostgreSQL |
| v3.2 · entorno de armado, sin base | **130 passed, 17 skipped** |
| v3.2 · entorno de armado, con PostgreSQL 16 real | **147 passed**, 0 saltadas |
| v3.2 · GitHub Actions (setup-python@v6, upload-artifact@v5, ubuntu-24.04) | **Pendiente:** confirmar que el CI sale en verde y sin avisos de Node.js 20 |

| Requisito | Tests (`test_panel.py`) |
|---|---|
| BOT-RF-17 | `test_RF17_si_el_saldo_alcanza_para_anos_no_muestra_una_fecha_enganosa` (y la fecha con año en `test_RF17_el_detalle_muestra_cuantos_dias_de_credito_quedan`) |
| BOT-RF-31 | `test_RF31_la_puesta_en_marcha_dice_que_falta_y_se_completa_paso_a_paso`, `test_RF31_el_alta_trae_las_direcciones_para_publicar_la_app` |
