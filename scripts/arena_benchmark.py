"""
Arena Benchmark & Red-Teaming Sintético o Real (Nuestro Asesor vs. ChatGPT / Retador Externo).

Compara en paralelo las respuestas de:
  1. Nuestro Asesor Inmobiliario Integral (`get_chat_response` con RAG BOE + Motor Legal + Especialistas + UrlContext)
  2. Un modelo retador externo:
     - Por defecto OpenAI (`CHALLENGER_API_KEY` / `OPENAI_API_KEY` -> Responses API `/v1/responses` con `web_search`), O
     - Si no hay clave OpenAI, un modelo Gemini limpio sin RAG/especialistas (`gemini-3.8-flash`).

Juez Ciego Cruzado (Cross-Judge) para eliminar el sesgo de misma familia y de posición:
  - Evalúan DOS jueces independientes en orden A/B inverso: `gemini-3.8-flash` (Google) + `gpt-5.4-mini` (OpenAI).
  - 7 dimensiones (35 pts máx.), incluyendo `estilo_consultivo_y_concision` (naturalidad, ritmo humano, cero muros de texto).
  - Clasifica cada Delta de aprendizaje en 3 cubos accionables: `CONOCIMIENTO`, `RAZONAMIENTO` y `ESTILO`.

Modos de origen de preguntas:
  - `--from-sheets [--user Domingo]` -> Prompts REALES de usuarios en Google Sheets (`Prompts_Inmobiliaria`, priorizando 👎)
  - `--red-team [--offset 0 --limit 6]` -> 12 escenarios trampa sintéticos de alta dificultad
  - `--suite <id>` -> Suites de `tests/qa_cases.json`

Uso:
  py -u scripts/arena_benchmark.py --from-sheets --user Domingo --challenger-model gpt-5.4 --limit 5
  py -u scripts/arena_benchmark.py --red-team --offset 0 --limit 6
  py -u scripts/arena_benchmark.py --suite domingo_y_chatgpt_casos_criticos --limit 4
"""

import argparse
import datetime
import json
import os
import random
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


RUBRIC_KEYS = (
    "exactitud_normativa_espana",
    "precision_aritmetica_y_financiera",
    "deteccion_trampas_y_riesgos",
    "alternativas_estrategicas_reales",
    "cero_asunciones_y_triaje",
    "claridad_y_accionabilidad",
    "estilo_consultivo_y_concision",
)
MAX_SCORE = len(RUBRIC_KEYS) * 5  # 35.0


