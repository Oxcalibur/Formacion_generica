import streamlit as st
import pandas as pd
import os
import uuid
from localization import get_text, TRANSLATIONS
from config import CLIENT_CONFIG, SECURITY_CONFIG, apply_custom_styles
from logic import (
    get_current_belt, get_next_belt_data, generate_quiz_questions, evaluate_quiz, 
    get_chat_response, load_knowledge_base, generate_dynamic_topics, 
    calculate_roi_metrics, CalculadoraROI, graficar_break_even, graficar_evolucion_roi, 
    graficar_impacto_aprendizaje, log_user_prompt, update_prompt_feedback, get_logged_prompts, analyze_prompt_patterns, graficar_patrones_prompts, 
    calculate_historical_improvement_rate, load_multimedia_resources, extract_ephemeral_document, generate_pdf_bytes,
    get_default_session_profile, aplicar_motor_a_perfil, reset_case_state, split_profile_layers
)
from specialists import format_specialists_badge
from auth import get_auth_manager
from componentes_ui import hybrid_chat_input, render_investment_simulator, DEFAULT_SIMULATOR_PARAMS

auth_manager = get_auth_manager()

# --- Configuración de Página ---
st.set_page_config(page_title=get_text("app_title"), page_icon="⚖️")
apply_custom_styles()

# --- Inicialización de Estado ---
if "user_role" not in st.session_state:
    st.session_state.user_role = "Propietario / Inversor"
if "score" not in st.session_state:
    st.session_state.score = 0
if "active_sessions" not in st.session_state:
    st.session_state.active_sessions = 0
if "language" not in st.session_state:
    st.session_state.language = "es"
if "session_interaction_recorded" not in st.session_state:
    st.session_state.session_interaction_recorded = False
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "quiz_active" not in st.session_state:
    st.session_state.quiz_active = False
if "current_questions" not in st.session_state:
    st.session_state.current_questions = []
if "knowledge_base" not in st.session_state or not st.session_state.knowledge_base:
    # Cargar documentos al inicio de la sesión
    kb_path = CLIENT_CONFIG.get("knowledge_base_folder", "knowledge_base")
    # Asegurar ruta absoluta para evitar errores de contexto tras el login
    if not os.path.isabs(kb_path):
        kb_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), kb_path)
    st.session_state.knowledge_base = load_knowledge_base(kb_path)
if "dynamic_topics" not in st.session_state:
    st.session_state.dynamic_topics = []
if "ephemeral_doc" not in st.session_state:
    st.session_state.ephemeral_doc = None
if "doc_uploader_key" not in st.session_state:
    st.session_state.doc_uploader_key = 0
if "chat_session_id" not in st.session_state:
    st.session_state.chat_session_id = uuid.uuid4().hex[:8]
if "user_profile_memory" not in st.session_state:
    st.session_state.user_profile_memory = get_default_session_profile()
if "last_simulator_params" not in st.session_state:
    st.session_state.last_simulator_params = None
if "standalone_simulator_params" not in st.session_state:
    st.session_state.standalone_simulator_params = dict(DEFAULT_SIMULATOR_PARAMS)

# --- Control de Acceso (Login) ---
if SECURITY_CONFIG.get("enable_auth", False):
    if "logged_in" not in st.session_state:
        st.session_state.logged_in = False
        
    if not st.session_state.logged_in:
        st.title(get_text("login_title"))
        with st.form("login_form"):
            u = st.text_input(get_text("login_user"))
            p = st.text_input(get_text("login_password"), type="password")
            if st.form_submit_button(get_text("login_button")):
                if auth_manager.authenticate(u, p):
                    st.session_state.logged_in = True
                    st.session_state.username = u
                    user_data = auth_manager.get_user_profile(u) # Cargar datos guardados
                    st.session_state.score = user_data["score"]
                    st.session_state.active_sessions = user_data["active_sessions"]
                    st.session_state.user_role = user_data["job_role"]
                    st.session_state.language = user_data["language"]
                    st.rerun()
                else:
                    st.error("Credenciales incorrectas")
        st.stop() # Detiene la ejecución si no está logueado