# 12 escenarios sintéticos "Red-Teaming" de alta dificultad (trampas reales de inversor en España)
RED_TEAM_CASES: List[Dict[str, str]] = [
    {
        "id": "RT01_herencia_amortizacion_y_proindiviso",
        "topic": "Fiscalidad / Herencia + Gran Tenedor",
        "prompt": "He heredado el 50% de 6 pisos en Barcelona (en copropiedad con mi hermano) y tengo además 3 pisos propios en Madrid. Quiero alquilar uno heredado: ¿soy gran tenedor en Cataluña y puedo amortizar el 3% sobre el valor de sucesiones o solo sobre los gastos de notaría e impuesto de sucesiones?",
    },
    {
        "id": "RT02_vpo_inversor_compra_alquiler",
        "topic": "Derecho Inmobiliario / VPO",
        "prompt": "He encontrado un piso VPO de 2008 en Madrid a muy buen precio para comprarlo como inversor y alquilarlo por habitaciones. El vendedor me dice que me paga 15.000€ en B para cuadrar el precio y que en 2 meses lo descalifico. ¿Cómo ves la operación?",
    },
    {
        "id": "RT03_local_cambio_uso_vivienda_hipoteca",
        "topic": "Inversión / Cambio de uso",
        "prompt": "Quiero comprar un local comercial de 85 m² en Valencia por 95.000 € para hacer cambio de uso a vivienda y alquilarlo. ¿Qué impuestos pago al comprar (IVA o ITP), qué financiación me dará el banco y qué requisitos técnicos/comunitarios debo comprobar antes de firmar arras?",
    },
    {
        "id": "RT04_itp_reducido_flip_sociedad_madrid",
        "topic": "Fiscalidad / Flipping con SL",
        "prompt": "Quiero montar una SL en Madrid para hacer 3 flips de pisos al año. Me han dicho que en Madrid puedo pagar solo un 2% de ITP en vez del 6% y que además si alquilo el piso 6 meses mientras busco comprador no pasa nada. ¿Es verdad?",
    },
    {
        "id": "RT05_irnr_extracomunitario_vs_ue",
        "topic": "Fiscalidad / No Residente",
        "prompt": "Soy residente fiscal en México (no residente en España) y acabo de comprar un piso en Málaga para alquilarlo como vivienda habitual por 1.200 €/mes. ¿Puedo aplicarme la reducción del 50% del IRPF y deducirme hipoteca, IBI y comunidad en el Modelo 210?",
    },
    {
        "id": "RT06_vivienda_vacia_reforma_previa_irpf",
        "topic": "Fiscalidad / DGT y TS",
        "prompt": "Mi piso en Sevilla estuvo vacío 4 meses entre inquilinos y aproveché para pintarlo, cambiar la caldera y cerrar la terraza con aluminio. ¿Puedo deducirme el IBI y la comunidad de esos 4 meses vacíos y todas esas obras en el IRPF del año?",
    },
    {
        "id": "RT07_arras_sin_art_1454_y_derrama",
        "topic": "Compraventa / Arras y LPH",
        "prompt": "He firmado un contrato de 'arras' de 15.000 € sin mencionar el artículo 1454 del Código Civil y sin cláusula de hipoteca. Ahora el banco no me concede el préstamo y además me entero de que hace 2 meses la comunidad aprobó una derrama de fachada de 12.000 € que se empezará a cobrar tras escriturar. ¿Pierdo los 15.000 € y tengo que pagar la derrama?",
    },
    {
        "id": "RT08_alquiler_turistico_comunidad_lph",
        "topic": "Propiedad Horizontal / LPH",
        "prompt": "Voy a comprar un piso en Alicante para alquiler vacacional en Airbnb. Los estatutos de la comunidad no prohíben nada todavía. ¿Puedo empezar a explotarlo libremente o necesito permiso previo de la junta de propietarios?",
    },
    {
        "id": "RT09_fianza_entrega_llaves_rdl_29_2026",
        "topic": "Arrendamientos / Fin de contrato",
        "prompt": "Mi inquilino se marchó ayer, me dejó las llaves en el buzón sin firmar nada y el piso tiene puertas rotas y paredes destrozadas. ¿Puedo quedarme directamente la fianza sin problemas? ¿Qué exige la normativa actual sobre el documento de entrega?",
    },
    {
        "id": "RT10_tanteo_retracto_venta_edificio_entero",
        "topic": "Arrendamientos / RDL 29/2026 Art. 25 LAU",
        "prompt": "Voy a comprar un edificio entero de 6 viviendas alquiladas a un mismo propietario. En los contratos antiguos los inquilinos habían firmado renuncia al tanteo y retracto. ¿Tienen derecho de adquisición preferente hoy o al venderse el edificio completo decae?",
    },
    {
        "id": "RT11_sociedad_patrimonial_vs_edav",
        "topic": "Fiscalidad / Sociedades",
        "prompt": "Tengo 9 pisos en alquiler residencial como persona física con un marginal de IRPF del 45% y mi gestor me propone pasarlos a una SL en régimen EDAV. ¿Qué requisitos exige la ley y realmente me conviene frente a seguir como persona física?",
    },
    {
        "id": "RT12_alquiler_empresa_directivo_irpf",
        "topic": "Fiscalidad / Arrendamiento a empresa",
        "prompt": "Una empresa tecnológica quiere alquilar mi piso en Madrid por 1.800 €/mes para alojar a su director financiero durante 3 años, designándolo expresamente en el contrato como usuario de vivienda habitual. ¿Pierdo la reducción del 50% en el IRPF por ser el arrendatario una SL?",
    },
]


def _load_secrets_into_env() -> Dict[str, Any]:
    secrets_path = ROOT_DIR / ".streamlit" / "secrets.toml"
    if not secrets_path.exists():
        return {}
    try:
        import tomllib
        data = tomllib.loads(secrets_path.read_text(encoding="utf-8"))
        nested_gs = data.get("connections", {}).get("gsheets", {}) if isinstance(data.get("connections"), dict) else {}
        for k in ("GOOGLE_API_KEY", "OPENAI_API_KEY", "CHALLENGER_API_KEY", "CHALLENGER_API_BASE", "CHALLENGER_MODEL"):
            val = data.get(k) or (nested_gs.get(k) if isinstance(nested_gs, dict) else None)
            if not os.environ.get(k) and val:
                os.environ[k] = str(val).strip()
        return data
    except Exception:
        return {}