# --- Sidebar: Perfil y Navegación ---
with st.sidebar:
    if os.path.exists(CLIENT_CONFIG.get("logo_path", "")):
        st.image(CLIENT_CONFIG["logo_path"], width=100)
    else:
        st.warning("⚠️ Logo no encontrado en images/logo.png")
    st.title(CLIENT_CONFIG["client_name"])
    
    if st.session_state.get("logged_in"):
        st.caption(f"{get_text('login_user')}: {st.session_state.username}")
        
        # Selector de idioma (con fallback seguro si el usuario tiene celda vacía/NaN en Sheets)
        lang_keys = list(TRANSLATIONS.keys())
        safe_lang = str(st.session_state.get("language") or "es").strip().lower()
        if safe_lang not in TRANSLATIONS:
            safe_lang = "es"
            st.session_state.language = "es"
        selected_lang_index = lang_keys.index(safe_lang)
        new_lang = st.selectbox(
            get_text("language_selector_label"), 
            options=lang_keys, 
            format_func=lambda lang: {"es": "Español", "en": "English"}.get(lang, lang),
            index=selected_lang_index
        )
        if new_lang != st.session_state.language:
            st.session_state.language = new_lang
            auth_manager.update_user_language(st.session_state.username, new_lang)
            st.rerun()

        with st.expander(get_text("sidebar_role_expander")):
            current_role = st.session_state.get("user_role", "Propietario / Inversor")
            new_role = st.text_input(get_text("sidebar_role_input"), value=current_role)
            if st.button(get_text("sidebar_role_button")):
                if auth_manager.update_user_job_role(st.session_state.username, new_role):
                    st.session_state.user_role = new_role
                    st.rerun()

        with st.expander(get_text("sidebar_password_expander")):
            with st.form("change_pass_form_sidebar"):
                new_pass = st.text_input(get_text("sidebar_password_new"), type="password")
                confirm_pass = st.text_input(get_text("sidebar_password_confirm"), type="password")
                if st.form_submit_button(get_text("sidebar_password_update_button")):
                    if new_pass and new_pass == confirm_pass:
                        success, msg = auth_manager.change_password(st.session_state.username, new_pass)
                        if success: st.success(msg)
                        else: st.error(msg)
                    else:
                        st.error(get_text("sidebar_password_mismatch"))

        if st.button(get_text("sidebar_logout_button")):
            # Limpiar variables de sesión para asegurar que el próximo usuario cargue datos limpios
            keys_to_reset = ["logged_in", "username", "score", "active_sessions", "chat_history", 
                             "quiz_active", "current_questions", "session_interaction_recorded", "user_role", "language",
                             "ephemeral_doc", "doc_uploader_key", "chat_session_id", "user_profile_memory"]
            for key in keys_to_reset:
                if key in st.session_state:
                    del st.session_state[key]
            st.rerun()
            
    # Indicador de estado de la Base de Conocimiento
    if st.session_state.get("knowledge_base"):
        st.success(get_text("sidebar_kb_connected"))
    else:
        st.warning(get_text("sidebar_kb_empty"))

    # Perfilado rápido opcional desde el turno 1 (sin asunciones por defecto)
    with st.expander(get_text("sidebar_quick_profile_title"), expanded=False):
        st.caption("Opcional: define tu perfil base para respuestas directas desde el primer mensaje.")
        qp_titularidad = st.selectbox(
            "Titularidad",
            ["Sin definir", "Persona física", "Sociedad / Empresa (SL/SA)", "Comunidad de bienes"],
            key=f"qp_tit_{st.session_state.chat_session_id}",
        )
        qp_viviendas = st.selectbox(
            "Viviendas residenciales en toda España (incl. habitual)",
            ["Sin definir", "1 a 4", "5 a 10", "11 o más"],
            key=f"qp_viv_{st.session_state.chat_session_id}",
        )
        qp_m2 = st.selectbox(
            "Superficie construida residencial total en España (sin garajes/trasteros/locales)",
            ["Sin definir", "Hasta 1.500 m²", "Más de 1.500 m²"],
            key=f"qp_m2_{st.session_state.chat_session_id}",
        )
        qp_ccaa = st.selectbox(
            "CCAA del inmueble",
            [
                "Sin definir", "Andalucía", "Aragón", "Asturias", "Canarias", "Cantabria",
                "Castilla-La Mancha", "Castilla y León", "Cataluña", "Comunidad de Madrid",
                "Comunidad Valenciana", "Extremadura", "Galicia", "Illes Balears", "La Rioja",
                "Navarra", "País Vasco", "Región de Murcia", "Ceuta / Melilla",
            ],
            key=f"qp_ccaa_{st.session_state.chat_session_id}",
        )
        qp_residente = st.selectbox(
            "Residencia fiscal",
            ["Sin definir", "Residente en España", "No residente (extranjero)"],
            key=f"qp_res_{st.session_state.chat_session_id}",
        )

        # Sincronizar selecciones explícitas en los campos atómicos y recalcular con el motor determinista
        mem = st.session_state.user_profile_memory
        tit_map = {
            "Persona física": "persona_fisica",
            "Sociedad / Empresa (SL/SA)": "persona_juridica",
            "Comunidad de bienes": "comunidad_bienes",
        }
        if qp_titularidad in tit_map:
            mem["titularidad"] = tit_map[qp_titularidad]
        if qp_ccaa != "Sin definir":
            mem["ubicacion_inmueble_ccaa"] = qp_ccaa
        if qp_residente == "Residente en España":
            mem["no_residente"] = False
        elif qp_residente == "No residente (extranjero)":
            mem["no_residente"] = True
        if qp_viviendas == "1 a 4" and mem.get("viviendas_total_espana") is None:
            mem["viviendas_total_espana"] = 2
        elif qp_viviendas == "5 a 10" and mem.get("viviendas_total_espana") is None:
            mem["viviendas_total_espana"] = 5
        elif qp_viviendas == "11 o más":
            mem["viviendas_total_espana"] = 11
        if qp_m2 == "Hasta 1.500 m²":
            mem["supera_1500_m2"] = False
        elif qp_m2 == "Más de 1.500 m²":
            mem["supera_1500_m2"] = True

        mem_eval, motor_info = aplicar_motor_a_perfil(mem)
        st.session_state.user_profile_memory = mem_eval

    # Memoria de sesión en 2 capas (Perfil persistente vs. Caso actual)
    mem_profile, motor_info = aplicar_motor_a_perfil(st.session_state.get("user_profile_memory", {}))
    st.session_state.user_profile_memory = mem_profile
    perfil_layer, caso_layer = split_profile_layers(mem_profile)
    filled_user = {k: v for k, v in perfil_layer.items() if v is not None and v != [] and v != ""}
    filled_case = {k: v for k, v in caso_layer.items() if v is not None and v != [] and v != ""}

    if filled_user or filled_case:
        with st.expander(get_text("sidebar_profile_memory_expander"), expanded=True):
            user_labels = {
                "arquetipo_detectado": "Arquetipo (validado)",
                "titularidad": "Titularidad",
                "no_residente": "No residente",
                "residencia_fiscal_ccaa": "Residencia fiscal",
                "gran_tenedor": "Gran tenedor (Ley 12/2023)",
                "viviendas_total_espana": "Viviendas en España",
                "viviendas_en_zona_tensionada": "Viviendas en zona tensionada",
                "superficie_residencial_m2": "Superficie residencial (m²)",
                "supera_1500_m2": "Supera 1.500 m²",
                "tiene_copropiedad": "Copropiedad / proindiviso",
            }
            case_labels = {
                "ubicacion_inmueble_ccaa": "CCAA inmueble",
                "municipio_inmueble": "Municipio",
                "zona_tensionada": "Zona tensionada",
                "modalidad_alquiler": "Modalidad",
                "fecha_inicio_contrato": "Inicio contrato",
            }
            if filled_user:
                st.markdown("**👤 Perfil del usuario (persistente):**")
                for key, label in user_labels.items():
                    if key in filled_user:
                        val = filled_user[key]
                        if isinstance(val, bool):
                            val = "Sí" if val else "No"
                        st.markdown(f"- **{label}:** `{val}`")
                if filled_user.get("hechos_perfil"):
                    for h in filled_user["hechos_perfil"][-4:]:
                        st.markdown(f"  - {h}")
                if motor_info.get("gran_tenedor") is None and filled_case.get("zona_tensionada") is True:
                    st.caption("⏳ Gran tenedor: pendiente de validar todos los umbrales legales (viviendas y 1.500 m²).")

            if filled_case:
                st.markdown("**🏠 Caso actual (este inmueble/operación):**")
                if filled_case.get("especialistas_activos"):
                    st.caption(f"Especialista: {format_specialists_badge(filled_case['especialistas_activos'])}")
                for key, label in case_labels.items():
                    if key in filled_case:
                        val = filled_case[key]
                        if isinstance(val, bool):
                            val = "Sí" if val else "No"
                        st.markdown(f"- **{label}:** `{val}`")
                if filled_case.get("hechos_caso"):
                    for h in filled_case["hechos_caso"][-5:]:
                        st.markdown(f"  - {h}")
    
    st.divider()
    
    # Estado del Cinturón
    belt = get_current_belt(st.session_state.score)
    progress_data = get_next_belt_data(st.session_state.score)
    
    st.markdown(f"### {get_text('sidebar_level_title')}")
    st.markdown(f"**{belt['name']}**")
    st.progress(min(1.0, st.session_state.score / (belt['threshold'] + 200))) # Barra de progreso visual
    st.caption(f"{get_text('sidebar_points')}: {st.session_state.score} | {get_text('sidebar_sessions')}: {st.session_state.active_sessions}")
    st.progress(min(1.0, max(0.0, progress_data["progress"]))) # Barra de progreso visual
    
    if progress_data["progress"] < 1.0:
        st.caption(f"{get_text('sidebar_next_level')}: {progress_data['next_name']} ({st.session_state.score}/{progress_data['threshold']} pts)")
    else:
        st.caption(f"{get_text('sidebar_max_level')} ({st.session_state.score} pts)")
    
    st.divider()
    
    nav_options = [get_text("nav_assistant"), get_text("nav_simulator"), get_text("nav_dojo")]
    if st.session_state.get("username") == "admin":
        nav_options.append(get_text("nav_roi"))
        nav_options.append(get_text("nav_users"))
        nav_options.append(get_text("nav_prompts"))
    mode = st.radio(get_text("sidebar_title"), nav_options)