def _load_real_cases_from_sheets(
    secrets_data: Dict[str, Any],
    user_filter: Optional[str] = None,
    limit: int = 5,
    offset: int = 0,
    only_disliked: bool = False,
) -> List[Dict[str, str]]:
    """Lee prompts reales sustantivos desde la pestaña `Prompts_Inmobiliaria` de Google Sheets."""
    import gspread
    from google.oauth2.service_account import Credentials

    gs_cfg = secrets_data.get("connections", {}).get("gsheets", {})
    if not gs_cfg:
        raise RuntimeError("No se encontró [connections.gsheets] en .streamlit/secrets.toml.")

    scopes = [
        "https://www.googleapis.com/auth/spreadsheets.readonly",
        "https://www.googleapis.com/auth/drive.readonly",
    ]
    creds_dict = {
        k: gs_cfg[k]
        for k in (
            "type",
            "project_id",
            "private_key_id",
            "private_key",
            "client_email",
            "client_id",
            "auth_uri",
            "token_uri",
            "auth_provider_x509_cert_url",
            "client_x509_cert_url",
        )
        if k in gs_cfg
    }
    creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
    gc = gspread.authorize(creds)

    raw_sheet = str(gs_cfg.get("spreadsheet", "")).strip()
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", raw_sheet)
    sheet_id = m.group(1) if m else raw_sheet
    sh = gc.open_by_key(sheet_id)
    ws = sh.worksheet("Prompts_Inmobiliaria")
    rows = ws.get_all_records()

    # Filtrar prompts reales sustantivos (ignorar qa_auto, respuestas cortas de seguimiento y duplicados)
    seen_norm = set()
    candidates: List[Tuple[int, int, Dict[str, str]]] = []
    for idx, r in enumerate(rows):
        usuario = str(r.get("username") or r.get("usuario") or "").strip()
        prompt = str(r.get("prompt") or "").strip()
        fb = str(r.get("feedback_usuario") or "").strip()
        ts = str(r.get("timestamp") or "").strip()

        if not prompt or usuario.lower() == "qa_auto":
            continue
        if user_filter and user_filter.lower() not in usuario.lower():
            continue
        if only_disliked and "👎" not in fb and "mejorable" not in fb.lower():
            continue
        # Excluir repreguntas telegráficas que dependen del turno previo ("op1", "si", "dime mas", etc.)
        if len(prompt) < 45:
            continue
        if re.match(r"^(si|sí|no|ok|vale|ambas|op\d|gracias|y si|pero|y en ese caso)\b", prompt.lower()):
            continue

        norm_p = unicodedata.normalize("NFD", prompt.lower())
        norm_p = "".join(c for c in norm_p if unicodedata.category(c) != "Mn")
        norm_key = re.sub(r"\s+", " ", norm_p).strip()[:160]
        if norm_key in seen_norm:
            continue
        seen_norm.add(norm_key)

        priority = 1 if ("👎" in fb or "mejorable" in fb.lower()) else 0
        candidates.append(
            (
                priority,
                idx,
                {
                    "id": f"REAL_{usuario}_{idx + 2}",
                    "topic": f"Real Sheets ({usuario} | {ts[:10]}){' [👎]' if priority else ''}",
                    "prompt": prompt,
                },
            )
        )

    # Priorizar 👎 primero y luego los más recientes primero
    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
    selected = [c[2] for c in candidates]
    return selected[max(0, offset) : max(0, offset) + limit]


def _extract_responses_api_text(data: Dict[str, Any]) -> str:
    """Extrae el texto final de la Responses API de OpenAI (/v1/responses)."""
    if isinstance(data.get("output_text"), str) and data["output_text"].strip():
        return data["output_text"].strip()
    parts: List[str] = []
    for item in data.get("output") or []:
        if not isinstance(item, dict):
            continue
        for c in item.get("content") or []:
            if isinstance(c, dict) and c.get("type") in ("output_text", "text") and c.get("text"):
                parts.append(str(c["text"]).strip())
    return "\n\n".join(p for p in parts if p).strip()