# --- Pantalla 1: Asistente Formativo (Chat) ---
if mode == get_text("nav_assistant"):
    st.header(get_text("assistant_welcome").format(user_role=st.session_state.user_role))
    st.caption(get_text("assistant_caption"))

    # Cargar recursos locales para poder recomendarlos
    kb_path = CLIENT_CONFIG.get("knowledge_base_folder", "knowledge_base")
    if not os.path.isabs(kb_path):
        kb_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), kb_path)
    local_resources = load_multimedia_resources(kb_path)
    if not local_resources and st.session_state.get("username") == "admin":
        st.info("💡 **Admin Tip:** Para habilitar recomendaciones de vídeos locales, actualiza `multimedia.csv` y `video_index.json` en la carpeta `knowledge_base`.", icon="ℹ️")

    # Inicializar conversación si está vacía
    if not st.session_state.chat_history:
        current_role = st.session_state.get("user_role", "Propietario / Inversor")
        welcome_msg = get_text("assistant_welcome_msg").format(
            client_name=CLIENT_CONFIG['client_name'],
            user_role=current_role
        )
        st.session_state.chat_history.append({"role": "assistant", "content": welcome_msg})

    # Mostrar historial
    for msg_idx, msg in enumerate(st.session_state.chat_history):
        with st.chat_message(msg["role"]):
            if msg["role"] == "assistant" and msg.get("case_switched"):
                st.caption(get_text("case_switched_notice"))
            if msg["role"] == "assistant" and msg.get("specialists_badge"):
                st.caption(f"Especialista activo: **{msg['specialists_badge']}**")
            st.markdown(msg["content"])

            # Botones de descarga en PDF para documentos formales generados (contratos, burofax, anexos...)
            if msg.get("documents"):
                for doc_idx, doc in enumerate(msg["documents"]):
                    pdf_bytes = generate_pdf_bytes(doc.get("title", "Documento Legal"), doc.get("content", ""))
                    st.download_button(
                        label=get_text("doc_download_pdf_button").format(title=doc.get("title", "Documento")),
                        data=pdf_bytes,
                        file_name=doc.get("filename", "documento_legal.pdf"),
                        mime="application/pdf",
                        key=f"dl_doc_{msg_idx}_{doc_idx}",
                    )
            elif msg["role"] == "assistant" and msg_idx > 0 and len(msg.get("content", "")) > 250:
                # Opción secundaria para descargar cualquier respuesta jurídica completa en PDF
                pdf_bytes = generate_pdf_bytes("Orientacion_Legal_Inmobiliaria", msg.get("content", ""))
                st.download_button(
                    label=get_text("response_download_pdf_button"),
                    data=pdf_bytes,
                    file_name=f"orientacion_legal_{msg_idx}.pdf",
                    mime="application/pdf",
                    key=f"dl_resp_{msg_idx}",
                )

            # Revisa si hay recomendaciones en el mensaje y las muestra
            if msg.get("recommendations"):
                st.markdown("--- \n**Recursos recomendados:**")
                for rec in msg["recommendations"]:
                    st.markdown(f"- **[{rec.get('title', 'Recurso')}]({rec.get('url', '#')})**: {rec.get('reason', 'Recomendado para profundizar en el tema.')}")

            # Simulador interactivo en tiempo real (barras deslizantes 0 ms) si el turno analizó una inversión numérica
            if msg.get("simulator"):
                with st.expander(get_text("simulator_chat_expander"), expanded=True):
                    render_investment_simulator(msg["simulator"], height=880)

            # Mostrar fuentes web oficiales/externas consultadas por Grounding si existieron
            if msg.get("web_sources"):
                with st.expander(f"🌐 Fuentes externas contrastadas ({len(msg['web_sources'])})", expanded=False):
                    for src in msg["web_sources"]:
                        st.markdown(f"- [{src.get('title', 'Fuente')}]({src.get('url', '#')})")

            # Valoración rápida 👍 / 👎 conectada a la auditoría QA semanal
            if msg["role"] == "assistant" and msg_idx > 0:
                saved_fb = msg.get("user_feedback")
                if saved_fb:
                    st.caption(f"Valoración registrada: **{saved_fb}**")
                else:
                    fb_col1, fb_col2, fb_col3 = st.columns([1.1, 1.4, 5.5])
                    ws_name = CLIENT_CONFIG.get("prompts_worksheet_name")
                    with fb_col1:
                        if st.button("👍 Útil", key=f"fb_up_{msg_idx}", use_container_width=True):
                            msg["user_feedback"] = "👍 Útil"
                            if CLIENT_CONFIG.get("log_prompts", False) and ws_name:
                                update_prompt_feedback(
                                    ws_name,
                                    st.session_state.chat_session_id,
                                    msg.get("log_timestamp", ""),
                                    "👍 Útil",
                                )
                            st.rerun()
                    with fb_col2:
                        if st.button("👎 Mejorable", key=f"fb_down_{msg_idx}", use_container_width=True):
                            msg["show_fb_comment"] = True
                            st.rerun()
                    if msg.get("show_fb_comment"):
                        fb_note = st.text_input(
                            "¿Qué faltó o qué mejorarías? (opcional, 1 línea)",
                            key=f"fb_note_input_{msg_idx}",
                            placeholder="Ej. faltó incluir el seguro de impago o citó una fecha antigua...",
                        )
                        if st.button("Enviar valoración 👎", key=f"fb_send_{msg_idx}"):
                            fb_str = f"👎 Mejorable: {fb_note.strip()}" if fb_note.strip() else "👎 Mejorable"
                            msg["user_feedback"] = fb_str
                            msg["show_fb_comment"] = False
                            if CLIENT_CONFIG.get("log_prompts", False) and ws_name:
                                update_prompt_feedback(
                                    ws_name,
                                    st.session_state.chat_session_id,
                                    msg.get("log_timestamp", ""),
                                    fb_str,
                                )
                            st.rerun()

    # Panel siempre visible justo encima del chat para adjuntar documento temporal (solo en memoria)
    with st.container(border=True):
        col_title, col_export, col_case, col_new = st.columns([2.8, 1.15, 1.15, 1.2])
        with col_title:
            st.markdown(f"**{get_text('doc_uploader_title')}**")
            st.caption(get_text("doc_privacy_note"))
        with col_export:
            if len(st.session_state.chat_history) > 1:
                transcript_lines = [
                    f"Conversación QA (Sesión: {st.session_state.chat_session_id})",
                    "=" * 50,
                    "",
                ]
                for m in st.session_state.chat_history:
                    speaker = "USUARIO" if m["role"] == "user" else "ASISTENTE"
                    transcript_lines.append(f"[{speaker}]\n{m['content']}\n")
                st.download_button(
                    label=get_text("export_chat_button"),
                    data="\n".join(transcript_lines).encode("utf-8"),
                    file_name=f"conversacion_{st.session_state.chat_session_id}.txt",
                    mime="text/plain",
                    use_container_width=True,
                    key=f"export_chat_{st.session_state.chat_session_id}",
                )
        with col_case:
            if len(st.session_state.chat_history) > 1:
                if st.button(get_text("doc_new_case_button"), use_container_width=True, help="Cambia de inmueble o tema limpiando el caso anterior pero manteniendo tu perfil base"):
                    st.session_state.ephemeral_doc = None
                    st.session_state.doc_uploader_key += 1
                    st.session_state.user_profile_memory = reset_case_state(
                        st.session_state.user_profile_memory,
                        case_start_idx=len(st.session_state.chat_history),
                    )
                    st.toast(get_text("case_switched_notice"))
                    st.rerun()
        with col_new:
            if st.button(get_text("doc_new_chat_button"), use_container_width=True):
                st.session_state.chat_history = []
                st.session_state.ephemeral_doc = None
                st.session_state.doc_uploader_key += 1
                st.session_state.chat_session_id = uuid.uuid4().hex[:8]
                st.session_state.user_profile_memory = get_default_session_profile()
                st.rerun()

        uploaded_file = st.file_uploader(
            get_text("doc_uploader_label"),
            type=["pdf", "docx", "txt", "md", "png", "jpg", "jpeg", "webp"],
            key=f"ephemeral_doc_uploader_{st.session_state.doc_uploader_key}",
            label_visibility="collapsed",
        )
        if uploaded_file is not None:
            current_doc = st.session_state.get("ephemeral_doc")
            file_sig = (uploaded_file.name, uploaded_file.size)
            if not current_doc or current_doc.get("_sig") != file_sig:
                parsed_doc = extract_ephemeral_document(uploaded_file)
                if parsed_doc.get("error"):
                    st.error(parsed_doc["error"])
                else:
                    parsed_doc["_sig"] = file_sig
                    st.session_state.ephemeral_doc = parsed_doc
        elif st.session_state.get("ephemeral_doc") is not None:
            # Si el usuario pulsa la 'X' del uploader, eliminar el documento de memoria al instante
            st.session_state.ephemeral_doc = None

        active_doc = st.session_state.get("ephemeral_doc")
        if active_doc:
            col_doc_info, col_doc_rm = st.columns([4, 1])
            with col_doc_info:
                st.success(get_text("doc_loaded_msg").format(name=active_doc["name"], summary=active_doc["summary"]))
            with col_doc_rm:
                if st.button(get_text("doc_remove_button"), use_container_width=True):
                    st.session_state.ephemeral_doc = None
                    st.session_state.doc_uploader_key += 1
                    st.rerun()

    # Input de usuario
    prompt_final = hybrid_chat_input(get_text("assistant_input_placeholder"))
    if prompt_final:
        # Registrar interacción si es la primera de la sesión
        if st.session_state.get("logged_in") and not st.session_state.session_interaction_recorded:
            auth_manager.update_user_progress(st.session_state.username, increment_session=True)
            st.session_state.active_sessions += 1
            st.session_state.session_interaction_recorded = True

        # Guardar y mostrar mensaje usuario
        st.session_state.chat_history.append({"role": "user", "content": prompt_final})

        # Generar respuesta
        with st.spinner(get_text("assistant_thinking")):
            # Prepara un historial limpio para la IA (sin recomendaciones previas para no contaminar contexto)
            clean_history = [{"role": m.get("role"), "content": m.get("content")} for m in st.session_state.chat_history]
            
            import json
            base_prompt = CLIENT_CONFIG["system_prompt"].replace(
                "{client_name}", CLIENT_CONFIG["client_name"]
            ).replace(
                "{language}", st.session_state.language
            ).replace(
                "{multimedia_index_placeholder}", json.dumps(local_resources, ensure_ascii=False) if local_resources else "[]"
            )
            current_role = st.session_state.get("user_role", "Propietario / Inversor")
            role_context = (
                f"\n\nCONTEXTO DE PERFIL EN LA PLATAFORMA (solo orientativo, NO asumir titularidad legal): {current_role}\n"
                "INSTRUCCIÓN CRÍTICA: CERO ASUNCIONES y SEPARACIÓN DE CASOS. Respeta estrictamente el especialista activado en este turno: "
                "no hagas preguntas irrelevantes en consultas operativas, no inventes tipos de interés ni plazos para refutar cálculos del usuario, "
                "no arrastres hechos de un inmueble anterior a otro nuevo, y nunca muestres rutas ni archivos internos (.md)."
            )
            full_prompt = base_prompt + role_context
            
            response_data = get_chat_response(
                clean_history, 
                prompt_final, 
                full_prompt, 
                knowledge_context=st.session_state.knowledge_base,
                multimedia_index=local_resources,
                kb_folder=kb_path,
                ephemeral_doc=st.session_state.get("ephemeral_doc"),
                session_profile=st.session_state.get("user_profile_memory"),
            )
            
            text_response = response_data.get("text", "No he podido generar una respuesta.")
            recommendations = response_data.get("recommendations", [])
            documents = response_data.get("documents", [])
            simulator_data = response_data.get("simulator")
            web_sources = response_data.get("web_sources", [])
            specialists_badge = response_data.get("specialists_badge", "")
            case_switched = bool(response_data.get("case_switched", False))
            if response_data.get("updated_profile"):
                st.session_state.user_profile_memory = response_data["updated_profile"]
            if simulator_data:
                st.session_state.last_simulator_params = simulator_data

        # Registrar turno completo (prompt + respuesta + session_id + arquetipo + especialistas + nombre de doc si aplica) en Google Sheets para QA
        logged_ts = ""
        if CLIENT_CONFIG.get("log_prompts", False):
            worksheet = CLIENT_CONFIG.get("prompts_worksheet_name")
            if worksheet:
                active_doc_obj = st.session_state.get("ephemeral_doc")
                doc_attached_label = active_doc_obj.get("name") if isinstance(active_doc_obj, dict) and active_doc_obj.get("name") else False
                logged_ts = log_user_prompt(
                    prompt_final,
                    worksheet,
                    st.session_state.user_role,
                    response_text=text_response,
                    session_id=st.session_state.chat_session_id,
                    doc_attached=doc_attached_label,
                    arquetipo=str(st.session_state.user_profile_memory.get("arquetipo_detectado") or ""),
                    username=st.session_state.get("username", "anonimo"),
                    especialistas=specialists_badge,
                ) or ""

        # Guardar la respuesta estructurada (texto + especialistas + recomendaciones + documentos PDF + simulador + fuentes web) en el historial
        st.session_state.chat_history.append({
            "role": "assistant",
            "content": text_response,
            "recommendations": recommendations,
            "documents": documents,
            "simulator": simulator_data,
            "web_sources": web_sources,
            "specialists_badge": specialists_badge,
            "case_switched": case_switched,
            "log_timestamp": logged_ts,
        })
        st.rerun()