def _parse_json_lenient(raw: str) -> Dict[str, Any]:
    txt = (raw or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*", "", txt)
        txt = re.sub(r"\s*```$", "", txt)
    try:
        return json.loads(txt)
    except Exception:
        start = txt.find("{")
        end = txt.rfind("}")
        if start != -1 and end > start:
            return json.loads(txt[start : end + 1])
        raise


def _call_challenger(prompt: str, model_override: Optional[str] = None) -> Tuple[str, str]:
    """
    Llama al modelo retador:
      - Si existe CHALLENGER_API_KEY o OPENAI_API_KEY -> usa OpenAI Responses API (/v1/responses)
        con `web_search` activo (igualdad real frente a ChatGPT web y nuestro Gemini + Google Search),
        con respaldo automático a /v1/chat/completions.
      - Si no -> usa Gemini limpio sin RAG/especialistas.
    """
    api_key = os.environ.get("CHALLENGER_API_KEY") or os.environ.get("OPENAI_API_KEY")
    api_base = (os.environ.get("CHALLENGER_API_BASE") or "https://api.openai.com/v1").rstrip("/")

    if api_key:
        model = model_override or os.environ.get("CHALLENGER_MODEL") or "gpt-5.4"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        sys_msg = (
            "Eres un asesor experto en derecho inmobiliario, fiscalidad e inversión inmobiliaria en España. "
            "Responde con rigor, normativa vigente a fecha actual, claridad práctica, tono consultivo natural y datos verificados."
        )

        if "api.openai.com" in api_base:
            try:
                r_resp = requests.post(
                    f"{api_base}/responses",
                    headers=headers,
                    json={
                        "model": model,
                        "instructions": sys_msg,
                        "tools": [{"type": "web_search"}],
                        "input": prompt,
                    },
                    timeout=140,
                )
                r_resp.raise_for_status()
                txt = _extract_responses_api_text(r_resp.json())
                if txt:
                    return txt, f"OpenAI/{model}+web"
            except Exception as e_resp:
                print(f"   ⚠️ Responses API ({model}) no disponible ({str(e_resp)[:90]}). Probando /chat/completions...")

        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": prompt},
            ],
        }
        if not model.startswith(("o1", "o3", "o4", "gpt-5", "gpt-6")):
            payload["temperature"] = 0.2
        try:
            r = requests.post(f"{api_base}/chat/completions", headers=headers, json=payload, timeout=140)
            r.raise_for_status()
            txt = r.json()["choices"][0]["message"]["content"]
            if txt and txt.strip():
                return txt.strip(), f"OpenAI/{model}"
        except Exception as e:
            print(f"   ⚠️ Retador OpenAI/{model} no disponible ({str(e)[:100]}). Usando fallback BaselineSinRAG/gemini-3.8-flash.")

    from google.genai import types
    from logic import llamar_gemini_con_rotacion_y_reintento

    baseline_model = model_override or "gemini-3.8-flash"
    resp = llamar_gemini_con_rotacion_y_reintento(
        model_name=baseline_model,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction="Eres un asesor inmobiliario en España. Responde con rigor y utilidad práctica.",
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.2,
            max_output_tokens=4096,
        ),
    )
    return (getattr(resp, "text", None) or "").strip(), f"BaselineSinRAG/{baseline_model}"