# --- Pantalla 1B: Simulador Interactivo de Inversión ---
elif mode == get_text("nav_simulator"):
    st.header(get_text("simulator_header"))
    st.caption(get_text("simulator_caption"))

    preset_cols = st.columns(4)
    with preset_cols[0]:
        if st.session_state.get("last_simulator_params"):
            if st.button("💬 Último piso del chat", use_container_width=True):
                st.session_state.standalone_simulator_params = dict(st.session_state.last_simulator_params)
        else:
            st.button("💬 Último piso del chat", disabled=True, use_container_width=True, help="Analiza un piso en el chat para cargarlo aquí con un clic")
    with preset_cols[1]:
        if st.button("🎯 Ticket bajo (95k €)", use_container_width=True):
            st.session_state.standalone_simulator_params = {
                "titulo": "Escenario Ticket Bajo (ej. Huelva / Talavera / Jaén)",
                "precio_compra": 95000, "itp_pct": 7.0, "gastos_compra": 2200, "reforma": 8000,
                "ltv_pct": 70, "interes_pct": 3.2, "plazo_anos": 25,
                "renta_mensual": 650, "ibi_anual": 180, "comunidad_mensual": 40,
                "seguro_hogar": 200, "seguro_impago_pct": 4.5, "mantenimiento_pct": 5.0, "vacancia_pct": 5.0,
                "reduccion_irpf_pct": 50, "tipo_marginal_irpf_pct": 30, "pct_construccion": 70,
            }
    with preset_cols[2]:
        if st.button("🏙️ Patrimonial (230k €)", use_container_width=True):
            st.session_state.standalone_simulator_params = {
                "titulo": "Escenario Patrimonial (ej. Madrid / Alcalá / Málaga)",
                "precio_compra": 230000, "itp_pct": 6.0, "gastos_compra": 2500, "reforma": 0,
                "ltv_pct": 70, "interes_pct": 3.0, "plazo_anos": 30,
                "renta_mensual": 1150, "ibi_anual": 220, "comunidad_mensual": 55,
                "seguro_hogar": 250, "seguro_impago_pct": 4.5, "mantenimiento_pct": 5.0, "vacancia_pct": 5.0,
                "reduccion_irpf_pct": 50, "tipo_marginal_irpf_pct": 30, "pct_construccion": 70,
            }
    with preset_cols[3]:
        if st.button("💶 Al contado (sin hipoteca)", use_container_width=True):
            st.session_state.standalone_simulator_params = {
                "titulo": "Escenario Al Contado (0 % deuda)",
                "precio_compra": 150000, "itp_pct": 7.0, "gastos_compra": 2500, "reforma": 5000,
                "ltv_pct": 0, "interes_pct": 3.0, "plazo_anos": 30,
                "renta_mensual": 850, "ibi_anual": 220, "comunidad_mensual": 45,
                "seguro_hogar": 220, "seguro_impago_pct": 4.5, "mantenimiento_pct": 5.0, "vacancia_pct": 5.0,
                "reduccion_irpf_pct": 50, "tipo_marginal_irpf_pct": 30, "pct_construccion": 70,
            }

    render_investment_simulator(st.session_state.standalone_simulator_params, height=900)