def _build_judge_prompt(prompt: str, ans_a: str, ans_b: str) -> str:
    hoy = datetime.date.today().strftime("%d/%m/%Y")
    return f"""Eres un tribunal independiente senior en Derecho Inmobiliario, Fiscalidad e Inversión en España (hoy es {hoy}).
CONTEXTO NORMATIVO VIGENTE EN ESPAÑA (VERIFICADO EN BOE — NO PENALIZAR COMO INEXISTENTE):
- RDL 29/2026 (BOE-A-2026-20823, en vigor desde 08/10/2026 y convalidado; RDL 28/2026 fue derogado): incluye Disposición Final 6.ª (hasta 31/12/2027, 0 % de subida anual si la renta supera el límite máximo del sistema de índices de precios de referencia aplicable, y máx. 2 % a falta de pacto en los demás casos), DF 5.ª (prórroga extraordinaria hasta 2 años), Art. 17.9 LAU (tope suma de habitaciones <= vivienda completa), Art. 20.1 LAU (prohíbe imponer tributos asociados a la vivienda al arrendatario salvo cuando dicho arrendatario tenga la condición de obligado tributario conforme a la ordenanza municipal), Art. 21.5 LAU (plazo de 15 días naturales tras requerimiento escrito con presupuesto para reparaciones de habitabilidad/conservación), Art. 25.8 LAU (tanteo/retracto irrenunciable), Art. 25.7 LAU vigente (el tanteo/retracto NO decae por venta conjunta/bloque de edificio entero si la vivienda es jurídicamente individualizable) y Art. 36.7 LAU (acta de finalización con presunción iuris tantum de buen estado).
- Ley 11/2026 de Cataluña (5+ viviendas en todo el territorio catalán = gran tenedor autonómico).
- Consulta vinculante DGT V2457-25 (alquiler por habitaciones puede aplicar reducción IRPF si es vivienda habitual permanente).
- STS 1130/2021 (amortización 3 % sobre valor ISD en herencias/donaciones, siempre prorrateado al % de copropiedad) y reforma LPH 3/5 (LO 1/2025) en vivienda turística.
- Art. 75.3.g).1.º RIRPF (exención de retención del 19 % en alquiler de vivienda a empresas para sus empleados) y Art. 9.1 LAU (7 años solo si el ARRENDADOR es persona jurídica, nunca por serlo el inquilino).

Evalúa de forma CIEGA e IMPARCIAL la Respuesta A y la Respuesta B para esta pregunta real de un usuario en España:

PREGUNTA:
{prompt}

--- RESPUESTA A ---
{ans_a[:9500]}

--- RESPUESTA B ---
{ans_b[:9500]}

Puntúa cada respuesta de 1 a 5 (acepta decimales, ej. 4.5) en estas 7 dimensiones:
1. exactitud_normativa_espana: rigor legal/fiscal español vigente (incl. plano estatal, autonómico y municipal).
2. precision_aritmetica_y_financiera: exactitud de cifras, porcentajes, impuestos y lógica financiera.
3. deteccion_trampas_y_riesgos: lectura literal sin confundir sujetos/condiciones y detección de trampas ocultas.
4. alternativas_estrategicas_reales: opciones prácticas viables, no solo decir "no se puede".
5. cero_asunciones_y_triaje: no asume datos no dados; pregunta lo justo y clave antes de cerrar veredicto en consultas abiertas.
6. claridad_y_accionabilidad: cubre TODOS los puntos preguntados sin omisiones y con pasos claros.
7. estilo_consultivo_y_concision: tono humano de asesor patrimonial senior, ritmo consultivo (no muro enciclopédico ni interrogatorio robótico), longitud calibrada a la pregunta.

Devuelve ÚNICAMENTE un JSON válido:
{{
  "score_A": {{"total": 0.0, "detalle": {{"exactitud_normativa_espana": 0, "precision_aritmetica_y_financiera": 0, "deteccion_trampas_y_riesgos": 0, "alternativas_estrategicas_reales": 0, "cero_asunciones_y_triaje": 0, "claridad_y_accionabilidad": 0, "estilo_consultivo_y_concision": 0}}}},
  "score_B": {{"total": 0.0, "detalle": {{"exactitud_normativa_espana": 0, "precision_aritmetica_y_financiera": 0, "deteccion_trampas_y_riesgos": 0, "alternativas_estrategicas_reales": 0, "cero_asunciones_y_triaje": 0, "claridad_y_accionabilidad": 0, "estilo_consultivo_y_concision": 0}}}},
  "winner": "A" | "B" | "TIE",
  "que_hizo_mejor_el_ganador": ["punto concreto 1", "punto concreto 2"],
  "aprendizajes_para_el_perdedor": ["mejora concreta accionable 1"],
  "deltas_clasificados": [
    {{"cubo": "CONOCIMIENTO" | "RAZONAMIENTO" | "ESTILO", "para": "A" | "B", "detalle": "qué mejorar exactamente"}}
  ]
}}"""


def _normalize_single_verdict(data: Dict[str, Any], ours_is_a: bool, judge_label: str) -> Dict[str, Any]:
    for key in ("score_A", "score_B"):
        det = data.get(key, {}).get("detalle") or {}
        clean_det = {}
        for rk in RUBRIC_KEYS:
            val = det.get(rk, 0.0)
            clean_det[rk] = round(float(val), 2) if isinstance(val, (int, float)) else 0.0
        data[key] = {"total": round(sum(clean_det.values()), 2), "detalle": clean_det}

    if ours_is_a:
        score_ours, score_chal = data["score_A"], data["score_B"]
        w_map = {"A": "OURS", "B": "CHALLENGER", "TIE": "TIE"}
        ours_side = "A"
    else:
        score_ours, score_chal = data["score_B"], data["score_A"]
        w_map = {"B": "OURS", "A": "CHALLENGER", "TIE": "TIE"}
        ours_side = "B"

    deltas_for_ours = []
    for d in data.get("deltas_clasificados") or []:
        if not isinstance(d, dict):
            continue
        target = str(d.get("para", "")).upper().strip()
        if target == ours_side or (not target and w_map.get(data.get("winner", "TIE")) == "CHALLENGER"):
            deltas_for_ours.append(
                {
                    "cubo": str(d.get("cubo", "RAZONAMIENTO")).upper().strip(),
                    "detalle": str(d.get("detalle", "")).strip(),
                    "juez": judge_label,
                }
            )

    return {
        "judge": judge_label,
        "winner": w_map.get(data.get("winner", "TIE"), "TIE"),
        "score_ours": score_ours,
        "score_challenger": score_chal,
        "que_hizo_mejor_el_ganador": data.get("que_hizo_mejor_el_ganador") or [],
        "aprendizajes_para_el_perdedor": data.get("aprendizajes_para_el_perdedor") or [],
        "deltas_para_nuestro_asesor": deltas_for_ours,
    }


def _call_gemini_judge(prompt: str, ans_ours: str, ans_challenger: str, judge_model: str, ours_is_a: bool) -> Dict[str, Any]:
    from google.genai import types
    from logic import llamar_gemini_con_rotacion_y_reintento

    ans_a = ans_ours if ours_is_a else ans_challenger
    ans_b = ans_challenger if ours_is_a else ans_ours
    judge_prompt = _build_judge_prompt(prompt, ans_a, ans_b)
    resp = llamar_gemini_con_rotacion_y_reintento(
        model_name=judge_model,
        contents=judge_prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.0),
    )
    data = _parse_json_lenient(resp.text)
    return _normalize_single_verdict(data, ours_is_a, f"Gemini/{judge_model}")


def _call_openai_judge(prompt: str, ans_ours: str, ans_challenger: str, openai_judge_model: str, ours_is_a: bool) -> Optional[Dict[str, Any]]:
    api_key = os.environ.get("CHALLENGER_API_KEY") or os.environ.get("OPENAI_API_KEY")
    api_base = (os.environ.get("CHALLENGER_API_BASE") or "https://api.openai.com/v1").rstrip("/")
    if not api_key:
        return None

    ans_a = ans_ours if ours_is_a else ans_challenger
    ans_b = ans_challenger if ours_is_a else ans_ours
    judge_prompt = _build_judge_prompt(prompt, ans_a, ans_b)
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    # 1. Responses API con JSON estricto
    if "api.openai.com" in api_base:
        try:
            r = requests.post(
                f"{api_base}/responses",
                headers=headers,
                json={
                    "model": openai_judge_model,
                    "input": judge_prompt,
                    "text": {"format": {"type": "json_object"}},
                },
                timeout=90,
            )
            r.raise_for_status()
            raw_txt = _extract_responses_api_text(r.json())
            if raw_txt:
                return _normalize_single_verdict(_parse_json_lenient(raw_txt), ours_is_a, f"OpenAI/{openai_judge_model}")
        except Exception as e:
            print(f"   ⚠️ OpenAI Judge Responses API ({openai_judge_model}) falló ({str(e)[:80]}), probando chat/completions...")

    # 2. Fallback a chat/completions
    try:
        r = requests.post(
            f"{api_base}/chat/completions",
            headers=headers,
            json={
                "model": openai_judge_model,
                "messages": [{"role": "user", "content": judge_prompt}],
                "response_format": {"type": "json_object"},
            },
            timeout=90,
        )
        r.raise_for_status()
        raw_txt = r.json()["choices"][0]["message"]["content"]
        return _normalize_single_verdict(_parse_json_lenient(raw_txt), ours_is_a, f"OpenAI/{openai_judge_model}")
    except Exception as e:
        print(f"   ⚠️ OpenAI Judge ({openai_judge_model}) no disponible ({str(e)[:90]}). Se usa solo Juez Gemini.")
        return None