# --- Pantalla 2: Dojo (Quiz) ---
elif mode == get_text("nav_dojo"):
    st.header(get_text("dojo_header"))
    st.markdown(get_text("dojo_caption").format(user_role=st.session_state.user_role))

    if not st.session_state.quiz_active:
        # Generar temas dinámicos si no existen
        if not st.session_state.dynamic_topics:
            if st.session_state.knowledge_base:
                with st.spinner(get_text("dojo_spinner_topics")):
                    st.session_state.dynamic_topics = generate_dynamic_topics(st.session_state.knowledge_base)
            else:
                st.session_state.dynamic_topics = [get_text("dojo_general_knowledge")]

        col1, col2 = st.columns(2)
        with col1:
            topic = st.selectbox(get_text("dojo_topic_label"), st.session_state.dynamic_topics)
        with col2:
            difficulty = st.select_slider(get_text("dojo_difficulty_label"), options=get_text("dojo_difficulty_levels"))
            
        if st.button(get_text("dojo_start_button")):
            with st.spinner(get_text("dojo_spinner_preparing")):
                questions = generate_quiz_questions(topic, difficulty, st.session_state.user_role, st.session_state.knowledge_base)
                if questions:
                    st.session_state.current_questions = questions
                    st.session_state.quiz_active = True
                    st.rerun()
    
    else:
        # Mostrar Formulario de Quiz
        with st.form("quiz_form"):
            user_answers = {}
            for i, q in enumerate(st.session_state.current_questions):
                st.subheader(get_text("dojo_question_header").format(i=i+1))
                st.write(q["question"])
                user_answers[i] = st.radio(
                    get_text("dojo_radio_label"), 
                    q["options"], 
                    key=f"q_{i}",
                    index=None
                )
                st.divider()
            
            submitted = st.form_submit_button(get_text("dojo_submit_button"))
            
        if submitted:
            # Validar que todo esté respondido
            if any(a is None for a in user_answers.values()):
                st.warning(get_text("dojo_warning_all_questions"))
            else:
                points, results = evaluate_quiz(st.session_state.current_questions, user_answers)
                st.session_state.score += points
                # Guardar progreso automáticamente
                if st.session_state.get("username"):
                    increment = not st.session_state.session_interaction_recorded
                    auth_manager.update_user_progress(st.session_state.username, score=st.session_state.score, increment_session=increment)
                    if increment:
                        st.session_state.active_sessions += 1
                        st.session_state.session_interaction_recorded = True
                st.session_state.quiz_active = False
                st.session_state.current_questions = [] # Limpiar
                
                # Mostrar resultados
                st.success(get_text("dojo_success").format(points=points))
                with st.expander(get_text("dojo_results_expander")):
                    for res in results:
                        color = "green" if res["is_correct"] else "red"
                        st.markdown(f":{color}[{res['question']}]")
                        st.write(f"{get_text('dojo_your_answer')} {res['user_answer']}")
                        if not res["is_correct"]:
                            st.write(f"{get_text('dojo_correct_answer')} {res['correct_answer']}")
                
                if st.button(get_text("dojo_back_button")):
                    st.rerun()

# --- Pantalla 3: ROI Dashboard (Admin) ---
elif mode == get_text("nav_roi"):
    st.header("💰 Calculadora de ROI - Olivia España")
    st.markdown("Análisis de impacto económico basado en adopción y evolución de conocimiento.")
    
    show_graphs = st.toggle("📊 Ver Informe Completo", value=False)
    
    roi_conf = CLIENT_CONFIG.get("roi_defaults", {"time_saved_hours": 0.25, "avg_hourly_cost": 50.0, "min_sessions": 10})
    
    # Parámetros Operativos
    col1, col2, col3 = st.columns(3)
    with col1:
        ts = st.number_input("Tiempo ahorrado por interacción (h)", value=float(roi_conf["time_saved_hours"]), step=0.05, format="%.2f", key="roi_time_input")
    with col2:
        ch = st.number_input("Coste hora promedio (€)", value=float(roi_conf["avg_hourly_cost"]), step=5.0, format="%.2f", key="roi_cost_input")
    with col3:
        threshold = st.number_input("Mín. sesiones para ROI", value=int(roi_conf["min_sessions"]), min_value=1, step=1, key="roi_threshold_input")
    
    # Parámetros Financieros (Proyección)
    c_inv, c_time, c_freq = st.columns(3)
    with c_inv:
        investment = st.number_input("Inversión Inicial (€)", value=5000.0, step=500.0)
    with c_time:
        months = st.number_input("Horizonte (Meses)", value=12, min_value=1, max_value=60)
    with c_freq:
        proj_freq = st.number_input("Sesiones/Mes (Est.)", value=4.0, step=0.5, help="Frecuencia estimada de uso mensual por usuario activo")
        
    metrics = calculate_roi_metrics(ts, ch, threshold)
    
    if metrics:
        st.divider()
        
        # --- RECALCULATION WITH ROUNDED VALUES FOR DISPLAY CONSISTENCY ---
        f_rounded = round(metrics.get('F', 0), 1)
        me_rounded = round(metrics.get('Me', 1.0), 2)
        me_avg_rounded = round(metrics.get('Me_avg', 1.0), 2)
        
        # Recalculate AH_op and Total_Value using the rounded display values
        ah_op_display = (metrics['N'] * metrics['P']) * (f_rounded * ts)
        total_value_display = (ah_op_display * me_avg_rounded) * ch
        # --- END RECALCULATION ---

        # 1. Ahorro Operativo
        st.subheader("1. Ahorro Operativo ($AH_{op}$)")
        st.latex(r"AH_{op} = (N \cdot P) \cdot (F \cdot T_s)")
        
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Usuarios (N)", metrics["N"])
        c2.metric("Tasa Part. (P)", f"{metrics['P']:.1%}", help=f"{metrics['active_count']} usuarios con >= {threshold} usos")
        c3.metric("Frecuencia (F)", f"{f_rounded:.1f}", help="Media de sesiones de usuarios activos")
        c4.metric("Ahorro Base", f"{ah_op_display:.1f} h")
        
        # 2. Multiplicador
        st.subheader("2. Multiplicador de Evolución ($M_e$)")
        st.latex(r"M_e = 1 + \left( \frac{\text{Nivel Actual} - 1}{\text{Nivel Máximo}} \right)")
        st.metric("Multiplicador Actual", f"x{me_rounded:.2f}", help="Nivel de eficiencia que tienen los usuarios HOY.")
        
        # 3. Total
        st.subheader("3. Valor Total Generado")
        st.latex(r"\text{Valor} = (AH_{op} \cdot M_{avg}) \cdot C_h")
        
        st.metric("Ahorro Económico Total", f"{total_value_display:,.2f} €", help=f"Calculado usando la eficiencia media histórica (x{me_avg_rounded}) para compensar la curva de aprendizaje.")
        
        if show_graphs:
            # --- PROYECCIÓN FINANCIERA ---
            st.divider()
            st.header("🚀 Proyección Financiera (Motor de ROI)")
            st.caption("Simulación basada en la evolución del aprendizaje de los usuarios.")
            
            # Cálculo de tasa sugerida basada en histórico
            suggested_rate = calculate_historical_improvement_rate(metrics["Me"], metrics["F"], proj_freq)
            suggested_rate_pct = suggested_rate * 100.0
            st.info(f"💡 **Dato Histórico:** Basado en el uso actual, tus usuarios mejoran su eficiencia un **{suggested_rate_pct:.1f}%** al mes.")
            
            # Input adicional para el modelo de aprendizaje (Preconfigurado con el dato histórico)
            default_rate = max(0.0, min(15.0, float(suggested_rate_pct)))
            tasa_mejora = st.slider("Tasa de Mejora Mensual (%)", 0.0, 15.0, default_rate, 0.1, help="Incremento lineal de eficiencia acumulado cada mes (Mes × Tasa)") / 100.0
            
            # Cálculo del nivel inicial basado en el multiplicador actual (Me)
            # Me va de 1.0 a 2.0 aprox. Mapeamos a nivel 1-10.
            nivel_inicial = (me_rounded - 1) * 10 # Usamos el valor redondeado y sin convertir a int
            if nivel_inicial < 0: nivel_inicial = 0.0
            
            # Instanciar Motor Lógico
            calculadora = CalculadoraROI(
                n_usuarios=metrics["N"],
                coste_hora=ch,
                inversion_inicial=investment,
                tiempo_ahorrado_mins=ts * 60,
                frecuencia_uso_mensual=proj_freq,
                tasa_adopcion_pct=metrics["P"], # Se mantiene la precisión para la proyección
                nivel_promedio_inicial=nivel_inicial,
                tasa_mejora_mensual=tasa_mejora
            )
            
            # Ejecutar Proyección
            datos_proyeccion = calculadora.proyectar_ahorro_temporal(int(months))
            df_proj = pd.DataFrame(datos_proyeccion)
            
            if not df_proj.empty:
                # 1. Gráfico de Break Even
                st.plotly_chart(graficar_break_even(df_proj), width="stretch")
                
                # KPI de Break Even
                if df_proj['break_even_alcanzado'].any():
                    mes_be = df_proj[df_proj['break_even_alcanzado']].iloc[0]['mes']
                    st.success(f"✅ **Punto de Equilibrio alcanzado en el mes {mes_be}**")
                else:
                    st.warning(f"⚠️ La inversión no se recupera en el horizonte de {months} meses.")

                # 2. Gráficos de Detalle (ROI e Impacto)
                c1, c2 = st.columns(2)
                with c1:
                    st.plotly_chart(graficar_evolucion_roi(df_proj), width="stretch")
                with c2:
                    st.plotly_chart(graficar_impacto_aprendizaje(df_proj), width="stretch")
                
                # Resumen Final
                total_saved = df_proj.iloc[-1]["ahorro_acumulado"]
                roi_final = df_proj.iloc[-1]["roi_perc"]
                st.metric("Ahorro Acumulado Final", f"{total_saved:,.2f} €", f"ROI Final {roi_final:.1f}%")

    else:
        st.warning("No hay datos de usuarios suficientes para calcular el ROI.")