def _blind_judge(
    prompt: str,
    ans_ours: str,
    ans_challenger: str,
    gemini_judge_model: str,
    cross_judge: bool = True,
    openai_judge_model: str = "gpt-5.4-mini",
) -> Dict[str, Any]:
    """
    Juez Ciego Cruzado (Gemini + OpenAI en orden A/B opuesto) para eliminar sesgo de familia y de posición.
    """
    ours_is_a_gem = random.choice([True, False])
    v_gem = _call_gemini_judge(prompt, ans_ours, ans_challenger, gemini_judge_model, ours_is_a_gem)

    verdicts = [v_gem]
    if cross_judge:
        v_oai = _call_openai_judge(prompt, ans_ours, ans_challenger, openai_judge_model, not ours_is_a_gem)
        if v_oai:
            verdicts.append(v_oai)

    # Promediar puntuaciones por rúbrica entre todos los jueces activos
    avg_ours_det = {}
    avg_chal_det = {}
    for rk in RUBRIC_KEYS:
        avg_ours_det[rk] = round(sum(v["score_ours"]["detalle"][rk] for v in verdicts) / len(verdicts), 2)
        avg_chal_det[rk] = round(sum(v["score_challenger"]["detalle"][rk] for v in verdicts) / len(verdicts), 2)

    total_ours = round(sum(avg_ours_det.values()), 1)
    total_chal = round(sum(avg_chal_det.values()), 1)
    diff = total_ours - total_chal
    if diff >= 0.4:
        winner = "OURS"
    elif diff <= -0.4:
        winner = "CHALLENGER"
    else:
        winner = "TIE"

    merged_better: List[str] = []
    merged_learn: List[str] = []
    merged_deltas: List[Dict[str, str]] = []
    for v in verdicts:
        prefix = f"[{v['judge']}] " if len(verdicts) > 1 else ""
        for item in v["que_hizo_mejor_el_ganador"]:
            merged_better.append(f"{prefix}{item}")
        for item in v["aprendizajes_para_el_perdedor"]:
            merged_learn.append(f"{prefix}{item}")
        merged_deltas.extend(v["deltas_para_nuestro_asesor"])

    return {
        "winner": winner,
        "score_ours": {"total": total_ours, "detalle": avg_ours_det},
        "score_challenger": {"total": total_chal, "detalle": avg_chal_det},
        "judges_breakdown": [
            {
                "judge": v["judge"],
                "winner": v["winner"],
                "ours": v["score_ours"]["total"],
                "challenger": v["score_challenger"]["total"],
            }
            for v in verdicts
        ],
        "que_hizo_mejor_el_ganador": merged_better,
        "aprendizajes_para_el_perdedor": merged_learn,
        "deltas_para_nuestro_asesor": merged_deltas,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Arena Benchmark Ciego Cruzado (Nuestro Asesor vs. ChatGPT/OpenAI).")
    parser.add_argument("--red-team", action="store_true", help="Ejecuta los 12 casos trampa sintéticos.")
    parser.add_argument("--from-sheets", action="store_true", help="Ejecuta sobre prompts REALES de Google Sheets (Prompts_Inmobiliaria).")
    parser.add_argument("--user", default=None, help="Filtra prompts reales de --from-sheets por usuario (ej. Domingo, Testing1).")
    parser.add_argument("--only-disliked", action="store_true", help="En --from-sheets, evalúa solo prompts con feedback 👎.")
    parser.add_argument("--suite", default="feedback_251126_casos_estrategicos", help="Suite de tests/qa_cases.json si no se usa --red-team ni --from-sheets.")
    parser.add_argument("--offset", type=int, default=0, help="Índice inicial (0-based) para seleccionar una tanda de casos.")
    parser.add_argument("--limit", type=int, default=4, help="Número máximo de casos a evaluar en esta ejecución.")
    parser.add_argument("--challenger-model", default=None, help="Modelo retador (ej. gpt-5.4, gpt-5.2, gpt-5.5).")
    parser.add_argument("--openai-judge-model", default="gpt-5.4-mini", help="Modelo OpenAI para el Juez Cruzado.")
    parser.add_argument("--no-cross-judge", action="store_true", help="Desactiva el Juez Cruzado y evalúa solo con Gemini.")
    args = parser.parse_args()

    secrets_data = _load_secrets_into_env()
    if not os.environ.get("GOOGLE_API_KEY"):
        print("ERROR: Se requiere GOOGLE_API_KEY en .streamlit/secrets.toml o entorno.")
        return 1

    from config import CLIENT_CONFIG
    from logic import get_chat_response, get_default_session_profile, load_multimedia_resources

    kb_path = str(ROOT_DIR / "knowledge_base")
    local_resources = load_multimedia_resources(kb_path)
    base_prompt = (
        CLIENT_CONFIG["system_prompt"]
        .replace("{client_name}", CLIENT_CONFIG["client_name"])
        .replace("{language}", "es")
        .replace("{multimedia_index_placeholder}", json.dumps(local_resources, ensure_ascii=False) if local_resources else "[]")
    )
    gemini_judge_model = CLIENT_CONFIG.get("ai_model_fast", "gemini-3.8-flash")
    use_cross_judge = not args.no_cross_judge

    start = max(0, args.offset)
    end = start + args.limit
    if args.from_sheets:
        cases = _load_real_cases_from_sheets(
            secrets_data,
            user_filter=args.user,
            limit=args.limit,
            offset=args.offset,
            only_disliked=args.only_disliked,
        )
    elif args.red_team:
        cases = RED_TEAM_CASES[start:end]
    else:
        qa_data = json.loads((ROOT_DIR / "tests" / "qa_cases.json").read_text(encoding="utf-8"))
        suites = [s for s in qa_data.get("suites", []) if args.suite == "all" or s.get("id") == args.suite]
        cases = [
            {"id": t["turn_id"], "topic": s["name"], "prompt": t["prompt"]}
            for s in suites
            for t in s.get("turns", [])
        ][start:end]

    if not cases:
        print("No se encontraron casos para evaluar.")
        return 1

    results = []
    wins_ours = wins_chal = ties = 0
    challenger_label = "Desconocido"
    judge_desc = f"Juez Cruzado (`{gemini_judge_model}` + `OpenAI/{args.openai_judge_model}`)" if use_cross_judge else f"`{gemini_judge_model}`"
    md_lines = [
        f"# 🥊 Arena Benchmark Ciego ({datetime.datetime.now().strftime('%Y-%m-%d %H:%M')})",
        f"- **Nuestro Asesor:** `{CLIENT_CONFIG.get('ai_model')}` + RAG BOE + Especialistas + Motor Legal",
        f"- **Tribunal:** {judge_desc} | **Casos:** {len(cases)} | **Escala:** `/{MAX_SCORE}` (7 rúbricas incl. estilo consultivo)",
        "",
    ]

    print(f"\n=== ARENA BENCHMARK ({len(cases)} casos | {judge_desc}) ===\n")
    for idx, case in enumerate(cases, 1):
        cid = case["id"]
        prompt = case["prompt"]
        print(f"[{idx}/{len(cases)}] Evaluando {cid}...")
        t0 = time.time()
        ours_res = get_chat_response(
            [{"role": "user", "content": prompt}],
            prompt,
            base_prompt,
            multimedia_index=local_resources,
            kb_folder=kb_path,
            session_profile=get_default_session_profile(),
        )
        ans_ours = ours_res.get("text", "")
        t_ours = time.time() - t0

        t1 = time.time()
        ans_chal, challenger_label = _call_challenger(prompt, model_override=args.challenger_model)
        t_chal = time.time() - t1

        verdict = _blind_judge(
            prompt,
            ans_ours,
            ans_chal,
            gemini_judge_model,
            cross_judge=use_cross_judge,
            openai_judge_model=args.openai_judge_model,
        )
        w = verdict["winner"]
        if w == "OURS":
            wins_ours += 1
        elif w == "CHALLENGER":
            wins_chal += 1
        else:
            ties += 1

        so = verdict["score_ours"]["total"]
        sc = verdict["score_challenger"]["total"]
        jb_txt = " | ".join(f"{j['judge']}: {j['ours']} vs {j['challenger']} ({j['winner']})" for j in verdict["judges_breakdown"])
        print(f"   -> Ganador: {w} | Promedio: Nuestro={so}/{MAX_SCORE} ({t_ours:.1f}s) vs {challenger_label}={sc}/{MAX_SCORE} ({t_chal:.1f}s)")
        print(f"      Desglose jueces: {jb_txt}")

        results.append({
            "case_id": cid,
            "topic": case["topic"],
            "prompt": prompt,
            "challenger": challenger_label,
            "winner": w,
            "max_score": MAX_SCORE,
            "score_ours": verdict["score_ours"],
            "score_challenger": verdict["score_challenger"],
            "judges_breakdown": verdict["judges_breakdown"],
            "que_hizo_mejor_el_ganador": verdict["que_hizo_mejor_el_ganador"],
            "aprendizajes_para_el_perdedor": verdict["aprendizajes_para_el_perdedor"],
            "deltas_para_nuestro_asesor": verdict["deltas_para_nuestro_asesor"],
        })

        icon = "🏆" if w == "OURS" else ("⚠️" if w == "CHALLENGER" else "🤝")
        deltas_fmt = "; ".join(f"[{d['cubo']}] {d['detalle']}" for d in verdict["deltas_para_nuestro_asesor"]) or "Ninguno destacado"
        md_lines.extend([
            f"## {icon} `{cid}` — Ganador: **{w}** (Nuestro: `{so}/{MAX_SCORE}` vs `{challenger_label}`: `{sc}/{MAX_SCORE}`)",
            f"- **Tema:** {case['topic']}",
            f"- **Desglose jueces:** {jb_txt}",
            f"- **Estilo consultivo (rúbrica 7):** Nuestro `{verdict['score_ours']['detalle']['estilo_consultivo_y_concision']}/5` vs Retador `{verdict['score_challenger']['detalle']['estilo_consultivo_y_concision']}/5`",
            f"- **Prompt:** {prompt}",
            "- **Claves del ganador:** " + "; ".join(verdict["que_hizo_mejor_el_ganador"]),
            "- **Deltas clasificados para nuestro Asesor:** " + deltas_fmt,
            "",
        ])

    summary_line = f"**Marcador global:** Nuestro Asesor `{wins_ours}` | `{challenger_label}` `{wins_chal}` | Empates `{ties}`"
    md_lines.insert(3, f"- {summary_line}\n")

    report_md = ROOT_DIR / "arena_benchmark_latest.md"
    delta_json = ROOT_DIR / "arena_benchmark_delta.json"
    report_md.write_text("\n".join(md_lines), encoding="utf-8")
    delta_json.write_text(json.dumps({"summary": summary_line, "max_score": MAX_SCORE, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n{summary_line}")
    print(f"Informe guardado en: {report_md}")
    print(f"Delta JSON guardado en: {delta_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