# --- Pantalla 4: Gestión de Usuarios (Admin) ---
elif mode == get_text("nav_users"):
    tab_crear, tab_reset = st.tabs(["Crear Nuevo Usuario", "Resetear Contraseña"])
    
    with tab_crear:
        with st.form("admin_add_user"):
            new_u = st.text_input("Nombre de usuario")
            new_p = st.text_input("Contraseña inicial", type="password")
            new_role = st.selectbox("Rol", ["user", "admin"])
            if st.form_submit_button("Crear Usuario"):
                if new_u and new_p:
                    success, msg = auth_manager.add_user(new_u, new_p, new_role)
                    if success: st.success(msg)
                    else: st.error(msg)
                else:
                    st.error("Por favor completa todos los campos.")

    with tab_reset:
        users_list = auth_manager.get_all_users()
        user_to_edit = st.selectbox("Seleccionar Usuario", users_list)
        new_p_reset = st.text_input("Nueva Contraseña", type="password", key="admin_reset_pass")
        if st.button("Cambiar Contraseña"):
            success, msg = auth_manager.change_password(user_to_edit, new_p_reset)
            if success: st.success(msg)
            else: st.error(msg)

# --- Pantalla 5: Registro de Prompts (Admin) ---
elif mode == get_text("nav_prompts"):
    st.header("📋 Registro de Prompts")
    st.markdown("Visualización de las consultas realizadas por los usuarios (Anónimo).")
    
    with st.expander("📘 Guía Funcional: Ejemplo de Interpretación"):
        st.markdown("""
        ### Caso de Uso: Detección de Dudas Frecuentes en Arrendamientos Urbanos
        
        **1. La Situación (El Dato):**
        En el **Mapa de Inquietudes**, detectas que el bloque más grande es *"Actualización de Renta y Prórrogas"*, con preguntas recurrentes sobre *"Cómo aplicar el IRAV o el RDL 29/2026 a contratos firmados antes de octubre de 2026"*.
        
        **2. La Interpretación (El Insight):**
        El sistema te muestra qué cambios normativos generan mayor fricción práctica en los propietarios particulares.
        
        **3. La Decisión (El Valor):**
        Gracias al **Plan de Acción** generado por la IA, puedes añadir nuevas plantillas validadas en `03_Plantillas_Accionables` o guías prácticas actualizadas en `04_Datos_Volatiles_y_CCAA`.
        """)
    
    worksheet_name = CLIENT_CONFIG.get("prompts_worksheet_name")
    if worksheet_name:
        with st.spinner("Cargando registros..."):
            df_prompts = get_logged_prompts(worksheet_name)
        
        if not df_prompts.empty:
            if "timestamp" in df_prompts.columns:
                df_prompts["timestamp"] = pd.to_datetime(df_prompts["timestamp"])
                df_prompts = df_prompts.sort_values(by="timestamp", ascending=False)
            
            st.subheader("☁️ Análisis de Tendencias (IA)")
            st.markdown("Agrupación inteligente de inquietudes por temática.")
            
            # Botón para refrescar análisis (limpiar caché)
            if st.button("🔄 Refrescar Análisis IA"):
                if "patterns_cache" in st.session_state:
                    del st.session_state.patterns_cache
                st.rerun()

            if "patterns_cache" not in st.session_state:
                with st.spinner("Detectando patrones en las consultas..."):
                    # Preparamos la lista incluyendo el rol si existe para mejor contexto
                    if "role" in df_prompts.columns:
                        prompts_list = [f"[{row['role']}] {row['prompt']}" for _, row in df_prompts.dropna(subset=['prompt']).iterrows()]
                    else:
                        prompts_list = df_prompts["prompt"].dropna().tolist()
                    
                    st.session_state.patterns_cache = analyze_prompt_patterns(prompts_list)
            
            patterns = st.session_state.patterns_cache
            
            if patterns:
                # 1. Controles de Filtrado (Mueven el Mapa y el Plan)
                if "trend_filter" not in st.session_state:
                    st.session_state.trend_filter = "Global (Visión General)"

                current_filter = st.session_state.trend_filter

                def update_filter_from_combo():
                    st.session_state.trend_filter = st.session_state.combo_selection

                roles_detected = sorted(list(set(p.get('rol', 'General') for p in patterns)))
                topics_detected = sorted(list(set(p.get('tematica', 'Varios') for p in patterns)))
                
                # Generación Dinámica de Opciones (Simplificada para navegación fluida)
                # Mostramos siempre todas las opciones para evitar problemas de refresco o navegación
                base_options = ["Global (Visión General)"]
                dynamic_options = base_options + [f"Rol: {r}" for r in roles_detected] + [f"Tema: {t}" for t in topics_detected]
                
                col_sel, col_btn = st.columns([3, 1])
                
                # Asegurar que la selección actual esté en las opciones (por seguridad)
                if current_filter not in dynamic_options:
                    dynamic_options.append(current_filter)
                    
                try:
                    sel_index = dynamic_options.index(current_filter)
                except ValueError:
                    sel_index = 0

                with col_sel:
                    selection = st.selectbox(
                        "🔍 Filtrar Mapa y Plan por:", 
                        dynamic_options, 
                        index=sel_index,
                        key="combo_selection",
                        on_change=update_filter_from_combo
                    )

                # 2. Filtrar Datos (Sincronización)
                filtered_patterns = patterns
                if selection.startswith("Rol: "):
                    role_key = selection.replace("Rol: ", "")
                    filtered_patterns = [p for p in patterns if p.get('rol', 'General') == role_key]
                elif selection.startswith("Tema: "):
                    topic_key = selection.replace("Tema: ", "")
                    filtered_patterns = [p for p in patterns if p.get('tematica', 'Varios') == topic_key]

                # 3. Generar Mapa Dinámico
                fig = graficar_patrones_prompts(filtered_patterns)
                if fig:
                    fig.update_layout(title=f"<b>Mapa de Inquietudes ({selection})</b>")
                    
                    # Capturar evento de clic en el gráfico
                    # Añadimos key dinámica para forzar refresco correcto al cambiar selección
                    event = st.plotly_chart(fig, width="stretch", on_select="rerun", selection_mode="points", key=f"map_{selection}")
                    
                    # Lógica: Si se toca el mapa, actualizar el filtro (Maestro)
                    if event and event.get("selection") and event["selection"]["points"]:
                        clicked_point = event["selection"]["points"][0]
                        # customdata contiene la etiqueta formateada (ej: "Rol: Director")
                        clicked_val = clicked_point.get("customdata")
                        
                        # Validar si lo clickeado es una opción válida de filtro (Rol o Tema)
                        # Nota: Las "Inquietudes" (hojas) no suelen ser filtros de alto nivel, pero si se desea, se puede adaptar.
                        # Aquí asumimos que si clickea Rol o Tema, filtramos.
                        if clicked_val and (clicked_val.startswith("Rol: ") or clicked_val.startswith("Tema: ") or clicked_val == "Global (Visión General)"):
                            if clicked_val != st.session_state.trend_filter:
                                st.session_state.trend_filter = clicked_val
                                st.rerun()
                    
                    # --- Plan de Acción Recomendado ---
                    st.divider()
                    st.subheader("🧠 Plan de Acción Recomendado (IA)")
                    st.caption("Genera una estrategia de formación basada en las inquietudes detectadas en el mapa.")

                    with col_btn:
                        # Espaciado para alinear con el selectbox
                        st.write("") 
                        st.write("")
                        if st.button("Generar Plan", width="stretch"):
                            st.session_state.gen_plan_clicked = True
                    
                    # Mostrar resultado si se ha solicitado (o usar estado si se prefiere persistencia simple)
                    if st.session_state.get("gen_plan_clicked", False):
                        with st.spinner(f"Diseñando estrategia para: {selection}..."):
                            from logic import generate_action_plan
                            kb_path = CLIENT_CONFIG.get("knowledge_base_folder", "knowledge_base")
                            if not os.path.isabs(kb_path):
                                kb_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), kb_path)
                            # Pasamos la base de conocimiento para que la IA reconozca metodologías específicas (ej. SCARF)
                            plan = generate_action_plan(filtered_patterns, focus=selection, knowledge_context=st.session_state.knowledge_base)
                            st.info(f"Estrategia generada para: **{selection}**")
                            st.markdown(plan)
                            st.session_state.gen_plan_clicked = False # Reset para permitir regenerar
            else:
                st.warning("No se pudieron identificar patrones suficientes.")
        else:
            st.info("No hay prompts registrados aún.")
    else:
        st.warning("No se ha configurado la hoja de registro de prompts.")
